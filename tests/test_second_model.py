"""The optional model beside Claude. Pi is a stand-in that lists models as Pi 1.12.0 does."""

import pytest

from multiplai_core import second_model as sm
from multiplai_core.decisions import DecisionSettings, load_settings
from multiplai_core.env import load_multiplai_conf

ASTRA = "pi:gpt-6.3-astra@openai-codex"
DEEPSEEK = "pi:deepseek/deepseek-v4-pro@openrouter"
GEMINI = "pi:google/gemini-3.1-pro-preview@openrouter"
ECHO = "echo '{}'"
HEAD = "provider  model  context  max-out  thinking  images"


@pytest.fixture
def machine(tmp_path, monkeypatch):
    """A computer with only Claude: no Pi, no login and no setting."""
    for name in (sm.SECOND_MODEL_ENV, "MULTIPLAI_PI_BIN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))
    monkeypatch.setenv("CLAUDE_MULTIPLAI_HOME", str(tmp_path))

    class Machine:
        def pi(self, *specs, name="bin/pi", body=None):
            """Install a Pi that has a login for *specs*' models."""
            rows = [s.removeprefix("pi:").rpartition("@") for s in specs]
            lines = [HEAD, *(f"{p}  {m}  1.0M  64K  yes  no" for m, _, p in rows)]
            text = "\n".join(lines) if rows else "No models available."
            file = tmp_path / name
            file.parent.mkdir(exist_ok=True)
            file.write_text(f"#!/bin/sh\n{body or ECHO.format(text)}\n")
            file.chmod(0o755)
            return str(file)

        def conf(self, text):
            (tmp_path / "multiplai.conf").write_text(text)

    return Machine()


def test_claude_alone_needs_no_setting(machine):
    assert sm.second_model() is None
    assert load_settings({}) == DecisionSettings(mode="auto", models=("opus", "fable"))


def test_a_logged_in_pi_turns_nothing_on(machine):
    machine.pi(ASTRA, DEEPSEEK)
    assert sm.second_model() is None
    assert load_settings({}).models == ("opus", "fable")


@pytest.mark.parametrize("spec", [ASTRA, DEEPSEEK, GEMINI])
def test_the_named_model_votes(machine, spec):
    machine.pi(spec)
    machine.conf(f'SECOND_MODEL="{spec}"\n[decisions]\nMAX_ROUNDS=2\n')
    assert sm.second_model() == (spec, "")
    got = load_settings({})
    assert (got.mode, got.models, got.max_rounds) == ("auto", ("opus", spec), 2)


def test_the_settings_file_in_the_home_folder_is_read(machine, tmp_path, monkeypatch):
    """The only place someone without the kit or a workspace has for every project."""
    machine.pi(ASTRA)
    monkeypatch.delenv("CLAUDE_MULTIPLAI_HOME")
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    home, project = tmp_path / "home", tmp_path / "project"
    (home / ".multiplai").mkdir(parents=True)
    project.mkdir()
    (home / ".multiplai/multiplai.conf").write_text(f"SECOND_MODEL={ASTRA}\n")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(project)
    assert sm.second_model() == (ASTRA, "")
    (project / ".env").write_text("")
    (project / "multiplai.conf").write_text(f"SECOND_MODEL={DEEPSEEK}\n")
    assert sm.second_model().spec == DEEPSEEK


def test_the_environment_wins_and_a_list_of_models_wins_over_both(machine, monkeypatch):
    machine.pi(ASTRA, DEEPSEEK)
    machine.conf(f"SECOND_MODEL={ASTRA}\n")
    monkeypatch.setenv(sm.SECOND_MODEL_ENV, DEEPSEEK)
    assert load_settings({}).models == ("opus", DEEPSEEK)
    assert load_settings({"models": ["opus", "sonnet"]}).models == ("opus", "sonnet")


def test_pi_is_found_where_the_setting_says(machine, monkeypatch):
    assert "not installed" in sm.problem(ASTRA)
    assert load_settings({"models": ["opus", ASTRA]}).mode == "ask"
    monkeypatch.setenv("MULTIPLAI_PI_BIN", machine.pi(ASTRA, name="my-pi"))
    assert sm.problem(ASTRA) == ""
    assert load_settings({"models": ["opus", ASTRA]}).models == ("opus", ASTRA)


def test_a_path_a_run_could_not_start_is_refused(machine, tmp_path, monkeypatch):
    """A run starts Pi in a folder of its own, where a relative path leads elsewhere."""
    machine.pi(ASTRA, name="my-pi")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MULTIPLAI_PI_BIN", "./my-pi")
    assert "not installed" in sm.problem(ASTRA)
    assert load_settings({"models": ["opus", ASTRA]}).mode == "ask"


def test_only_the_exact_name_counts(machine):
    machine.pi("pi:google/gemini-3-pro-image@openrouter", "pi:gpt-6.3-astra@other")
    assert "`pi --list-models`" in sm.problem("pi:google/gemini-3-pro@openrouter")
    assert "OPENROUTER_API_KEY" in sm.problem("pi:google/gemini-3-pro@openrouter")
    assert (
        "run `pi auth login openai-codex` (in an older Pi, `/login`), then"
        in sm.problem(ASTRA)
    )


def test_pi_is_asked_without_the_extensions_a_run_leaves_out(machine):
    row = "openai-codex gpt-6.3-astra"
    machine.pi(body=f'[ "$1" = --no-extensions ] || echo "{row}"')
    assert "no login for openai-codex" in sm.problem(ASTRA)


def test_a_pi_that_fails_is_a_problem_whatever_it_printed(machine):
    machine.pi(body='echo "openai-codex gpt-6.3-astra"; exit 9')
    assert "failed to list its models (exit 9)" in sm.problem(ASTRA)


def test_a_pi_that_hangs_is_a_problem(machine, monkeypatch):
    monkeypatch.setattr(sm, "_PI_TIMEOUT_S", 0.1)
    machine.pi(body="exec /bin/sleep 5")
    assert "did not answer (TimeoutExpired)" in sm.problem(ASTRA)


@pytest.mark.parametrize("damage", ["bytes", "folder"])
def test_a_home_settings_file_that_cannot_be_read_gives_the_defaults(
    tmp_path, monkeypatch, damage
):
    monkeypatch.delenv("CLAUDE_MULTIPLAI_HOME")
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    folder = tmp_path / ".multiplai"
    folder.mkdir()
    (folder / "multiplai.conf").write_bytes(b"SECOND_MODEL=x\n#\xff\n")
    if damage == "folder":
        folder.chmod(0)
    try:
        assert load_multiplai_conf() == {"_sections": {}}
    finally:
        folder.chmod(0o755)


@pytest.mark.parametrize(
    ("spec", "why"),
    [
        ("gpt-6.3-astra", "is not pi:<model>@<provider>"),
        ("pi:gpt-6.3-astra", "is not pi:<model>@<provider>"),
        ("pi:-x@openrouter", "is not pi:<model>@<provider>"),
        ("pi:gemini-3-pro@google", "use openrouter or openai-codex"),
        (ASTRA, "Pi has no login for openai-codex"),
    ],
)
def test_a_model_that_cannot_run_leaves_the_decision_to_a_person(
    machine, monkeypatch, spec, why
):
    machine.pi(DEEPSEEK)
    monkeypatch.setenv(sm.SECOND_MODEL_ENV, spec)
    named = sm.second_model()
    assert named.spec == spec and why in named.problem
    got = load_settings({})
    assert got.mode == "ask" and why in got.error
