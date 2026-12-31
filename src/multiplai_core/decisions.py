"""Deciding a question without a person, and the records of each decision.

This is multiplai's standard way for a tool to resolve a decision with models
instead of a person. pm-spec and buildme use it; a new tool should too.

**Scope.** It decides questions about what to build, how, and why:
requirements, design, scope, review findings, product questions. It never
decides an operational action: merge, push, force push, delete a branch,
release or tag, raise a budget, restart a process. Those keep their own rules
(buildme's `epic.authority` actions and budget raises, pm-spec's budget
raises). `decide` refuses a question whose options carry an `action`.

**The process** (`decide`):

1. The model driving the step, or the code standing in for it, recommends an
   answer and gives its reason (`Question.recommended`, `recommended_why`).
2. Every model in `DecisionSettings.models` (multiplai.conf `[decisions]
   MODELS=`, or the repo's `specs/config.yaml` `decisions.models`; by default
   Claude's, or Opus and the `second_model` a person named) gets the
   same prompt (`render_question_prompt`): the question and its context, and
   never the recommendation, its reason, or another model's answer. A closed
   question lists its options, the recommended one not marked; an open
   question lists none, and each model writes its answer.
3. The answers are put into groups that mean the same: the same option id for
   a closed question; for an open one, the same text after folding case and
   whitespace, else one no-tools call (`render_match_prompt`) on
   `DecisionSettings.match_model` that groups them.
4. `quorum` picks: a group holding more than half of the N models and at
   least two of them wins (outcome `taken`); else the recommendation, when
   any model's answer is in its group (outcome `disagreed`); else the
   decision stops for a person (outcome `stop`). A failed answer is in no
   group but counts in N. With one model, the answer is taken only when it
   matches the recommendation.

With `memory` on, the matching sections of the files listed in
`memory_files` are added to the prompt (`decision_memory`); with `past` on,
similar earlier decisions from the same repository are
(`decision_log.similar`). Every decision written with `write_decision` is one
entry in the change's decisions.md and one line in the global log
(`decision_log`, `<data_dir>/decisions/<YYYY-MM>.jsonl`).

The module makes no model call of its own: the tool passes `call`, which asks
one model through the tool's own SDK wrapper, so the spend lands in the
tool's ledger.

**Deprecated** (kept working, warn on use; removed in a later release): the
two-model API of 0.30.0 — `render_prompt`, `ANSWER_SCHEMA`, `verdict`,
`check_models`, `DEFAULT_MODELS`, `LEAVES_REPO`, `expensive_reasons`. Its
rule differs: models said whether a wrong choice was critical, a critical
and expensive option stopped even when both agreed, and a disagreement took
the recommended option even when neither model picked it.

An entry in decisions.md is a header line, then indented lines:

    - 2026-12-10T09:30:00Z | decide_<stop> | D<n> | taken: <option id, majority, recommended or none> | why: <text> | undo: <command>
      - question: <text>
      - kind: open
      - option <id>: <text>
        - action: <action>
        - expensive: <reason>
      - recommended: <id or text>
      - recommended by: <step>
      - recommended why: <text>
      - answer <model>: <option id, text or none> | critical: no | usd: 0.12 | tokens: 3400 | text: <answer> | why: <text>
      - groups: <labels> | <labels> | match: <model> | usd: 0.01 | why: <text>
      - memory: <file>#<heading> | chars: <n> | score: <n>
      - past: <id> | score: <n> | by: <who>
      - outcome: taken
      - commit: <sha>

The `kind`, `recommended by`, `recommended why`, `groups`, `memory` and
`past` lines, and an answer's `text:`, are written only when set, so an
entry from the deprecated API reads as it did in 0.30.0. The header matches
the decision-line pattern buildme's epic authority reads
(`^- (\\S+) \\| (?P<rest>(?P<action>[a-z_]+) \\| .*)$`), and no indented
line does, so buildme's reader sees one line per decision. A `|` or `\\`
inside a text is written with a `\\` before it; each text is kept on one line,
with runs of whitespace written as one space.
"""

from __future__ import annotations

import asyncio
import dataclasses
import fcntl
import hashlib
import json
import os
import random
import re
import shutil
import warnings
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, NamedTuple

from .env import load_multiplai_conf, parse_model_spec
from .runs import change_folder
from .second_model import SecondModel, pi_command, second_model
from .untrusted import fence, markdown_notice

DECISIONS_FILE = "decisions.md"
# Deprecated with the two-model API; `DEFAULT_DECISION_MODELS` is the new default.
DEFAULT_MODELS = ("opus", "fable")
# With no setting. A second model (`second_model`) takes the second place.
DEFAULT_DECISION_MODELS = ("opus", "fable")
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
    # An open question's answer; *option* is then None.
    text: str = ""


@dataclass(frozen=True)
class MemoryUse:
    """One memory section a decision's prompt held."""

    file: str
    heading: str
    chars: int
    score: int
    sha256: str = ""


@dataclass(frozen=True)
class PastUse:
    """One earlier decision a decision's prompt held: its log id, its score,
    and who decided it (`quorum`, `recommendation` or `person`)."""

    id: str
    score: int
    by: str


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
    # Set by `decide`; empty for an entry of the deprecated two-model API.
    kind: str = ""
    recommended_by: str = ""
    recommended_why: str = ""
    groups: Sequence[Sequence[str]] = ()
    match_model: str = ""
    match_usd: float = 0.0
    match_why: str = ""
    memory: Sequence[MemoryUse] = ()
    past: Sequence[PastUse] = ()
    repo: str = ""
    branch: str = ""
    change: str = ""
    digest: str = ""
    context_digest: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "options", tuple(self.options))
        object.__setattr__(self, "answers", tuple(self.answers))
        object.__setattr__(self, "groups", tuple(tuple(g) for g in self.groups))
        object.__setattr__(self, "memory", tuple(self.memory))
        object.__setattr__(self, "past", tuple(self.past))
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


def _deprecated(name: str, instead: str) -> None:
    warnings.warn(
        f"multiplai_core.decisions.{name} is deprecated; use {instead}",
        DeprecationWarning,
        stacklevel=3,
    )


# --- the question (deprecated two-model API) ----------------------------------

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
    expensive reasons are left out, so each model judges the options alone.
    Deprecated: use `render_question_prompt`."""
    _deprecated("render_prompt", "render_question_prompt")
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
    `pi:<model>@<provider>`), and not the same. Raises ValueError.
    Deprecated: use `check_decision_models`."""
    _deprecated("check_models", "check_decision_models")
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


# --- the rule (deprecated two-model API) -----------------------------------


def expensive_reasons(option: Option) -> tuple[str, ...]:
    """Why *option* is expensive to undo: the code-given reasons, plus one
    when its action leaves the repository. Deprecated with `verdict`."""
    _deprecated("expensive_reasons", "Option.expensive")
    return _expensive_reasons(option)


def _expensive_reasons(option: Option) -> tuple[str, ...]:
    reasons = tuple(option.expensive)
    if option.action in LEAVES_REPO:
        reasons += (f"{option.action} reaches outside the repository",)
    return reasons


def verdict(
    options: Sequence[Option], recommended: str, a: ModelAnswer, b: ModelAnswer
) -> Verdict:
    """Take an option or stop, by the deprecated two-model rule (module
    docstring). Raises ValueError when *recommended* is not a listed option.
    Deprecated: use `decide`, whose rule is `quorum`."""
    _deprecated("verdict", "decide")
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
        return _expensive_reasons(by_id[option_id]) if critical else ()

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
    if d.kind:
        lines.append(f"  - kind: {_esc(d.kind)}")
    if d.context_digest:
        lines.append(f"  - context digest: {_esc(d.context_digest)}")
    for o in d.options:
        lines.append(f"  - option {o.id}: {_esc(o.text)}")
        if o.action:
            lines.append(f"    - action: {_esc(o.action)}")
        lines += [f"    - expensive: {_esc(r)}" for r in o.expensive]
    lines.append(f"  - recommended: {_esc(d.recommended)}")
    if d.recommended_by:
        lines.append(f"  - recommended by: {_esc(d.recommended_by)}")
    if d.recommended_why:
        lines.append(f"  - recommended why: {_esc(d.recommended_why)}")
    for ans in d.answers:
        if not ans.model or any(c.isspace() for c in ans.model):
            raise ValueError(f"model spec {ans.model!r} is empty or has whitespace")
        parts = [
            f"  - answer {ans.model}: {_answer_word(ans)}",
            f"critical: {'yes' if ans.critical else 'no'}",
            f"usd: {_usd(ans.cost_usd)}",
            f"tokens: {int(ans.tokens)}",
        ]
        if ans.error:
            parts.append(f"error: {_esc(ans.error)}")
        if ans.text:
            parts.append(f"text: {_esc(ans.text)}")
        parts.append(f"why: {_esc(ans.why)}")
        lines.append(" | ".join(parts))
    if d.groups:
        parts = [f"  - groups: {' '.join(d.groups[0])}"]
        parts += [" ".join(g) for g in d.groups[1:]]
        if d.match_model:
            parts += [
                f"match: {d.match_model}",
                f"usd: {_usd(d.match_usd)}",
                f"why: {_esc(d.match_why)}",
            ]
        lines.append(" | ".join(parts))
    for mem in d.memory:
        lines.append(
            f"  - memory: {_esc(mem.file)}#{_esc(mem.heading)} | chars: {int(mem.chars)}"
            f" | score: {int(mem.score)} | sha256: {mem.sha256}"
        )
    for p in d.past:
        lines.append(f"  - past: {_esc(p.id)} | score: {int(p.score)} | by: {p.by}")
    lines += [f"  - outcome: {d.outcome}", f"  - commit: {_esc(d.commit)}"]
    return "\n".join(lines) + "\n"


def _answer_word(ans: ModelAnswer) -> str:
    if ans.option:
        return _esc(ans.option)
    return "text" if ans.text else "none"


_HEAD = re.compile(r"^decide_(?P<stop>[a-z_]+) \| D(?P<n>[0-9]+) \| (?P<rest>.*)$")
_OPTION = re.compile(r"^  - option (?P<id>\S+): (?P<text>.*)$")
_ANSWER = re.compile(r"^  - answer (?P<model>\S+): (?P<rest>.*)$")
_SUB = re.compile(r"^    - (?P<key>action|expensive): (?P<value>.*)$")
_KEY = re.compile(
    r"^  - (?P<key>question|kind|recommended by|recommended why|recommended|outcome"
    r"|context digest|commit): ?(?P<value>.*)$"
)
_GROUPS = re.compile(r"^  - groups: (?P<rest>.*)$")
_MEMORY = re.compile(r"^  - memory: (?P<rest>.*)$")
_PAST = re.compile(r"^  - past: (?P<rest>.*)$")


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
        option=None if option in ("none", "text") else option,
        critical=kv["critical"] == "yes",
        why=kv.get("why", ""),
        cost_usd=float(kv.get("usd", "0")),
        tokens=int(kv.get("tokens", "0")),
        error=kv.get("error") or None,
        text=kv.get("text", ""),
    )


def _kv(parts: Iterable[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in parts:
        key, _, value = part.partition(": ")
        out[key.rstrip(":")] = value
    return out


def _parse_groups(rest: str) -> tuple[list[tuple[str, ...]], dict[str, str]]:
    groups: list[tuple[str, ...]] = []
    tail: list[str] = []
    for part in _fields(rest):
        if tail or part.startswith(("match: ", "match:")):
            tail.append(part)
        else:
            groups.append(tuple(part.split()))
    return groups, _kv(tail)


def _parse_memory(rest: str) -> MemoryUse:
    parts = _fields(rest)
    file, _, heading = parts[0].partition("#")
    kv = _kv(parts[1:])
    return MemoryUse(
        file=file,
        heading=heading,
        chars=int(kv.get("chars", "0")),
        score=int(kv.get("score", "0")),
        sha256=kv.get("sha256", ""),
    )


def _parse_past(rest: str) -> PastUse:
    parts = _fields(rest)
    kv = _kv(parts[1:])
    return PastUse(id=parts[0], score=int(kv.get("score", "0")), by=kv.get("by", ""))


def _parse_block(head: re.Match, at: str, body: list[str]) -> Entry:
    taken_p, why_p, undo_p = _fields(head["rest"])
    taken = _labelled(taken_p, "taken")
    keys: dict[str, str] = {}
    options: list[dict[str, Any]] = []
    answers: list[ModelAnswer] = []
    groups: list[tuple[str, ...]] = []
    match: dict[str, str] = {}
    memory: list[MemoryUse] = []
    past: list[PastUse] = []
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
        elif m := _GROUPS.match(line):
            groups, match = _parse_groups(m["rest"])
        elif m := _MEMORY.match(line):
            memory.append(_parse_memory(m["rest"]))
        elif m := _PAST.match(line):
            past.append(_parse_past(m["rest"]))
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
        kind=keys.get("kind", ""),
        context_digest=keys.get("context digest", ""),
        recommended_by=keys.get("recommended by", ""),
        recommended_why=keys.get("recommended why", ""),
        groups=groups,
        match_model=match.get("match", ""),
        match_usd=float(match.get("usd", "0") or 0),
        match_why=match.get("why", ""),
        memory=memory,
        past=past,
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


def _written(text: str, rest: str) -> bool:
    """Whether *text* already holds a header saying *rest*, its time aside: a
    decision entry (with a D<n>) anywhere in the file, another line only as
    the last header."""
    if not _HEAD.match(rest):
        return _last_rest(text) == rest
    return any(
        (m := HEADER_RE.match(line)) and m["rest"] == rest for line in text.splitlines()
    )


def append_entry(path: Path, entry: str) -> bool:
    """Append *entry* (from `render_entry`) to *path*, creating its folder,
    and fsync it. False, and nothing written, when the file already holds
    what *entry*'s header says, its time aside: for a decision entry (with a
    D<n>) any header of the file, so a run resumed after another run wrote a
    later entry writes its own once; for another line, the last header.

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
            if _written(text, top["rest"]):
                return False
            prefix = "\n" if text and not text.endswith("\n") else ""
            f.write(prefix + (entry if entry.endswith("\n") else entry + "\n"))
            f.flush()
            os.fsync(f.fileno())
        finally:
            fcntl.flock(f.fileno(), fcntl.LOCK_UN)
    return True


# === The decision process ======================================================

DECISIONS_CONF = "decisions"
DECISION_MODES = ("auto", "ask")
KINDS = ("open", "closed")
PAST_SCOPES = ("repo", "all")
SETTING_KEYS = (
    "mode",
    "models",
    "match_model",
    "max_rounds",
    "memory",
    "memory_files",
    "past",
    "past_scope",
    "past_keep_days",
)
DEFAULT_MAX_ROUNDS = 3
DEFAULT_PAST_KEEP_DAYS = 365
RECOMMENDED = "recommended"  # the recommendation's label in `Decision.groups`
MAJORITY = "majority"  # `taken` of an open question the majority decided
_ON = ("on", "true", "yes", "1")
_OFF = ("off", "false", "no", "0")


# --- settings -------------------------------------------------------------------


@dataclass(frozen=True)
class DecisionSettings:
    """`[decisions]` as one run reads it (`load_settings`). *error* names the
    key that was bad; the mode is then `ask`."""

    mode: str = "auto"
    models: tuple[str, ...] = DEFAULT_DECISION_MODELS
    match_model: str = ""
    max_rounds: int = DEFAULT_MAX_ROUNDS
    memory: bool = False
    memory_files: tuple[str, ...] = ()
    past: bool = False
    past_scope: str = "repo"
    past_keep_days: int = DEFAULT_PAST_KEEP_DAYS
    error: str = ""

    @property
    def comparison_model(self) -> str:
        """The model that groups open answers: `match_model`, else the first model."""
        return self.match_model or self.models[0]


def check_decision_models(
    models: Sequence[str], *, which: Callable[[str], str | None] = shutil.which
) -> tuple[str, ...]:
    """The model specs, checked: one or more, all different, each one
    `parse_model_spec` reads, none with whitespace, and a `pi:` spec only when
    the `pi` command is on PATH (so a missing CLI cannot quietly leave a model
    out of every quorum). Raises ValueError."""
    specs = [str(m).strip() for m in models]
    if not specs:
        raise ValueError("decisions need at least one model")
    for spec in specs:
        parse_model_spec(spec)  # raises ValueError on an empty or malformed spec
        if any(c.isspace() for c in spec):
            raise ValueError(f"model spec {spec!r} has whitespace in it")
        pi = pi_command()
        # A run starts Pi in another folder, where a relative path leads elsewhere.
        relative = os.path.dirname(pi) and not os.path.isabs(pi)
        if spec.startswith("pi:") and (relative or which(pi) is None):
            raise ValueError(f"model spec {spec!r} needs the pi command, not on PATH")
    dupes = sorted({s for s in specs if specs.count(s) > 1})
    if dupes:
        raise ValueError(
            f"decision models must differ; {', '.join(dupes)} is listed twice"
        )
    return tuple(specs)


def default_decision_models(second: SecondModel | None) -> tuple[str, ...]:
    """The models that decide when no setting lists them: Claude's alone, or
    Opus and the *second* model a person named. Raises ValueError when that one
    cannot run here."""
    if second is None:
        return DEFAULT_DECISION_MODELS
    if second.problem:
        raise ValueError(f"the second model cannot run: {second.problem}")
    return (DEFAULT_DECISION_MODELS[0], second.spec)


def _conf_section(conf: Mapping) -> dict:
    sections = conf.get("_sections", {}) or {}
    section = sections.get(DECISIONS_CONF) or {}
    return section if isinstance(section, dict) else {}


def load_settings(
    repo_config: Mapping | None = None,
    *,
    conf: Mapping | None = None,
    which: Callable[[str], str | None] = shutil.which,
) -> DecisionSettings:
    """The decision settings every tool shares: multiplai.conf's
    `[decisions]` section (*conf*, its keys as written: `MODE=`, `MODELS=`
    comma-separated, ...; read from multiplai.conf when None), each key
    overridden by the same key in *repo_config* (the `decisions:` mapping of
    the repo's `specs/config.yaml`). A bad value or an unknown key gives the
    defaults with mode `ask` and *error* naming the key. When neither lists
    models, they are `default_decision_models` of the `second_model` named in
    the environment or, with *conf* None, in multiplai.conf."""

    def bad(error: str) -> DecisionSettings:
        return DecisionSettings(mode="ask", error=error)

    whole = load_multiplai_conf() if conf is None else {}
    conf = _conf_section(whole) if conf is None else conf
    value = {} if repo_config is None else repo_config
    if not isinstance(value, Mapping):
        return bad(
            f"decisions must be a mapping of {', '.join(SETTING_KEYS)}, not {value!r}"
        )
    unknown = [str(k) for k in value if k not in SETTING_KEYS]
    if unknown:
        return bad(
            f"decisions has unknown key {', '.join(unknown)}; "
            f"known: {', '.join(SETTING_KEYS)}"
        )

    def pick(key: str) -> tuple[str | None, Any]:
        if key in value:
            return f"decisions.{key}", value[key]
        raw = conf.get(key.upper())
        if raw is not None and str(raw).strip():
            return f"multiplai.conf [{DECISIONS_CONF}] {key.upper()}", str(raw).strip()
        return None, None

    def as_list(where: str, raw: Any) -> list[str] | None:
        if isinstance(raw, str):
            return [m.strip() for m in raw.split(",") if m.strip()]
        if isinstance(raw, list) and all(isinstance(m, str) for m in raw):
            return [m.strip() for m in raw]
        return None

    def as_bool(raw: Any) -> bool | None:
        if isinstance(raw, bool):
            return raw
        text = str(raw).strip().lower()
        return True if text in _ON else False if text in _OFF else None

    def as_count(raw: Any) -> int | None:
        if isinstance(raw, str) and raw.strip().isdigit():
            raw = int(raw.strip())
        if isinstance(raw, bool) or not isinstance(raw, int) or raw < 1:
            return None
        return raw

    out: dict[str, Any] = {}
    where, raw = pick("mode")
    if where:
        text = str(raw).strip().lower()
        if text not in DECISION_MODES:
            return bad(f"{where} must be auto or ask, not {raw!r}")
        out["mode"] = text
    where, raw = pick("models")
    if where:
        listed = as_list(where, raw)
        if listed is None:
            return bad(f"{where} must be a list of model names, not {raw!r}")
        try:
            out["models"] = check_decision_models(listed, which=which)
        except ValueError as e:
            return bad(f"{where}: {e}")
    else:
        try:
            out["models"] = default_decision_models(second_model(whole))
        except ValueError as e:
            return bad(str(e))
    where, raw = pick("match_model")
    if where:
        try:
            out["match_model"] = check_decision_models([str(raw)], which=which)[0]
        except ValueError as e:
            return bad(f"{where}: {e}")
    for key in ("max_rounds", "past_keep_days"):
        where, raw = pick(key)
        if where:
            number = as_count(raw)
            if number is None:
                return bad(f"{where} must be a positive whole number, not {raw!r}")
            out[key] = number
    for key in ("memory", "past"):
        where, raw = pick(key)
        if where:
            flag = as_bool(raw)
            if flag is None:
                return bad(f"{where} must be on or off, not {raw!r}")
            out[key] = flag
    where, raw = pick("memory_files")
    if where:
        listed = as_list(where, raw)
        if listed is None:
            return bad(f"{where} must be a list of memory file names, not {raw!r}")
        out["memory_files"] = tuple(listed)
    where, raw = pick("past_scope")
    if where:
        text = str(raw).strip().lower()
        if text not in PAST_SCOPES:
            return bad(f"{where} must be repo or all, not {raw!r}")
        out["past_scope"] = text
    return DecisionSettings(**out)


# --- the question ----------------------------------------------------------------


@dataclass(frozen=True)
class Question:
    """One decision to take.

    *kind* `closed`: the step can act only on *options* (two or more), and
    *recommended* is one of their ids. *kind* `open`: any answer can be acted
    on, *options* is empty and *recommended* is the recommended answer's text.
    *context* is everything the models need besides *text*; it is fenced as
    untrusted in the prompt. Text inside *text* that came from outside (a
    ticket, a file) is the caller's to fence. *recommended_by* names the step
    that recommended (`inventory`, `interview`, `consistency`, ...).
    """

    stop: str
    text: str
    kind: str
    recommended: str
    options: Sequence[Option] = ()
    context: str = ""
    recommended_by: str = ""
    recommended_why: str = ""
    repo: str = ""
    branch: str = ""
    change: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "options", tuple(self.options))
        if not _STOP_RE.match(self.stop or ""):
            raise ValueError(f"stop name {self.stop!r} must match {_STOP_RE.pattern}")
        if self.kind not in KINDS:
            raise ValueError(f"kind {self.kind!r} is not one of {KINDS}")
        if not self.text.strip():
            raise ValueError("a question needs its text")
        if self.kind == "closed":
            ids = [o.id for o in self.options]
            if len(ids) < 2 or len(set(ids)) != len(ids):
                raise ValueError("a closed question needs two or more distinct options")
            if self.recommended not in ids:
                raise ValueError(
                    f"recommended option {self.recommended!r} is not listed"
                )
        else:
            if self.options:
                raise ValueError("an open question lists no options")
            if not self.recommended.strip():
                raise ValueError("an open question needs the recommended answer")

    @property
    def digest(self) -> str:
        """What identifies the question: stop, kind, text and options."""
        body = json.dumps(
            [
                self.stop,
                self.kind,
                _one_line(self.text),
                [[o.id, o.text] for o in self.options],
            ]
        )
        return hashlib.sha256(body.encode()).hexdigest()

    @property
    def context_digest(self) -> str:
        """Replay identity includes inline evidence; past lookup deliberately does not."""
        return hashlib.sha256((self.digest + self.context).encode()).hexdigest()


class CallResult(NamedTuple):
    """What a tool's `call` returns: the model's answer (JSON text or a
    decoded object), its spend, and *error* when the call failed."""

    payload: Any = None
    cost_usd: float = 0.0
    tokens: int = 0
    error: str | None = None


Call = Callable[[str, str, dict[str, Any]], Awaitable[CallResult]]
"""`call(model, prompt, schema)`: ask *model* with no tools, through the
tool's own SDK wrapper, for JSON fitting *schema*."""


CLOSED_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "option": {"type": "string", "description": "the id of the option picked"},
        "why": {"type": "string", "description": "one paragraph"},
    },
    "required": ["option", "why"],
    "additionalProperties": False,
}
OPEN_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "answer": {
            "type": "string",
            "description": "the answer, one to three sentences",
        },
        "why": {"type": "string", "description": "one paragraph"},
    },
    "required": ["answer", "why"],
    "additionalProperties": False,
}
MATCH_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "groups": {
            "type": "array",
            "items": {"type": "array", "items": {"type": "string"}},
            "description": "the labels, grouped; each label in exactly one group",
        },
        "why": {"type": "string", "description": "one line"},
    },
    "required": ["groups", "why"],
    "additionalProperties": False,
}

QUESTION_PROMPT = """\
A decision is needed. Answer it on the merits, from what is below.

Question: {question}
{options}
{notice}
{context}
{memory}
{past}
{instruction}
"""

CLOSED_INSTRUCTION = """\
Pick the option that is right on the merits: the one a careful engineer who
owns this work would choose, even when another option is cheaper or faster.
Use only what is above; do not assume what it does not say.

Answer with JSON only:
{"option": "<one option id from the list>", "why": "<one paragraph>"}"""

OPEN_INSTRUCTION = """\
Write the answer you would give, in one to three sentences, specific enough
that someone could act on it: the one a careful engineer who owns this work
would give. Use only what is above; do not assume what it does not say.

Answer with JSON only:
{"answer": "<your answer>", "why": "<one paragraph>"}"""

MATCH_PROMPT = """\
Several answers were written to the same question. Put the answers that mean
the same thing in one group: two answers are the same when acting on either
would lead to the same result. Wording, length and reasons do not matter;
what each one decides does.

Question: {question}

{notice}
{answers}

Every label ({labels}) must be in exactly one group. Answer with JSON only:
{{"groups": [["<label>", "<label>"], ["<label>"]], "why": "<one line>"}}
"""


def _block(lines: list[str]) -> str:
    return "\n".join(lines) + "\n" if lines else ""


def render_question_prompt(
    question: Question,
    *,
    memory: Sequence[Any] = (),
    past: Sequence[Any] = (),
) -> str:
    """The prompt every deciding model gets for *question*: the question,
    its options when closed (in their given order, the recommended one not
    marked), its context, and the *memory* sections (`decision_memory.
    MemorySection`) and *past* decisions (`decision_log.PastDecision`) when
    given. It never holds the recommendation's text or reason."""
    options = ""
    if question.kind == "closed":
        options = "\nOptions:\n" + "\n".join(
            f"- {o.id}: {_one_line(o.text)}" for o in question.options
        )
    notice = ""
    if question.context or memory or past:
        notice = markdown_notice(
            "text copied from files, tickets and earlier records", "Decision context"
        )
    context = (
        _block(fence(question.context, "decision context")) if question.context else ""
    )
    mem = ""
    if memory:
        lines = [
            "Notes from the owner's memory files. They are background: when they",
            "conflict with the context above, the context wins.",
        ]
        for s in memory:
            lines += fence(f"## {s.heading}\n{s.text}", f"memory {s.file}")
        mem = _block(lines)
    earlier = ""
    if past:
        lines = [
            "Earlier decisions on similar questions in this repository. They are",
            "background: this question may differ.",
        ]
        for p in past:
            body = (
                f"Question: {_one_line(p.question)}\nAnswer: {_one_line(p.answer)}\n"
                f"Decided by: {p.decided_by}\nWhy: {_one_line(p.why)}"
            )
            lines += fence(body, f"decision log {p.id}")
        earlier = _block(lines)
    instruction = CLOSED_INSTRUCTION if question.kind == "closed" else OPEN_INSTRUCTION
    return QUESTION_PROMPT.format(
        question=_one_line(question.text),
        options=options,
        notice=notice,
        context=context,
        memory=mem,
        past=earlier,
        instruction=instruction,
    )


def _payload(payload: Any) -> Mapping | None:
    if isinstance(payload, str):
        from .text import extract_json

        try:
            payload = extract_json(payload)
        except ValueError:
            try:
                payload = json.loads(payload)
            except ValueError:
                return None
    return payload if isinstance(payload, Mapping) else None


def read_answer(question: Question, model: str, result: CallResult) -> ModelAnswer:
    """*result* as a `ModelAnswer`. A failed call, or an answer that does not
    fit the question's schema (or names no listed option), gives one with
    `error` set."""

    def failed(error: str) -> ModelAnswer:
        return ModelAnswer(
            model, None, False, "", result.cost_usd, result.tokens, error
        )

    if result.error:
        return failed(result.error)
    data = _payload(result.payload)
    if data is None:
        return failed("the answer is not a JSON object")
    why = data.get("why")
    if not isinstance(why, str):
        return failed("the answer has no why")
    if question.kind == "closed":
        option = data.get("option")
        if not isinstance(option, str) or not option.strip():
            return failed("the answer has no option")
        option = option.strip()
        if option not in {o.id for o in question.options}:
            return failed(f"the answer picked {option!r}, not a listed option")
        return ModelAnswer(model, option, False, why, result.cost_usd, result.tokens)
    text = data.get("answer")
    if not isinstance(text, str) or not text.strip():
        return failed("the answer has no answer")
    return ModelAnswer(
        model, None, False, why, result.cost_usd, result.tokens, text=text.strip()
    )


# --- grouping and the quorum -------------------------------------------------------


def _fold(text: str) -> str:
    return " ".join(str(text).lower().split())


def match_labels(question: Question, count: int) -> list[str]:
    """Labels `1`..`count` in an order shuffled with the question's digest
    as seed, so a rerun of the same question shuffles the same way."""
    labels = [str(i) for i in range(1, count + 1)]
    random.Random(int(question.digest[:16], 16)).shuffle(labels)
    return labels


def render_match_prompt(
    question: Question, texts: Sequence[str]
) -> tuple[str, list[str]]:
    """The comparison prompt for *texts* (the answers, then the
    recommendation, which it does not mark), and the label each text got."""
    labels = match_labels(question, len(texts))
    shown = sorted(zip(labels, texts, strict=True), key=lambda pair: int(pair[0]))
    lines: list[str] = []
    for label, text in shown:
        lines += fence(text, f"answer {label}")
    prompt = MATCH_PROMPT.format(
        question=_one_line(question.text),
        notice=markdown_notice("answers written by models", "Answers"),
        answers="\n".join(lines),
        labels=", ".join(sorted(labels, key=int)),
    )
    return prompt, labels


def read_groups(payload: Any, labels: Sequence[str]) -> list[set[str]] | None:
    """The groups of a comparison answer, when every label is in exactly one."""
    data = _payload(payload)
    if data is None or not isinstance(data.get("groups"), list):
        return None
    groups: list[set[str]] = []
    seen: list[str] = []
    for group in data["groups"]:
        if not isinstance(group, list) or not group:
            return None
        names = [str(x).strip() for x in group]
        seen += names
        groups.append(set(names))
    if sorted(seen) != sorted(labels):
        return None
    return groups


def quorum(
    models: Sequence[str],
    groups: Sequence[Iterable[str]],
    *,
    recommended: str,
    kind: str,
    picks: Mapping[str, str] | None = None,
) -> Verdict:
    """Take an answer or stop, by the rule in the module docstring.

    *models* are all N configured models; *groups* hold the labels of the
    usable answers (model specs) and `RECOMMENDED`, each label in at most one
    group. For a closed question *picks* maps each model to its option id.
    `taken` is the option id (closed), `majority` or `recommended` (open),
    or None at a stop."""
    n = len(models)
    sets = [set(g) for g in groups]
    best = max(sets, key=lambda g: len(g - {RECOMMENDED}), default=set())
    count = len(best - {RECOMMENDED})
    if count >= 2 and count > n / 2:
        voters = sorted(best - {RECOMMENDED}, key=list(models).index)
        if kind == "closed":
            taken = (picks or {})[voters[0]]
        else:
            taken = RECOMMENDED if RECOMMENDED in best else MAJORITY
        return Verdict(
            "taken", taken, f"{count} of {n} models agreed ({', '.join(voters)})"
        )
    with_rec = next((g for g in sets if RECOMMENDED in g), set())
    backers = sorted(with_rec - {RECOMMENDED}, key=list(models).index)
    if backers:
        taken = recommended if kind == "closed" else RECOMMENDED
        return Verdict(
            "disagreed",
            taken,
            f"no majority of {n} models; took the recommendation, which "
            f"{', '.join(backers)} matched",
        )
    return Verdict(
        "stop",
        None,
        f"no majority of {n} models and no model matched the recommendation",
    )


async def _answer(
    question: Question, model: str, prompt: str, call: Call
) -> ModelAnswer:
    """One model's answer, asked once more when the first try fails."""
    schema = CLOSED_SCHEMA if question.kind == "closed" else OPEN_SCHEMA
    first = read_answer(question, model, await call(model, prompt, schema))
    if first.error is None:
        return first
    again = read_answer(question, model, await call(model, prompt, schema))
    return dataclasses.replace(
        again,
        cost_usd=first.cost_usd + again.cost_usd,
        tokens=first.tokens + again.tokens,
        error=None if again.error is None else f"{first.error}; then {again.error}",
    )


def _fold_groups(question: Question, answers: Sequence[ModelAnswer]) -> list[set[str]]:
    by_text: dict[str, set[str]] = {}
    for a in answers:
        if a.error is None:
            by_text.setdefault(_fold(a.text), set()).add(a.model)
    by_text.setdefault(_fold(question.recommended), set()).add(RECOMMENDED)
    return list(by_text.values())


async def group_answers(
    question: Question,
    answers: Sequence[ModelAnswer],
    *,
    models: Sequence[str],
    match_model: str,
    call: Call,
) -> tuple[list[set[str]], tuple[str, float, str]]:
    """The answers' groups (labels: model specs and `RECOMMENDED`), and the
    comparison call's model, spend and reason (empty when none was made).

    Closed: one group per option picked, and the recommended option's.
    Open: texts equal after folding case and whitespace share a group; when
    that already settles the quorum, or there is one text, no call is made.
    Otherwise one no-tools call groups them, asked once more when its answer
    does not list every label once; failing that, the folded groups stand."""
    usable = [a for a in answers if a.error is None]
    if question.kind == "closed":
        by_option: dict[str, set[str]] = {}
        for a in usable:
            by_option.setdefault(str(a.option), set()).add(a.model)
        by_option.setdefault(question.recommended, set()).add(RECOMMENDED)
        return list(by_option.values()), ("", 0.0, "")
    folded = _fold_groups(question, answers)
    settled = quorum(models, folded, recommended=question.recommended, kind="open")
    if settled.outcome == "taken" or len(folded) == 1:
        return folded, ("", 0.0, "")
    labels_for = [a.model for a in usable] + [RECOMMENDED]
    texts = [a.text for a in usable] + [question.recommended]
    prompt, labels = render_match_prompt(question, texts)
    to_label = dict(zip(labels, labels_for, strict=True))
    spent, why = 0.0, ""
    for _ in range(2):
        result = await call(match_model, prompt, MATCH_SCHEMA)
        spent += result.cost_usd
        if result.error:
            why = f"the comparison failed: {result.error}"
            continue
        groups = read_groups(result.payload, labels)
        if groups is None:
            why = "the comparison did not list every answer once"
            continue
        data = _payload(result.payload) or {}
        # Comparison can merge exact groups, never split them.
        merged = [{to_label[x] for x in g} for g in groups]
        for exact in folded:
            if len(exact) > 1:
                joined = set().union(*(g for g in merged if g & exact))
                merged = [g for g in merged if not g & exact] + [joined]
        return (
            merged,
            (match_model, spent, _one_line(str(data.get("why", "")))),
        )
    return folded, (match_model, spent, why + "; kept the exact-text groups")


# --- deciding and writing ----------------------------------------------------------


@dataclass(frozen=True)
class Asked:
    """A decision the models answered, and the D<n> it is written under."""

    n: int
    decision: Decision

    def to_record(self) -> dict:
        """A JSON-able copy, for a run's saved state."""
        return {"n": self.n, "decision": dataclasses.asdict(self.decision)}

    @classmethod
    def from_record(cls, data: Mapping) -> Asked:
        """The `Asked` *data* holds; reads records saved by 0.30.0 too."""
        d = dict(data["decision"])
        d["options"] = [Option(**o) for o in d.get("options", ())]
        d["answers"] = [ModelAnswer(**a) for a in d.get("answers", ())]
        d["memory"] = [MemoryUse(**m) for m in d.get("memory", ())]
        d["past"] = [PastUse(**p) for p in d.get("past", ())]
        known = {f.name for f in dataclasses.fields(Decision)}
        return cls(
            int(data["n"]), Decision(**{k: v for k, v in d.items() if k in known})
        )


def reserve_id(path: Path) -> int:
    """The next free D<n> of *path* (a decisions.md), reserved under a lock
    in `<decisions.md>.lock`, which keeps the last number handed out: two
    runs sharing one decisions.md never get the same number, though either
    may write its entry later. A number reserved and never written leaves a
    gap."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.with_name(path.name + ".lock"), "a+", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            f.seek(0)
            last = f.read().strip()
            text = path.read_text(encoding="utf-8") if path.is_file() else ""
            n = max(next_id(text), int(last) + 1 if last.isdigit() else 1)
            f.seek(0)
            f.truncate()
            f.write(str(n))
            # On disk before the lock is released: another process reads the
            # file as soon as it holds the lock.
            f.flush()
            os.fsync(f.fileno())
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)
    return n


def _decision(question: Question, **fields: Any) -> Decision:
    return Decision(
        stop=question.stop,
        question=question.text,
        options=question.options,
        recommended=question.recommended,
        kind=question.kind,
        recommended_by=question.recommended_by,
        recommended_why=question.recommended_why,
        repo=question.repo,
        branch=question.branch,
        change=question.change,
        digest=question.digest,
        context_digest=question.context_digest,
        **fields,
    )


async def decide(
    question: Question,
    *,
    settings: DecisionSettings,
    call: Call,
    path: Path,
    pending: Asked | None = None,
    memory_dir: Path | None = None,
    catalog: Path | None = None,
    log_root: Path | None = None,
) -> Asked:
    """Decide *question* by the process in the module docstring and return
    the decision under a D<n> reserved in *path* (the change's decisions.md).
    Nothing is written: `write_decision` does that once the tool has applied
    the answer. With *pending* (a resumed run's saved `Asked`), return it and
    call no model.

    *memory_dir*, *catalog* and *log_root* default to multiplai's own
    (`Paths.memory_dir`, `<catalogs_dir>/memory.json`, `<data_dir>/decisions`).

    Raises:
        ValueError: the mode is `ask` (a person decides), or an option names
            an operational `action` (outside the module's scope).
    """
    if pending is not None:
        return pending
    if settings.mode != "auto":
        raise ValueError(
            f"decisions mode is {settings.mode}: a person decides {question.stop}"
            + (f" ({settings.error})" if settings.error else "")
        )
    acting = [o.id for o in question.options if o.action]
    if acting:
        raise ValueError(
            f"option(s) {', '.join(acting)} name an operational action; "
            "decisions decide what, how and why, never an operation"
        )
    memory: list[Any] = []
    if settings.memory and settings.memory_files:
        from .decision_memory import memory_sections

        memory = memory_sections(
            question.text + " " + question.context,
            settings.memory_files,
            memory_dir=memory_dir,
            catalog=catalog,
        )
    past: list[Any] = []
    if settings.past:
        from .decision_log import similar

        past = similar(question, scope=settings.past_scope, root=log_root)
    prompt = render_question_prompt(question, memory=memory, past=past)
    models = list(settings.models)
    answers = list(
        await asyncio.gather(*(_answer(question, m, prompt, call) for m in models))
    )
    groups, (match_model, match_usd, match_why) = await group_answers(
        question,
        answers,
        models=models,
        match_model=settings.comparison_model,
        call=call,
    )
    picks = {a.model: str(a.option) for a in answers if a.error is None}
    outcome, taken, reason = quorum(
        models,
        groups,
        recommended=question.recommended,
        kind=question.kind,
        picks=picks,
    )
    order = [*models, RECOMMENDED]
    decision = _decision(
        question,
        answers=answers,
        taken=taken,
        outcome=outcome,
        why=reason,
        groups=[sorted(g, key=order.index) for g in groups],
        match_model=match_model,
        match_usd=match_usd,
        match_why=match_why,
        memory=[
            MemoryUse(s.file, s.heading, len(s.text), s.score, s.sha256) for s in memory
        ],
        past=[PastUse(p.id, p.score, p.decided_by) for p in past],
    )
    return Asked(reserve_id(path), decision)


def undecided(question: Question, path: Path, why: str = "") -> Asked:
    """A decision a person takes (mode `ask`, `--manual`): no model call,
    `taken: none`, under a D<n> reserved in *path*, so it is recorded like
    every other decision."""
    return Asked(
        reserve_id(path),
        _decision(
            question,
            answers=(),
            taken=None,
            outcome="stop",
            why=why or "a person decides (decisions mode ask)",
        ),
    )


def taken_answer(decision: Decision) -> str:
    """The answer *decision* took, as text: the option's text (closed), the
    majority's or the recommendation's text (open); empty at a stop."""
    if decision.taken is None:
        return ""
    if decision.kind != "open":
        option = next((o for o in decision.options if o.id == decision.taken), None)
        return option.text if option else decision.taken
    if decision.taken == RECOMMENDED:
        return decision.recommended
    group = max(decision.groups, key=lambda g: len(set(g) - {RECOMMENDED}), default=())
    voters = set(group)
    for a in decision.answers:
        if a.model in voters and a.error is None:
            return a.text
    return next((a.text for a in decision.answers if a.error is None), "")


def write_decision(
    path: Path,
    asked: Asked,
    *,
    tool: str,
    commit: str = "",
    undo: str = "",
    keep_days: int = DEFAULT_PAST_KEEP_DAYS,
    now: datetime | None = None,
    log_root: Path | None = None,
) -> tuple[bool, bool]:
    """Write *asked* as an entry in *path* (decisions.md), with the commit
    that applied it and the command that undoes it, and as one line of the
    global log. *tool* names the writer (`pm-spec 0.38.0`). Each write is
    skipped when it is already there (a resumed run writing it again);
    returns whether each was written."""
    from .decision_log import append_decision

    decision = dataclasses.replace(asked.decision, commit=commit, undo=undo)
    wrote_entry = append_entry(path, render_entry(decision, asked.n, now))
    wrote_line = append_decision(
        dataclasses.replace(asked, decision=decision),
        tool=tool,
        keep_days=keep_days,
        now=now,
        root=log_root,
    )
    return wrote_entry, wrote_line
