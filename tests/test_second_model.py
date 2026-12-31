"""The optional model beside Claude. Pi is a stand-in; the logins are made up."""

import json

import pytest

from multiplai_core import second_model as sm
from multiplai_core.decisions import DecisionSettings, load_settings

ASTRA = "pi:gpt-6.3-astra@openai-codex"
DEEPSEEK = "pi:deepseek/deepseek-v4-pro@openrouter"
GEMINI = "pi:google/gemini-3-pro@openrouter"
SECRET = "made-up-value"


@pytest.fixture
def machine(tmp_path, monkeypatch):
    """A computer with only Claude: no Pi, no login and no setting."""
    for name in (sm.SECOND_MODEL_ENV, "MULTIPLAI_PI_BIN", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(tmp_path / "agent"))
    monkeypatch.setenv("CLAUDE_MULTIPLAI_HOME", str(tmp_path))

    class Machine:
        def pi(self, name="bin/pi"):
            file = tmp_path / name
            file.parent.mkdir(exist_ok=True)
            file.write_text("#!/bin/sh\nexit 9\n")
            file.chmod(0o755)
            return str(file)

        def login(self, *providers):
            (tmp_path / "agent").mkdir(exist_ok=True)
            logins = {p: {"key": SECRET} for p in providers}
            (tmp_path / "agent/auth.json").write_text(json.dumps(logins))

        def conf(self, text):
            (tmp_path / "multiplai.conf").write_text(text)

    return Machine()


def test_claude_alone_needs_no_setting(machine):
    assert sm.second_model() is None
    assert load_settings({}) == DecisionSettings(mode="auto", models=("opus", "fable"))


def test_a_logged_in_pi_turns_nothing_on(machine):
    machine.pi()
    machine.login("openai-codex", "openrouter")
    assert sm.second_model() is None
    assert load_settings({}).models == ("opus", "fable")


@pytest.mark.parametrize("spec", [ASTRA, DEEPSEEK, GEMINI])
def test_the_named_model_votes(machine, spec):
    machine.pi()
    machine.login(spec.rpartition("@")[2])
    machine.conf(f'SECOND_MODEL="{spec}"\n[decisions]\nMAX_ROUNDS=2\n')
    assert sm.second_model() == (spec, "")
    got = load_settings({})
    assert (got.mode, got.models, got.max_rounds) == ("auto", ("opus", spec), 2)


def test_the_settings_file_in_the_home_folder_is_read(machine, tmp_path, monkeypatch):
    """The only place someone without the kit or a workspace has for every project."""
    machine.pi()
    machine.login("openai-codex")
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
    machine.pi()
    machine.login("openai-codex", "openrouter")
    machine.conf(f"SECOND_MODEL={ASTRA}\n")
    monkeypatch.setenv(sm.SECOND_MODEL_ENV, DEEPSEEK)
    assert load_settings({}).models == ("opus", DEEPSEEK)
    assert load_settings({"models": ["opus", "sonnet"]}).models == ("opus", "sonnet")


def test_an_openrouter_key_in_the_environment_is_a_login(machine, monkeypatch):
    machine.pi()
    assert "pi auth login openrouter" in sm.problem(DEEPSEEK)
    monkeypatch.setenv("OPENROUTER_API_KEY", SECRET)
    assert sm.problem(DEEPSEEK) == ""
    assert "pi auth login openai-codex" in sm.problem(ASTRA)


def test_pi_is_found_where_the_setting_says(machine, monkeypatch):
    machine.login("openai-codex")
    assert "not installed" in sm.problem(ASTRA)
    assert load_settings({"models": ["opus", ASTRA]}).mode == "ask"
    monkeypatch.setenv("MULTIPLAI_PI_BIN", machine.pi("my-pi"))
    assert sm.problem(ASTRA) == ""
    assert load_settings({"models": ["opus", ASTRA]}).models == ("opus", ASTRA)


@pytest.mark.parametrize(
    ("spec", "why"),
    [
        ("gpt-6.3-astra", "is not pi:<model>@<provider>"),
        ("pi:gpt-6.3-astra", "is not pi:<model>@<provider>"),
        ("pi:gemini-3-pro@google", "use openrouter or openai-codex"),
        (ASTRA, "Pi has no openai-codex login"),
    ],
)
def test_a_model_that_cannot_run_leaves_the_decision_to_a_person(
    machine, monkeypatch, spec, why
):
    machine.pi()
    machine.login("openrouter")
    monkeypatch.setenv(sm.SECOND_MODEL_ENV, spec)
    named = sm.second_model()
    assert named.spec == spec and why in named.problem and SECRET not in named.problem
    got = load_settings({})
    assert got.mode == "ask" and why in got.error


@pytest.mark.parametrize("text", ["", "[]", "not json", '{"openai-codex": null}'])
def test_an_auth_file_without_the_login(machine, tmp_path, text):
    machine.pi()
    machine.login()
    (tmp_path / "agent/auth.json").write_text(text)
    assert "no openai-codex login" in sm.problem(ASTRA)
