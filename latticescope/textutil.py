"""Text normalisation and keyword matching helpers."""
from __future__ import annotations

import re
import unicodedata

_LATEX_CMDS = re.compile(r"\\(?:mathrm|rm|text|textrm|mathcal|mathbf|bf|it|emph|textit)\b")
_LATEX_OTHER = re.compile(r"\\([a-zA-Z]+)")
_WS = re.compile(r"\s+")


def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def normalize(text: str) -> str:
    """Lower-case, de-LaTeX and de-accent text for keyword matching."""
    if not text:
        return ""
    s = strip_accents(text)
    s = _LATEX_CMDS.sub("", s)
    s = _LATEX_OTHER.sub(r"\1", s)          # \chi -> chi, \mu -> mu
    s = s.replace("$", " ").replace("{", "").replace("}", "")
    s = re.sub(r"([_^])\s+", r"\1", s)        # "_ CS" -> "_CS"
    s = s.replace("\u2013", "-").replace("\u2014", "-").replace("\u2010", "-")
    s = _WS.sub(" ", s).strip().lower()
    return s


def clean_display(text: str) -> str:
    """Collapse whitespace for display, keep LaTeX (the frontend renders it lightly)."""
    return _WS.sub(" ", text or "").strip()


def compile_keyword(kw: str) -> re.Pattern:
    """Compile a config keyword.

    "word"  -> the word/phrase, optional plural -s/-es
    "word*" -> prefix match; '*' may also appear mid-phrase
    """
    kw = kw.strip().lower()
    wildcard_end = kw.endswith("*")
    parts = [re.escape(p) for p in kw.split("*")]
    body = r"[\w\-]*".join(parts)
    if not wildcard_end and kw[-1:].isalnum():
        body += r"(?:s|es)?"
    prefix = r"(?<![a-z0-9])" if kw[:1].isalnum() else ""
    suffix = r"(?![a-z0-9])" if (wildcard_end or kw[-1:].isalnum()) else ""
    return re.compile(prefix + body + suffix)


def contains_any(text: str, words) -> bool:
    for w in words or ():
        w = w.lower()
        if w.strip() and (" " in w or not w.isalnum()):
            if w in text:
                return True
        elif re.search(r"(?<![a-z0-9])" + re.escape(w), text):
            return True
    return False


# ----- author names --------------------------------------------------------

def name_key(name: str) -> tuple[str, str] | None:
    """('glozman', 'l') from 'Leonid Ya. Glozman' / 'L. Ya. Glozman' / 'Glozman, L.'."""
    if not name:
        return None
    s = strip_accents(name)
    s = re.sub(r"\(.*?\)", " ", s).strip()
    if "," in s:                      # "Surname, Given"
        last, first = [p.strip() for p in s.split(",", 1)]
    else:
        toks = s.replace(".", ". ").split()
        if not toks:
            return None
        last, first = toks[-1], (toks[0] if len(toks) > 1 else "")
    last = re.sub(r"[^a-z\-']", "", last.lower())
    first = re.sub(r"[^a-z]", "", first.lower())
    if not last:
        return None
    return last, first[:1]


def split_authors(creator: str) -> list[str]:
    if not creator:
        return []
    s = re.sub(r"\s+", " ", creator)
    s = re.sub(r"\([^)]*\)", "", s)                 # drop affiliations
    s = re.sub(r",?\s+and\s+", ", ", s)
    return [a.strip() for a in s.split(",") if a.strip()]
