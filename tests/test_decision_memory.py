"""The memory sections a decision's prompt may hold (`multiplai_core.decision_memory`)."""

import json

from multiplai_core import decision_memory as M

QUESTION = "Should an overdue library book block new loans until it is returned?"


def memory(tmp_path):
    root = tmp_path / "memory"
    root.mkdir()
    (root / "library.md").write_text(
        "# Billing\n\nIntro text.\n\n"
        "## Loans\nAn overdue library book blocks new loans until it is returned.\n\n"
        "## Shelves\nShelves are numbered per floor.\n"
    )
    (root / "secret.md").write_text(
        "## Loans\noverdue library book blocks new loans returned\n"
    )
    (tmp_path / "outside.md").write_text(
        "## Loans\noverdue library book blocks new loans\n"
    )
    return root


def test_no_files_listed_means_nothing_is_read(tmp_path, monkeypatch):
    root = memory(tmp_path)
    opened = []
    real = M.Path.read_text
    monkeypatch.setattr(
        M.Path,
        "read_text",
        lambda self, *a, **k: opened.append(self) or real(self, *a, **k),
    )
    assert (
        M.memory_sections(QUESTION, [], memory_dir=root, catalog=tmp_path / "c.json")
        == []
    )
    assert opened == []


def test_only_listed_files_are_read(tmp_path):
    root = memory(tmp_path)
    got = M.memory_sections(
        QUESTION, ["library.md"], memory_dir=root, catalog=tmp_path / "c.json"
    )
    assert [(s.file, s.heading) for s in got] == [("library.md", "Loans")]
    assert all(s.file != "secret.md" for s in got)


def test_a_path_outside_the_memory_dir_is_skipped(tmp_path):
    root = memory(tmp_path)
    got = M.memory_sections(
        QUESTION,
        ["../outside.md", "nope.md"],
        memory_dir=root,
        catalog=tmp_path / "none.json",
    )
    assert got == []


def test_the_catalog_adds_to_a_file_score(tmp_path):
    root = memory(tmp_path)
    catalog = tmp_path / "memory.json"
    catalog.write_text(
        json.dumps(
            {
                "entries": [
                    {
                        "source": "library.md",
                        "intent_domains": ["shelves numbered"],
                        "keywords": ["floor"],
                    }
                ]
            }
        )
    )
    q = "How are shelves numbered on each floor?"
    got = M.memory_sections(q, ["library.md"], memory_dir=root, catalog=catalog)
    assert got[0].heading == "Shelves" and got[0].score >= 4


def test_the_size_cap_cuts_the_first_and_skips_the_rest(tmp_path):
    root = tmp_path / "memory"
    root.mkdir()
    body = "overdue library book blocks new loans returned " * 300
    (root / "big.md").write_text(f"## One\n{body}\n## Two\n{body}\n")
    got = M.memory_sections(
        QUESTION,
        ["big.md"],
        memory_dir=root,
        catalog=tmp_path / "none.json",
        max_chars=6000,
    )
    assert len(got) == 1
    assert got[0].text.endswith("[cut at the size limit]")
    assert len(got[0].text) <= 6000 + len("\n[cut at the size limit]")


def test_k_and_min_score_bound_the_pick(tmp_path):
    root = memory(tmp_path)
    got = M.memory_sections(
        QUESTION,
        ["library.md", "secret.md"],
        memory_dir=root,
        catalog=tmp_path / "none.json",
        k=1,
    )
    assert len(got) == 1
    assert (
        M.memory_sections(
            "zebra", ["library.md"], memory_dir=root, catalog=tmp_path / "none.json"
        )
        == []
    )


def test_words_drop_short_words_and_stopwords():
    assert M.words("The cat and THE loan-limit, as of now") == {"cat", "loan-limit"}
