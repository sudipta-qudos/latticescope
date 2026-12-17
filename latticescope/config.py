"""Configuration loading."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re

import yaml

from .textutil import compile_keyword, name_key


@dataclass
class Topic:
    id: str
    label: str
    scope: list[str]
    weight: float
    keywords: list[str]
    description: str
    needs_context: str | None = None
    needs_context_for: list[str] | None = None
    exclude: list[str] = field(default_factory=list)
    exclude_rescue: list[str] | str | None = None
    rank: bool = True
    require_title: bool = False
    patterns: list[tuple[str, re.Pattern, bool]] = field(default_factory=list)
    exclude_patterns: list[re.Pattern] = field(default_factory=list)

    def anchor_text(self) -> str:
        plain = [kw for kw, _, needs in self.patterns if not needs] or self.keywords
        kws = ", ".join(k.replace("*", "") for k in plain[:8])
        return f"{self.label}. {self.description.strip()} Keywords: {kws}."


@dataclass
class Config:
    raw: dict
    root: Path
    topics: list[Topic]
    categories: dict
    home_order: list[str]
    contexts: dict[str, list[str]]
    followed: list[dict]
    collaborations: list[str]
    self_keys: list[tuple[str, str]]
    collab_patterns: list = field(default_factory=list)   # [(label, [regex, ...])]

    @property
    def profile(self) -> dict:
        return self.raw.get("profile", {})

    @property
    def data_dir(self) -> Path:
        return self.root / "data"

    def get(self, *path, default=None):
        node = self.raw
        for p in path:
            if not isinstance(node, dict) or p not in node:
                return default
            node = node[p]
        return node

    def topics_for(self, category: str) -> list[Topic]:
        return [t for t in self.topics if category in t.scope]

    def rescue_words(self, topic: Topic) -> list[str]:
        r = topic.exclude_rescue
        if isinstance(r, str):
            return self.contexts.get(r, [])
        return r or []


def load_config(path: str | Path = "config.yaml") -> Config:
    path = Path(path).resolve()
    raw = yaml.safe_load(path.read_text())
    topics = []
    for tid, t in (raw.get("topics") or {}).items():
        topic = Topic(
            id=tid,
            label=t.get("label", tid),
            scope=list(t.get("scope") or list(raw["categories"].keys())),
            weight=float(t.get("weight", 1)),
            keywords=list(t.get("keywords") or []),
            description=t.get("description", ""),
            needs_context=t.get("needs_context"),
            needs_context_for=t.get("needs_context_for"),
            exclude=list(t.get("exclude") or []),
            exclude_rescue=t.get("exclude_rescue"),
            rank=bool(t.get("rank", True)),
            require_title=bool(t.get("require_title", False)),
        )
        ctx_set = {k.lower() for k in (topic.needs_context_for or [])}
        for kw in topic.keywords:
            needs = bool(topic.needs_context) and (
                not topic.needs_context_for or kw.lower() in ctx_set)
            topic.patterns.append((kw, compile_keyword(kw), needs))
        topic.exclude_patterns = [compile_keyword(k) for k in topic.exclude]
        topics.append(topic)

    followed = []
    for name in raw.get("followed_authors") or []:
        key = name_key(name)
        if key:
            followed.append({"name": name, "key": key})
    self_keys = [k for k in (name_key(n) for n in raw.get("profile", {}).get("self_names", [])) if k]

    return Config(
        raw=raw,
        root=path.parent,
        topics=topics,
        categories=raw["categories"],
        home_order=[c for c in (raw.get("home_order") or []) if c in raw["categories"]]
                   + [c for c in raw["categories"] if c not in (raw.get("home_order") or [])],
        contexts={k: [w.lower() for w in v] for k, v in (raw.get("contexts") or {}).items()},
        followed=followed,
        collaborations=list(raw.get("followed_collaborations") or []),
        self_keys=self_keys,
        collab_patterns=[(label, [compile_keyword(v) for v in (variants or [label])])
                         for label, variants in (raw.get("collaborations") or {}).items()],
    )
