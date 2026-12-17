"""Relevance scoring: keyword topics + semantic similarity + followed authors."""
from __future__ import annotations

import math

import numpy as np

from .config import Config, Topic
from .textutil import contains_any, name_key, normalize


def match_topic(cfg: Config, topic: Topic, title_n: str, abs_n: str) -> dict | None:
    full = f"{title_n} {abs_n}"
    in_title, in_abs = [], []
    ctx_words = cfg.contexts.get(topic.needs_context or "", [])
    ctx_ok = None
    for kw, rx, needs in topic.patterns:
        t_hit = rx.search(title_n) is not None
        a_hit = rx.search(abs_n) is not None
        if not (t_hit or a_hit):
            continue
        if needs:
            if ctx_ok is None:
                ctx_ok = contains_any(full, ctx_words)
            if not ctx_ok:
                continue
        (in_title if t_hit else in_abs).append(kw.replace("*", ""))
    if not (in_title or in_abs):
        return None
    if topic.require_title and not in_title:
        return None
    if topic.exclude_patterns and any(rx.search(full) for rx in topic.exclude_patterns):
        if not contains_any(full, cfg.rescue_words(topic)):
            return None
    points = min(5, 3 * len(in_title) + len(in_abs))
    return {"id": topic.id, "label": topic.label, "terms": in_title + in_abs,
            "in_title": bool(in_title), "points": points, "via": "keyword"}


def detect_collaborations(cfg: Config, p: dict) -> list[str]:
    """Collaborations named in a paper's authors, title or abstract."""
    text = normalize(f"{p.get('title', '')} {p.get('abstract', '')} {' '.join(p.get('authors', []))}")
    return [label for label, pats in cfg.collab_patterns if any(rx.search(text) for rx in pats)]


def followed_matches(cfg: Config, authors: list[str]) -> tuple[list[str], bool]:
    keys = [name_key(a) for a in authors]
    hits = []
    for f in cfg.followed:
        last, init = f["key"]
        for k, a in zip(keys, authors):
            if k and k[0] == last and (not init or not k[1] or k[1] == init):
                hits.append(f["name"])
                break
    joined = " ".join(authors).lower()
    for c in cfg.collaborations:
        if c.lower() in joined:
            hits.append(c)
    is_self = any(k and any(k[0] == s[0] and (not s[1] or k[1] == s[1]) for s in cfg.self_keys)
                  for k in keys)
    return hits, is_self


def score_papers(cfg: Config, papers: list[dict], backend, seeds: list[dict]) -> dict:
    """Annotate papers in place. Returns info about the run."""
    topics = cfg.topics
    anchors = [t.anchor_text() for t in topics]
    seed_texts = [f"{s['title']}. {s['abstract']}" for s in seeds if s.get("abstract")]
    profile = (cfg.profile.get("summary") or "").strip()
    if profile:
        seed_texts.append(profile)

    docs = [f"{p['title']}. {p['abstract']}" for p in papers]
    topic_sims, seed_sims = backend.similarities(docs, anchors, seed_texts)
    thr = cfg.get("semantic", "thresholds", backend.name, default={}) or {}
    floor, ceiling = thr.get("floor", 0.0), thr.get("ceiling", 1.0)
    rank = cfg.get("ranking", default={}) or {}

    for i, p in enumerate(papers):
        tn, an = normalize(p["title"]), normalize(p["abstract"])
        matched = []
        for t in topics:
            m = match_topic(cfg, t, tn, an)
            if m:
                m["weight"] = t.weight if t.rank else 0.0
                m["rank"] = t.rank
                matched.append(m)
        matched.sort(key=lambda m: -m["points"] * m["weight"])

        tsims = topic_sims[i] if topic_sims.size else np.zeros(len(topics))
        ssim = float(seed_sims[i].max()) if seed_sims.size else 0.0
        p["_topic_sims"] = {t.id: float(tsims[j]) for j, t in enumerate(topics)}
        p["_seed_sim"] = ssim

        followed, is_self = followed_matches(cfg, p["authors"])
        kw_points = sum(m["points"] * m["weight"] for m in matched)
        kw_part = 60.0 * (1.0 - math.exp(-kw_points / 8.0))
        best_sem = max([ssim] + [float(x) for x in tsims]) if len(tsims) else ssim
        sem_part = 30.0 * min(1.0, max(0.0, (best_sem - floor) / max(1e-9, ceiling - floor)))
        bonus = (rank.get("followed_author_bonus", 20) if followed else 0) + \
                (rank.get("self_bonus", 30) if is_self else 0)

        p["score"] = int(round(min(100.0, kw_part + sem_part + bonus)))
        p["sem"] = round(best_sem, 4)
        p["topics"] = [{k: m[k] for k in ("id", "label", "terms", "via")} for m in matched]
        p["_unranked"] = {m["id"] for m in matched if not m["rank"]}
        p["followed"] = followed
        p["is_self"] = is_self
    return {"backend": backend.name, "thresholds": thr}


def relevance_for(cfg: Config, p: dict, category: str, backend_name: str) -> tuple[str, float]:
    """'keyword' | 'semantic' | 'borderline' | 'author' | '' for a secondary category.

    'author' means: not relevant by topic, but written by a followed author.
    Such papers are kept for the Followed Authors page only; the category
    pages show topic-relevant papers exclusively.
    """
    scope_ids = {t.id for t in cfg.topics_for(category)}
    if any(t["id"] in scope_ids for t in p["topics"]):
        return "keyword", 1.0
    thr = cfg.get("semantic", "thresholds", backend_name, default={}) or {}
    sims = [v for k, v in p["_topic_sims"].items() if k in scope_ids] + [p["_seed_sim"]]
    best = max(sims) if sims else 0.0
    if best >= thr.get("relevant", 9):
        return "semantic", best
    if best >= thr.get("borderline", 9):
        return "borderline", best
    if p["followed"] or p["is_self"]:
        return "author", best
    return "", best


def best_semantic_topic(cfg: Config, p: dict, category: str) -> dict | None:
    scope = cfg.topics_for(category)
    if not scope:
        return None
    t = max(scope, key=lambda t: p["_topic_sims"].get(t.id, 0.0))
    return {"id": t.id, "label": t.label, "terms": [], "via": "semantic"}
