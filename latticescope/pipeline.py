"""Daily pipeline: fetch -> merge -> score -> select -> summarise -> archive."""
from __future__ import annotations

import collections
import datetime as dt
import json
import logging
import time
from pathlib import Path

from . import aggregate, feeds, llm
from .config import Config
from .embed import get_backend
from .scoring import best_semantic_topic, detect_collaborations, relevance_for, score_papers

log = logging.getLogger("latticescope")

PUBLIC_FIELDS = ("id", "version", "title", "authors", "abstract", "categories", "announce",
                 "home", "also", "date", "doi", "journal_ref", "score", "sem", "topics",
                 "followed", "is_self", "relevance", "summary", "collabs")


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def _write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")))


# ---------------------------------------------------------------------------

def load_seeds(cfg: Config, offline: bool) -> list[dict]:
    path = cfg.data_dir / "seeds.json"
    cache = _read_json(path, {})
    wanted = [str(s) for s in cfg.get("seed_papers", default=[]) or []]
    missing = [s for s in wanted if s not in cache]
    if missing and not offline:
        try:
            for rec in feeds.fetch_by_ids(missing):
                cache[rec["id"]] = {"title": rec["title"], "abstract": rec["abstract"],
                                    "authors": rec["authors"][:10]}
            _write_json(path, cache)
            log.info("Fetched %d seed papers", len(missing))
        except Exception as e:  # noqa: BLE001
            log.warning("Could not fetch seed papers: %s", e)
    return [dict(id=s, **cache[s]) for s in wanted if s in cache]


def merge_items(cfg: Config, items_by_feed: dict[str, list[dict]]) -> list[dict]:
    papers: dict[str, dict] = {}
    for cat in cfg.categories:
        for it in items_by_feed.get(cat, []):
            p = papers.get(it["id"])
            if p is None:
                p = {k: it.get(k) for k in ("id", "version", "title", "authors", "abstract",
                                             "categories", "date", "doi", "journal_ref")}
                p["feeds"] = {}
                papers[it["id"]] = p
            p["feeds"][cat] = it["announce"]
            if (it.get("version") or "") > (p.get("version") or ""):
                p["version"] = it["version"]
    return list(papers.values())


def select(cfg: Config, papers: list[dict], backend_name: str) -> None:
    """Decide home category and visibility of every paper (in place)."""
    all_mode = [c for c in cfg.home_order if cfg.categories.get(c, {}).get("mode") == "all"]
    cap = int(cfg.get("semantic", "max_semantic_only", default=6))
    for p in papers:
        feeds_in = list(p["feeds"])
        home_all = next((c for c in all_mode if c in feeds_in), None)
        if home_all:
            p["home"], p["relevance"] = home_all, "all"
        else:
            results = {c: relevance_for(cfg, p, c, backend_name) for c in feeds_in}
            # the paper's own primary category first ("new"/"replace" in that
            # feed), then cross-listings; home_order breaks ties
            rank = {c: i for i, c in enumerate(cfg.home_order)}
            order = sorted(results, key=lambda c: (p["feeds"][c] not in ("new", "replace"),
                                                   rank.get(c, 99)))
            good = [c for c in order if results[c][0] in ("keyword", "semantic")]
            border = [c for c in order if results[c][0] == "borderline"]
            author = [c for c in order if results[c][0] == "author"]
            if good:
                p["home"], p["relevance"] = good[0], results[good[0]][0]
            elif border:
                p["home"], p["relevance"] = border[0], "borderline"
            elif author:
                p["home"], p["relevance"] = author[0], "author"
            else:
                p["home"], p["relevance"] = (order[0] if order else feeds_in[0]), ""
        if home_all and p.get("_unranked"):
            p["topics"] = [t for t in p["topics"] if t["id"] not in p["_unranked"]]
        p["announce"] = p["feeds"][p["home"]]
        p["also"] = [c for c in feeds_in if c != p["home"]]

    # Guard: at most `cap` semantic-only papers per secondary category per day.
    by_cat = collections.defaultdict(list)
    for p in papers:
        if p["relevance"] == "semantic":
            by_cat[p["home"]].append(p)
    for cat, lst in by_cat.items():
        lst.sort(key=lambda p: -p["sem"])
        for p in lst[cap:]:
            p["relevance"] = "borderline"
    for p in papers:
        if p["relevance"] in ("semantic", "borderline") and not p["topics"]:
            t = best_semantic_topic(cfg, p, p["home"])
            if t:
                p["topics"] = [t]


def count_feeds(cfg: Config, items_by_feed, papers) -> dict:
    counts = {}
    for cat in cfg.categories:
        items = items_by_feed.get(cat, [])
        c = collections.Counter(
            "replace" if it["announce"].startswith("replace") else it["announce"] for it in items)
        home = [p for p in papers if p["home"] == cat]
        counts[cat] = {
            "total": len(items), "new": c.get("new", 0), "cross": c.get("cross", 0),
            "replace": c.get("replace", 0),
            "shown": sum(1 for p in home if p["relevance"] not in ("", "borderline", "author")),
            "borderline": sum(1 for p in home if p["relevance"] == "borderline"),
        }
    return counts


def process_day(cfg: Config, items_by_feed, date: str, source: str, backend, seeds,
                use_llm: bool) -> dict:
    papers = merge_items(cfg, items_by_feed)
    info = score_papers(cfg, papers, backend, seeds)
    for p in papers:
        p["collabs"] = detect_collaborations(cfg, p)
    select(cfg, papers, backend.name)
    counts = count_feeds(cfg, items_by_feed, papers)
    keep = [p for p in papers if p["relevance"] != ""]
    keep.sort(key=lambda p: (-p["score"], p["id"]))

    if use_llm and llm.available(cfg):
        cache_path = cfg.data_dir / "cache" / "summaries.json"
        cache = _read_json(cache_path, {})
        shown = [p for p in keep if p["relevance"] not in ("borderline", "author")]
        sums = llm.summarize(cfg, shown, cache)
        for p in keep:
            if p["id"] in sums:
                p["summary"] = sums[p["id"]]
        _write_json(cache_path, cache)

    for p in keep:
        p["date"] = date
    return {
        "date": date,
        "source": source,
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "backend": info["backend"],
        "counts": counts,
        "papers": [{k: p.get(k) for k in PUBLIC_FIELDS if p.get(k) is not None} for p in keep],
    }


# ---------------------------------------------------------------------------

def _latest_archived(cfg: Config) -> str | None:
    days = sorted((cfg.data_dir / "days").glob("*.json"))
    return days[-1].stem if days else None


def _write_status(cfg: Config, **info) -> None:
    """data/status.json: when arXiv was last checked and what was found.
    Not committed (see .gitignore) but published with the site, so the
    dashboard can say "checked at 14:23, nothing new from arXiv yet"."""
    info.setdefault("latest", _latest_archived(cfg))
    info["checked_at"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    _write_json(cfg.data_dir / "status.json", info)


def _weekday_feed(meta: dict) -> bool:
    d = meta.get("pub_date")
    try:
        return dt.date.fromisoformat(d).weekday() < 5 if d else True
    except ValueError:
        return True


def run(cfg: Config, feed_dir: str | None = None, force: bool = False, use_llm: bool = True,
        backend_name: str | None = None) -> str | None:
    items_by_feed: dict[str, list[dict]] = {}
    status = {"feed_date": None, "feed_items": 0, "list_date": None, "source": None}
    for i, cat in enumerate(cfg.categories):
        if feed_dir:
            xml = (Path(feed_dir) / f"{cat}.xml").read_bytes()
        else:
            if i:
                time.sleep(feeds.POLITE_DELAY)
            try:
                xml = feeds.fetch_rss(cat)
            except Exception as e:  # noqa: BLE001
                log.error("Could not fetch the %s feed: %s", cat, e)
                print(f"::warning::Could not reach arXiv for {cat} ({e}). The site was "
                      "rebuilt from the archive; the next scheduled run will try again.")
                aggregate.rebuild(cfg, use_llm=use_llm)
                _write_status(cfg, result="error", message=str(e)[:200], **status)
                return None
        meta, items = feeds.parse_rss(xml, cat)
        status.update(feed_date=meta.get("pub_date"), feed_items=len(items))
        log.info("%-8s %3d items (feed dated %s, built %s, %d bytes)", cat, len(items),
                 meta.get("pub_date"), meta.get("build_date"), len(xml))
        if items:
            status["source"] = "feed"
        elif _weekday_feed(meta):
            # The feed is empty on a weekday: arXiv's feed is sometimes hours
            # late. Its "new" list page is updated on time, so read that.
            try:
                page = None
                if feed_dir:
                    f = Path(feed_dir) / f"{cat}.html"
                    page = f.read_bytes() if f.exists() else None
                else:
                    time.sleep(feeds.POLITE_DELAY)
                    page = feeds.fetch_listing(cat)
                if page:
                    lmeta, litems = feeds.parse_listing(page, cat)
                    status["list_date"] = lmeta.get("pub_date")
                    log.info("%-8s list page: %d items (dated %s)", cat, len(litems), lmeta.get("pub_date"))
                    if litems and lmeta.get("pub_date") and not (
                            cfg.data_dir / "days" / f"{lmeta['pub_date']}.json").exists():
                        log.info("Feed is empty but the list page has a new day; using the list page.")
                        items, status["source"] = litems, "list page"
            except Exception as e:  # noqa: BLE001
                log.warning("Could not read the %s list page: %s", cat, e)
        items_by_feed[cat] = items

    all_items = [it for v in items_by_feed.values() for it in v]
    if not all_items:
        log.info("No new arXiv list (weekend, arXiv holiday, or not released yet).")
        if not (cfg.data_dir / "index.json").exists():
            aggregate.rebuild(cfg, use_llm=use_llm)
        already = status.get("list_date") and (cfg.data_dir / "days" / f"{status['list_date']}.json").exists()
        _write_status(cfg, result="nothing-new" if already else "no-new-list", **status)
        return None

    date = collections.Counter(it["date"] for it in all_items if it["date"]).most_common(1)[0][0]
    day_path = cfg.data_dir / "days" / f"{date}.json"
    if day_path.exists() and not force:
        old = _read_json(day_path, {})
        old_ids = {p["id"] for p in old.get("papers", [])}
        if old.get("source") in ("rss", "list page") and old_ids:
            log.info("Announcement of %s already processed; nothing new.", date)
            _write_status(cfg, result="nothing-new", **status)
            return date

    seeds = load_seeds(cfg, offline=bool(feed_dir))
    backend = get_backend(backend_name or cfg.get("semantic", "backend", default="fastembed"),
                          cfg.get("semantic", "model"))
    day = process_day(cfg, items_by_feed, date, "rss" if status["source"] == "feed" else "list page",
                      backend, seeds, use_llm)
    _write_json(day_path, day)
    c = day["counts"]
    log.info("Wrote %s: %s", day_path.name,
             ", ".join(f"{k} {v['shown']}/{v['total']}" for k, v in c.items()))
    aggregate.rebuild(cfg, use_llm=use_llm)
    _write_status(cfg, result="new", added=date, **status)
    return date


def backfill(cfg: Config, days: int, backend_name: str | None = None) -> None:
    """Approximate history from the arXiv API (grouped by submission date) so
    that Trends and Followed Authors are useful from day one. No AI summaries.

    Asks arXiv for one week at a time with long pauses. If arXiv still refuses
    (it rate-limits shared cloud machines), it stops quietly and keeps whatever
    it already has: the history is a nice-to-have and must never block the
    daily update."""
    seeds = load_seeds(cfg, offline=False)
    backend = get_backend(backend_name or cfg.get("semantic", "backend", default="fastembed"),
                          cfg.get("semantic", "model"))
    today = dt.date.today()
    start = today - dt.timedelta(days=days)
    written = 0
    week_start = start
    while week_start < today:
        week_end = min(week_start + dt.timedelta(days=6), today - dt.timedelta(days=1))
        by_day: dict[str, dict[str, list[dict]]] = {}
        try:
            for cat in cfg.categories:
                recs = feeds.fetch_submitted_between(cat, week_start, week_end)
                time.sleep(15)
                for r in recs:
                    d = r.get("published") or week_start.isoformat()
                    by_day.setdefault(d, {c: [] for c in cfg.categories})[cat].append(
                        dict(r, feed=cat, date=d,
                             announce="new" if r.get("primary") == cat else "cross"))
        except Exception as e:  # noqa: BLE001
            log.warning("arXiv refused the history request (%s). Keeping the %d days "
                        "already filled in; the daily update continues normally.", e, written)
            print(f"::warning::History backfill stopped early: arXiv said {e}. "
                  "Not a problem for the daily update; you can try the backfill again another day.")
            break
        for d, items_by_feed in sorted(by_day.items()):
            path = cfg.data_dir / "days" / f"{d}.json"
            if path.exists() or not any(items_by_feed.values()):
                continue
            day = process_day(cfg, items_by_feed, d, "backfill", backend, seeds, False)
            _write_json(path, day)
            written += 1
        log.info("Backfilled %s to %s", week_start, week_end)
        week_start = week_end + dt.timedelta(days=1)
    log.info("Backfill finished: %d days added", written)
    aggregate.rebuild(cfg, use_llm=False)

