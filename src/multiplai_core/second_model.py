"""An optional model beside Claude, for cross-reviews and decisions.

Every multiplai tool works with Claude alone. A person who wants a model of
another vendor to review or to vote as well names it once, in the environment
or above the first section of multiplai.conf:

    MULTIPLAI_SECOND_MODEL=pi:<model>@<provider>
    SECOND_MODEL="pi:<model>@<provider>"

It runs through Pi (`multiplai_core.pi`, reached by `agent_runner`), which the
person installs and logs in. Two logins are supported: ChatGPT
(`pi:gpt-6.3-astra@openai-codex`) and OpenRouter, for DeepSeek, Gemini and
others (`pi:deepseek/deepseek-v4-pro@openrouter`).

Nothing is guessed from what is installed: with the setting unset, no code
and no prompt leaves for another vendor, also where Pi is logged in.
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Mapping
from typing import NamedTuple

from .env import load_multiplai_conf

SECOND_MODEL_ENV = "MULTIPLAI_SECOND_MODEL"
SECOND_MODEL_KEY = "SECOND_MODEL"
CHATGPT, OPENROUTER = PROVIDERS = ("openai-codex", "openrouter")
_PI_BIN_ENV = "MULTIPLAI_PI_BIN"  # as `pi.backend` reads it, not imported here
_PI_TIMEOUT_S = 30


class SecondModel(NamedTuple):
    """The model a person named. *problem* says why it cannot run here, "" when it can. A
    review then goes on with Claude and says why; a decision is left to a person."""

    spec: str
    problem: str = ""


def pi_command() -> str:
    """The Pi program: `MULTIPLAI_PI_BIN`, else `pi` on PATH."""
    return os.environ.get(_PI_BIN_ENV, "").strip() or "pi"


def problem(spec: str) -> str:
    """Why *spec* cannot run on this machine as the second model, or "".

    Pi itself is asked, in 0.2 s and without a model call: it lists only the models it has
    a login for, wherever that login is kept. The name must be in the list exactly, since a
    run would quietly take the model with the closest name instead.
    """
    from .agent_runner import _hook_session_dir

    model, _, provider = spec.removeprefix("pi:").rpartition("@")
    odd = model.startswith("-") or any(c.isspace() for c in spec)
    if not spec.startswith("pi:") or not model or odd:
        return f"{spec!r} is not pi:<model>@<provider>"
    if provider not in PROVIDERS:
        return (
            f"{provider!r} is not a supported provider; use {OPENROUTER} or {CHATGPT}"
        )
    pi = pi_command()
    try:
        # As a run starts it: without the person's extensions, and in the folder a run
        # with none given starts in, so that a relative path means the same.
        done = subprocess.run(
            [pi, "--no-extensions", "--list-models", model],
            cwd=_hook_session_dir(),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=_PI_TIMEOUT_S,
            check=False,
        )
    except FileNotFoundError:
        return f"the Pi program ({pi}) is not installed"
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as e:
        return f"the Pi program ({pi}) did not answer ({type(e).__name__})"
    if done.returncode:
        return (
            f"the Pi program ({pi}) failed to list its models (exit {done.returncode})"
        )
    if [provider, model] in [line.split()[:2] for line in done.stdout.splitlines()]:
        return ""
    key = " or set OPENROUTER_API_KEY," if provider == OPENROUTER else ""
    return (
        f"Pi has no login for {provider}, or no model with exactly this name: run "
        f"`pi auth login {provider}` (in an older Pi, `/login`),{key} then look the name up with `pi --list-models`"
    )


def second_model(conf: Mapping | None = None) -> SecondModel | None:
    """The second model a person named, or None when they named none. *conf* is
    `load_multiplai_conf()`'s answer, read when None."""
    spec = os.environ.get(SECOND_MODEL_ENV, "").strip()
    if not spec:
        conf = load_multiplai_conf() if conf is None else conf
        spec = str(conf.get(SECOND_MODEL_KEY) or "").strip()
    return SecondModel(spec, problem(spec)) if spec else None
