"""Deciding a pipeline stop with two models, and the decisions.md record of it.

A pipeline that would stop and wait for a person (pm-spec's questions, buildme's
split proposal, ...) can instead ask two models which option is right, take it,
and write down what it did. This module holds the parts both pipelines share.
It makes no model call: each pipeline asks the models through its own SDK
wrapper, so the spend lands in its own ledger, and hands the answers here.

- `render_prompt` and `ANSWER_SCHEMA`: what each model is asked, and the JSON
  it answers with. `parse_answer` turns that JSON into a `ModelAnswer`; a
  failed or malformed answer is kept, with `error` set.
- `verdict`: the rule that takes an option or stops for a person.
- `render_entry`, `parse_entries`, `next_id`, `append_entry`: one entry per
  decision in `decisions.md`, which `decisions_path` places in the change's
  folder under the data dir, shared by pm-spec and buildme.

The rule (`verdict`). Whether an option is expensive to undo is decided by
code only: the caller lists the reasons in `Option.expensive`, and an option
whose `action` is in `LEAVES_REPO` is always expensive. Whether getting the
decision wrong is critical is decided by the models: it is critical when
either model says so. An option is blocking when the decision is critical and
the option is expensive.

- Both models pick the same option: take it, unless it is blocking; then stop.
- They pick different options: take the stop's recommended option (outcome
  `disagreed`) when neither chosen option and not the recommended one is
  blocking; else stop.
- A failed or malformed answer, or one naming no listed option, stops.

At a stop where every option is already expensive by code (pm-spec's
questions), the critical flag alone decides.

An entry in decisions.md is a header line, then indented lines:

    - 2026-12-10T09:30:00Z | decide_<stop> | D<n> | taken: <option id or none> | why: <text> | undo: <command>
      - question: <text>
      - option <id>: <text>
        - action: <action>
        - expensive: <reason>
      - recommended: <id>
      - answer <model>: <option id or none> | critical: yes | usd: 0.12 | tokens: 3400 | why: <text>
      - outcome: taken
      - commit: <sha>

The header matches the decision-line pattern buildme's epic authority reads
(`^- (\\S+) \\| (?P<rest>(?P<action>[a-z_]+) \\| .*)$`), and no indented line
does, so buildme's reader sees one line per decision. A `|` or `\\` inside a
text is written with a `\\` before it; each text is kept on one line, with runs
of whitespace written as one space.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, NamedTuple

from .env import parse_model_spec
from .runs import change_folder

DECISIONS_FILE = "decisions.md"
DEFAULT_MODELS = ("opus", "fable")
LEAVES_REPO = ("merge", "force_push", "delete_branch", "release")
OUTCOMES = ("taken", "disagreed", "stop")

# buildme's decision-line pattern (epic/authority.py `_LINE`), kept identical.
HEADER_RE = re.compile(r"^- (\S+) \| (?P<rest>(?P<action>[a-z_]+) \| .*)$")
_STOP_RE = re.compile(r"^[a-z_]+$")
_ID_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
_ACTION_PREFIX = "decide_"


@dataclass(frozen=True)
class Option:
    """One choice at a stop. *expensive* lists, from code, why it is costly to undo."""

    id: str
    text: str
    expensive: Sequence[str] = ()
    action: str = ""

    def __post_init__(self) -> None:
        if not _ID_RE.match(self.id or ""):
            raise ValueError(f"option id {self.id!r} must match {_ID_RE.pattern}")
        object.__setattr__(self, "expensive", tuple(self.expensive))


@dataclass(frozen=True)
class ModelAnswer:
    """One model's answer. *error* is set when the call failed or its answer
    could not be read; such an answer always stops the decision."""

    model: str
    option: str | None
    critical: bool
    why: str
    cost_usd: float = 0.0
    tokens: int = 0
    error: str | None = None


@dataclass(frozen=True)
class Decision:
    """A decided stop: what was asked, both answers, and what was done."""

    stop: str
    question: str
    options: Sequence[Option]
    recommended: str
    answers: Sequence[ModelAnswer]
    taken: str | None
    outcome: str
    why: str = ""
    commit: str = ""
    undo: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "options", tuple(self.options))
        object.__setattr__(self, "answers", tuple(self.answers))
        if self.outcome not in OUTCOMES:
            raise ValueError(f"outcome {self.outcome!r} is not one of {OUTCOMES}")


class Verdict(NamedTuple):
    """`outcome` is one of `OUTCOMES`; `taken` is None when it is `stop`;
    `reason` says why, in one sentence."""

    outcome: str
    taken: str | None
    reason: str


@dataclass(frozen=True)
class Entry:
    """One parsed decisions.md entry: its number, its UTC time, the decision."""

    n: int
    at: str
    decision: Decision


# --- the question ------------------------------------------------------------

PROMPT = """\
A pipeline has stopped at `{stop}` and needs one decision before it goes on.

Question: {question}

Options:
{options}

The files for this stop:
{files}

Read those files, and any other file in the repository you need, with Read,
Glob and Grep. Then pick the option that is correct on the merits: the one a
careful engineer who owns this code would choose, even when another option
is cheaper or faster. Pick on the merits,
never the one that is easier to undo or keeps the run moving.

Then say whether getting this decision wrong is critical. It is critical when
the wrong choice would lose or corrupt data, open a security hole, change a
public interface, schema or stored format that other code or people rely on,
or send later work in a direction that has to be redone across several parts
of the change. It is not critical when the wrong choice is local and a
reviewer or a later step would catch and fix it cheaply.

Answer with JSON only:
{{"option": "<one option id from the list>", "critical": true or false, "why": "<one paragraph>"}}
"""

ANSWER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "option": {"type": "string", "description": "the id of the option picked"},
        "critical": {
            "type": "boolean",
            "description": "true when getting this decision wrong is critical",
        },
        "why": {"type": "string", "description": "one paragraph"},
    },
    "required": ["option", "critical", "why"],
    "additionalProperties": False,
}


def render_prompt(
    *, stop: str, question: str, options: Sequence[Option], files: Iterable[str]
) -> str:
    """`PROMPT` filled in for one stop. The recommended option and the
    expensive reasons are left out, so each model judges the options alone."""
    listed = "\n".join(f"- {o.id}: {_one_line(o.text)}" for o in options)
    named = "\n".join(f"- {f}" for f in files) or "- (none named)"
    return PROMPT.format(
        stop=stop, question=_one_line(question), options=listed, files=named
    )


def parse_answer(
    model: str, payload: Any, *, cost_usd: float = 0.0, tokens: int = 0
) -> ModelAnswer:
    """A `ModelAnswer` from *payload* (the JSON text or the decoded object).
    Anything that does not fit `ANSWER_SCHEMA` gives an answer with `error` set."""

    def failed(error: str) -> ModelAnswer:
        return ModelAnswer(model, None, False, "", cost_usd, tokens, error=error)

    data = payload
    if isinstance(payload, str):
        try:
            data = json.loads(payload)
        except ValueError:
            return failed("the answer is not JSON")
    if not isinstance(data, Mapping):
        return failed("the answer is not a JSON object")
    option, critical, why = data.get("option"), data.get("critical"), data.get("why")
    if not isinstance(option, str) or not option.strip():
        return failed("the answer has no option")
    if not isinstance(critical, bool):
        return failed("the answer's critical is not true or false")
    if not isinstance(why, str):
        return failed("the answer has no why")
    return ModelAnswer(model, option.strip(), critical, why, cost_usd, tokens)


def check_models(models: Sequence[str]) -> tuple[str, str]:
    """The two model specs, checked: exactly two, each a model spec
    `parse_model_spec` reads (a Claude family name, a model id, or
    `pi:<model>@<provider>`), and not the same. Raises ValueError."""
    specs = [str(m).strip() for m in models]
    if len(specs) != 2:
        raise ValueError(f"decisions need exactly two models, got {len(specs)}")
    for spec in specs:
        parse_model_spec(spec)  # raises ValueError on an empty or malformed spec
        if any(c.isspace() for c in spec):
            raise ValueError(f"model spec {spec!r} has whitespace in it")
    if specs[0] == specs[1]:
        raise ValueError(f"decisions need two different models, got {specs[0]!r} twice")
    return specs[0], specs[1]


# --- the rule ----------------------------------------------------------------


def expensive_reasons(option: Option) -> tuple[str, ...]:
    """Why *option* is expensive to undo: the code-given reasons, plus one
    when its action leaves the repository."""
    reasons = tuple(option.expensive)
    if option.action in LEAVES_REPO:
        reasons += (f"{option.action} reaches outside the repository",)
    return reasons


def verdict(
    options: Sequence[Option], recommended: str, a: ModelAnswer, b: ModelAnswer
) -> Verdict:
    """Take an option or stop, by the rule in the module docstring.
    Raises ValueError when *recommended* is not a listed option."""
    by_id = {o.id: o for o in options}
    if recommended not in by_id:
        raise ValueError(f"recommended option {recommended!r} is not listed")
    picks: list[str] = []
    for ans in (a, b):
        if ans.error:
            return Verdict(
                "stop", None, f"{ans.model} gave no usable answer: {ans.error}"
            )
        if ans.option is None or ans.option not in by_id:
            return Verdict(
                "stop", None, f"{ans.model} picked {ans.option!r}, not a listed option"
            )
        picks.append(ans.option)
    pick_a, pick_b = picks
    critical = a.critical or b.critical

    def blocking(option_id: str) -> tuple[str, ...]:
        return expensive_reasons(by_id[option_id]) if critical else ()

    if pick_a == pick_b:
        reasons = blocking(pick_a)
        if reasons:
            return Verdict(
                "stop",
                None,
                f"both models picked {pick_a}; a wrong choice is critical and it is "
                f"expensive to undo ({'; '.join(reasons)})",
            )
        return Verdict("taken", pick_a, f"both models picked {pick_a}")
    for option_id in dict.fromkeys((pick_a, pick_b, recommended)):
        reasons = blocking(option_id)
        if reasons:
            return Verdict(
                "stop",
                None,
                f"the models disagreed ({pick_a}, {pick_b}); a wrong choice is "
                f"critical and {option_id} is expensive to undo ({'; '.join(reasons)})",
            )
    return Verdict(
        "disagreed",
        recommended,
        f"the models disagreed ({pick_a}, {pick_b}); took the recommended {recommended}",
    )


# --- decisions.md --------------------------------------------------------------


def decisions_path(repo: str, branch: str) -> Path:
    """`<data_dir>/changes/<repo>/<branch>/decisions.md`: one file per change,
    in the folder `runs.change_folder` names, shared by pm-spec and buildme."""
    return change_folder(repo, branch) / DECISIONS_FILE


def _one_line(text: str) -> str:
    return " ".join(str(text).split())


def _esc(text: str) -> str:
    return _one_line(text).replace("\\", "\\\\").replace("|", "\\|")


def _unesc(text: str) -> str:
    out, i = [], 0
    while i < len(text):
        if text[i] == "\\" and i + 1 < len(text):
            out.append(text[i + 1])
            i += 2
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


def _fields(text: str) -> list[str]:
    """*text* split at each ` | ` whose `|` has no `\\` before it, each part unescaped."""
    parts, cur, i = [], [], 0
    while i < len(text):
        if text[i] == "\\" and i + 1 < len(text):
            cur.append(text[i : i + 2])
            i += 2
        elif text.startswith(" | ", i):
            parts.append("".join(cur))
            cur = []
            i += 3
        else:
            cur.append(text[i])
            i += 1
    parts.append("".join(cur))
    return [_unesc(p) for p in parts]


def _usd(value: float) -> str:
    return repr(float(value))


def render_entry(decision: Decision, n: int, now: datetime | None = None) -> str:
    """The text of entry D<n>, ending in a newline. Raises ValueError for a
    stop name buildme's pattern cannot read, or a model spec with whitespace."""
    d = decision
    if not _STOP_RE.match(d.stop):
        raise ValueError(f"stop name {d.stop!r} must match {_STOP_RE.pattern}")
    stamp = (now or datetime.now(UTC)).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    head = " | ".join(
        [
            f"- {stamp}",
            f"{_ACTION_PREFIX}{d.stop}",
            f"D{int(n)}",
            f"taken: {_esc(d.taken) if d.taken else 'none'}",
            f"why: {_esc(d.why)}",
            f"undo: {_esc(d.undo)}",
        ]
    )
    lines = [head, f"  - question: {_esc(d.question)}"]
    for o in d.options:
        lines.append(f"  - option {o.id}: {_esc(o.text)}")
        if o.action:
            lines.append(f"    - action: {_esc(o.action)}")
        lines += [f"    - expensive: {_esc(r)}" for r in o.expensive]
    lines.append(f"  - recommended: {_esc(d.recommended)}")
    for ans in d.answers:
        if not ans.model or any(c.isspace() for c in ans.model):
            raise ValueError(f"model spec {ans.model!r} is empty or has whitespace")
        parts = [
            f"  - answer {ans.model}: {_esc(ans.option) if ans.option else 'none'}",
            f"critical: {'yes' if ans.critical else 'no'}",
            f"usd: {_usd(ans.cost_usd)}",
            f"tokens: {int(ans.tokens)}",
        ]
        if ans.error:
            parts.append(f"error: {_esc(ans.error)}")
        parts.append(f"why: {_esc(ans.why)}")
        lines.append(" | ".join(parts))
    lines += [f"  - outcome: {d.outcome}", f"  - commit: {_esc(d.commit)}"]
    return "\n".join(lines) + "\n"


_HEAD = re.compile(r"^decide_(?P<stop>[a-z_]+) \| D(?P<n>[0-9]+) \| (?P<rest>.*)$")
_OPTION = re.compile(r"^  - option (?P<id>\S+): (?P<text>.*)$")
_ANSWER = re.compile(r"^  - answer (?P<model>\S+): (?P<rest>.*)$")
_SUB = re.compile(r"^    - (?P<key>action|expensive): (?P<value>.*)$")
_KEY = re.compile(r"^  - (?P<key>question|recommended|outcome|commit): ?(?P<value>.*)$")


def _labelled(part: str, label: str) -> str:
    prefix = f"{label}: "
    if part == f"{label}:":
        return ""
    if not part.startswith(prefix):
        raise ValueError(f"expected {label!r}, got {part!r}")
    return part[len(prefix) :]


def _parse_answer_line(model: str, rest: str) -> ModelAnswer:
    parts = _fields(rest)
    option = parts[0]
    kv: dict[str, str] = {}
    for part in parts[1:]:
        key, _, value = part.partition(": ")
        kv[key.rstrip(":")] = value
    return ModelAnswer(
        model=model,
        option=None if option == "none" else option,
        critical=kv["critical"] == "yes",
        why=kv.get("why", ""),
        cost_usd=float(kv.get("usd", "0")),
        tokens=int(kv.get("tokens", "0")),
        error=kv.get("error") or None,
    )


def _parse_block(head: re.Match, at: str, body: list[str]) -> Entry:
    taken_p, why_p, undo_p = _fields(head["rest"])
    taken = _labelled(taken_p, "taken")
    keys: dict[str, str] = {}
    options: list[dict[str, Any]] = []
    answers: list[ModelAnswer] = []
    for line in body:
        if m := _OPTION.match(line):
            options.append(
                {
                    "id": m["id"],
                    "text": _unesc(m["text"]),
                    "expensive": [],
                    "action": "",
                }
            )
        elif (m := _SUB.match(line)) and options:
            if m["key"] == "action":
                options[-1]["action"] = _unesc(m["value"])
            else:
                options[-1]["expensive"].append(_unesc(m["value"]))
        elif m := _ANSWER.match(line):
            answers.append(_parse_answer_line(m["model"], m["rest"]))
        elif m := _KEY.match(line):
            keys[m["key"]] = _unesc(m["value"])
    decision = Decision(
        stop=head["stop"],
        question=keys.get("question", ""),
        options=[Option(**o) for o in options],
        recommended=keys.get("recommended", ""),
        answers=answers,
        taken=None if taken == "none" else taken,
        outcome=keys.get("outcome", "stop"),
        why=_labelled(why_p, "why"),
        commit=keys.get("commit", ""),
        undo=_labelled(undo_p, "undo"),
    )
    return Entry(int(head["n"]), at, decision)


def parse_entries(text: str) -> list[Entry]:
    """Every decision entry in *text*, in file order. Lines that are not part
    of a `decide_` entry (other decision lines, notes) are skipped, and so is
    an entry that cannot be read."""
    entries: list[Entry] = []
    current: tuple[re.Match, str] | None = None
    body: list[str] = []

    def flush() -> None:
        if current is None:
            return
        try:
            entries.append(_parse_block(current[0], current[1], body))
        except (ValueError, KeyError, TypeError):
            pass

    for line in text.splitlines():
        top = HEADER_RE.match(line)
        if top:
            flush()
            head = _HEAD.match(top["rest"])
            current = (head, top.group(1)) if head else None
            body = []
        elif current is not None and line.startswith("  "):
            body.append(line)
        elif current is not None:
            flush()
            current, body = None, []
    flush()
    return entries


def next_id(text: str) -> int:
    """One more than the highest D<n> among the decision headers in *text*; 1 when none."""
    ids = [
        int(head["n"])
        for line in text.splitlines()
        if (top := HEADER_RE.match(line)) and (head := _HEAD.match(top["rest"]))
    ]
    return max(ids, default=0) + 1


def _last_rest(text: str) -> str | None:
    rests = [m["rest"] for m in map(HEADER_RE.match, text.splitlines()) if m]
    return rests[-1] if rests else None


def append_entry(path: Path, entry: str) -> bool:
    """Append *entry* (from `render_entry`) to *path*, creating its folder,
    and fsync it. False, and nothing written, when the file's last header line
    already says what *entry*'s header says, its time aside: a run stopped
    after writing an entry and resumed writes it once.

    Under an exclusive `flock` on the file, so the check and the write are one
    step for two writers on one machine."""
    first = entry.splitlines()[0] if entry else ""
    top = HEADER_RE.match(first)
    if not top:
        raise ValueError("an entry starts with a decision header line")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+", encoding="utf-8") as f:
        fcntl.flock(f.fileno(), fcntl.LOCK_EX)
        try:
            f.seek(0)
            text = f.read()
            if _last_rest(text) == top["rest"]:
                return False
            prefix = "\n" if text and not text.endswith("\n") else ""
            f.write(prefix + (entry if entry.endswith("\n") else entry + "\n"))
            f.flush()
            os.fsync(f.fileno())
        finally:
            fcntl.flock(f.fileno(), fcntl.LOCK_UN)
    return True
