"""The memory sections a decision's prompt may hold (`decisions.decide` with
`memory` on).

Only the files named in `DecisionSettings.memory_files` are read, each a
path under `Paths.memory_dir`; no other file in the memory dir is opened. The
reason is who reads the prompt: every deciding model, including ones outside
Anthropic reached through pi, and the memory dir also holds personal files.

Each file is split into sections at its `## ` headings (the text before the
first heading is a section with an empty heading). A section's score is the
number of distinct words it shares with the question, plus the number the
question shares with the file's `intent_domains` and `keywords` in the
memory catalog (`<catalogs_dir>/memory.json`) when the file has an entry. A
word is a run of three or more letters, digits, `_` or `-`, lowercased, not
in `STOPWORDS`. The best `k` sections scoring at least `min_score` are kept,
at most `max_chars` characters together. No model is called. The idea is the
one multiplai-context's `token_overlap` memory router uses; that router lives
in a plugin, which core cannot import.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

MEMORY_CATALOG = "memory.json"
DEFAULT_K = 3
DEFAULT_MIN_SCORE = 2
DEFAULT_MAX_CHARS = 6000

STOPWORDS = frozenset(
    [
        "the",
        "and",
        "for",
        "are",
        "but",
        "not",
        "you",
        "all",
        "any",
        "can",
        "had",
        "has",
        "her",
        "was",
        "one",
        "our",
        "out",
        "his",
        "how",
        "its",
        "may",
        "new",
        "now",
        "old",
        "see",
        "two",
        "way",
        "who",
        "did",
        "get",
        "let",
        "put",
        "say",
        "she",
        "too",
        "use",
        "what",
        "when",
        "with",
        "this",
        "that",
        "from",
        "they",
        "will",
        "would",
        "there",
        "their",
        "them",
        "then",
        "than",
        "been",
        "have",
        "into",
        "more",
        "most",
        "must",
        "only",
        "other",
        "over",
        "same",
        "some",
        "such",
        "very",
        "which",
        "while",
        "your",
        "about",
        "after",
        "also",
        "because",
        "before",
        "being",
        "both",
        "does",
        "each",
        "even",
        "just",
        "like",
        "make",
        "many",
        "much",
        "should",
        "still",
        "under",
        "until",
        "upon",
        "where",
        "whether",
        "why",
        "yes",
    ]
)
_WORD = re.compile(r"[a-z0-9][a-z0-9_-]{2,}")


def words(text: str) -> set[str]:
    """The distinct words of *text*, lowercased, stopwords left out."""
    return {w for w in _WORD.findall(str(text).lower()) if w not in STOPWORDS}


@dataclass(frozen=True)
class MemorySection:
    """One section picked for a prompt."""

    file: str
    heading: str
    text: str
    score: int
    sha256: str


def sections(text: str) -> list[tuple[str, str]]:
    """*text* split at its `## ` headings: (heading, body) pairs."""
    out: list[tuple[str, list[str]]] = [("", [])]
    for line in text.splitlines():
        if line.startswith("## "):
            out.append((line[3:].strip(), []))
        else:
            out[-1][1].append(line)
    return [(h, "\n".join(b).strip()) for h, b in out if "\n".join(b).strip()]


def _catalog_words(catalog: Path | None) -> dict[str, set[str]]:
    if catalog is None or not catalog.is_file():
        return {}
    try:
        data = json.loads(catalog.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        log.warning("cannot read the memory catalog %s: %s", catalog, e)
        return {}
    entries = data.get("entries", []) if isinstance(data, dict) else []
    out: dict[str, set[str]] = {}
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict) or not isinstance(entry.get("source"), str):
            continue
        terms = [
            *(entry.get("intent_domains") or []),
            *(entry.get("keywords") or []),
        ]
        out[entry["source"]] = words(" ".join(str(t) for t in terms))
    return out


def _allowed(memory_dir: Path, name: str) -> Path | None:
    """*name* under *memory_dir*, when it is a `.md` file inside it."""
    root = memory_dir.resolve()
    path = (root / name).resolve()
    if path.suffix != ".md" or not path.is_relative_to(root) or not path.is_file():
        log.warning("memory file %r is not a .md file under %s; skipped", name, root)
        return None
    return path


def memory_sections(
    question_text: str,
    files: Iterable[str],
    *,
    memory_dir: Path | None = None,
    catalog: Path | None = None,
    k: int = DEFAULT_K,
    min_score: int = DEFAULT_MIN_SCORE,
    max_chars: int = DEFAULT_MAX_CHARS,
) -> list[MemorySection]:
    """The sections of *files* that best match *question_text*, by the rule
    in the module docstring. *memory_dir* and *catalog* default to
    multiplai's (`Paths.memory_dir`, `<catalogs_dir>/memory.json`)."""
    names = [str(f).strip() for f in files if str(f).strip()]
    if not names:
        return []
    if memory_dir is None or catalog is None:
        from .paths import get_paths

        paths = get_paths()
        memory_dir = Path(paths.memory_dir) if memory_dir is None else memory_dir
        catalog = (
            Path(paths.catalogs_dir) / MEMORY_CATALOG if catalog is None else catalog
        )
    wanted = words(question_text)
    extra = _catalog_words(catalog)
    scored: list[tuple[int, int, MemorySection]] = []
    for name in names:
        path = _allowed(Path(memory_dir), name)
        if path is None:
            continue
        bonus = len(wanted & extra.get(path.name, set()))
        text = path.read_text(encoding="utf-8", errors="replace")
        for i, (heading, body) in enumerate(sections(text)):
            score = len(wanted & words(heading + " " + body)) + bonus
            if score < min_score:
                continue
            digest = hashlib.sha256(body.encode()).hexdigest()
            scored.append(
                (score, -i, MemorySection(name, heading, body, score, digest))
            )
    scored.sort(key=lambda s: (s[0], s[1]), reverse=True)
    picked: list[MemorySection] = []
    used = 0
    for _, _, sec in scored:
        if len(picked) == k:
            break
        room = max_chars - used
        if room <= 0:
            break
        if len(sec.text) > room:
            if picked:
                continue
            sec = MemorySection(
                sec.file,
                sec.heading,
                sec.text[:room] + "\n[cut at the size limit]",
                sec.score,
                sec.sha256,
            )
        picked.append(sec)
        used += len(sec.text)
    return picked
