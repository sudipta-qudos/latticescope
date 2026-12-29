"""Command line: python -m latticescope <command> [options]

  run          fetch today's feeds, score, archive, rebuild (the daily job)
  rebuild      rebuild dashboard JSON from the archive only
  backfill     approximate the last N days from the arXiv API (for Trends)
  build-site   assemble the static site (site/ + data/) into an output folder
"""
from __future__ import annotations

import argparse
import logging
import shutil
import sys
from pathlib import Path

from . import aggregate, pipeline
from .config import load_config

SITE_DATA = ("index.json", "recent.json", "authors.json", "trends.json", "config.json", "status.json")


def build_site(cfg, out: Path) -> None:
    site = cfg.root / "site"
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(site, out)
    data = cfg.data_dir
    (out / "data").mkdir(exist_ok=True)
    for name in SITE_DATA:
        if (data / name).exists():
            shutil.copy2(data / name, out / "data" / name)
    for sub in ("days", "weekly"):
        if (data / sub).exists():
            shutil.copytree(data / sub, out / "data" / sub)
    (out / ".nojekyll").write_text("")
    print(f"Site written to {out}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="latticescope", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("-v", "--verbose", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run")
    r.add_argument("--feed-dir", help="read <category>.xml files from this folder instead of arXiv")
    r.add_argument("--force", action="store_true", help="reprocess even if this announcement exists")
    r.add_argument("--no-llm", action="store_true", help="skip AI summaries")
    r.add_argument("--backend", choices=["fastembed", "tfidf"])

    sub.add_parser("rebuild").add_argument("--no-llm", action="store_true")

    b = sub.add_parser("backfill")
    b.add_argument("--days", type=int, default=28)
    b.add_argument("--backend", choices=["fastembed", "tfidf"])

    s = sub.add_parser("build-site")
    s.add_argument("--out", default="public")

    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if a.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    cfg = load_config(a.config)

    if a.cmd == "run":
        pipeline.run(cfg, feed_dir=a.feed_dir, force=a.force, use_llm=not a.no_llm,
                     backend_name=a.backend)
    elif a.cmd == "rebuild":
        aggregate.rebuild(cfg, use_llm=not a.no_llm)
    elif a.cmd == "backfill":
        pipeline.backfill(cfg, a.days, backend_name=a.backend)
    elif a.cmd == "build-site":
        build_site(cfg, Path(a.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
