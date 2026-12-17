# LatticeScope

A personal arXiv dashboard for lattice QCD research. Each morning it reads the
new **hep-lat** announcement (new submissions, cross-lists and revised papers),
ranks every paper for your work, and publishes one page you can bookmark.

Pages: Daily Digest, Recommended for Me, hep-lat, Followed Authors, Revised
Papers, Pinned, Research Trends, Weekly Briefing, Settings.

No server is involved. A GitHub Actions job runs once a day, writes JSON into
`data/`, commits it, and deploys the static site to GitHub Pages.

---

## Setup (about 10 minutes)

1. **Create a repository** on GitHub, for example `latticescope`, and push
   this folder to it:
   ```bash
   cd latticescope
   git init && git add . && git commit -m "LatticeScope"
   git branch -M main
   git remote add origin https://github.com/<you>/latticescope.git
   git push -u origin main
   ```
2. **Turn on Pages:** repository *Settings → Pages → Build and deployment →
   Source: GitHub Actions*.
3. **Allow the workflow to push:** *Settings → Actions → General → Workflow
   permissions → Read and write permissions*.
4. *(Optional)* **AI summaries:** *Settings → Secrets and variables → Actions →
   New repository secret*, name `ANTHROPIC_API_KEY`. Without it, everything
   works except the one-line summaries and the written weekly briefing.
5. **First run:** *Actions → Update LatticeScope → Run workflow*. Set
   `backfill_days` to `56` so Research Trends and Followed Authors have about
   two months of history straight away (this run takes several minutes,
   because arXiv asks for a few seconds between API requests).
6. Your site is at `https://<you>.github.io/latticescope/`. Bookmark it.

After that it runs by itself every day at 05:37 UTC, shortly after arXiv
refreshes its feeds at midnight US Eastern, with a second attempt at 08:37 UTC
in case arXiv is late. arXiv does not announce on Saturdays or Sundays (or on
its holidays), so those days the page keeps showing the last announcement.

> GitHub Pages on a free account needs a **public** repository, so
> `config.yaml` (your topics and followed authors) will be public. Your
> library, notes and read marks are never uploaded: they stay in your browser.

---

## Changing how papers are ranked: `config.yaml`

Everything lives in one file, and the next daily run picks up your changes.

- **`topics`**: each topic has keywords and a weight for the ranking. Keyword
  syntax: `"screening mass*"` (prefix), `"hisq"` (word or phrase, plural
  allowed).
- **`needs_context`**: broad terms only count when the abstract also contains
  a context word, e.g. "effective field theory" only counts next to
  temperature/density words.
- **`followed_authors`**: a starter list is filled in; edit it freely. Matching
  uses surname plus first initial.
- **`seed_papers`**: arXiv IDs of papers that define your interests. New
  papers similar to them rank higher. Check their titles on the Settings page
  after the first run.
- **`ranking.recommended_threshold`**: the score needed for "Read first" and
  "Recommended for Me" (also adjustable per browser on the Settings page).

### How the score (0–100) is built

1. **Keywords** in title (counts 3×) and abstract, weighted by topic.
2. **Semantic similarity** of the abstract to each topic description and to
   your seed papers, using the small `BAAI/bge-small-en-v1.5` embedding model
   on CPU. If the model can't be installed or downloaded, it falls back to
   TF-IDF automatically.
3. **Followed authors** and your own papers add a bonus.

Every hep-lat paper is always displayed; the score only decides the order and
what appears under "Read first".

---

## Running locally

```bash
pip install -r requirements.txt
python -m latticescope run                 # fetch today, score, archive
python -m latticescope build-site --out public
cd public && python -m http.server 8000    # open http://localhost:8000
```

Other commands: `backfill --days N`, `rebuild`. Add `--no-llm` to skip
summaries and `--backend tfidf` to skip the embedding model.

Offline tests on synthetic feeds:
```bash
python tests/test_pipeline.py
```

---

## Layout

```
config.yaml              what to rank and how
latticescope/            Python pipeline (feed, scoring, summaries, aggregates)
site/                    static dashboard (HTML/CSS/JS, fonts and KaTeX vendored)
data/                    archive written by the workflow (one JSON per announcement)
.github/workflows/       the daily job
tests/                   synthetic RSS generator and tests
```

## Notes

- **Source:** arXiv's hep-lat RSS feed (`rss.arxiv.org/rss/hep-lat`) for the
  daily list, and the arXiv API only for seed papers and backfill. Backfilled
  days are grouped by submission date, so they approximate announcements.
- **AI summaries** use the Claude API (`llm.model` in the config) and only
  ever see titles and abstracts. Every failure is skipped silently, so the
  page never breaks because of them.
- **Pinned papers are kept per browser.** Use Export / Import on the Pinned page
  to move it between devices.
- GitHub pauses scheduled workflows in repositories with no activity for 60
  days; the daily commits normally keep it active.

Thank you to arXiv for use of its open access interoperability.
