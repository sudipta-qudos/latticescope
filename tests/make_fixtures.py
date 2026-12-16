"""Generate synthetic arXiv RSS feeds for testing and for the demo preview.

Every paper here is INVENTED (titles, abstracts and author names) to exercise
the ranking. Format follows the
arXiv RSS 2.0 specification (arxiv:announce_type, dc:creator, one <category>
per subject class).

Usage: python tests/make_fixtures.py OUT_DIR
Creates OUT_DIR/<YYYY-MM-DD>/hep-lat.xml for a run of weekdays plus
OUT_DIR/weekend/ with an empty feed.
"""
from __future__ import annotations

import datetime as dt
import random
import sys
from pathlib import Path
from xml.sax.saxutils import escape

NAMES = ["Aino Virtanen", "Tomás Ferreira", "Mei Tanaka", "Jonas Albrecht", "Priya Raman",
         "Ewa Kowalska", "Daniel Osei", "Hugo Laurent", "Sofia Marino", "Ravi Kulkarni",
         "Nadia Petrova", "Lukas Weber", "Ines Duarte", "Kenji Mori", "Amara Nwosu",
         "Felix Brandt", "Chen Wei", "Laila Haddad", "Oskar Lind", "Beatriz Souza",
         "Arjun Menon", "Clara Jensen", "Yusuf Demir", "Hana Novak", "Marco Rossi"]
FOLLOWED = ["Aino Virtanen", "Tomás Ferreira", "Mei Tanaka"]

# (title, abstract, weight) ------------------------------------------------
HEPLAT_RELEVANT = [
    ("Meson screening masses in (2+1)-flavor QCD with HISQ up to {T} GeV",
     "We compute spatial meson screening masses in (2+1)-flavor QCD using the highly improved "
     "staggered quark (HISQ) action on lattices with N_tau = 8, 12 and 16. Screening masses of "
     "scalar, pseudoscalar, vector and axial-vector channels are extracted from spatial correlation "
     "functions between 140 MeV and {T} GeV and compared with the free-theory limit."),
    ("Chiral-spin symmetry in spatial meson correlators above the pseudocritical temperature",
     "We test the emergence of chiral-spin SU(2)_CS symmetry in hot QCD using spatial meson "
     "correlators at temperatures between 1.1 T_pc and 3 T_pc. Multiplet patterns consistent with "
     "SU(2)_CS and SU(4) appear in an intermediate temperature window, which we discuss in terms of "
     "a stringy fluid regime above the chiral crossover."),
    ("Baryon screening masses and parity doubling near the chiral crossover",
     "Nucleon and Delta screening masses are computed with staggered quarks at finite temperature. "
     "We observe parity doubling of the nucleon screening masses above the pseudocritical "
     "temperature, signalling chiral symmetry restoration in the baryon sector."),
    ("U(1)_A breaking and the chiral condensate at the physical point",
     "We study the axial anomaly above the chiral crossover with (2+1)-flavor HISQ ensembles. The "
     "difference of pion and delta susceptibilities indicates that U(1)_A remains broken up to "
     "1.3 T_pc while the chiral condensate vanishes in the chiral limit."),
    ("Normalizing flows as control variates for noisy lattice observables",
     "We construct control variates from normalizing flows to reduce the variance of noisy "
     "expectation values in lattice field theory. Applied to the Polyakov loop correlator at "
     "finite temperature, the method improves the signal-to-noise ratio by a factor of four."),
    ("Learning the generating functional for variance reduction in hot QCD",
     "A learned generating functional is trained on Monte Carlo configurations to provide "
     "variance reduction for disconnected contributions to quark number susceptibilities. We "
     "compare naive and improved architectures and quantify the gain at each step."),
    ("Gauge-equivariant flows for SU(3) lattice gauge theory in four dimensions",
     "We present gauge-equivariant normalizing flow architectures for SU(3) lattice gauge theory "
     "and study their scaling towards the continuum. Effective sample size and autocorrelation "
     "times are compared with hybrid Monte Carlo."),
    ("Topological freezing and multilevel sampling at fine lattice spacings",
     "Critical slowing down and topological freezing limit simulations at fine lattice spacings. We "
     "combine multilevel sampling with open boundary conditions and measure the integrated "
     "autocorrelation time of the topological charge."),
    ("Fluctuations of conserved charges from lattice QCD at imaginary chemical potential",
     "We compute second- and fourth-order cumulants of baryon number, electric charge and "
     "strangeness at imaginary chemical potential and extrapolate to real values. Results "
     "constrain the location of the QCD critical point and the curvature of the crossover line."),
    ("The QCD equation of state at finite density from Taylor expansion",
     "We present the equation of state of (2+1)-flavor QCD at finite temperature and nonzero "
     "baryon chemical potential up to sixth order in the Taylor expansion, using HISQ ensembles, "
     "and compare with the hadron resonance gas model."),
    ("A Python interface to a GPU lattice QCD code via pybind11",
     "We describe Python bindings for a GPU-accelerated lattice QCD software package and validate "
     "pure gauge observables such as the plaquette and Polyakov loop to double precision."),
]
HEPLAT_OTHER = [
    ("Semileptonic B to D* form factors from lattice QCD at nonzero recoil",
     "We present a lattice calculation of the B to D* form factors at nonzero recoil with domain "
     "wall light quarks and relativistic heavy quarks, and determine |V_cb|."),
    ("Hadronic vacuum polarization contribution to the muon g-2 at the physical point",
     "We compute the leading-order hadronic vacuum polarization contribution to the anomalous "
     "magnetic moment of the muon with improved control over finite-volume effects."),
    ("Pion-kaon scattering lengths from the finite-volume formalism",
     "Using several volumes we determine the I=3/2 and I=1/2 pion-kaon scattering lengths and "
     "phase shifts, and compare with chiral perturbation theory."),
    ("Gradient flow scale setting in pure SU(3) Yang-Mills theory",
     "We determine the gradient flow scales t_0 and w_0 in pure SU(3) gauge theory with "
     "sub-percent precision and study discretization effects of different flow actions."),
    ("Quantum simulation of a Z2 gauge theory with trapped ions",
     "We propose a trapped-ion implementation of a one-dimensional Z2 lattice gauge theory coupled "
     "to matter and study string breaking dynamics."),
    ("Glueball spectrum of SU(N) gauge theories at large N",
     "We compute the low-lying glueball spectrum in SU(N) gauge theories for N up to 8 and "
     "extrapolate to the large-N limit."),
    ("Nucleon axial charge with physical quark masses",
     "We present a calculation of the nucleon isovector axial charge with clover fermions at the "
     "physical pion mass and control excited-state contamination."),
    ("Non-perturbative renormalization of four-quark operators in the RI-SMOM scheme",
     "Renormalization constants of Delta S=2 four-quark operators are determined "
     "non-perturbatively and converted to the MS-bar scheme."),
    ("Kaon light-cone distribution amplitudes from large-momentum effective theory",
     "We compute the kaon light-cone distribution amplitude using large-momentum effective theory "
     "with boosted kaons and hybrid renormalization."),
    ("Tensor network study of the Schwinger model with a topological term",
     "Using matrix product states we study the massive Schwinger model at nonzero theta angle "
     "and locate the critical point of the first-order line."),
    ("Charmonium spectral functions from the Backus-Gilbert method",
     "We reconstruct charmonium spectral functions from Euclidean correlators and discuss "
     "systematic uncertainties of the Backus-Gilbert method."),
]
STATML_RELEVANT = [
    ("Normalizing flows for amortized Bayesian inference with misspecified simulators",
     "We study normalizing flows as amortized posteriors and propose a robust training objective "
     "for misspecified simulators."),
    ("Control variates for Markov chain Monte Carlo via Stein operators",
     "We construct control variates from Stein operators and show variance reduction for MCMC "
     "estimators of expectation values in high dimension."),
    ("Sequential Monte Carlo samplers with learned proposals",
     "Learned proposals inside sequential Monte Carlo samplers are trained by minimizing the "
     "variance of the incremental importance weights."),
    ("Boltzmann generators for scalar lattice field theory",
     "We train Boltzmann generators on two-dimensional phi^4 lattice field theory and analyse the "
     "effective sample size near criticality."),
    ("Score-based diffusion models for sampling lattice field configurations",
     "We adapt score-based diffusion models to sample lattice field theory configurations and "
     "correct the bias with importance sampling."),
    ("Non-reversible proposals that reduce mixing time in Markov chain Monte Carlo",
     "We construct non-reversible proposals for MCMC and prove bounds on the mixing time and the "
     "integrated autocorrelation time."),
]
NUCLTH_RELEVANT = [
    ("Net-proton cumulants and the QCD critical point from the beam energy scan",
     "We analyse net-proton number cumulants measured in heavy-ion collisions and compare with "
     "predictions near a QCD critical point including non-critical baselines."),
    ("Chiral symmetry restoration in the quark-meson model with the functional renormalization group",
     "The chiral phase transition at finite temperature and density is studied in the quark-meson "
     "model using the functional renormalization group, including the critical end point."),
    ("Hard thermal loop perturbation theory for the quark-gluon plasma equation of state",
     "We compute the QCD equation of state at high temperature in hard thermal loop perturbation "
     "theory at three loops and compare with lattice data."),
    ("Hadron resonance gas with repulsive interactions confronts lattice susceptibilities",
     "An excluded-volume hadron resonance gas is compared with lattice QCD susceptibilities of "
     "conserved charges at temperatures below the crossover."),
    ("Viscous hydrodynamics of the quark-gluon plasma with a lattice-based equation of state",
     "We study anisotropic flow in heavy-ion collisions using viscous hydrodynamics with a lattice "
     "QCD equation of state at finite temperature."),
    ("O(4) scaling and the chiral critical point in a Polyakov-loop extended NJL model",
     "We determine critical exponents and scaling functions near the chiral transition in a PNJL "
     "model and test O(4) universality."),
    ("Parity doubling of nucleons at finite temperature in a chiral model",
     "Nucleon parity partners become degenerate at high temperature in a parity-doublet model, "
     "consistent with lattice results on baryon screening masses."),
]

RSS_HEAD = """<?xml version='1.0' encoding='UTF-8'?>
<rss xmlns:arxiv="http://arxiv.org/schemas/atom" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:atom="http://www.w3.org/2005/Atom" xmlns:content="http://purl.org/rss/1.0/modules/content/" version="2.0">
  <channel>
    <title>{cat} updates on arXiv.org</title>
    <link>http://rss.arxiv.org/rss/{cat}</link>
    <description>{cat} updates on the arXiv.org e-print archive.</description>
    <atom:link href="http://rss.arxiv.org/rss/{cat}" rel="self" type="application/rss+xml"/>
    <docs>http://www.rssboard.org/rss-specification</docs>
    <language>en-us</language>
    <lastBuildDate>{build}</lastBuildDate>
    <managingEditor>rss-help@arxiv.org</managingEditor>
    <pubDate>{pub}</pubDate>
    <skipDays>
      <day>Saturday</day>
      <day>Sunday</day>
    </skipDays>
"""
ITEM = """    <item>
      <title>{title}</title>
      <link>https://arxiv.org/abs/{id}</link>
      <description>arXiv:{id}{v} Announce Type: {ann}
Abstract: {abstract}</description>
      <guid isPermaLink="false">oai:arXiv.org:{id}{v}</guid>
{cats}      <pubDate>{pub}</pubDate>
      <arxiv:announce_type>{ann}</arxiv:announce_type>
      <dc:rights>http://creativecommons.org/licenses/by/4.0/</dc:rights>
      <dc:creator>{authors}</dc:creator>
    </item>
"""


VARIANTS = ["", "", ": a first look", " revisited", " on finer lattices", " with improved statistics",
            ": systematic study", " in the continuum limit", ": a progress report"]


def vary(r, title):
    return title + r.choice(VARIANTS)


class Gen:
    def __init__(self, seed=7):
        self.rng = random.Random(seed)
        self.counter = 0
        self.history = []          # (id, title, abstract, cats, authors) for replacements

    def new_id(self, date):
        self.counter += 1
        # "0000.xxxxx" is not a valid arXiv number, so sample papers can never
        # be mistaken for (or link to) real ones
        return f"0000.{10000 + self.counter:05d}"

    def authors(self, followed_p=0.12):
        k = self.rng.randint(1, 6)
        a = self.rng.sample(NAMES[3:], k)
        if self.rng.random() < followed_p:
            a[self.rng.randrange(len(a))] = self.rng.choice(FOLLOWED)
        return a


def item_xml(pid, v, title, abstract, cats, ann, authors, pub):
    cat_xml = "".join(f"      <category>{c}</category>\n" for c in cats)
    return ITEM.format(id=pid, v=v, title=escape(title), abstract=escape(abstract), ann=ann,
                       cats=cat_xml, pub=pub, authors=escape(", ".join(authors)))


def make_day(g: Gen, date: dt.date, out: Path):
    pub = date.strftime("%a, %d %b %Y 00:00:00 -0500")
    build = date.strftime("%a, %d %b %Y 05:00:00 +0000")
    items = []
    r = g.rng
    T = r.choice(["1", "1.5", "2", "3"])

    def add(title, abstract, cats, ann="new", v="v1", pid=None, authors=None):
        pid = pid or g.new_id(date)
        authors = authors or g.authors()
        items.append(item_xml(pid, v, title, abstract, cats, ann, authors, pub))
        g.history.append((pid, title, abstract, cats, authors))

    # new hep-lat submissions: a few close to the research profile, more ordinary
    for t, a in r.sample(HEPLAT_RELEVANT, r.randint(2, 4)):
        add(vary(r, t.format(T=T)), a.format(T=T), ["hep-lat"] + list(r.choice([(), (), ("hep-ph",), ("nucl-th",)])))
    for t, a in r.sample(HEPLAT_OTHER, r.randint(6, 9)):
        add(t, a, ["hep-lat"] + list(r.choice([(), ("hep-ph",)])))
    # cross-lists into hep-lat (primary category elsewhere)
    for t, a in r.sample(STATML_RELEVANT, 1):
        add(vary(r, t), a, ["stat.ML", "hep-lat"], ann="cross")
    for t, a in r.sample(NUCLTH_RELEVANT, r.randint(1, 2)):
        add(vary(r, t), a, ["nucl-th", "hep-lat"], ann="cross")
    for t, a in r.sample(HEPLAT_OTHER, 1):
        add(t.replace("lattice", "effective-theory"), a, ["hep-ph", "hep-lat"], ann="cross")
    # revised versions of earlier papers
    old = g.history[:-20] or g.history
    for pid, title, abstract, cats, authors in r.sample(old, min(len(old), 4)):
        ann = "replace" if cats[0] == "hep-lat" else "replace-cross"
        items.append(item_xml(pid, "v2", title, abstract, cats, ann, authors, pub))

    out.mkdir(parents=True, exist_ok=True)
    (out / "hep-lat.xml").write_text(RSS_HEAD.format(cat="hep-lat", pub=pub, build=build)
                                     + "".join(items) + "  </channel>\n</rss>\n")


def main(out_dir: str, end: str = "2026-12-16", n_days: int = 17):
    out = Path(out_dir)
    g = Gen()
    d = dt.date.fromisoformat(end)
    dates = []
    while len(dates) < n_days:
        if d.weekday() < 5:
            dates.append(d)
        d -= dt.timedelta(days=1)
    for day in reversed(dates):
        make_day(g, day, out / day.isoformat())
    wk = out / "weekend"
    wk.mkdir(parents=True, exist_ok=True)
    (wk / "hep-lat.xml").write_text(RSS_HEAD.format(cat="hep-lat", pub="Sat, 19 Dec 2026 00:00:00 -0500",
                                                    build="Sat, 19 Dec 2026 05:00:00 +0000")
                                    + "  </channel>\n</rss>\n")
    print(f"{len(dates)} days written to {out}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "tests/fixtures/feeds")
