"""Offline tests: parse synthetic arXiv RSS, run the full pipeline, check ranking.

Run:  python -m pytest tests/  (or simply: python tests/test_pipeline.py)
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import make_fixtures  # noqa: E402
from latticescope import feeds, pipeline  # noqa: E402
from latticescope.config import load_config  # noqa: E402
from latticescope.scoring import detect_collaborations  # noqa: E402
from latticescope.textutil import compile_keyword, detex, name_key, normalize, tidy_tex  # noqa: E402


def _setup():
    tmp = Path(tempfile.mkdtemp(prefix="latticescope-test-"))
    make_fixtures.main(str(tmp / "feeds"), end="2026-12-16", n_days=6)
    cfg_text = (ROOT / "config.yaml").read_text()
    start, end = cfg_text.index("followed_authors:"), cfg_text.index("# Collaboration names")
    cfg_text = (cfg_text[:start] + "followed_authors:\n  - Aino Virtanen\n  - Tomás Ferreira\n  - Mei Tanaka\n\n"
                + cfg_text[end:])
    (tmp / "config.yaml").write_text(cfg_text)
    return tmp


def test_keyword_syntax():
    assert compile_keyword("normalizing flow*").search("normalizing flows for sampling")
    assert compile_keyword("hisq").search("with hisq quarks")
    assert not compile_keyword("hisq").search("whisqy")
    assert compile_keyword("screening mass*").search("meson screening masses")
    assert compile_keyword("su(2)_cs").search(normalize(r"emergent $SU(2)_{\rm CS}$ symmetry"))


def test_name_keys():
    assert name_key("Leonid Ya. Glozman") == ("glozman", "l")
    assert name_key("L. Glozman") == ("glozman", "l")
    assert name_key("Glozman, Leonid") == ("glozman", "l")
    assert name_key("Tomás Ferreira") == ("ferreira", "t")


def test_tex_cleanup():
    assert detex(r"D\'enes Sexty") == "Dénes Sexty"
    assert detex(r"Ji\v{r}\'i Ho\v{s}ek") == "Jiří Hošek"
    assert detex(r"S{\o}ren") == "Søren"
    assert tidy_tex(r"{to the light-cone} at $\mu_{B}/T$") == r"to the light-cone at $\mu_{B}/T$"


def test_collaborations():
    cfg = load_config(ROOT / "config.yaml")
    p = {"title": "Screening masses", "abstract": "HISQ ensembles of the HotQCD collaboration and MILC",
         "authors": ["A. B."]}
    assert detect_collaborations(cfg, p) == ["HotQCD", "MILC"]
    assert detect_collaborations(cfg, {"title": r"Nucleon from $\chi$QCD", "abstract": "", "authors": []}) == ["χQCD"]
    assert detect_collaborations(cfg, {"title": "We flag outliers", "abstract": "", "authors": []}) == []


def test_rss_parsing():
    tmp = _setup()
    try:
        day = sorted((tmp / "feeds").glob("2026-*"))[-1]
        meta, items = feeds.parse_rss((day / "hep-lat.xml").read_bytes(), "hep-lat")
        assert meta["pub_date"] == day.name
        assert items and all(i["id"] and i["title"] and i["abstract"] for i in items)
        assert {"new", "cross"} <= {i["announce"] for i in items}
        assert all(i["authors"] for i in items)
        _, empty = feeds.parse_rss((tmp / "feeds" / "weekend" / "hep-lat.xml").read_bytes(), "hep-lat")
        assert empty == []
    finally:
        shutil.rmtree(tmp)


def test_pipeline_and_filters():
    tmp = _setup()
    try:
        cfg = load_config(tmp / "config.yaml")
        for d in sorted((tmp / "feeds").glob("2026-*")):
            pipeline.run(cfg, feed_dir=str(d), use_llm=False, backend_name="tfidf")
        pipeline.run(cfg, feed_dir=str(tmp / "feeds" / "weekend"), use_llm=False, backend_name="tfidf")

        days = [json.loads(p.read_text()) for p in sorted((tmp / "data" / "days").glob("*.json"))]
        assert len(days) == 6

        # only hep-lat is monitored, and every paper in its feed is displayed
        for d in days:
            assert set(d["counts"]) == {"hep-lat"}
            assert all(p["home"] == "hep-lat" and p["relevance"] == "all" for p in d["papers"])
            assert d["counts"]["hep-lat"]["shown"] == len({p["id"] for p in d["papers"]})

        # ranking: chiral-spin / screening papers beat B-physics and g-2 papers
        hep = [p for d in days for p in d["papers"]]
        core = [p["score"] for p in hep if "screening" in p["title"].lower() or "chiral-spin" in p["title"].lower()]
        other = [p["score"] for p in hep if "B to D*" in p["title"] or "muon g-2" in p["title"]]
        assert core and other and min(core) > max(other)

        # cross-lists from other archives keep their topic tags
        assert any(p["announce"] == "cross" and p["topics"] for p in hep)

        for f in ("index.json", "recent.json", "authors.json", "trends.json", "config.json",
                  "weekly/index.json"):
            assert (tmp / "data" / f).exists(), f
        authors = json.loads((tmp / "data" / "authors.json").read_text())
        assert sum(len(a["papers"]) for a in authors["authors"]) > 0
    finally:
        shutil.rmtree(tmp)


LISTING = """<h3>Showing new listings for Tuesday, 22 December 2026</h3>
<dl id='articles'>
<h3>New submissions (showing 1 of 1 entries)</h3>
<dt><a href ="/abs/0000.20001" title="Abstract" id="0000.20001">arXiv:0000.20001</a>
 [<a href="https://arxiv.org/html/0000.20001v1">html</a>]</dt>
<dd><div class='meta'>
<div class='list-title mathjax'><span class='descriptor'>Title:</span> Meson screening masses with HISQ at $N_\\tau=16$</div>
<div class='list-authors'><a href="x">D\\'enes Sample</a>, <a href="y">Mei Tanaka</a></div>
<div class='list-subjects'><span class='descriptor'>Subjects:</span> <span class="primary-subject">High Energy Physics - Lattice (hep-lat)</span>; Nuclear Theory (nucl-th)</div>
<p class='mathjax'>We compute spatial screening masses with the HotQCD collaboration ensembles.</p>
</div></dd>
<h3>Cross submissions (showing 1 of 1 entries)</h3>
<dt><a href ="/abs/0000.20002" title="Abstract" id="0000.20002">arXiv:0000.20002</a> (cross-list from hep-ph)</dt>
<dd><div class='meta'>
<div class='list-title mathjax'><span class='descriptor'>Title:</span> A cross-listed paper</div>
<div class='list-authors'><a href="z">A. Author</a></div>
<div class='list-subjects'><span class='descriptor'>Subjects:</span> <span class="primary-subject">High Energy Physics - Phenomenology (hep-ph)</span>; High Energy Physics - Lattice (hep-lat)</div>
<p class='mathjax'>Abstract text.</p>
</div></dd>
</dl>"""


def test_listing_parser():
    meta, items = feeds.parse_listing(LISTING.encode(), "hep-lat")
    assert meta["pub_date"] == "2026-12-22"
    assert [i["announce"] for i in items] == ["new", "cross"]
    assert items[0]["version"] == "v1" and items[0]["authors"][0] == "Dénes Sample"
    assert items[1]["categories"][:2] == ["hep-ph", "hep-lat"]


def test_listing_fallback_when_feed_is_empty():
    tmp = _setup()
    try:
        cfg = load_config(tmp / "config.yaml")
        d = tmp / "late"
        d.mkdir()
        (d / "hep-lat.xml").write_text(make_fixtures.RSS_HEAD.format(
            cat="hep-lat", pub="Tue, 22 Dec 2026 00:00:00 -0500",
            build="Tue, 22 Dec 2026 05:00:00 +0000") + "  </channel>\n</rss>\n")
        (d / "hep-lat.html").write_text(LISTING)
        assert pipeline.run(cfg, feed_dir=str(d), use_llm=False, backend_name="tfidf") == "2026-12-22"
        day = json.loads((tmp / "data" / "days" / "2026-12-22.json").read_text())
        assert day["source"] == "list page" and len(day["papers"]) == 2
        status = json.loads((tmp / "data" / "status.json").read_text())
        assert status["result"] == "new" and status["source"] == "list page"
        # running again finds nothing new and says so
        pipeline.run(cfg, feed_dir=str(d), use_llm=False, backend_name="tfidf")
        assert json.loads((tmp / "data" / "status.json").read_text())["result"] == "nothing-new"
    finally:
        shutil.rmtree(tmp)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
