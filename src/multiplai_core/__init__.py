"""multiplai-core — shared library for the Multiplai Claude Code plugins.

One source of truth for path resolution, config loading, logging, and the
model client. Every Multiplai plugin imports from here instead of vendoring
its own copy.

The asyncio-heavy modules (``agent_runner``, ``aio``, ``model_client``) are
imported lazily via PEP 562: a hook that only needs a path, an option, or a
``log_event`` no longer pays for ``asyncio`` at import time. Every public
name still resolves through ``from multiplai_core import X`` exactly as
before — the import just happens on first use.
"""

from typing import TYPE_CHECKING

from .banks import (
    BANK_MODES,
    BANKS_FILENAME,
    DEFAULT_SHARED_MODE,
    OWNED_MODE,
    PERSONAL_BANK,
    PERSONAL_MODE,
    MemoryBank,
    bank_ref,
    is_bank_name,
    load_banks,
    parse_bank_ref,
    personal_bank,
    split_bank_ref,
)
from .config import (
    load_config,
    load_yaml,
    read_memory_files,
    read_session_state,
    save_yaml,
    write_session_state,
)
from .env import (
    CURRENT_MODEL,
    DEFAULT_PROVIDER,
    EFFORT_TIERS,
    KNOWN_EFFORTS,
    ModelSpec,
    env_candidates,
    find_project_root,
    load_env,
    load_multiplai_conf,
    parse_model_spec,
    pick_effort,
    pick_model,
    pick_model_spec,
    resolve_effort,
    resolve_model,
    resolve_model_spec,
)
from .log_utils import (
    HookRun,
    hook_run,
    log_event,
    resolve_level,
    retention_days,
    setup_logging,
)

# NB: do not re-export the `paths` singleton here — binding the name `paths`
# in the package namespace would shadow the `multiplai_core.paths` submodule.
# Import the singleton explicitly via `from multiplai_core.paths import paths`.
from .paths import Paths, get_paths
from .plugin_options import (
    OPTION_PREFIX,
    option,
    option_bool,
    option_float,
    option_int,
    option_present,
    option_var,
)
from .session import (
    default_effort,
    default_effort_source,
    default_model,
    default_model_source,
    pin_session_settings,
    session_effort,
    session_model,
)
from .text import extract_json
from .untrusted import (
    bracket_notice,
    contains_injection,
    defang,
    fence,
    markdown_notice,
)

if TYPE_CHECKING:  # pragma: no cover — for type checkers only; runtime is lazy
    from . import decision_log, decision_memory, decisions, runs, second_model
    from .agent_runner import (
        MAX_PROMPT_BYTES,
        TOOL_UNIVERSE,
        AgentRunError,
        AgentRunResult,
        AgentRunTimeout,
        AgentUsage,
        ToolCall,
        UnknownAgentBackendError,
        UsageLimitError,
        deny_list,
        is_usage_limit,
        register_agent_backend,
        registered_agent_backends,
        run_agent,
    )
    from .aio import hard_timeout, swallow_task_result
    from .budget import BudgetExceededError, SpendLedger
    from .checkpoint import load_model, save_model
    from .citations import (
        GIT_ARGV,
        check_quote,
        file_at,
        git_env,
        lines_at,
        normalise_ws,
    )
    from .model_client import (
        DEFAULT_MAX_TOKENS,
        DEFAULT_MODEL,
        AgentSDKClient,
        AnthropicAPIClient,
        ModelClient,
        ModelResponse,
        SDKQueryError,
        UnknownProviderError,
        create_client,
        create_client_for,
        detect_client_type,
        register_provider,
        registered_providers,
        unregister_provider,
    )
    from .progress import ProgressWriter
    from .specs import (
        CHANGE_META_FILE,
        SPEC_STATUS_DRAFT,
        SPEC_STATUS_READY,
        RequirementBlock,
        ScenarioBlock,
        apply_delta,
        archive_change,
        archived_change_dirs,
        capabilities,
        change_root,
        clear_spec_issues,
        component_dirs,
        expected_capabilities,
        is_ready,
        mark_draft,
        mark_ready,
        merge_delta_requirements,
        normalize_change_name,
        parse_requirements,
        read_change_meta,
        requirement_texts,
        set_spec_issues,
        spec_files,
        spec_revision,
        split_capabilities,
        valid_requirement,
        valid_requirement_text,
        valid_specs_text,
        write_change_meta,
    )
    from .stage_config import check_effort, coerce_int, conf_value, read_yaml_mapping
    from .structured import StructuredAnswerError, parse_answer, reformat_prompt

# Which lazily-imported submodule serves each deferred public name. The three
# module names themselves are included so `multiplai_core.agent_runner` (and
# `.aio`, `.model_client`) keep working after a bare `import multiplai_core`
# — the eager `from .agent_runner import …` this replaces bound the submodule
# attribute as a side effect. No other submodule was ever bound that way, so
# none is listed here: `from multiplai_core.costing import …` imports the
# submodule directly and never reaches `__getattr__`. The pipeline modules
# (`budget`, `checkpoint`, `progress`, `stage_config`, `structured`,
# `citations`, `specs`) are the exception: they are listed by module name too, because
# `budget`'s ContextVar helpers are public API spelled
# `multiplai_core.budget.start(...)`, and `citations.file_at.cache_clear()` is
# how a caller drops the cached file text.
#
# This map is a THIRD list that must agree with `__all__` and the
# TYPE_CHECKING block above. Type checkers validate those two; only
# tests/test_package_api.py validates this one, and without it a missing entry
# is an ImportError for a public name that the whole suite passes straight
# over.
_LAZY_ATTRS: dict[str, str] = {
    **dict.fromkeys(
        (
            "run_agent",
            "AgentRunResult",
            "AgentRunError",
            "AgentRunTimeout",
            "AgentUsage",
            "MAX_PROMPT_BYTES",
            "TOOL_UNIVERSE",
            "deny_list",
            "ToolCall",
            "UnknownAgentBackendError",
            "register_agent_backend",
            "registered_agent_backends",
            "UsageLimitError",
            "is_usage_limit",
            "agent_runner",
        ),
        "agent_runner",
    ),
    **dict.fromkeys(("hard_timeout", "swallow_task_result", "aio"), "aio"),
    **dict.fromkeys(
        (
            "create_client",
            "detect_client_type",
            "ModelClient",
            "ModelResponse",
            "AgentSDKClient",
            "AnthropicAPIClient",
            "SDKQueryError",
            "DEFAULT_MODEL",
            "DEFAULT_MAX_TOKENS",
            "create_client_for",
            "register_provider",
            "unregister_provider",
            "registered_providers",
            "UnknownProviderError",
            "model_client",
        ),
        "model_client",
    ),
    **dict.fromkeys(("SpendLedger", "BudgetExceededError", "budget"), "budget"),
    **dict.fromkeys(("save_model", "load_model", "checkpoint"), "checkpoint"),
    **dict.fromkeys(
        (
            "check_quote",
            "file_at",
            "lines_at",
            "normalise_ws",
            "GIT_ARGV",
            "git_env",
            "citations",
        ),
        "citations",
    ),
    **dict.fromkeys(("ProgressWriter", "progress"), "progress"),
    **dict.fromkeys(
        (
            "conf_value",
            "read_yaml_mapping",
            "coerce_int",
            "check_effort",
            "stage_config",
        ),
        "stage_config",
    ),
    **dict.fromkeys(
        ("parse_answer", "reformat_prompt", "StructuredAnswerError", "structured"),
        "structured",
    ),
    **dict.fromkeys(
        (
            "CHANGE_META_FILE",
            "SPEC_STATUS_DRAFT",
            "SPEC_STATUS_READY",
            "RequirementBlock",
            "ScenarioBlock",
            "apply_delta",
            "archive_change",
            "archived_change_dirs",
            "capabilities",
            "change_root",
            "clear_spec_issues",
            "component_dirs",
            "expected_capabilities",
            "is_ready",
            "mark_draft",
            "mark_ready",
            "merge_delta_requirements",
            "normalize_change_name",
            "parse_requirements",
            "read_change_meta",
            "requirement_texts",
            "set_spec_issues",
            "spec_files",
            "spec_revision",
            "split_capabilities",
            "valid_requirement",
            "valid_requirement_text",
            "valid_specs_text",
            "write_change_meta",
            "specs",
        ),
        "specs",
    ),
    "runs": "runs",
    "decisions": "decisions",
    "decision_log": "decision_log",
    "decision_memory": "decision_memory",
    "second_model": "second_model",
}


def __getattr__(name: str):
    module_name = _LAZY_ATTRS.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    from importlib import import_module

    module = import_module(f".{module_name}", __name__)
    value = module if name == module_name else getattr(module, name)
    globals()[name] = value  # cache: __getattr__ runs at most once per name
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__) | set(_LAZY_ATTRS))


__version__ = "0.34.0"

__all__ = [
    # agent runner
    "run_agent",
    "AgentRunResult",
    "AgentRunError",
    "AgentRunTimeout",
    "AgentUsage",
    "ToolCall",
    "MAX_PROMPT_BYTES",
    "TOOL_UNIVERSE",
    "deny_list",
    "register_agent_backend",
    "registered_agent_backends",
    "UnknownAgentBackendError",
    "UsageLimitError",
    "is_usage_limit",
    # paths
    "Paths",
    "get_paths",
    # memory banks
    "BANKS_FILENAME",
    "BANK_MODES",
    "DEFAULT_SHARED_MODE",
    "OWNED_MODE",
    "PERSONAL_BANK",
    "PERSONAL_MODE",
    "MemoryBank",
    "bank_ref",
    "is_bank_name",
    "load_banks",
    "parse_bank_ref",
    "personal_bank",
    "split_bank_ref",
    # plugin options
    "OPTION_PREFIX",
    "option",
    "option_bool",
    "option_float",
    "option_int",
    "option_present",
    "option_var",
    # config
    "load_config",
    "load_yaml",
    "save_yaml",
    "read_memory_files",
    "read_session_state",
    "write_session_state",
    # logging
    "setup_logging",
    "log_event",
    "hook_run",
    "HookRun",
    "resolve_level",
    "retention_days",
    # model client
    "create_client",
    "detect_client_type",
    "ModelClient",
    "ModelResponse",
    "AgentSDKClient",
    "AnthropicAPIClient",
    "SDKQueryError",
    "DEFAULT_MODEL",
    "DEFAULT_MAX_TOKENS",
    # provider seam
    "create_client_for",
    "register_provider",
    "unregister_provider",
    "registered_providers",
    "UnknownProviderError",
    "ModelSpec",
    "parse_model_spec",
    "pick_model_spec",
    "resolve_model_spec",
    "DEFAULT_PROVIDER",
    # async helpers
    "hard_timeout",
    "swallow_task_result",
    # env / config loading
    "load_env",
    "env_candidates",
    "find_project_root",
    "load_multiplai_conf",
    "resolve_model",
    "resolve_effort",
    "pick_model",
    "pick_effort",
    "EFFORT_TIERS",
    "KNOWN_EFFORTS",
    "CURRENT_MODEL",
    # session defaults: the model/effort for a step no config names
    "session_model",
    "session_effort",
    "pin_session_settings",
    "default_model",
    "default_effort",
    "default_model_source",
    "default_effort_source",
    # text
    "extract_json",
    # untrusted content
    "defang",
    "fence",
    "contains_injection",
    "markdown_notice",
    "bracket_notice",
    # pipeline primitives: structured answers, spend ledger, checkpoint,
    # progress file, per-stage config
    "parse_answer",
    "reformat_prompt",
    "StructuredAnswerError",
    "SpendLedger",
    "BudgetExceededError",
    "save_model",
    "load_model",
    "ProgressWriter",
    "conf_value",
    "read_yaml_mapping",
    "coerce_int",
    "check_effort",
    # citation check: does path:line at a commit contain a quote
    "check_quote",
    "file_at",
    "lines_at",
    "normalise_ws",
    "GIT_ARGV",
    "git_env",
    # the specs/ directory format: requirement files, registry merge,
    # archive, and the ready record in .change.yaml
    "CHANGE_META_FILE",
    "SPEC_STATUS_DRAFT",
    "SPEC_STATUS_READY",
    "RequirementBlock",
    "ScenarioBlock",
    "apply_delta",
    "archive_change",
    "archived_change_dirs",
    "capabilities",
    "change_root",
    "clear_spec_issues",
    "component_dirs",
    "expected_capabilities",
    "is_ready",
    "mark_draft",
    "mark_ready",
    "merge_delta_requirements",
    "normalize_change_name",
    "parse_requirements",
    "read_change_meta",
    "requirement_texts",
    "set_spec_issues",
    "spec_files",
    "spec_revision",
    "split_capabilities",
    "valid_requirement",
    "valid_requirement_text",
    "valid_specs_text",
    "write_change_meta",
    # one line per pipeline run in <data_dir>/runs.jsonl, read by the viewers
    "runs",
    # the decision process: models decide a question without a person
    "decisions",
    # the global decision log under <data_dir>/decisions/
    "decision_log",
    # the memory sections a decision's prompt may hold
    "decision_memory",
    # the optional model beside Claude, for cross-reviews and decisions
    "second_model",
    "__version__",
]
