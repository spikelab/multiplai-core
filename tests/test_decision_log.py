"""The global decision log (`multiplai_core.decision_log`)."""

import json
from datetime import UTC, datetime

from multiplai_core import decision_log as L
from multiplai_core import runs
from multiplai_core.decisions import Asked, Decision, ModelAnswer, Option, Question

NOW = datetime(2026, 12, 16, 9, 0, 0, tzinfo=UTC)
KEEP = 365


def question(
    text="Should the export include archived rows?", repo="shop", branch="feat-x"
):
    return Question(
        stop="questions",
        text=text,
        kind="closed",
        options=[Option("yes", "include them"), Option("no", "leave them out")],
        recommended="no",
        repo=repo,
        branch=branch,
        change=branch,
    )


def asked(q, n=1, outcome="taken", taken="yes"):
    d = Decision(
        stop=q.stop,
        question=q.text,
        options=q.options,
        recommended=q.recommended,
        answers=[ModelAnswer("m1", taken, False, "archived rows matter")]
        if taken
        else [],
        taken=taken,
        outcome=outcome,
        kind=q.kind,
        repo=q.repo,
        branch=q.branch,
        change=q.change,
        digest=q.digest,
    )
    return Asked(n, d)


def lines(root):
    return [
        json.loads(x)
        for p in sorted(root.glob("*.jsonl"))
        for x in p.read_text().splitlines()
    ]


def test_a_decision_is_one_line_and_written_once(tmp_path):
    a = asked(question())
    assert L.append_decision(a, tool="t 1", keep_days=KEEP, now=NOW, root=tmp_path)
    assert not L.append_decision(a, tool="t 1", keep_days=KEEP, now=NOW, root=tmp_path)
    (rec,) = lines(tmp_path)
    assert rec["type"] == "decision" and rec["id"] == "shop/feat-x#D1"
    assert rec["answer"] == "include them" and rec["decided_by"] == "quorum"
    assert (tmp_path / "2026-12.jsonl").is_file()


def test_a_correction_is_written_once(tmp_path):
    kw = {
        "how": "answer",
        "answer": "leave them out",
        "keep_days": KEEP,
        "now": NOW,
        "root": tmp_path,
    }
    assert L.append_correction("shop/feat-x#D1", **kw)
    assert not L.append_correction("shop/feat-x#D1", **kw)
    assert L.append_correction("shop/feat-x#D1", **{**kw, "how": "undo", "answer": ""})
    assert [r["how"] for r in lines(tmp_path)] == ["answer", "undo"]


def test_a_line_written_last_month_is_not_written_again_this_month(tmp_path):
    """Review finding M12: a run resumed after the month changed writes its
    decision and its correction once, not once per month file."""
    a = asked(question())
    nxt = datetime(2027, 1, 2, tzinfo=UTC)
    kw = {"how": "answer", "answer": "x", "keep_days": KEEP, "root": tmp_path}
    assert L.append_decision(a, tool="t", keep_days=KEEP, now=NOW, root=tmp_path)
    assert L.append_correction("shop/feat-x#D1", now=NOW, **kw)
    assert not L.append_decision(a, tool="t", keep_days=KEEP, now=nxt, root=tmp_path)
    assert not L.append_correction("shop/feat-x#D1", now=nxt, **kw)
    assert len(lines(tmp_path)) == 2


def test_a_correction_must_say_how(tmp_path):
    import pytest

    with pytest.raises(ValueError):
        L.append_correction(
            "x#D1", how="edit", answer="", keep_days=KEEP, root=tmp_path
        )


def test_a_new_month_file_prunes_old_ones(tmp_path):
    (tmp_path / "2025-10.jsonl").write_text("{}\n")
    (tmp_path / "2025-12.jsonl").write_text("{}\n")
    (tmp_path / "notes.jsonl").write_text("{}\n")
    L.append_decision(
        asked(question()), tool="t", keep_days=365, now=NOW, root=tmp_path
    )
    names = sorted(p.name for p in tmp_path.glob("*.jsonl"))
    assert names == ["2025-12.jsonl", "2026-12.jsonl", "notes.jsonl"]


def test_the_default_root_is_under_the_data_dir_and_gitignored(tmp_path, monkeypatch):
    monkeypatch.setattr(runs, "_data_dir", lambda: tmp_path)
    assert L.log_root() == tmp_path / "decisions"
    assert (tmp_path / ".gitignore").read_text() == "*\n"


def test_read_records_stops_at_its_limits(tmp_path):
    for month in ("2026-10", "2026-11", "2026-12"):
        (tmp_path / f"{month}.jsonl").write_text(
            "\n".join(json.dumps({"month": month, "i": i}) for i in range(3))
            + "\nnot json\n"
        )
    got = L.read_records(tmp_path, max_files=2, max_lines=4)
    assert [(r["month"], r["i"]) for r in got] == [
        ("2026-12", 2),
        ("2026-12", 1),
        ("2026-12", 0),
        ("2026-11", 2),
    ]


def test_similar_keeps_to_the_same_repo_unless_scope_is_all(tmp_path):
    other = asked(question(repo="billing", branch="feat-b"))
    L.append_decision(other, tool="t", keep_days=KEEP, now=NOW, root=tmp_path)
    q = question(branch="feat-z")
    assert L.similar(q, root=tmp_path) == []
    (p,) = L.similar(q, scope="all", root=tmp_path)
    assert p.id == "billing/feat-b#D1" and p.answer == "include them"


def test_similar_skips_a_model_answer_to_the_same_question_in_the_same_change(tmp_path):
    q = question()
    L.append_decision(asked(q), tool="t", keep_days=KEEP, now=NOW, root=tmp_path)
    assert L.similar(q, root=tmp_path) == []
    L.append_correction(
        "shop/feat-x#D1",
        how="answer",
        answer="leave them out",
        why="a person said so",
        keep_days=KEEP,
        now=NOW,
        root=tmp_path,
    )
    (p,) = L.similar(q, root=tmp_path)
    assert (p.answer, p.decided_by, p.why) == (
        "leave them out",
        "person",
        "a person said so",
    )


def test_similar_skips_a_model_answer_in_the_same_change_that_is_the_recommendation(
    tmp_path,
):
    """Review finding M11: an earlier model-made decision of the same change
    (another stop, another question) whose answer is this question's
    recommendation is that recommendation in disguise: never shown."""
    first = Question(
        stop="interview",
        text="Should the export include archived rows at all?",
        kind="open",
        recommended="Include them",
        repo="shop",
        branch="feat-x",
        change="feat-x",
    )
    d = asked(first, taken="majority")
    d = Asked(
        1,
        Decision(
            **{
                **d.decision.__dict__,
                "options": (),
                "answers": [
                    ModelAnswer("m1", "", False, "w", text="include archived rows")
                ],
            }
        ),
    )
    L.append_decision(d, tool="t", keep_days=KEEP, now=NOW, root=tmp_path)
    later = Question(
        stop="questions",
        text="Should the export include archived rows?",
        kind="open",
        recommended="Include  ARCHIVED rows",
        repo="shop",
        branch="feat-x",
        change="feat-x",
    )
    assert L.similar(later, root=tmp_path, min_score=1) == []
    other = Question(**{**later.__dict__, "recommended": "leave them out"})
    assert [p.id for p in L.similar(other, root=tmp_path, min_score=1)] == [
        "shop/feat-x#D1"
    ]


def test_similar_ranks_person_decisions_first_and_drops_weak_matches(tmp_path):
    base = question(branch="feat-a")
    L.append_decision(
        asked(base, n=1), tool="t", keep_days=KEEP, now=NOW, root=tmp_path
    )
    L.append_decision(
        asked(base, n=2), tool="t", keep_days=KEEP, now=NOW, root=tmp_path
    )
    L.append_correction(
        "shop/feat-a#D2",
        how="answer",
        answer="leave them out",
        keep_days=KEEP,
        now=NOW,
        root=tmp_path,
    )
    weak = question(text="Rename the colour column?", branch="feat-c")
    L.append_decision(
        asked(weak, n=1), tool="t", keep_days=KEEP, now=NOW, root=tmp_path
    )
    got = L.similar(
        question(text="Include archived rows in the export file?", branch="feat-q"),
        root=tmp_path,
    )
    assert [p.id for p in got] == ["shop/feat-a#D2", "shop/feat-a#D1"]
    assert got[0].score == 2 * got[1].score


def test_a_stop_with_no_correction_has_no_answer_to_show(tmp_path):
    L.append_decision(
        asked(question(branch="feat-a"), outcome="stop", taken=None),
        tool="t",
        keep_days=KEEP,
        now=NOW,
        root=tmp_path,
    )
    assert L.similar(question(branch="feat-b"), root=tmp_path) == []
