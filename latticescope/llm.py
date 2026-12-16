"""Optional AI summaries through the Claude Messages API.

Only used when the ANTHROPIC_API_KEY environment variable is set (a GitHub
repository secret in the workflow). Every failure is logged and skipped, so the
dashboard never breaks because of this step.
"""
from __future__ import annotations

import json
import logging
import os
import re
import urllib.request

log = logging.getLogger("latticescope")

API = "https://api.anthropic.com/v1/messages"


def available(cfg) -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY")) and bool(cfg.get("llm", "enabled", default=True))


def _call(model: str, system: str, user: str, max_tokens: int = 4000) -> str:
    body = json.dumps({
        "model": model,
        "max_tokens": max_tokens,
        "system": system,
        "messages": [{"role": "user", "content": user}],
    }).encode()
    req = urllib.request.Request(API, data=body, method="POST", headers={
        "x-api-key": os.environ["ANTHROPIC_API_KEY"],
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    })
    with urllib.request.urlopen(req, timeout=180) as r:
        data = json.loads(r.read())
    return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")


def _extract_json(text: str):
    text = text.strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    for open_c, close_c in (("[", "]"), ("{", "}")):
        a, b = text.find(open_c), text.rfind(close_c)
        if a != -1 and b > a:
            try:
                return json.loads(text[a:b + 1])
            except json.JSONDecodeError:
                continue
    raise ValueError("no JSON found in model output")


SUMMARY_SYSTEM = """You summarise new arXiv papers for one researcher.
Researcher profile: {profile}

For each paper return an object with:
  "id": the arXiv id given,
  "tldr": what the paper does and finds, at most 30 words, plain text, no hype,
  "why": one sentence (max 25 words) on how it connects to the researcher's
         work, or "" if it does not,
  "details": {{"action": lattice action or null, "nf": flavours like "2+1" or null,
              "observables": short list of main observables or null,
              "temperature": temperature/chemical-potential range or null}}
Use null for anything the abstract does not state. Never guess.
Return only a JSON array, one object per paper, in the given order."""


def summarize(cfg, papers: list[dict], cache: dict) -> dict:
    """Return {id: summary}; uses and updates `cache` (keyed by id+version)."""
    if not available(cfg) or not papers:
        return {}
    model = cfg.get("llm", "model", default="claude-haiku-5-5")
    batch_size = int(cfg.get("llm", "batch_size", default=12))
    limit = int(cfg.get("llm", "max_papers_per_day", default=120))
    system = SUMMARY_SYSTEM.format(profile=" ".join((cfg.profile.get("summary") or "").split()))

    out, todo = {}, []
    for p in papers:
        key = f"{p['id']}{p.get('version', '')}"
        if key in cache:
            out[p["id"]] = cache[key]
        else:
            todo.append(p)
    todo = todo[:limit]
    for i in range(0, len(todo), batch_size):
        batch = todo[i:i + batch_size]
        user = "\n\n".join(
            f"[{p['id']}] {p['title']}\nAuthors: {', '.join(p['authors'][:8])}\n"
            f"Abstract: {p['abstract']}" for p in batch)
        try:
            items = _extract_json(_call(model, system, user))
            for obj in items if isinstance(items, list) else []:
                pid = str(obj.get("id", "")).strip()
                match = next((p for p in batch if p["id"] == pid), None)
                if not match:
                    continue
                s = {"tldr": obj.get("tldr") or "", "why": obj.get("why") or "",
                     "details": obj.get("details") or {}}
                out[pid] = s
                cache[f"{pid}{match.get('version', '')}"] = s
        except Exception as e:  # noqa: BLE001
            log.warning("summary batch %d failed: %s", i // batch_size, e)
    log.info("AI summaries: %d papers (%d new)", len(out), len(todo))
    return out


BRIEFING_SYSTEM = """You write a weekly research briefing for one researcher.
Researcher profile: {profile}

You get the week's most relevant arXiv papers (id, title, abstract excerpt).
Return JSON: {{"headline": one sentence on the week's most important development
for this researcher, "themes": [{{"title": short theme name, "summary": 2-3
sentences in plain language on what the papers in this theme show and how they
relate, "ids": [arXiv ids]}}] (2-5 themes), "read_first": [up to 3 arXiv ids,
most worth reading first, with "reason" for each as {{"id":..., "reason":...}}]}}.
Only use information in the abstracts. No hype."""


def weekly_briefing(cfg, papers: list[dict]) -> dict | None:
    if not available(cfg) or not papers:
        return None
    model = cfg.get("llm", "briefing_model", default=cfg.get("llm", "model", default="claude-haiku-5-5"))
    system = BRIEFING_SYSTEM.format(profile=" ".join((cfg.profile.get("summary") or "").split()))
    user = "\n\n".join(f"[{p['id']}] {p['title']}\n{p.get('abstract', '')[:900]}" for p in papers)
    try:
        obj = _extract_json(_call(model, system, user, max_tokens=3000))
        return obj if isinstance(obj, dict) else None
    except Exception as e:  # noqa: BLE001
        log.warning("weekly briefing failed: %s", e)
        return None
