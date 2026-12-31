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

import json
import os
import shutil
from collections.abc import Mapping
from pathlib import Path
from typing import NamedTuple

from .env import load_multiplai_conf

SECOND_MODEL_ENV = "MULTIPLAI_SECOND_MODEL"
SECOND_MODEL_KEY = "SECOND_MODEL"
CHATGPT, OPENROUTER = PROVIDERS = ("openai-codex", "openrouter")
_PI_BIN_ENV = "MULTIPLAI_PI_BIN"  # as `pi.backend` reads it, not imported here
_PI_DIR_ENV = "PI_CODING_AGENT_DIR"  # Pi's own
_OPENROUTER_KEY_ENV = "OPENROUTER_API_KEY"  # Pi's own


class SecondModel(NamedTuple):
    """The model a person named. *problem* says why it cannot run here, "" when
    it can; a tool then goes on without it and tells the person."""

    spec: str
    problem: str = ""


def pi_command() -> str:
    """The Pi program: `MULTIPLAI_PI_BIN`, else `pi` on PATH."""
    return os.environ.get(_PI_BIN_ENV, "").strip() or "pi"


def _logged_in(provider: str) -> bool:
    """Pi holds a login for *provider*. No value of it is kept or shown."""
    if provider == OPENROUTER and os.environ.get(_OPENROUTER_KEY_ENV, "").strip():
        return True
    folder = os.environ.get(_PI_DIR_ENV, "").strip() or "~/.pi/agent"
    try:
        text = (Path(folder).expanduser() / "auth.json").read_text(encoding="utf-8")
        logins = json.loads(text)
    except (OSError, ValueError):
        return False
    return isinstance(logins, dict) and bool(logins.get(provider))


def problem(spec: str) -> str:
    """Why *spec* cannot run on this machine as the second model, or ""."""
    model, _, provider = spec.removeprefix("pi:").rpartition("@")
    if not spec.startswith("pi:") or not model or any(c.isspace() for c in spec):
        return f"{spec!r} is not pi:<model>@<provider>"
    if provider not in PROVIDERS:
        return (
            f"{provider!r} is not a supported provider; use {OPENROUTER} or {CHATGPT}"
        )
    if shutil.which(pi_command()) is None:
        return f"the Pi program ({pi_command()}) is not installed"
    if not _logged_in(provider):
        extra = f", or set {_OPENROUTER_KEY_ENV}" if provider == OPENROUTER else ""
        return f"Pi has no {provider} login: run `pi auth login {provider}`{extra}"
    return ""


def second_model(conf: Mapping | None = None) -> SecondModel | None:
    """The second model a person named, or None when they named none. *conf* is
    `load_multiplai_conf()`'s answer, read when None."""
    spec = os.environ.get(SECOND_MODEL_ENV, "").strip()
    if not spec:
        conf = load_multiplai_conf() if conf is None else conf
        spec = str(conf.get(SECOND_MODEL_KEY) or "").strip()
    return SecondModel(spec, problem(spec)) if spec else None
