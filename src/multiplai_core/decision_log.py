"""The global decision log: every decision, from every tool and change, in
`<data_dir>/decisions/<YYYY-MM>.jsonl`, and the lookup of similar past
decisions (`decisions.decide` with `past` on).

One JSON object per line, appended under an exclusive `flock` and fsynced.

- `"type": "decision"` (`append_decision`, which `decisions.write_decision`
  calls): `id` (`<repo>/<branch>#D<n>`, the same D<n> as the change's
  decisions.md), `time`, `tool`, `repo`, `branch`, `change`, `stop`, `kind`,
  `question`, `options`, `recommended`, `recommended_by`, `recommended_why`,
  `answers`, `groups`, `match`, `outcome`, `taken`, `answer` (the taken
  answer's text), `decided_by` (`quorum`, `recommendation` or `person`),
  `memory`, `past`, `question_digest`, `commit`, `undo`.
- `"type": "correction"` (`append_correction`): `of` (a decision id), `time`,
  `by` (`person`), `how` (`undo`, `answer` or `accept`), `answer`, `why`. A
  tool writes one where it reads what a person did after a decision.

A line already in the file (a decision with the same id, or a correction
with the same `of`, `how` and `answer`) is not written again, so a resumed
run writes each line once. When a month's file is first written, files older
than `keep_days` are deleted. The log lives under the data dir, which holds a
`.gitignore` of `*`, so git ignores it. Nothing here sends it anywhere, but
with `past` on, matching decisions are shown to every deciding model. `similar` reads at most the newest `MAX_FILES` files and
`MAX_LINES` lines.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .decision_memory import words
from .decisions import Asked, Question, _fold, taken_answer
from .runs import folder_name

LOG_DIR = "decisions"
MAX_FILES = 12
MAX_LINES = 20000
DEFAULT_K = 3
DEFAULT_MIN_SCORE = 3
_FILE_RE = re.compile(r"^(?P<y>[0-9]{4})-(?P<m>[0-9]{2})\.jsonl$")
CORRECTIONS = ("undo", "answer", "accept")
_DECIDED_BY = {"taken": "quorum", "disagreed": "recommendation", "stop": "person"}


def log_root() -> Path:
    """`<data_dir>/decisions`; the data dir's `*` `.gitignore` is made sure of."""
    from . import runs
    from .paths import _ensure_data_gitignore

    data_dir = runs._data_dir()
    _ensure_data_gitignore(data_dir)
    return data_dir / LOG_DIR


def decision_id(repo: str, branch: str, n: int) -> str:
    """`<repo>/<branch>#D<n>`, each part cleaned as the change folder's is."""
    return (
        f"{folder_name(repo or 'unknown')}/{folder_name(branch or 'unknown')}#D{int(n)}"
    )


def _stamp(now: datetime | None) -> datetime:
    return (now or datetime.now(UTC)).astimezone(UTC)


def _month_file(root: Path, now: datetime) -> Path:
    return root / f"{now:%Y-%m}.jsonl"


def prune(root: Path, keep_days: int, now: datetime | None = None) -> list[Path]:
    """Delete the month files whose month ended more than *keep_days* ago."""
    now = _stamp(now)
    gone: list[Path] = []
    for path in sorted(root.glob("*.jsonl")):
        m = _FILE_RE.match(path.name)
        if not m:
            continue
        y, mo = int(m["y"]), int(m["m"])
        end = datetime(y + (mo == 12), mo % 12 + 1, 1, tzinfo=UTC)
        if now - end > timedelta(days=keep_days):
            try:
                path.unlink()
                gone.append(path)
            except OSError:
                pass
    return gone


def _same(a: Mapping, b: Mapping) -> bool:
    if a.get("type") != b.get("type"):
        return False
    if a.get("type") == "decision":
        return a.get("id") == b.get("id")
    return all(a.get(k) == b.get(k) for k in ("of", "how", "answer"))


def _holds(path: Path, record: Mapping) -> bool:
    """Whether the month file *path* already has *record*'s line."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return False
    for old in text.splitlines():
        try:
            if _same(json.loads(old), record):
                return True
        except ValueError:
            continue
    return False


def _append(
    record: dict, *, keep_days: int, now: datetime | None, root: Path | None
) -> bool:
    now = _stamp(now)
    root = log_root() if root is None else Path(root)
    root.mkdir(parents=True, exist_ok=True)
    path = _month_file(root, now)
    new = not path.exists()
    line = json.dumps(record, ensure_ascii=False, sort_keys=True)
    # A run resumed after the month changed: its line may be in an earlier
    # month's file.
    for other in sorted(root.glob("*.jsonl")):
        if other != path and _FILE_RE.match(other.name) and _holds(other, record):
            return False
    with path.open("a+", encoding="utf-8") as f:
        fcntl.flock(f.fileno(), fcntl.LOCK_EX)
        try:
            f.seek(0)
            for old in f.read().splitlines():
                try:
                    if _same(json.loads(old), record):
                        return False
                except ValueError:
                    continue
            f.write(line + "\n")
            f.flush()
            os.fsync(f.fileno())
        finally:
            fcntl.flock(f.fileno(), fcntl.LOCK_UN)
    if new:
        prune(root, keep_days, now)
    return True


def decision_record(asked: Asked, *, tool: str, now: datetime | None = None) -> dict:
    """The log line for *asked*."""
    d = asked.decision
    match = (
        {"model": d.match_model, "usd": d.match_usd, "why": d.match_why}
        if d.match_model
        else None
    )
    return {
        "type": "decision",
        "id": decision_id(d.repo, d.branch, asked.n),
        "time": _stamp(now).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "tool": tool,
        "repo": d.repo,
        "branch": d.branch,
        "change": d.change,
        "stop": d.stop,
        "kind": d.kind,
        "question": d.question,
        "options": [
            {"id": o.id, "text": o.text, "expensive": list(o.expensive)}
            for o in d.options
        ],
        "recommended": d.recommended,
        "recommended_by": d.recommended_by,
        "recommended_why": d.recommended_why,
        "answers": [
            {
                "model": a.model,
                "option": a.option,
                "text": a.text,
                "why": a.why,
                "usd": a.cost_usd,
                "tokens": a.tokens,
                "error": a.error,
            }
            for a in d.answers
        ],
        "groups": [list(g) for g in d.groups],
        "match": match,
        "outcome": d.outcome,
        "taken": d.taken,
        "answer": taken_answer(d),
        "decided_by": _DECIDED_BY[d.outcome],
        "memory": [asdict(m) for m in d.memory],
        "past": [p.id for p in d.past],
        "question_digest": d.digest,
        "commit": d.commit,
        "undo": d.undo,
    }


def append_decision(
    asked: Asked,
    *,
    tool: str,
    keep_days: int,
    now: datetime | None = None,
    root: Path | None = None,
) -> bool:
    """Append *asked*'s line; False when the log already has this id."""
    return _append(
        decision_record(asked, tool=tool, now=now),
        keep_days=keep_days,
        now=now,
        root=root,
    )


def append_correction(
    of: str,
    *,
    how: str,
    answer: str,
    why: str = "",
    keep_days: int,
    now: datetime | None = None,
    root: Path | None = None,
) -> bool:
    """Append a person's correction of decision *of*: *how* is `undo` (the
    decision was undone), `answer` (a person answered where it stopped or
    replaced its answer) or `accept` (a person accepted a finding). False
    when the same correction is already there."""
    if how not in CORRECTIONS:
        raise ValueError(f"how {how!r} is not one of {CORRECTIONS}")
    record = {
        "type": "correction",
        "of": of,
        "time": _stamp(now).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "by": "person",
        "how": how,
        "answer": answer,
        "why": why,
    }
    return _append(record, keep_days=keep_days, now=now, root=root)


def read_records(
    root: Path | None = None, *, max_files: int = MAX_FILES, max_lines: int = MAX_LINES
) -> list[dict]:
    """The log's lines, newest file first, at most *max_files* files and
    *max_lines* lines; a line that is not a JSON object is skipped."""
    root = log_root() if root is None else Path(root)
    if not root.is_dir():
        return []
    files = sorted(
        (p for p in root.glob("*.jsonl") if _FILE_RE.match(p.name)), reverse=True
    )
    out: list[dict] = []
    for path in files[:max_files]:
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in reversed(lines):
            if len(out) >= max_lines:
                return out
            try:
                data = json.loads(line)
            except ValueError:
                continue
            if isinstance(data, dict):
                out.append(data)
    return out


@dataclass(frozen=True)
class PastDecision:
    """An earlier decision shown to the deciding models."""

    id: str
    question: str
    answer: str
    decided_by: str
    why: str
    score: int


def _why(rec: Mapping) -> str:
    taken = rec.get("taken")
    for a in rec.get("answers") or []:
        if not isinstance(a, Mapping) or a.get("error"):
            continue
        if rec.get("kind") == "closed" and a.get("option") == taken:
            return str(a.get("why", ""))
        if rec.get("kind") == "open" and a.get("text") == rec.get("answer"):
            return str(a.get("why", ""))
    return str(rec.get("recommended_why", ""))


def similar(
    question: Question,
    *,
    scope: str = "repo",
    root: Path | None = None,
    k: int = DEFAULT_K,
    min_score: int = DEFAULT_MIN_SCORE,
    records: Iterable[Mapping] | None = None,
) -> list[PastDecision]:
    """Up to *k* earlier decisions most like *question*.

    Candidates: decision lines with a final answer (the latest correction's,
    else the taken answer), from the same repository when *scope* is `repo`.
    A model-made decision of the same change and the same question (same
    digest) is left out: its answer is this question's earlier
    recommendation. So is a model-made decision of the same change whose
    answer is this question's recommendation (case and spaces aside): an
    earlier stop's answer that became this recommendation. Score: the distinct words the two questions share, +2
    for the same stop, doubled when a person decided or corrected it; kept
    at *min_score* or more, best first, newest first among equals."""
    rows = list(read_records(root) if records is None else records)
    corrections: dict[str, Mapping] = {}
    for rec in rows:  # newest first: keep the first seen per decision
        if rec.get("type") == "correction" and isinstance(rec.get("of"), str):
            corrections.setdefault(rec["of"], rec)
    wanted = words(question.text)
    repo = folder_name(question.repo or "unknown")
    # The recommendation as an answer would read: its text, or for a closed
    # question its option's text.
    recommended = {
        _fold(t)
        for t in (
            question.recommended,
            *(o.text for o in question.options if o.id == question.recommended),
        )
        if t
    }
    found: list[tuple[int, int, PastDecision]] = []
    for i, rec in enumerate(rows):
        if rec.get("type") != "decision" or not isinstance(rec.get("id"), str):
            continue
        if scope == "repo" and folder_name(str(rec.get("repo") or "unknown")) != repo:
            continue
        fix = corrections.get(rec["id"])
        person = fix is not None or rec.get("decided_by") == "person"
        answer = str(fix.get("answer", "")) if fix else str(rec.get("answer") or "")
        if not answer.strip():
            continue
        same_change = (
            rec.get("repo") == question.repo and rec.get("branch") == question.branch
        )
        if same_change and fix is None:
            if rec.get("question_digest") == question.digest:
                continue
            if _fold(answer) in recommended:
                continue
        score = len(wanted & words(str(rec.get("question", ""))))
        score += 2 if rec.get("stop") == question.stop else 0
        score *= 2 if person else 1
        if score < min_score:
            continue
        why = str(fix.get("why", "")) if fix else _why(rec)
        found.append(
            (
                score,
                -i,
                PastDecision(
                    id=rec["id"],
                    question=str(rec.get("question", "")),
                    answer=answer,
                    decided_by="person" if fix else str(rec.get("decided_by", "")),
                    why=why,
                    score=score,
                ),
            )
        )
    found.sort(key=lambda f: (f[0], f[1]), reverse=True)
    return [p for _, _, p in found[:k]]
