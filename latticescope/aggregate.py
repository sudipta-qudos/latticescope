"""Build the JSON files the dashboard reads from the archive of day files."""
from __future__ import annotations

import collections
import datetime as dt
import json
import logging
import os
from pathlib import Path

from . import llm
from .scoring import detect_collaborations
from .textutil import detex, tidy_tex

log = logging.getLogger("latticescope")


def _read(path: Path, default=None):
    try:
        return json.loads(path.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def _write(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")))


def compact(p: dict) -> dict:
    return {
        "id": p["id"], "version": p.get("version", ""), "title": p["title"],
        "authors": p["authors"][:8], "n_authors": len(p["authors"]),
        "date": p["date"], "home": p["home"], "announce": p["announce"],
        "score": p["score"], "topics": [t["id"] for t in p.get("topics", [])],
        "followed": p.get("followed", []), "is_self": p.get("is_self", False),
        "relevance": p.get("relevance", ""), "collabs": p.get("collabs", []),
    }


def iso_week(date_str: str) -> tuple[str, dt.date]:
    d = dt.date.fromisoformat(date_str)
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}", d - dt.timedelta(days=d.weekday())


def _is_shown(p):
    return p.get("relevance") not in ("", "borderline", "author", None)


def rebuild(cfg, use_llm: bool = True) -> None:
    data = cfg.data_dir
    day_files = sorted((data / "days").glob("*.json"))
    days = []
    for f in day_files:
        d = _read(f)
        if not d:
            continue
        # days archived before the Collaboration filter existed get tagged once
        # (and their TeX accents / braces cleaned, e.g. D\'enes -> Dénes)
        if any("collabs" not in p for p in d.get("papers", [])):
            for p in d["papers"]:
                p["authors"] = [detex(x) for x in p.get("authors", [])]
                p["title"] = tidy_tex(p.get("title", ""))
                p["abstract"] = tidy_tex(p.get("abstract", ""))
                p["collabs"] = detect_collaborations(cfg, p)
            _write(f, d)
        days.append(d)
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")

    # ---- index -----------------------------------------------------------
    _write(data / "index.json", {
        "generated_at": now,
        "latest": days[-1]["date"] if days else None,
        "days": [{"date": d["date"], "source": d.get("source", "rss"), "counts": d["counts"]}
                 for d in reversed(days)],
    })

    # ---- recent (compact, for 7-day views and local author search) --------
    n_recent = int(cfg.get("archive", "recent_days", default=30))
    recent = [compact(p) for d in days[-n_recent:] for p in d["papers"] if _is_shown(p)]
    _write(data / "recent.json", {"generated_at": now, "papers": recent})

    # ---- followed authors --------------------------------------------------
    window = int(cfg.get("archive", "author_window_days", default=120))
    cutoff = (dt.date.today() - dt.timedelta(days=window)).isoformat()
    by_author = collections.defaultdict(list)
    mine = []
    for d in days:
        if d["date"] < cutoff:
            continue
        for p in d["papers"]:
            if not (_is_shown(p) or p.get("relevance") == "author"):
                continue
            for name in p.get("followed", []):
                by_author[name].append(compact(p))
            if p.get("is_self"):
                mine.append(compact(p))
    authors = []
    for f in cfg.followed:
        authors.append({"name": f["name"], "kind": "author",
                        "papers": sorted(by_author.get(f["name"], []), key=lambda p: p["date"], reverse=True)})
    for c in cfg.collaborations:
        authors.append({"name": c, "kind": "collaboration",
                        "papers": sorted(by_author.get(c, []), key=lambda p: p["date"], reverse=True)})
    _write(data / "authors.json", {"generated_at": now, "window_days": window, "authors": authors,
                                   "self": sorted(mine, key=lambda p: p["date"], reverse=True)})

    # ---- trends & weekly ---------------------------------------------------
    weeks = collections.OrderedDict()
    for d in days:
        key, start = iso_week(d["date"])
        w = weeks.setdefault(key, {"week": key, "start": start.isoformat(),
                                   "end": (start + dt.timedelta(days=6)).isoformat(),
                                   "days": [], "sources": set(), "papers": [],
                                   "counts": collections.Counter()})
        w["days"].append(d["date"])
        w["sources"].add(d.get("source", "rss"))
        for cat, c in d["counts"].items():
            if cfg.categories.get(cat, {}).get("mode") == "all":
                w["counts"][f"{cat}"] += c.get("new", 0) + c.get("cross", 0)
                w["counts"][f"{cat}:replace"] += c.get("replace", 0)
            else:
                w["counts"][f"{cat}"] += c.get("shown", 0)
                w["counts"][f"{cat}:total"] += c.get("total", 0)
        w["papers"].extend(p for p in d["papers"] if _is_shown(p))

    topic_ids = [t.id for t in cfg.topics]
    trend = {"generated_at": now, "weeks": [], "categories": collections.defaultdict(list),
             "topics": {t: [] for t in topic_ids}, "partial": []}
    current_week = iso_week(dt.date.today().isoformat())[0]
    for key, w in weeks.items():
        trend["weeks"].append({"week": key, "start": w["start"],
                               "backfill": w["sources"] == {"backfill"}})
        for cat in cfg.categories:
            trend["categories"][cat].append(w["counts"].get(cat, 0))
        tc = collections.Counter()
        for p in w["papers"]:
            if p["announce"].startswith("replace"):
                continue
            for t in p.get("topics", []):
                if t.get("via") == "keyword":
                    tc[t["id"]] += 1
        for t in topic_ids:
            trend["topics"][t].append(tc.get(t, 0))
        trend["partial"].append(key == current_week)
    trend["categories"] = dict(trend["categories"])
    trend["labels"] = {t.id: t.label for t in cfg.topics}
    _write(data / "trends.json", trend)

    weekly_index = []
    llm_ok = use_llm and llm.available(cfg)
    for key, w in weeks.items():
        fresh = [p for p in w["papers"] if not p["announce"].startswith("replace")]
        fresh.sort(key=lambda p: -p["score"])
        tc = collections.Counter(t["id"] for p in fresh for t in p.get("topics", []) if t.get("via") == "keyword")
        has_friday = any(dt.date.fromisoformat(x).weekday() == 4 for x in w["days"])
        complete = key != current_week or has_friday
        path = data / "weekly" / f"{key}.json"
        old = _read(path, {}) or {}
        briefing = old.get("briefing")
        if (briefing is None and complete and llm_ok and "rss" in w["sources"]):
            briefing = llm.weekly_briefing(cfg, fresh[:25])
        rec = {
            "week": key, "start": w["start"], "end": w["end"], "days": w["days"],
            "complete": complete, "backfill": w["sources"] == {"backfill"},
            "counts": dict(w["counts"]),
            "n_papers": len(fresh),
            "top": [dict(compact(p), abstract=p.get("abstract", "")[:600],
                         summary=p.get("summary")) for p in fresh[:12]],
            "followed": [compact(p) for p in fresh if p.get("followed") or p.get("is_self")],
            "topics": [{"id": t, "label": trend["labels"].get(t, t), "n": n} for t, n in tc.most_common(8)],
            "briefing": briefing,
        }
        _write(path, rec)
        weekly_index.append({"week": key, "start": w["start"], "end": w["end"],
                             "complete": complete, "n_papers": len(fresh),
                             "has_briefing": bool(briefing)})
    _write(data / "weekly" / "index.json", {"generated_at": now, "weeks": list(reversed(weekly_index))})

    # ---- public config (Settings page) -------------------------------------
    seeds = _read(data / "seeds.json", {}) or {}
    last_backend = days[-1].get("backend") if days else None
    _write(data / "config.json", {
        "generated_at": now,
        "profile": {"name": cfg.profile.get("name"), "summary": " ".join((cfg.profile.get("summary") or "").split())},
        "categories": cfg.categories,
        "home_order": cfg.home_order,
        "topics": [{"id": t.id, "label": t.label, "scope": t.scope, "weight": t.weight,
                    "keywords": t.keywords, "needs_context": t.needs_context}
                   for t in cfg.topics],
        "followed_authors": [f["name"] for f in cfg.followed],
        "followed_collaborations": cfg.collaborations,
        "collaborations": [label for label, _ in cfg.collab_patterns],
        "seeds": [{"id": s, "title": (seeds.get(str(s)) or {}).get("title")}
                  for s in cfg.get("seed_papers", default=[]) or []],
        "semantic": {"backend_configured": cfg.get("semantic", "backend"),
                     "backend_last_run": last_backend,
                     "thresholds": cfg.get("semantic", "thresholds"),
                     "max_semantic_only": cfg.get("semantic", "max_semantic_only")},
        "ranking": cfg.get("ranking"),
        "llm": {"configured": bool(cfg.get("llm", "enabled", default=True)),
                "key_present": bool(os.environ.get("ANTHROPIC_API_KEY")),
                "model": cfg.get("llm", "model")},
    })
    log.info("Rebuilt aggregates from %d day files", len(days))
