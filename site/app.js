/* LatticeScope dashboard. Plain JS, no build step.
   Reads the JSON written by the Python pipeline from ./data/.
   Personal state (library, notes, read marks, settings) lives in this
   browser's localStorage only. */
"use strict";
(() => {
  // ------------------------------------------------------------------ utils
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => Array.from(el.querySelectorAll(s));
  const ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ESC[c]);
  // Categories come from config.yaml (data/config.json); these are fallbacks.
  let CATS = ["hep-lat", "stat.ML", "stat.CO", "nucl-th"];
  let CAT_EMOJI = { "hep-lat": "⚛️", "stat.ML": "🧠", "stat.CO": "🎲", "nucl-th": "🔬" };
  let SECONDARY = ["stat.ML", "stat.CO", "nucl-th"];
  const isAllMode = (cat) => (state.config?.categories?.[cat]?.mode || (cat === "hep-lat" ? "all" : "relevant")) === "all";
  const joinAnd = (a) => (a.length <= 1 ? a.join("") : `${a.slice(0, -1).join(", ")} and ${a[a.length - 1]}`);
  const isRevised = (p) => (p.announce || "").startsWith("replace");
  const isCross = (p) => p.announce === "cross";
  const isShown = (p) => !["", "borderline", "author", undefined].includes(p.relevance);

  const fmtDate = (d, opts) => {
    if (!d) return "";
    const dt = new Date(d + "T12:00:00Z");
    return dt.toLocaleDateString("en-GB", Object.assign({ timeZone: "UTC" }, opts || { weekday: "short", day: "numeric", month: "short" }));
  };
  const longDate = (d) => fmtDate(d, { weekday: "long", day: "numeric", month: "long", year: "numeric" });
  const plural = (n, one, many) => `${n} ${n === 1 ? one : (many || one + "s")}`;

  // ---------------------------------------------------------------- storage
  const store = {
    get(k, d) { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : d; } catch (e) { return d; } },
    set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* storage unavailable */ } },
  };
  const DEFAULTS = { theme: "auto", threshold: null, hideRead: false, expandAbstracts: false,
                     showBorderline: false, boost: [], localAuthors: [] };
  let settings = Object.assign({}, DEFAULTS, store.get("ls.settings", {}));
  let library = store.get("ls.library", {});
  let readSet = new Set(store.get("ls.read", []));
  const saveSettings = () => store.set("ls.settings", settings);
  const saveLibrary = () => { store.set("ls.library", library); updateNavCounts(); };
  const saveRead = () => store.set("ls.read", Array.from(readSet).slice(-5000));

  function applyTheme() {
    const t = settings.theme;
    if (t === "light" || t === "dark") document.documentElement.dataset.theme = t;
    else delete document.documentElement.dataset.theme;
  }

  // ------------------------------------------------------------------- data
  const jsonCache = {};
  function getJSON(path) {
    if (!(path in jsonCache)) {
      jsonCache[path] = fetch(path, { cache: "no-cache" })
        .then((r) => (r.ok ? r.json() : null)).catch(() => null);
    }
    return jsonCache[path];
  }
  const loadDay = (d) => (d ? getJSON(`data/days/${d}.json`) : Promise.resolve(null));
  const state = { index: null, config: null, status: null, byId: new Map(), demo: false };

  function threshold() {
    if (settings.threshold != null) return settings.threshold;
    return (state.config && state.config.ranking && state.config.ranking.recommended_threshold) || 35;
  }

  // ----------------------------------------------------- personal adjustments
  function stripAccents(s) { return s.normalize("NFKD").replace(/[̀-ͯ]/g, ""); }
  function nameKey(name) {
    if (!name) return null;
    let s = stripAccents(name).replace(/\(.*?\)/g, " ").trim();
    let last, first;
    if (s.includes(",")) { [last, first] = s.split(",", 2).map((x) => x.trim()); }
    else {
      const toks = s.replace(/\./g, ". ").split(/\s+/).filter(Boolean);
      if (!toks.length) return null;
      last = toks[toks.length - 1]; first = toks.length > 1 ? toks[0] : "";
    }
    last = last.toLowerCase().replace(/[^a-z\-']/g, "");
    first = (first || "").toLowerCase().replace(/[^a-z]/g, "");
    return last ? [last, first.slice(0, 1)] : null;
  }
  let followKeys = [];
  function rebuildFollowKeys() {
    const names = ((state.config && state.config.followed_authors) || []).concat(settings.localAuthors || []);
    followKeys = names.map(nameKey).filter(Boolean);
  }
  function isFollowedName(n) {
    const k = nameKey(n);
    return !!k && followKeys.some(([l, i]) => l === k[0] && (!i || !k[1] || i === k[1]));
  }
  function localAuthorHits(p) {
    const locals = (settings.localAuthors || []).map(nameKey).filter(Boolean);
    return (p.authors || []).filter((a) => {
      const k = nameKey(a);
      return k && locals.some(([l, i]) => l === k[0] && (!i || !k[1] || i === k[1]));
    });
  }
  function adj(p) {
    const text = `${p.title || ""} ${p.abstract || ""}`.toLowerCase();
    const boosts = (settings.boost || []).filter((k) => k && text.includes(k.toLowerCase()));
    const local = localAuthorHits(p);
    const bonus = boosts.length * 15 + (local.length && !(p.followed || []).length ? 20 : 0);
    return { score: Math.min(100, (p.score || 0) + bonus), boosts };
  }

  // ------------------------------------------------------------ components
  function authorsHTML(p) {
    const list = p.authors || [];
    const more = (p.n_authors || list.length) - list.length;
    const shown = list.slice(0, 12);
    const parts = shown.map((a) => {
      if (p.is_self && (state.config?.profile?.name || "") && nameKey(a)?.[0] === nameKey(state.config.profile.name)?.[0])
        return `<span class="you">${esc(a)}</span>`;
      return isFollowedName(a) ? `<span class="followed">${esc(a)}</span>` : esc(a);
    });
    const extra = list.length - shown.length + Math.max(0, more);
    return parts.join(", ") + (extra > 0 ? ` and ${extra} more` : "");
  }

  function detailsLine(d) {
    if (!d) return "";
    const bits = [];
    if (d.action) bits.push(`Action: ${esc(d.action)}`);
    if (d.nf) bits.push(`N<sub>f</sub> = ${esc(d.nf)}`);
    if (d.observables) bits.push(`Observables: ${esc(Array.isArray(d.observables) ? d.observables.join(", ") : d.observables)}`);
    if (d.temperature) bits.push(`Range: ${esc(d.temperature)}`);
    return bits.length ? `<p class="details">${bits.join("; ")}</p>` : "";
  }

  function paperHTML(p, opts = {}) {
    state.byId.set(p.id, p);
    const a = adj(p);
    const hot = a.score >= threshold();
    const saved = !!library[p.id];
    const read = readSet.has(p.id);
    const compact = !!opts.compact;
    const absId = `abs-${p.id.replace(/[^\w]/g, "")}-${Math.random().toString(36).slice(2, 7)}`;
    const meta = [];
    meta.push(state.demo ? `<span class="id">sample paper (invented)</span>`
                         : `<span class="id">arXiv:${esc(p.id)}${p.version ? esc(p.version) : ""}</span>`);
    if (opts.showCat !== false) meta.push(`<span class="tag cat">${esc(p.home)}</span>`);
    if (isRevised(p)) meta.push(`<span class="tag revised">revised${p.version ? " " + esc(p.version) : ""}</span>`);
    else if (isCross(p)) meta.push(`<span class="tag cross">cross-list</span>`);
    (p.collabs || []).forEach((c) => meta.push(`<span class="tag collab">${esc(c)}</span>`));
    if (p.also && p.also.length) meta.push(`<span>also in ${esc(p.also.join(", "))}</span>`);
    if (opts.showDate) meta.push(`<span>${esc(fmtDate(p.date))}</span>`);
    if (p.relevance === "borderline") meta.push(`<span>near-miss (wording similar, no keyword match)</span>`);
    if (saved && opts.libFlag) meta.push(`<span class="lib-flag">📌 Pinned by you</span>`);

    const topicsList = (p.topics || []).slice(0, 5).map((t) => {
      if (typeof t === "string") {
        const lbl = (state.config?.topics || []).find((x) => x.id === t)?.label || t;
        return `<span class="topic">${esc(lbl)}</span>`;
      }
      const why = t.terms && t.terms.length ? `Matched: ${t.terms.slice(0, 4).join(", ")}` : "Similar wording to this topic";
      return `<span class="topic${t.via === "semantic" ? " sem" : ""}" title="${esc(why)}">${esc(t.label)}</span>`;
    });
    a.boosts.forEach((b) => topicsList.push(`<span class="topic boost" title="Your boost keyword">${esc(b)}</span>`));
    (p.followed || []).filter((f) => !(p.authors || []).some((x) => x === f)).slice(0, 2)
      .forEach((f) => topicsList.push(`<span class="topic sem" title="Followed">${esc(f)}</span>`));

    let body = "";
    if (!compact) {
      const s = p.summary;
      if (s && s.tldr) {
        body = `<div class="p-body"><p class="tldr">${esc(s.tldr)}</p>${s.why ? `<p class="why">${esc(s.why)}</p>` : ""}${detailsLine(s.details)}
          ${p.abstract ? `<p class="abstract clamp" id="${absId}" hidden>${esc(p.abstract)}</p>` : ""}</div>`;
      } else if (p.abstract) {
        body = `<div class="p-body"><p class="abstract${settings.expandAbstracts ? "" : " clamp"}" id="${absId}">${esc(p.abstract)}</p></div>`;
      }
    }
    const hasAbsToggle = !compact && p.abstract;
    const absLabel = p.summary && p.summary.tldr ? "Show abstract" : (settings.expandAbstracts ? "Show less" : "Show more");
    const note = opts.note ? `<div class="p-note"><label class="small muted" for="note-${absId}">Note</label>
        <textarea id="note-${absId}" data-note="${esc(p.id)}" placeholder="Why you pinned it, what to check, how it relates to your work">${esc(library[p.id]?.note || "")}</textarea></div>` : "";

    return `<li class="paper${compact ? " compact" : ""}${read ? " is-read" : ""}" id="p-${esc(p.id)}" data-id="${esc(p.id)}">
      <div class="rel${hot ? " hot" : ""}" data-tip="Relevance ${a.score}/100${a.score !== p.score ? ` (server ${p.score}, plus your boosts)` : ""}">
        <span class="num">${a.score}</span><span class="bar"><i style="height:${Math.max(4, a.score)}%"></i></span>
      </div>
      <div>
        <h3 class="p-title">${state.demo ? esc(p.title) : `<a href="https://arxiv.org/abs/${esc(p.id)}" target="_blank" rel="noopener">${esc(p.title)}</a>`}</h3>
        <p class="p-authors">${authorsHTML(p)}</p>
        <div class="p-meta">${meta.join("")}</div>
        ${topicsList.length ? `<div class="topics">${topicsList.join("")}</div>` : ""}
        ${body}
        <div class="p-actions">
          <button class="pin" data-act="save" aria-pressed="${saved}" title="${saved ? "Unpin" : "Pin to read later"}">${saved ? "📌 Pinned" : "📌 Pin"}</button>
          ${state.demo ? `<button data-act="demo-link">PDF</button><button data-act="demo-link">HTML</button><button data-act="demo-link">INSPIRE</button><button data-act="demo-link">Copy BibTeX</button>` : `
          <a href="https://arxiv.org/pdf/${esc(p.id)}" target="_blank" rel="noopener">PDF</a>
          <a href="https://arxiv.org/html/${esc(p.id)}" target="_blank" rel="noopener">HTML</a>
          <a href="https://inspirehep.net/literature?q=arxiv%3A${esc(p.id)}" target="_blank" rel="noopener">INSPIRE</a>
          <button data-act="bib">Copy BibTeX</button>`}
          <button data-act="read" aria-pressed="${read}">${read ? "Mark unread" : "Mark read"}</button>
          ${hasAbsToggle ? `<button data-act="abs" data-target="${absId}">${absLabel}</button>` : ""}
          ${opts.remove ? `<button data-act="remove">Unpin (done reading)</button>` : ""}
        </div>
        ${note}
      </div>
    </li>`;
  }

  // ---- Topic and Collaboration filters --------------------------------
  function topicsOf(p) {
    return (p.topics || []).map((t) => (typeof t === "string"
      ? { id: t, label: (state.config?.topics || []).find((x) => x.id === t)?.label || t }
      : { id: t.id, label: t.label }));
  }
  function applyFacets(list, params) {
    return list.filter((p) =>
      (!params.tp || topicsOf(p).some((t) => t.id === params.tp)) &&
      (!params.co || (p.collabs || []).includes(params.co)));
  }
  function facetsActive(params) { return !!(params.tp || params.co); }
  function facetsHTML(list, params) {
    const tCount = new Map(), cCount = new Map(), labels = {};
    list.forEach((p) => {
      const seen = new Set();
      topicsOf(p).forEach((t) => {
        labels[t.id] = labels[t.id] || t.label;
        if (!seen.has(t.id)) { seen.add(t.id); tCount.set(t.id, (tCount.get(t.id) || 0) + 1); }
      });
      (p.collabs || []).forEach((c) => cCount.set(c, (cCount.get(c) || 0) + 1));
    });
    if (params.tp && !tCount.has(params.tp)) {
      tCount.set(params.tp, 0);
      labels[params.tp] = (state.config?.topics || []).find((x) => x.id === params.tp)?.label || params.tp;
    }
    if (params.co && !cCount.has(params.co)) cCount.set(params.co, 0);
    const order = state.config?.collaborations || [];
    const collabs = [...cCount].sort((a, b) => b[1] - a[1] || order.indexOf(a[0]) - order.indexOf(b[0]));
    const topics = [...tCount].sort((a, b) => b[1] - a[1] || labels[a[0]].localeCompare(labels[b[0]]));
    const chip = (key, val, label, n) => {
      const on = params[key] === val;
      return `<button class="facet${on ? " on" : ""}" data-param="${key}=${on ? "" : esc(val)}" aria-pressed="${on}"><span>${esc(label)}</span><span class="n">${n}</span></button>`;
    };
    return `<aside class="facets" aria-label="Filter papers">
      <h3>Collaboration</h3>
      ${collabs.length ? `<div class="facet-list">${collabs.map(([c, n]) => chip("co", c, c, n)).join("")}</div>`
                       : `<p class="small muted">No collaboration is named in these papers.</p>`}
      <h3>Topic</h3>
      ${topics.length ? `<div class="facet-list">${topics.map(([id, n]) => chip("tp", id, labels[id], n)).join("")}</div>`
                      : `<p class="small muted">None of these papers matched one of your topics.</p>`}
      ${facetsActive(params) ? `<button class="btn clear" data-act="clear-facets">Clear filters</button>` : ""}
    </aside>`;
  }
  function facetNote(shown, total, params) {
    if (!facetsActive(params)) return "";
    const parts = [];
    if (params.co) parts.push(`from <b>${esc(params.co)}</b>`);
    if (params.tp) {
      const lbl = (state.config?.topics || []).find((x) => x.id === params.tp)?.label || params.tp;
      parts.push(`about <b>${esc(lbl)}</b>`);
    }
    return `<p class="filter-note">Showing ${shown} of ${plural(total, "paper")} ${parts.join(" ")}.</p>`;
  }
  function withFacets(list, params, render) {
    const filtered = applyFacets(list, params);
    return `<div class="with-facets">${facetsHTML(list, params)}<div class="facet-main">${facetNote(filtered.length, list.length, params)}${render(filtered)}</div></div>`;
  }
  const FACET_EMPTY = `No paper here matches the selected filters. <button class="linkish" data-act="clear-facets">Clear filters</button>`;

  function listHTML(papers, opts = {}) {
    let list = papers;
    if (settings.hideRead && !opts.keepRead) list = list.filter((p) => !readSet.has(p.id));
    if (!list.length) return opts.empty ? `<div class="empty">${opts.empty}</div>` : "";
    return `<ul class="papers">${list.map((p) => paperHTML(p, opts)).join("")}</ul>`;
  }

  function sortByAdj(list) {
    return list.slice().sort((a, b) => adj(b).score - adj(a).score || a.id.localeCompare(b.id));
  }

  // ---- days: "Today", "Yesterday", then dates --------------------------
  function localISO(d) {
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  }
  function dayLabel(date) {
    const now = new Date();
    const y = new Date(now); y.setDate(now.getDate() - 1);
    if (date === localISO(now)) return "Today";
    if (date === localISO(y)) return "Yesterday";
    return fmtDate(date, { weekday: "short", day: "numeric", month: "short" });
  }
  function dayPhrase(date) {
    const l = dayLabel(date);
    if (l === "Today") return "today";
    if (l === "Yesterday") return "yesterday";
    return `on ${fmtDate(date, { weekday: "long", day: "numeric", month: "long" })}`;
  }
  function dayTitle(date) {
    const l = dayLabel(date);
    return l === "Today" || l === "Yesterday" ? `${l}, ${longDate(date)}` : longDate(date);
  }
  // ---- "last checked" note: proof the daily check is running --------------
  function checkedPhrase() {
    const s = state.status;
    if (!s || !s.checked_at) return "";
    const when = new Date(s.checked_at);
    const t = when.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
    const day = localISO(when) === localISO(new Date()) ? "today" : fmtDate(localISO(when));
    return `${day} at ${t}`;
  }
  function statusHTML() {
    const s = state.status;
    if (!s || !s.checked_at) return "";
    const latest = state.index?.latest;
    const when = checkedPhrase();
    if (s.result === "error") {
      return `<p class="status-line">LatticeScope couldn't reach arXiv ${esc(when)}. It tries again every hour, so there is nothing you need to do.</p>`;
    }
    if (latest && latest === localISO(new Date())) {
      return `<p class="status-line ok">✓ Today's papers are in. LatticeScope last checked arXiv ${esc(when)}.</p>`;
    }
    const since = latest ? fmtDate(latest, { weekday: "long", day: "numeric", month: "long" }) : "";
    return `<p class="status-line">LatticeScope last checked arXiv ${esc(when)}. arXiv has not released a new hep-lat list${since ? ` since ${esc(since)}` : ""}.
      LatticeScope checks every hour, so new papers appear here as soon as arXiv publishes them. Weekends and arXiv holidays have none.</p>`;
  }

  function dateBar(route, date) {
    const days = state.index?.days || [];
    if (!days.length) return "";
    const latest = days[0].date;
    const n = (d) => d.counts?.["hep-lat"]?.total ?? 0;
    // real daily announcements get buttons; approximate history goes in the menu
    const recent = days.filter((d) => d.source !== "backfill").slice(0, 7);
    const rest = days.filter((d) => !recent.includes(d));
    const chips = recent.map((d) => {
      const on = d.date === date;
      return `<button class="day${on ? " on" : ""}" data-param="d=${d.date === latest ? "" : d.date}" aria-pressed="${on}" title="${esc(longDate(d.date))}">
        <span>${esc(dayLabel(d.date))}</span><span class="n">${plural(n(d), "paper")}</span></button>`;
    }).join("");
    const olderOn = rest.some((d) => d.date === date);
    const older = rest.length ? `<select data-route="${route}" aria-label="Earlier days" class="${olderOn ? "on" : ""}">
      <option value="">Earlier days</option>${rest.slice(0, 200).map((d) =>
        `<option value="${d.date}"${d.date === date ? " selected" : ""}>${esc(fmtDate(d.date, { weekday: "short", day: "numeric", month: "short", year: "numeric" }))}${d.source === "backfill" ? " (approx.)" : ""}</option>`).join("")}</select>` : "";
    return `<div class="days" role="group" aria-label="Choose a day">${chips}${older}</div>`;
  }

  function noDataHTML() {
    return `<div class="empty"><b>No announcements archived yet.</b><br>
      The daily workflow writes the first day the next time arXiv publishes (Sunday to Thursday
      evenings US Eastern, picked up at about 05:00 UTC). To start now, open the repository's
      Actions tab and run “Update LatticeScope” by hand.</div>`;
  }

  // -------------------------------------------------------------- the lattice
  function latticeSVG(papers, date) {
    const n = papers.length;
    if (!n) return "";
    const cols = Math.max(4, Math.min(10, Math.ceil(Math.sqrt(n * 1.7))));
    const rows = Math.ceil(n / cols);
    const gap = n > 40 ? 30 : 42, pad = 16;
    const W = pad * 2 + (cols - 1) * gap, H = pad * 2 + (rows - 1) * gap;
    const thr = threshold();
    const pos = (k) => [pad + (k % cols) * gap, pad + Math.floor(k / cols) * gap];
    let links = "";
    for (let k = 0; k < n; k++) {
      const [x, y] = pos(k);
      if ((k % cols) < cols - 1 && k + 1 < n) links += `M${x} ${y}H${x + gap}`;
      if (k + cols < n) links += `M${x} ${y}V${y + gap}`;
    }
    const sites = papers.map((p, k) => {
      const [x, y] = pos(k);
      const s = adj(p).score;
      const r = (2.6 + 8.4 * Math.sqrt(s / 100)).toFixed(1);
      const tip = `<b>${esc(p.title)}</b><br>Relevance ${s}${isRevised(p) ? ", revised" : isCross(p) ? ", cross-list" : ""}`;
      let dot;
      if (isRevised(p)) dot = `<circle class="dot" cx="${x}" cy="${y}" r="${Math.max(4, r)}" fill="var(--sheet)" stroke="var(--revised)" stroke-width="1.6" style="stroke:var(--revised)"/>`;
      else if (s >= thr) dot = `<circle class="dot" cx="${x}" cy="${y}" r="${r}" fill="var(--accent)"/>`;
      else dot = `<circle class="dot" cx="${x}" cy="${y}" r="${r}" fill="var(--ink-3)" fill-opacity=".55"/>`;
      return `<g class="site" tabindex="0" role="link" data-goto="#/hep-lat?d=${date}&p=${encodeURIComponent(p.id)}" data-tip="${esc(tip)}" aria-label="${esc(p.title)}, relevance ${s}">
        <circle class="halo" cx="${x}" cy="${y}" r="15"/>${dot}</g>`;
    }).join("");
    return `<svg class="lattice" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" aria-label="Today's hep-lat papers as lattice sites; larger sites are more relevant">
      <path class="link" d="${links}"/>${sites}</svg>
      <div class="lattice-key" aria-hidden="true">
        <span><svg viewBox="0 0 14 14"><circle cx="7" cy="7" r="5.5" fill="var(--accent)"/></svg>Close to your work</span>
        <span><svg viewBox="0 0 14 14"><circle cx="7" cy="7" r="4" fill="var(--ink-3)" fill-opacity=".55"/></svg>Other</span>
        <span><svg viewBox="0 0 14 14"><circle cx="7" cy="7" r="4.5" fill="none" stroke="var(--revised)" stroke-width="1.6"/></svg>Revised</span>
      </div>`;
  }

  // ------------------------------------------------------------------ pages
  async function pageDigest(params) {
    const date = params.d || state.index?.latest;
    if (!date) return `<div class="page-head"><h1>Daily Digest</h1></div>${statusHTML()}${noDataHTML()}`;
    const day = await loadDay(date);
    if (!day) return `${dateBar("digest", date)}<div class="empty">This day could not be loaded.</div>`;
    const papers = day.papers;
    const thr = threshold();
    const hep = papers.filter((p) => p.home === "hep-lat").sort((a, b) => a.id.localeCompare(b.id));
    const hepFresh = hep.filter((p) => !isRevised(p));
    const hepHot = hepFresh.filter((p) => adj(p).score >= thr);
    const shown = papers.filter(isShown);
    const top = sortByAdj(shown.filter((p) => !isRevised(p) && adj(p).score >= thr)).slice(0, 8);
    const rest = sortByAdj(hepFresh.filter((p) => !top.includes(p)));
    const c = day.counts || {};
    const sec = SECONDARY.map((cat) => {
      const k = c[cat] || { shown: 0, total: 0 };
      return { cat, shown: k.shown, total: k.total };
    });
    const revisedN = papers.filter((p) => isRevised(p) && isShown(p)).length;
    const followedToday = shown.filter((p) => (p.followed || []).length || p.is_self || localAuthorHits(p).length);
    const savedRevised = papers.filter((p) => isRevised(p) && library[p.id]);

    const headline = hepFresh.length
      ? `${plural(hepFresh.length, "new hep-lat paper")} ${dayPhrase(date)}${hepHot.length ? `, ${hepHot.length} close to your work.` : "."}`
      : `No new hep-lat papers ${dayPhrase(date)}.`;
    const summary = [
      sec.length ? `${joinAnd(sec.map((s) => `<b>${s.shown}</b> of ${s.total} ${s.cat}`))} papers passed your filters.` : "",
      !sec.length && c["hep-lat"] ? `Includes <b>${c["hep-lat"].cross}</b> cross-listed from other archives; <b>${c["hep-lat"].replace}</b> earlier ${c["hep-lat"].replace === 1 ? "paper was" : "papers were"} revised.` : "",
      followedToday.length ? `<b>${plural(followedToday.length, "paper")}</b> by people you follow.` : "",
      savedRevised.length ? `<b>${plural(savedRevised.length, "paper")}</b> you pinned got a new version.` : "",
    ].filter(Boolean).join(" ");

    const strip = `<div class="secondary-strip">
      ${sec.map((s) => `<a class="strip-card" href="#/${s.cat}?d=${date}"><div class="k">${CAT_EMOJI[s.cat]} ${s.cat}</div><div class="v">${s.shown ? `${plural(s.shown, "relevant paper")}` : "Nothing relevant"} out of ${s.total}</div></a>`).join("")}
      <a class="strip-card" href="#/revised?d=${date}"><div class="k">🔄 Revised</div><div class="v">${revisedN ? plural(revisedN, "new version") : "No revisions"}${savedRevised.length ? `, ${savedRevised.length} of them pinned by you` : ""}</div></a>
      <a class="strip-card" href="#/authors"><div class="k">👥 Followed authors</div><div class="v">${followedToday.length ? plural(followedToday.length, "paper") + " today" : "None today"}</div></a>
    </div>`;

    const pinned = Object.values(library).sort((a, b) => (b.savedAt || "").localeCompare(a.savedAt || ""));
    const pinnedHTML = pinned.length ? `<h2>📌 Pinned to read <span class="h-count">${pinned.length}</span></h2>
      ${listHTML(pinned.slice(0, 5).map((x) => x.paper), { compact: true, showDate: true, keepRead: true })}
      ${pinned.length > 5 ? `<p class="small"><a href="#/library">See all ${pinned.length} pinned papers</a></p>` : ""}` : "";
    return `${statusHTML()}${dateBar("digest", date)}
      <p class="days-hint">Each day shows the papers arXiv announced that day. Click a day to see its papers.</p>
      <section class="hero">
        <div>
          <p class="when">${esc(dayTitle(date))}${day.source === "backfill" ? " (approximated from submission dates)" : ""}</p>
          <h1>${esc(headline)}</h1>
          <p class="summary">${summary}</p>
        </div>
        <div>${latticeSVG(hep, date)}</div>
      </section>
      ${pinnedHTML}
      ${strip}
      <h2>Read first</h2>
      <p class="filter-note">The number beside each paper is how close it is to your research, from 0 to 100.
        The coloured tags show which of your topics it matched. Click a title to open the paper on arXiv.</p>
      ${listHTML(top, { empty: `Nothing scored ${thr} or more today. Everything is still listed under <a href="#/hep-lat?d=${date}">hep-lat</a>; you can lower the threshold in <a href="#/settings">Settings</a>.` })}
      ${rest.length ? `<h2>Everything else in hep-lat</h2>${listHTML(rest, { compact: true, showCat: false })}` : ""}`;
  }

  async function pageForYou(params) {
    const range = params.r === "7" ? "7" : "1";
    const thr = threshold();
    const seg = `<div class="seg" role="group" aria-label="Time range">
        <button data-param="r=" aria-pressed="${range === "1"}">Latest day</button>
        <button data-param="r=7" aria-pressed="${range === "7"}">Last 7 announcements</button></div>`;
    const head = `<div class="page-head"><div><h1>Recommended for Me</h1>
      <p class="lede">Papers scoring ${thr} or more, by keyword topics, similarity to your seed papers, and followed authors.</p></div>${seg}</div>`;
    if (!state.index?.latest) return head + noDataHTML();
    if (range === "1") {
      const day = await loadDay(state.index.latest);
      const list = sortByAdj((day?.papers || []).filter((p) => isShown(p) && adj(p).score >= thr));
      return head + `<p class="filter-note">Announcement of ${esc(longDate(state.index.latest))}.</p>` +
        withFacets(list, params, (l) => listHTML(l, { empty: facetsActive(params) ? FACET_EMPTY
          : `Nothing reached ${thr} in the latest announcement. Lower the threshold in <a href="#/settings">Settings</a> or browse <a href="#/hep-lat">hep-lat</a>.` }));
    }
    const recent = await getJSON("data/recent.json");
    const dates = new Set((state.index.days || []).slice(0, 7).map((d) => d.date));
    const list = sortByAdj((recent?.papers || []).filter((p) => dates.has(p.date) && adj(p).score >= thr));
    return head + `<p class="filter-note">${plural(list.length, "paper")} over the last ${dates.size} announcements. Open a title for the abstract.</p>` +
      withFacets(list, params, (l) => listHTML(l, { compact: true, showDate: true,
        empty: facetsActive(params) ? FACET_EMPTY : "Nothing above the threshold in this window." }));
  }

  async function pageCategory(cat, params) {
    const date = params.d || state.index?.latest;
    const title = `${CAT_EMOJI[cat]} ${cat}`;
    if (!date) return `<div class="page-head"><h1>${title}</h1></div>${noDataHTML()}`;
    const day = await loadDay(date);
    const all = (day?.papers || []).filter((p) => p.home === cat);
    const c = day?.counts?.[cat] || {};
    const sortMode = params.s === "arxiv" ? "arxiv" : "rel";
    const sorter = (list) => sortMode === "arxiv" ? list.slice().sort((a, b) => a.id.localeCompare(b.id)) : sortByAdj(list);
    const toolbar = `<div class="toolbar">
      <span>Sort</span><div class="seg" role="group" aria-label="Sort order">
        <button data-param="s=" aria-pressed="${sortMode === "rel"}">Relevance</button>
        <button data-param="s=arxiv" aria-pressed="${sortMode === "arxiv"}">arXiv order</button></div>
      <label><input type="checkbox" data-setting="hideRead" ${settings.hideRead ? "checked" : ""}> Hide papers I've read</label></div>`;
    const head = `<div class="page-head"><h1>${title}</h1></div>${dateBar(cat, date)}`;

    if (isAllMode(cat)) {
      const tab = ["new", "cross", "revised"].includes(params.t) ? params.t : "all";
      const groups = {
        all: all, new: all.filter((p) => p.announce === "new"),
        cross: all.filter(isCross), revised: all.filter(isRevised),
      };
      const label = { all: "All", new: "New", cross: "Cross-lists", revised: "Revised" };
      const tabs = `<div class="tabs" role="tablist">${Object.keys(groups).map((k) =>
        `<button role="tab" aria-selected="${k === tab}" data-param="t=${k === "all" ? "" : k}">${label[k]}<span class="n">${groups[k].length}</span></button>`).join("")}</div>`;
      return head + `<p class="filter-note">Every hep-lat paper announced ${esc(dayPhrase(date))}: ${c.new || 0} new, ${c.cross || 0} cross-listed, ${c.replace || 0} revised. Ranked by how close each is to your work.</p>` +
        tabs + toolbar + withFacets(groups[tab], params, (list) => listHTML(sorter(list), {
          showCat: false, empty: facetsActive(params) ? FACET_EMPTY : "No papers in this group." }));
    }

    const shown = all.filter(isShown);
    const border = all.filter((p) => p.relevance === "borderline");
    const topics = (state.config?.topics || []).filter((t) => t.scope.includes(cat));
    const inHep = (day?.papers || []).filter((p) => p.home === "hep-lat" && (p.also || []).includes(cat));
    const note = `<p class="filter-note">${shown.length} of ${c.total || 0} ${cat} papers in this announcement match your interests.
      Filtering on ${topics.length} topics (keywords plus semantic similarity); see <a href="#/settings">Settings</a>.
      ${inHep.length ? `${plural(inHep.length, `${cat} paper was`, `${cat} papers were`)} also listed in hep-lat and ${inHep.length === 1 ? "appears" : "appear"} <a href="#/hep-lat?d=${date}">there</a>.` : ""}</p>`;
    let borderHTML = "";
    if (border.length) {
      borderHTML = settings.showBorderline
        ? `<details class="more"><summary>${plural(border.length, "near-miss", "near-misses")}: similar wording, no keyword match</summary>${listHTML(sortByAdj(border), { showCat: false, keepRead: true })}</details>`
        : `<p class="small muted" style="margin-top:22px">${plural(border.length, "near-miss", "near-misses")} hidden. You can list them under a collapsed section from <a href="#/settings">Settings</a>.</p>`;
    }
    return head + note + toolbar + listHTML(sorter(shown), {
      showCat: false,
      empty: `No ${cat} paper matched your interests in this announcement.`,
    }) + borderHTML;
  }

  async function pageAuthors() {
    const [authors, recent] = await Promise.all([getJSON("data/authors.json"), getJSON("data/recent.json")]);
    const head = `<div class="page-head"><div><h1>Followed Authors</h1>
      <p class="lede">Papers from the last ${authors?.window_days || 120} days by people and collaborations in your config.</p></div></div>`;
    if (!authors) return head + noDataHTML();
    const rows = (authors.authors || []).slice().sort((a, b) =>
      (b.papers[0]?.date || "").localeCompare(a.papers[0]?.date || "") || a.name.localeCompare(b.name));
    const row = (a) => `<li><details${a.papers.length && a.papers[0].date === state.index?.latest ? " open" : ""}>
        <summary><span class="name">${esc(a.name)}</span><span class="kind">${a.kind === "collaboration" ? "collaboration" : ""}</span>
        <span class="latest">${a.papers[0] ? "latest " + esc(fmtDate(a.papers[0].date)) : ""}</span>
        <span class="n">${plural(a.papers.length, "paper")}</span></summary>
        <div class="inner">${a.papers.length ? listHTML(a.papers, { compact: true, showDate: true, keepRead: true }) : '<p class="small muted">Nothing in this window.</p>'}</div>
      </details></li>`;
    let mine = "";
    if ((authors.self || []).length) mine = `<h2>Your papers</h2>${listHTML(authors.self, { compact: true, showDate: true, keepRead: true })}`;
    let local = "";
    if ((settings.localAuthors || []).length) {
      const loc = (settings.localAuthors || []).map((name) => {
        const k = nameKey(name);
        const papers = (recent?.papers || []).filter((p) => (p.authors || []).some((x) => {
          const kk = nameKey(x); return kk && k && kk[0] === k[0] && (!k[1] || !kk[1] || kk[1] === k[1]);
        })).sort((a, b) => b.date.localeCompare(a.date));
        return { name, kind: "author", papers };
      });
      local = `<h2>Added in this browser</h2><p class="filter-note">Matched against the last ${state.config?.archive?.recent_days || 30} days of displayed papers.</p><ul class="author-list">${loc.map(row).join("")}</ul>`;
    }
    return head + mine + `<ul class="author-list">${rows.map(row).join("")}</ul>` + local +
      `<p class="small muted" style="margin-top:18px">Add or remove people in <code>config.yaml</code> (followed_authors), or just for this browser in <a href="#/settings">Settings</a>.</p>`;
  }

  async function pageRevised(params) {
    const date = params.d || state.index?.latest;
    const head = `<div class="page-head"><div><h1>Revised Papers</h1>
      <p class="lede">New versions announced on this day: every hep-lat revision${SECONDARY.length ? `, and revisions of ${esc(joinAnd(SECONDARY))} papers that match your interests` : ""}.</p></div></div>${dateBar("revised", date)}`;
    if (!date) return head + noDataHTML();
    const day = await loadDay(date);
    const rev = (day?.papers || []).filter((p) => isRevised(p) && isShown(p));
    const inLib = rev.filter((p) => library[p.id]);
    let html = head;
    if (inLib.length) html += `<h2>📌 Papers you pinned</h2>${listHTML(inLib, { libFlag: true, keepRead: true })}`;
    for (const cat of CATS) {
      const list = sortByAdj(rev.filter((p) => p.home === cat && !library[p.id]));
      if (list.length) html += `<h2>${CAT_EMOJI[cat]} ${cat}</h2>${listHTML(list, { showCat: false })}`;
    }
    if (!rev.length) html += `<div class="empty">No revisions in this announcement.</div>`;
    return html;
  }

  async function pageLibrary(params) {
    const q = (params.q || "").toLowerCase();
    let items = Object.values(library).sort((a, b) => (b.savedAt || "").localeCompare(a.savedAt || ""));
    const total = items.length;
    if (q) items = items.filter((it) => `${it.paper.title} ${(it.paper.authors || []).join(" ")} ${it.note || ""} ${it.paper.id}`.toLowerCase().includes(q));
    const head = `<div class="page-head"><div><h1>📌 Pinned</h1>
      <p class="lede">${total ? `${plural(total, "paper")} waiting for you to read. They stay here until you unpin them.` : "Papers you pin to read later appear here."}
      They are kept in this browser; use Export to move them to another device.</p></div>
      <div class="toolbar" style="margin:0">
        <button class="btn" data-act="export-bib" ${total ? "" : "disabled"}>Export as BibTeX</button>
        <button class="btn" data-act="export-json" ${total ? "" : "disabled"}>Export pinned list</button>
        <label class="btn" style="cursor:pointer">Import pinned list<input type="file" accept="application/json" data-act="import-json" hidden></label>
      </div></div>`;
    const search = total ? `<div class="toolbar"><label style="flex:1;max-width:420px">
      <input type="search" data-act="libsearch" value="${esc(params.q || "")}" placeholder="Search your pinned papers" style="width:100%;padding:7px 10px;border-radius:6px;border:1px solid var(--rule-strong);background:var(--sheet)"></label></div>` : "";
    if (!total) return head + `<div class="empty"><b>Nothing pinned yet.</b> Click “📌 Pin” on any paper to keep it here to read later, with your own notes. If a pinned paper gets a new version, the Daily Digest tells you.</div>`;
    return head + search + listHTML(items.map((it) => it.paper), { note: true, remove: true, showDate: true, keepRead: true, empty: "No pinned paper matches that search." });
  }

  // ---- charts (single-series bar charts with hover tips and table views)
  function niceMax(v) {
    if (v <= 4) return Math.max(1, Math.ceil(v));
    const p = Math.pow(10, Math.floor(Math.log10(v)));
    for (const m of [1, 2, 2.5, 5, 10]) if (m * p >= v) return m * p;
    return 10 * p;
  }
  function barPath(x, y, w, base) {
    const h = base - y;
    if (h <= 0) return "";
    const r = Math.min(4, w / 2, h);
    return `M${x} ${base}V${y + r}Q${x} ${y} ${x + r} ${y}H${x + w - r}Q${x + w} ${y} ${x + w} ${y + r}V${base}Z`;
  }
  function barChart(values, labels, opt = {}) {
    const W = opt.w || 640, H = opt.h || 180, L = opt.left ?? 30, B = 22, T = 8, R = 4;
    const n = values.length;
    const max = niceMax(Math.max(1, ...values));
    const pw = W - L - R, ph = H - T - B;
    const step = pw / Math.max(1, n);
    const bw = Math.max(2, Math.min(28, step - 2));
    const y = (v) => T + ph - (v / max) * ph;
    const ticks = opt.mini ? [max] : [0, max / 2, max];
    let g = ticks.map((t) => `<line class="grid" x1="${L}" x2="${W - R}" y1="${y(t)}" y2="${y(t)}"/>
      <text class="tick" x="${L - 6}" y="${y(t) + 4}" text-anchor="end">${Number.isInteger(t) ? t : t.toFixed(1)}</text>`).join("");
    g += `<line class="base" x1="${L}" x2="${W - R}" y1="${T + ph}" y2="${T + ph}"/>`;
    const every = Math.max(1, Math.ceil(n / (opt.mini ? 2 : 8)));
    const cols = values.map((v, i) => {
      const x = L + i * step + (step - bw) / 2;
      const partial = opt.partial && opt.partial[i];
      const tip = `${esc(opt.tipLabel ? opt.tipLabel(i) : labels[i])}: <b>${v}</b>${partial ? " (week in progress)" : ""}`;
      const lbl = (i % every === 0 || i === n - 1) && !opt.mini
        ? `<text class="tick" x="${x + bw / 2}" y="${H - 6}" text-anchor="middle">${esc(labels[i])}</text>` : "";
      return `<g class="col" data-tip="${esc(tip)}"><rect class="hit" x="${L + i * step}" y="${T}" width="${step}" height="${ph}"/>
        <path class="bar${partial ? " partial" : ""}" d="${barPath(x, y(v), bw, T + ph)}"/>${lbl}</g>`;
    }).join("");
    return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(opt.aria || "bar chart")}">${g}${cols}</svg>`;
  }
  function tableHTML(header, rows) {
    return `<details class="table-toggle"><summary class="small muted">Show as table</summary>
      <table class="data"><thead><tr>${header.map((h) => `<th>${esc(h)}</th>`).join("")}</tr></thead>
      <tbody>${rows.map((r) => `<tr>${r.map((c) => `<td>${esc(c)}</td>`).join("")}</tr>`).join("")}</tbody></table></details>`;
  }

  async function pageTrends() {
    const t = await getJSON("data/trends.json");
    const vw = Math.max(300, ($("#view").clientWidth || 900));
    const fullW = Math.round(vw - 38);
    const scols = Math.max(1, Math.min(SECONDARY.length, Math.floor((vw + 14) / (300 + 14))));
    const halfW = Math.round((vw - 14 * (scols - 1)) / scols - 38);
    const mcols = Math.max(1, Math.floor((vw + 12) / (210 + 12)));
    const miniW = Math.round((vw - 12 * (mcols - 1)) / mcols - 30);
    const head = `<div class="page-head"><div><h1>Research Trends</h1>
      <p class="lede">Weekly activity in ${esc(joinAnd(CATS))} and in each of your topics, from the archive this site has built up.</p></div></div>`;
    if (!t || !t.weeks.length) return head + noDataHTML();
    const N = 16;
    const k0 = Math.max(0, t.weeks.length - N);
    const weeks = t.weeks.slice(k0);
    const partial = (t.partial || []).slice(k0);
    const labels = weeks.map((w) => fmtDate(w.start, { day: "numeric", month: "short" }));
    const tipLabel = (i) => `Week of ${fmtDate(weeks[i].start, { day: "numeric", month: "short", year: "numeric" })}`;
    const series = (arr) => (arr || []).slice(k0);
    const backfilled = weeks.filter((w) => w.backfill).length;

    const hep = series(t.categories["hep-lat"]);
    let html = head;
    if (backfilled) html += `<p class="filter-note">${plural(backfilled, "early week")} ${backfilled === 1 ? "is" : "are"} approximated from arXiv submission dates.</p>`;
    html += `<div class="chart-card"><h3>hep-lat papers per week</h3><p class="sub">New submissions plus cross-lists. The lighter bar is the week in progress.</p>
      ${barChart(hep, labels, { partial, tipLabel, w: fullW, h: 200, aria: "hep-lat papers per week" })}
      ${tableHTML(["Week of", "hep-lat"], weeks.map((w, i) => [w.start, hep[i]]))}</div>`;

    if (SECONDARY.length) html += `<h2>Relevant papers in the secondary categories</h2><div class="grid-2">` + SECONDARY.map((cat) => {
      const v = series(t.categories[cat]);
      return `<div class="chart-card"><h3>${CAT_EMOJI[cat]} ${cat}</h3><p class="sub">Papers that passed your filters, per week</p>
        ${barChart(v, labels, { partial, tipLabel, w: halfW, h: 150, aria: `${cat} relevant papers per week` })}
        ${tableHTML(["Week of", cat], weeks.map((w, i) => [w.start, v[i]]))}</div>`;
    }).join("") + `</div>`;

    const topics = Object.keys(t.topics).map((id) => {
      const v = series(t.topics[id]);
      const total = v.reduce((a, b) => a + b, 0);
      const done = v.filter((_, i) => !partial[i]);
      const last4 = done.slice(-4).reduce((a, b) => a + b, 0);
      const prev4 = done.slice(-8, -4).reduce((a, b) => a + b, 0);
      return { id, label: t.labels[id] || id, v, total, delta: last4 - prev4, last4 };
    }).filter((x) => x.total > 0).sort((a, b) => b.total - a.total);
    const completeWeeks = partial.filter((x) => !x).length;
    const rising = completeWeeks < 8 ? [] : topics.filter((x) => x.delta > 0).sort((a, b) => b.delta - a.delta).slice(0, 3);
    html += `<h2>Topic activity</h2><p class="filter-note">New papers per week matching each topic's keywords, across everything displayed.
      ${rising.length ? `Picking up lately: ${rising.map((r) => `<b>${esc(r.label)}</b> (${r.last4} in the last four full weeks, ${r.delta > 0 ? "+" : ""}${r.delta})`).join(", ")}.` : ""}</p>
      <div class="multiples">${topics.map((x) => `<div class="multiple"><div class="t">${esc(x.label)}</div>
        <div class="s">${plural(x.total, "paper")} in ${weeks.length} weeks</div>
        ${barChart(x.v, labels, { partial, tipLabel, w: miniW, h: 64, left: 18, mini: true, aria: `${x.label} per week` })}</div>`).join("")}</div>
      ${tableHTML(["Topic"].concat(weeks.map((w) => w.start.slice(5))), topics.map((x) => [x.label].concat(x.v)))}`;
    return html;
  }

  async function pageWeekly(params) {
    const idx = await getJSON("data/weekly/index.json");
    const head = (sel) => `<div class="page-head"><h1>Weekly Briefing</h1>${sel || ""}</div>`;
    if (!idx || !idx.weeks.length) return head() + noDataHTML();
    const wk = params.w || idx.weeks[0].week;
    const sel = `<div class="datebar"><select aria-label="Choose week" data-week>${idx.weeks.map((w) =>
      `<option value="${w.week}"${w.week === wk ? " selected" : ""}>${esc(fmtDate(w.start, { day: "numeric", month: "short" }))} to ${esc(fmtDate(w.end, { day: "numeric", month: "short", year: "numeric" }))}${w.complete ? "" : " (in progress)"}</option>`).join("")}</select></div>`;
    const w = await getJSON(`data/weekly/${wk}.json`);
    if (!w) return head(sel) + `<div class="empty">This week could not be loaded.</div>`;
    const c = w.counts || {};
    let html = head(sel) + `<div class="stats-line">
      <span><b>${c["hep-lat"] || 0}</b> hep-lat papers</span>
      ${SECONDARY.map((cat) => `<span><b>${c[cat] || 0}</b> relevant in ${esc(cat)}</span>`).join("")}
      <span><b>${c["hep-lat:replace"] || 0}</b> hep-lat revisions</span>
      <span>${plural(w.days.length, "announcement")}</span></div>`;
    if (w.briefing) {
      const b = w.briefing;
      const ref = (id) => `<a href="https://arxiv.org/abs/${esc(id)}" target="_blank" rel="noopener">${esc(id)}</a>`;
      html += `<h2>This week for you</h2><div class="briefing">
        ${b.headline ? `<p class="headline">${esc(b.headline)}</p>` : ""}
        ${(b.themes || []).map((th) => `<div class="theme"><h3>${esc(th.title)}</h3><p>${esc(th.summary)}</p>
          ${(th.ids || []).length ? `<div class="refs muted">${th.ids.map(ref).join(", ")}</div>` : ""}</div>`).join("")}
        ${(b.read_first || []).length ? `<div class="theme"><h3>Read first</h3>${b.read_first.map((r) => `<p>${ref(r.id)}: ${esc(r.reason || "")}</p>`).join("")}</div>` : ""}
      </div>`;
    } else {
      html += `<p class="filter-note">${w.complete
        ? (state.config?.llm?.key_present ? "No AI briefing was generated for this week." : "AI-written briefings appear here once an Anthropic API key is added to the repository (see README). The ranked list below works without it.")
        : "The written briefing is generated after Friday's announcement. Below is the week so far."}</p>`;
    }
    if ((w.topics || []).length) html += `<h2>Most active topics</h2><div class="topics">${w.topics.map((t) => `<span class="topic">${esc(t.label)} ${t.n}</span>`).join("")}</div>`;
    html += `<h2>Top papers of the week</h2>` + listHTML(w.top || [], { showDate: true, keepRead: true, empty: "No papers this week." });
    if ((w.followed || []).length) html += `<h2>From people you follow</h2>` + listHTML(w.followed, { compact: true, showDate: true, keepRead: true });
    return html;
  }

  async function pageSettings() {
    const cfg = state.config || {};
    const thr = threshold();
    const topicsBy = (cat) => (cfg.topics || []).filter((t) => t.scope.includes(cat));
    const cfgTopics = (cat) => `<div class="cfg-topics">${topicsBy(cat).map((t) =>
      `<div class="cfg-topic"><b>${esc(t.label)}</b>${t.needs_context ? ` <span class="muted">(needs ${esc(t.needs_context.replace("_", " "))} context)</span>` : ""}<br>
       <span class="kw">${esc(t.keywords.join(", "))}</span></div>`).join("")}</div>`;
    const sem = cfg.semantic || {};
    return `<div class="page-head"><div><h1>Settings</h1>
      <p class="lede">Changes here apply to this browser only. What LatticeScope fetches and how it filters is set in <code>config.yaml</code> in your repository, shown at the bottom.</p></div></div>
      <div class="settings">
      <section><h2>Appearance</h2>
        <div class="field"><span class="lbl">Theme</span><div class="seg" role="group" aria-label="Theme">
          ${["auto", "light", "dark"].map((t) => `<button data-theme-set="${t}" aria-pressed="${settings.theme === t}">${t === "auto" ? "Match system" : t[0].toUpperCase() + t.slice(1)}</button>`).join("")}</div></div>
        <label class="check"><input type="checkbox" data-setting="expandAbstracts" ${settings.expandAbstracts ? "checked" : ""}><span>Show full abstracts instead of two lines</span></label>
        <label class="check"><input type="checkbox" data-setting="hideRead" ${settings.hideRead ? "checked" : ""}><span>Hide papers I've marked as read</span></label>
        ${SECONDARY.length ? `<label class="check"><input type="checkbox" data-setting="showBorderline" ${settings.showBorderline ? "checked" : ""}><span>List near-misses in ${esc(joinAnd(SECONDARY))} under a collapsed section</span></label>` : ""}
      </section>
      <section><h2>Ranking</h2>
        <div class="field"><label for="thr">Recommended threshold: <span id="thr-v">${thr}</span></label>
          <p class="hint">Papers at or above this score appear in Read first and Recommended for Me. Default from config: ${cfg.ranking?.recommended_threshold ?? 35}.</p>
          <input id="thr" type="range" min="0" max="100" step="1" value="${thr}" data-threshold>
          ${settings.threshold != null ? `<button class="btn" data-act="thr-reset" style="margin-left:10px">Use default</button>` : ""}</div>
        <div class="field"><label for="boost">Boost keywords</label>
          <p class="hint">One per line. Each match in a title or abstract adds 15 points, for this browser only. Good for a topic you're reading up on this month.</p>
          <textarea id="boost" data-list="boost" placeholder="e.g. spectral function&#10;Polyakov loop">${esc((settings.boost || []).join("\n"))}</textarea></div>
        <div class="field"><label for="la">Extra authors to follow</label>
          <p class="hint">One per line, “First Last”. Matched by surname and first initial.</p>
          <textarea id="la" data-list="localAuthors" placeholder="e.g. Jane Doe">${esc((settings.localAuthors || []).join("\n"))}</textarea></div>
      </section>
      <section><h2>Your data</h2>
        <p class="muted">${plural(Object.keys(library).length, "pinned paper")}, ${plural(readSet.size, "paper")} marked read.</p>
        <div class="toolbar" style="margin:8px 0 0">
          <button class="btn" data-act="export-json">Export pinned list</button>
          <label class="btn" style="cursor:pointer">Import pinned list<input type="file" accept="application/json" data-act="import-json" hidden></label>
          <button class="btn" data-act="clear-read">Clear read marks</button>
        </div>
      </section>
      <section><h2>From config.yaml</h2>
        <dl class="kv">
          <dt>Profile</dt><dd>${esc(cfg.profile?.name || "")}</dd>
          <dt>Categories</dt><dd>${Object.entries(cfg.categories || {}).map(([k, v]) => `${esc(k)}: ${v.mode === "all" ? "every paper" : "relevant papers only"}`).join("<br>")}</dd>
          <dt>Similarity</dt><dd>${esc(sem.backend_last_run || sem.backend_configured || "")}${sem.backend_last_run && sem.backend_configured && sem.backend_last_run !== sem.backend_configured ? ` (configured ${esc(sem.backend_configured)}, fell back on the last run)` : ""}</dd>
          <dt>AI summaries</dt><dd>${cfg.llm?.key_present ? `On (${esc(cfg.llm.model)})` : "Off: no API key in the repository"}</dd>
          <dt>Followed</dt><dd>${esc((cfg.followed_authors || []).concat(cfg.followed_collaborations || []).join(", "))}</dd>
          <dt>Seed papers</dt><dd>${(cfg.seeds || []).map((s) => `<a href="https://arxiv.org/abs/${esc(s.id)}" target="_blank" rel="noopener">${esc(s.id)}</a> ${s.title ? esc(s.title) : '<span class="muted">(not fetched yet)</span>'}`).join("<br>")}</dd>
        </dl>
        ${SECONDARY.map((cat) => `<h3>${esc(cat)} filter topics</h3>${cfgTopics(cat)}`).join("")}
        <h3>hep-lat ranking topics</h3>${cfgTopics("hep-lat")}
      </section></div>`;
  }

  // ------------------------------------------------------------------ router
  function parseHash() {
    const h = location.hash.replace(/^#\/?/, "");
    const [path, query] = h.split("?");
    const params = {};
    new URLSearchParams(query || "").forEach((v, k) => { params[k] = v; });
    return { route: path || "digest", params };
  }
  function setParam(kv) {
    const { route, params } = parseHash();
    const [k, v] = kv.split("=");
    if (v) params[k] = v; else delete params[k];
    const q = new URLSearchParams(params).toString();
    location.hash = `#/${route}${q ? "?" + q : ""}`;
  }

  const ROUTES = {
    digest: pageDigest, foryou: pageForYou,
    authors: pageAuthors, revised: pageRevised, library: pageLibrary,
    trends: pageTrends, weekly: pageWeekly, settings: pageSettings,
  };
  const TITLES = { digest: "Daily Digest", foryou: "Recommended for Me", authors: "Followed Authors",
    revised: "Revised Papers", library: "Pinned", trends: "Research Trends", weekly: "Weekly Briefing", settings: "Settings" };

  let renderSeq = 0;
  async function render(keepScroll) {
    const seq = ++renderSeq;
    const { route, params } = parseHash();
    const known = !!ROUTES[route] || CATS.includes(route);
    const fn = CATS.includes(route) ? (p) => pageCategory(route, p) : (ROUTES[route] || pageDigest);
    $$("#nav a").forEach((a) => a.toggleAttribute("aria-current", a.dataset.route === (known ? route : "digest")));
    $$("#nav a[aria-current]").forEach((a) => a.setAttribute("aria-current", "page"));
    document.title = `${TITLES[route] || route} · LatticeScope`;
    const view = $("#view");
    const y = window.scrollY;
    let html;
    try { html = await fn(params); } catch (e) { console.error(e); html = `<div class="empty">Something went wrong rendering this page: ${esc(e.message)}</div>`; }
    if (seq !== renderSeq) return;
    view.innerHTML = html;
    updateNavCounts(route === "digest" || CATS.includes(route) ? params.d : null);
    if (window.renderMathInElement) {
      try {
        window.renderMathInElement(view, { delimiters: [
          { left: "$$", right: "$$", display: true }, { left: "$", right: "$", display: false },
          { left: "\\(", right: "\\)", display: false }], throwOnError: false,
          ignoredTags: ["script", "noscript", "style", "textarea", "pre", "code", "option", "select"] });
      } catch (e) { /* leave raw TeX */ }
    }
    if (params.p) {
      const el = document.getElementById(`p-${params.p}`);
      if (el) { el.scrollIntoView({ block: "center" }); el.style.background = "var(--accent-wash)"; setTimeout(() => { el.style.background = ""; }, 1600); }
    } else if (keepScroll) window.scrollTo(0, y);
    else window.scrollTo(0, 0);
  }

  async function updateNavCounts(date) {
    const lib = $('[data-count="library"]');
    if (lib) lib.textContent = Object.keys(library).length || "";
    const d = date || state.index?.latest;
    const day = await loadDay(d);
    for (const cat of CATS) {
      const el = $(`[data-count="${cat}"]`);
      if (!el) continue;
      const c = day?.counts?.[cat];
      el.textContent = c ? (isAllMode(cat) ? (c.new + c.cross) : c.shown) : "";
    }
  }

  // ----------------------------------------------------------------- actions
  function toast(msg) {
    const t = $("#toast");
    t.textContent = msg; t.hidden = false;
    clearTimeout(toast._t); toast._t = setTimeout(() => { t.hidden = true; }, 2200);
  }
  async function copy(text) {
    try { await navigator.clipboard.writeText(text); return true; } catch (e) {
      const ta = document.createElement("textarea"); ta.value = text; document.body.appendChild(ta); ta.select();
      let ok = false; try { ok = document.execCommand("copy"); } catch (e2) { ok = false; }
      ta.remove(); return ok;
    }
  }
  function bibtex(p) {
    const year = /^\d{4}\./.test(p.id) ? "20" + p.id.slice(0, 2) : "";
    const authors = (p.authors || []).join(" and ") + ((p.n_authors || 0) > (p.authors || []).length ? " and others" : "");
    return `@misc{${p.id},\n  title = {${p.title}},\n  author = {${authors}},\n  year = {${year}},\n  eprint = {${p.id}},\n  archivePrefix = {arXiv},\n  primaryClass = {${p.home || (p.categories || [])[0] || ""}},\n  url = {https://arxiv.org/abs/${p.id}}\n}`;
  }
  function download(name, text, type) {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([text], { type }));
    a.download = name; document.body.appendChild(a); a.click();
    setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 500);
  }
  function snapshot(p) {
    const keep = ["id", "version", "title", "authors", "n_authors", "abstract", "home", "announce", "date", "score", "topics", "followed", "summary", "categories"];
    const o = {}; keep.forEach((k) => { if (p[k] !== undefined) o[k] = p[k]; });
    return o;
  }

  document.addEventListener("click", async (ev) => {
    const t = ev.target.closest("button, [data-goto], [data-nav]");
    if (!t) return;
    if (t.dataset.goto) { location.hash = t.dataset.goto; return; }
    if (t.dataset.nav) { location.hash = t.dataset.nav; return; }
    if (t.dataset.date !== undefined && t.classList.contains("iconbtn")) { if (t.dataset.date) setParam(`d=${t.dataset.date}`); return; }
    if (t.dataset.param !== undefined) { setParam(t.dataset.param); return; }
    if (t.dataset.themeSet) { settings.theme = t.dataset.themeSet; saveSettings(); applyTheme(); render(true); return; }
    const item = t.closest(".paper");
    const id = item?.dataset.id;
    const p = id ? state.byId.get(id) || library[id]?.paper : null;
    switch (t.dataset.act) {
      case "save": {
        if (!p) return;
        if (library[id]) { delete library[id]; toast("Unpinned"); }
        else { library[id] = { paper: snapshot(p), savedAt: new Date().toISOString(), note: "" }; toast("Pinned. Find it under 📌 Pinned in the menu."); }
        saveLibrary();
        t.setAttribute("aria-pressed", String(!!library[id]));
        t.title = library[id] ? "Unpin" : "Pin to read later";
        t.textContent = library[id] ? "📌 Pinned" : "📌 Pin";
        break;
      }
      case "remove": if (id && library[id]) { delete library[id]; saveLibrary(); toast("Unpinned"); render(true); } break;
      case "read": {
        if (!id) return;
        if (readSet.has(id)) readSet.delete(id); else readSet.add(id);
        saveRead();
        const r = readSet.has(id);
        item.classList.toggle("is-read", r);
        t.setAttribute("aria-pressed", String(r)); t.textContent = r ? "Mark unread" : "Mark read";
        break;
      }
      case "bib": if (p) toast((await copy(bibtex(p))) ? "BibTeX copied" : "Copy failed; your browser blocked clipboard access"); break;
      case "abs": {
        const el = document.getElementById(t.dataset.target);
        if (!el) return;
        if (el.hidden) { el.hidden = false; el.classList.remove("clamp"); t.textContent = "Hide abstract"; }
        else if (el.classList.contains("clamp")) { el.classList.remove("clamp"); t.textContent = "Show less"; }
        else if (p && p.summary && p.summary.tldr) { el.hidden = true; t.textContent = "Show abstract"; }
        else { el.classList.add("clamp"); t.textContent = "Show more"; }
        break;
      }
      case "export-bib": download("latticescope-pinned.bib", Object.values(library).map((x) => bibtex(x.paper)).join("\n\n") + "\n", "application/x-bibtex"); break;
      case "export-json": download("latticescope-pinned.json", JSON.stringify({ version: 1, library, read: Array.from(readSet), settings }, null, 1), "application/json"); break;
      case "demo-link": toast("This is an invented sample paper, so it has no arXiv page. On your real site this opens the paper."); break;
      case "clear-facets": {
        const { route, params } = parseHash();
        delete params.tp; delete params.co;
        const q = new URLSearchParams(params).toString();
        location.hash = `#/${route}${q ? "?" + q : ""}`;
        break;
      }
      case "clear-read": readSet = new Set(); saveRead(); toast("Read marks cleared"); render(true); break;
      case "thr-reset": settings.threshold = null; saveSettings(); render(true); break;
      default: break;
    }
  });

  document.addEventListener("keydown", (ev) => {
    const g = ev.target.closest && ev.target.closest("[data-goto]");
    if (g && (ev.key === "Enter" || ev.key === " ")) { ev.preventDefault(); location.hash = g.dataset.goto; }
  });

  document.addEventListener("change", async (ev) => {
    const t = ev.target;
    if (t.matches("select[data-route]")) { setParam(`d=${t.value}`); return; }
    if (t.matches("select[data-week]")) { setParam(`w=${t.value}`); return; }
    if (t.dataset.setting) { settings[t.dataset.setting] = t.checked; saveSettings(); render(true); return; }
    if (t.dataset.threshold !== undefined) { settings.threshold = Number(t.value); saveSettings(); render(true); return; }
    if (t.dataset.list) {
      settings[t.dataset.list] = t.value.split("\n").map((s) => s.trim()).filter(Boolean);
      saveSettings(); rebuildFollowKeys(); toast("Saved"); return;
    }
    if (t.dataset.act === "import-json" && t.files && t.files[0]) {
      try {
        const obj = JSON.parse(await t.files[0].text());
        const lib = obj.library || obj;
        let n = 0;
        for (const [k, v] of Object.entries(lib)) if (v && v.paper && v.paper.id) { library[k] = v; n++; }
        (obj.read || []).forEach((x) => readSet.add(x));
        saveLibrary(); saveRead(); toast(`Imported ${plural(n, "paper")}`); render(true);
      } catch (e) { toast("That file isn't a LatticeScope pinned-list export"); }
    }
  });

  let noteTimer = null;
  document.addEventListener("input", (ev) => {
    const t = ev.target;
    if (t.dataset.threshold !== undefined) { const v = $("#thr-v"); if (v) v.textContent = t.value; }
    if (t.dataset.note) {
      clearTimeout(noteTimer);
      noteTimer = setTimeout(() => { if (library[t.dataset.note]) { library[t.dataset.note].note = t.value; saveLibrary(); } }, 400);
    }
    if (t.dataset.act === "libsearch") {
      clearTimeout(noteTimer);
      const v = t.value;
      noteTimer = setTimeout(async () => {
        const pos = t.selectionStart;
        history.replaceState(null, "", `#/library${v ? "?q=" + encodeURIComponent(v) : ""}`);
        await render(true);
        const s = $('[data-act="libsearch"]'); if (s) { s.focus(); s.setSelectionRange(pos, pos); }
      }, 250);
    }
  });

  // tooltip for anything with data-tip (lattice sites, chart bars, scores)
  const tip = $("#tip");
  function showTip(el, x, y) {
    tip.innerHTML = el.dataset.tip; tip.hidden = false;
    const r = tip.getBoundingClientRect();
    let left = x + 14, top = y + 14;
    if (left + r.width > window.innerWidth - 8) left = x - r.width - 14;
    if (top + r.height > window.innerHeight - 8) top = y - r.height - 14;
    tip.style.left = Math.max(8, left) + "px"; tip.style.top = Math.max(8, top) + "px";
  }
  document.addEventListener("mousemove", (ev) => {
    const el = ev.target.closest && ev.target.closest("[data-tip]");
    if (el) showTip(el, ev.clientX, ev.clientY); else tip.hidden = true;
  });
  document.addEventListener("focusin", (ev) => {
    const el = ev.target.closest && ev.target.closest("[data-tip]");
    if (el) { const r = el.getBoundingClientRect(); showTip(el, r.right, r.top); }
  });
  document.addEventListener("focusout", () => { tip.hidden = true; });
  window.addEventListener("scroll", () => { tip.hidden = true; }, { passive: true });

  // -------------------------------------------------------------------- boot
  async function boot() {
    applyTheme();
    const [index, config, demo, status] = await Promise.all([
      getJSON("data/index.json"), getJSON("data/config.json"), getJSON("data/demo.json"), getJSON("data/status.json")]);
    state.status = status;
    state.index = index || { days: [] };
    state.config = config || {};
    rebuildFollowKeys();
    const cats = state.config.categories;
    if (cats && Object.keys(cats).length) {
      CATS = Object.keys(cats);
      SECONDARY = CATS.filter((c) => cats[c].mode !== "all");
      CATS.forEach((c) => { CAT_EMOJI[c] = cats[c].emoji || CAT_EMOJI[c] || "📄"; });
    }
    const anchor = $("#nav-after-cats");
    CATS.forEach((cat, i) => {
      const li = document.createElement("li");
      if (i === 0) li.className = "gap";
      li.innerHTML = `<a href="#/${esc(cat)}" data-route="${esc(cat)}"><span class="em" aria-hidden="true">${esc(CAT_EMOJI[cat])}</span>${esc(cat)}<span class="count" data-count="${esc(cat)}"></span></a>`;
      anchor.parentNode.insertBefore(li, anchor);
    });
    if (demo && demo.message) { state.demo = true; const b = $("#demo-banner"); b.textContent = demo.message; b.hidden = false; }
    const gen = index?.generated_at ? new Date(index.generated_at) : null;
    $("#side-foot").innerHTML = state.status?.checked_at
      ? `Checked arXiv ${esc(checkedPhrase())}.<br>Checks every hour.`
      : gen ? `Updated ${esc(gen.toLocaleString(undefined, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }))}.`
        : "Waiting for the first update.";
    window.addEventListener("hashchange", () => render(false));
    render(false);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot); else boot();
})();
