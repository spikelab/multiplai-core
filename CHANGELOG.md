# Changelog

All notable changes to `multiplai-core` are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and
this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html)
with the pre-1.0 reading spelled out in
[README → Versioning and what a bump means](README.md#versioning-and-what-a-bump-means):
**a `0.x.0` minor bump may add and may break the public API; a `0.x.Y` patch bump
is fixes only and never breaks.** Read this file before taking a minor bump.

Entries are written for the **consumer** — a plugin author deciding whether to
move a PEP 723 pin. "Public API" means the names exported from `multiplai_core`
(its `__all__`); anything else is internal.

Sections start at `0.6.0`. Tags `v0.1`–`v0.5.2` predate this changelog and are
not backfilled; their contents are recoverable from `git log`.

## [Unreleased]

## [0.34.0] – 2027-01-02

### Changed

- **The `[sdk]` extra now requires `claude-agent-sdk>=0.2.199` (was `>=0.2.168`).** When
  the program ends before the SDK has stopped its CLI, 0.2.168 can leave behind a CLI that
  ignores SIGTERM. 0.2.199 stops it. What you must change: nothing, unless you pin
  `claude-agent-sdk` below 0.2.199 yourself; then the two no longer resolve together. The
  `<0.3` ceiling is unchanged.

### Fixed

- **Cancelling a default `run_agent` call stops its agent.** Only `restart=False` did;
  otherwise the CLI went on working, and spending, until the program ended. For both, the
  call now ends when the CLI has stopped: about 5 seconds for a busy one, 10 when it ignores
  SIGTERM, 20 at most. A second cancel ends that wait at once. The `pi` backend is unchanged.
- **`run_agent(component=...)` records the cost of every try.** When a run was retried, only
  the last try was in the cost ledger. There is now one record for each try the CLI reported
  a cost for, so one call can leave several. Totals go up; nothing is counted twice.

## [0.33.0] – 2026-12-31

### Added

- **`second_model`**: an optional model beside Claude, for cross-reviews and decisions.
  A person names it once, as `MULTIPLAI_SECOND_MODEL` or as `SECOND_MODEL=` above the first
  section of `multiplai.conf`. It is written `pi:<model>@<provider>` and runs through Pi,
  logged in with ChatGPT (`openai-codex`) or OpenRouter (`openrouter`). `second_model()`
  gives the name and, when it cannot run on this machine, why. It asks Pi, so any place Pi
  keeps a login counts, and a name Pi does not know exactly is refused.
- **`decisions.default_decision_models(second)`**: the models that decide when no setting
  lists them.

### Changed

- **`decisions.load_settings` works with Claude alone.** The default models were Opus and
  Astra, so without Pi every decision went to a person. They are now `opus` and `fable`, or
  `opus` and the second model when one is named. To keep Astra, set
  `SECOND_MODEL="pi:gpt-6.3-astra@openai-codex"`. A list in `MODELS=` or `decisions.models`
  works as before.

### Fixed

- **`load_multiplai_conf` reads `~/.multiplai/multiplai.conf`** when neither
  `CLAUDE_MULTIPLAI_HOME` nor `CLAUDE_CONFIG_DIR` is set and the project root has no
  `multiplai.conf`. A file it cannot read or decode gives the defaults. Before, someone with only Claude Code had no place to write a setting
  for every project. multiplai-context already read it there.
- `decisions.check_decision_models` looks for Pi where `MULTIPLAI_PI_BIN` says.

## [0.32.0] – 2026-12-30

### Added

- A memory bank can be declared with `mode: own`: a second folder of the same
  user's memory, which several environments can mount. `MemoryBank.is_owned` is
  true, `is_shared` is false and `accepts_direct_writes` is true. **Check any code
  that treats "not shared" as "the personal bank";** `is_personal` is the test for
  that. Its `remote` is not used. Existing configurations behave as before, except
  one that already said `own`, which was read as `propose`.
- `run_agent(restart=False)` starts the agent at most once. By default a
  connection error or HTTP 5xx still starts it again in the same folder for up
  to 15 minutes; set this when a second try must not see files the first one
  changed. The `AgentRunError` carries what the agent did in `.partial`. It
  cannot be combined with `max_attempts` above 1. A backend you registered with
  `register_agent_backend` gets `restart` only when a caller sets it.
- `AgentRunError.network_error` (the run failed on a connection error or HTTP
  5xx) and `AgentRunError.session_id`. The `pi` backend sets neither.

### Changed

- The `opus` and `sonnet` family names now expand to `claude-opus-5-6` and
  `claude-sonnet-5-6` (were the 5.5 IDs). An ID you write out in full is used
  as written.
- `anthropic` 2.x is now allowed (`>=0.122.0,<3.0`, was `<2.0`). With 2.x, the
  API-key client asks for API version `2026-10-21` and sends the key as
  `Authorization: Bearer` instead of `X-Api-Key`. Nothing to change unless you
  put a proxy that reads `X-Api-Key` in front of the API.

### Added

- Bundled list prices for `claude-opus-5-6` ($4/$20, cache read $0.20) and
  `claude-sonnet-5-6` ($2/$10, cache read $0.10), from
  <https://platform.claude.com/docs/en/about-claude/pricing.md>, read
  2026-12-24. Before this, the offline table priced `claude-opus-5-6` at the
  Claude Opus 5 rates, because it matched that entry by prefix.

### Fixed

- **A relative `WORKSPACE` counts as not set.** `WORKSPACE=ws` or `WORKSPACE=.` was
  read from the folder the process ran in, so memory, diary and state could land in
  a different folder on each run. The next rule now applies: a `.multiplai/`
  above the project, then `~/.multiplai`. State looks in the plugin's data folder first. **What to change:**
  write the full path; `~/…` still works. The `workspace_dir` option is read as before.
- `SECURITY.md` and three comments now say what the code does: plugins get the commit
  in the marketplace's `uv.lock`, the CLI's error stream is also written to the debug
  log, and with `past` on earlier decisions are shown to the deciding models.
- The bundled cache-read price of `claude-sonnet-5-5` is $0.10 per MTok, not
  the $0.20 the default multiplier gave.
- **A `pi:` run no longer loads instructions from the folder it works in, or
  your own Pi setup.** `AGENTS.md` and `CLAUDE.md` of a repository, its `.pi/`
  files, and your personal `SYSTEM.md`, skills, prompt templates, MCP servers
  and extensions used to load into every run; the Claude path never loaded
  their equivalents. `WebSearch` and `WebFetch` still work: core loads the
  `pi-web-access` package from Pi's own npm directory when they are asked for,
  and leaves Pi's extension discovery on for that run when the package is
  installed another way (which then needs Pi 1.0.4 or later, for `--no-mcp`).
  Pi's `llama.cpp` provider still works too. **What to change:** a provider that
  only one of your own Pi extensions registers is no longer found; put it in
  Pi's `models.json`.
- **A `pi:` run that stops at `max_turns` with work still pending raises
  `AgentRunError`** with the reason `Reached maximum number of turns (N)`, as the
  Claude path does, instead of returning half-finished work as a result. The
  text, files and usage so far are on `.partial`, and it is not retried. A run
  that gave its answer on its last allowed turn still returns normally.
- A brief provider error no longer ends a `pi:` run at its turn limit: a turn
  that failed is not counted, so Pi's own retry can finish.
- When Pi retries an answer that broke off halfway, the broken half is no longer
  in front of the real answer in `AgentRunResult.text`.
- A `pi:` run keeps only the latest streaming update of each message and tool
  call, so its memory no longer grows with every token streamed.

## [0.31.2] – 2026-12-17

### Added

- `Question.context_digest` identifies the question, options and inline evidence for replay. New decisions carry it through checkpoints and decisions.md; older entries read with an empty value. `Question.digest` still identifies related questions for past lookup.

### Fixed

- An open-answer comparison can join equivalent answers but no longer split exact matches, including matches with the recommendation.

## [0.31.1] – 2026-12-17

### Fixed

- **`reserve_id` could hand two processes the same D<n>.** The number was written to `<decisions.md>.lock` after the lock was released, so a second process sharing the decisions.md (two children of one epic) could read the emptied file and reserve the same number; the global log then kept only one of the two decisions. The number is now flushed and fsynced before the lock is released.
- **A resumed decision could be written twice.** `append_entry` skipped an entry only when it repeated the file's last header, so a run resumed after another run wrote D2 appended its D1 again; a decision entry (one with a D<n>) is now skipped when any header of the file says the same. Other lines keep the last-header rule. In the global log, a decision or correction line already in an earlier month's file is no longer written again into the new month's file (a run resumed after the month changed).
- **Past decisions could show the models the recommendation.** With `PAST=on`, `similar` left out only a model-made decision of the same change and the same question. An earlier stop's answer that became a later question's recommendation (pm-spec's interview answer, decided again at its questions) could be shown as an earlier decision. `similar` now also leaves out a model-made decision of the same change whose answer is the question's recommendation, case and spaces aside.

## [0.31.0] – 2026-12-17

### Added

- **The decision process, for any number of models** (`multiplai_core.decisions`). `decide(question, settings=, call=, path=)` asks every configured model the same `Question` and returns an `Asked` under a D<n> reserved in the change's decisions.md. A `Question` is `closed` (options listed, the recommended one not marked) or `open` (no options; each model writes its answer). The models never see the recommendation or its reason. `quorum` then takes the answer of a group holding more than half of the N models and at least two of them; else the recommendation when any model's answer matches it; else it stops for a person. With one model, its answer is taken only when it matches the recommendation. Open answers are grouped by exact text after folding case and whitespace, and otherwise by one no-tools call on `match_model` (`render_match_prompt`, `MATCH_SCHEMA`). You pass `call(model, prompt, schema) -> CallResult`, which asks one model through your own SDK wrapper, so the spend stays in your ledger; core still makes no model call itself. A failed answer is asked once more.
- **Scope rule, in the module docstring:** the module decides what to build, how and why (requirements, design, scope, findings, questions), never an operational action (merge, push, delete a branch, release, raise a budget, restart a process). `decide` refuses a question whose options carry an `action`.
- **One settings source for every tool:** `load_settings(repo_config)` reads multiplai.conf's `[decisions]` section (`MODE`, `MODELS` comma-separated, `MATCH_MODEL`, `MAX_ROUNDS`, `MEMORY`, `MEMORY_FILES`, `PAST`, `PAST_SCOPE`, `PAST_KEEP_DAYS`), and the same keys in the repo's `specs/config.yaml` `decisions:` mapping override it one key at a time. The default models are `DEFAULT_DECISION_MODELS = ("opus", "pi:gpt-6.3-astra@openai-codex")`. A `pi:` model when the `pi` command is not on PATH, or any bad key, gives mode `ask` with an error naming the key. `check_decision_models` checks one or more distinct specs.
- **`write_decision`** writes a decision as one decisions.md entry and one line of the global log, each once. `undecided` records a decision a person takes (mode `ask`), and `taken_answer` gives the taken answer's text.
- **The global decision log** (`multiplai_core.decision_log`): `<data_dir>/decisions/<YYYY-MM>.jsonl`, one line per decision and one per later correction by a person (`append_correction`, `how` = `undo`, `answer` or `accept`). Each line is written once. When a month file is first written, files older than `PAST_KEEP_DAYS` (365) are deleted. The data dir's `*` `.gitignore` is made sure of. `similar(question)` returns up to three earlier decisions with the most words in common with the question, from the same repository unless `PAST_SCOPE=all`. Decisions a person made or corrected count double. It skips a model-made answer to the same question in the same change.
- **Memory in a decision's prompt** (`multiplai_core.decision_memory`), off unless `MEMORY=on`. Only files listed in `MEMORY_FILES` under `Paths.memory_dir` are read. Their `## ` sections are scored by words shared with the question, plus the file's catalog `intent_domains` and `keywords`. The best three are added, at most 6,000 characters together, with no model call.
- **decisions.md entries** take new lines, written only when set: `kind`, `recommended by`, `recommended why`, `groups` (with the comparison's model, spend and reason), `memory`, `past`, and `text:` on an answer. Entries written by 0.30.0 read as before. `Asked` (with `to_record`/`from_record`, which reads records saved by 0.30.0) and `reserve_id` move here from pm-spec and buildme.

### Deprecated

- **The two-model API of 0.30.0:** `verdict`, `render_prompt`, `check_models` and `expensive_reasons` still work and now raise a `DeprecationWarning`. `PROMPT`, `ANSWER_SCHEMA`, `parse_answer`, `DEFAULT_MODELS` (`("opus", "fable")`, unchanged) and `LEAVES_REPO` stay for them. They will be removed in a later release. To move, build a `Question`, call `decide` with `load_settings(...)` and your `call`, and write with `write_decision`. Note that the old rule differs: it stopped when a model called an expensive option critical even if both agreed, and on a disagreement it took the recommended option even when neither model picked it.

## [0.30.0] – 2026-12-10

### Added

- **`multiplai_core.decisions`**, a new module for a pipeline that asks two models to decide a stop instead of waiting for a person. It makes no model call. It holds the prompt each model gets (`render_prompt`, `PROMPT`) and the JSON it answers with (`ANSWER_SCHEMA`, read by `parse_answer`); the rule that takes an option or stops (`verdict`, returning `Verdict(outcome, taken, reason)`): both models agree and the option is not both critical and expensive to undo, take it; they disagree, take the recommended option only when no chosen option and not the recommended one is critical and expensive; a failed or malformed answer stops. Expensive comes from the caller's `Option.expensive` reasons, and an option whose action is `merge`, `force_push`, `delete_branch` or `release` (`LEAVES_REPO`) is always expensive. It also writes and reads the entries of a change's `decisions.md` (`render_entry`, `parse_entries`, `next_id`, `append_entry`, which fsyncs and writes nothing when the last header line is the same), whose header lines match buildme's decision-line pattern. `decisions_path(repo, branch)` returns `<data_dir>/changes/<repo>/<branch>/decisions.md`. `check_models` accepts any two different model specs, `pi:<model>@<provider>` included; `DEFAULT_MODELS` is `("opus", "fable")`. Additive: nothing existing changes.
- **`bash_check=` on `run_agent`** takes a function that is called with each `Bash` command before it runs. A returned string denies the call, and the agent sees that string as the reason; `None` or `""` lets the command run. It is installed as a `PreToolUse` hook on `Bash`, beside the `read_roots` hook when both are given. A check that raises lets the command run and logs a warning. Like `read_roots`, it refuses to start (`AgentRunError`) on an SDK without `HookMatcher`. The pi backend accepts it and does not enforce it. A backend registered with `register_agent_backend` receives `bash_check` like every other keyword, so one that lists its keywords instead of taking `**kwargs` must add it. Omitting it changes nothing.
- **`prompt_cache_ttl=` on `AgentSDKClient.query` and `AnthropicAPIClient.query`** (`"5m"` or `"1h"`) sets the prompt-cache TTL for one call. On the SDK path it sets `CLAUDE_CODE_PROMPT_CACHE_TTL` for that call's CLI; on the API path it goes on the system prompt's cache breakpoint. Pass `"5m"` for one-shot calls whose cache nothing reads back: on a subscription the CLI writes the cache at 1h by default, which costs 2x input against 1.25x for 5m. Omitting it changes nothing. A client registered through `register_provider` does not take the keyword until it adds it.
- `cacheable_system()` takes an optional `ttl`.

### Fixed

- **`run_agent` accepts a system prompt over 128 KB.** The SDK passed the system prompt as one command-line argument, and Linux refuses an argument over 128 KB (`Argument list too long`). A system prompt of 100,000 bytes or more now goes as `--system-prompt-file`, written to `hook-sessions/system-prompts/<sha256>.txt` and removed a day after its last use. Shorter prompts are sent exactly as before.

## [0.29.1] – 2026-11-16

### Fixed

- `run_agent` returns when the CLI sends a successful result, instead of waiting for the stream to end; a shell the agent left running no longer holds the call open until the timeout.

## [0.29.0] – 2026-11-15

### Added

- **`multiplai_core.fable_guard`: a Fable step runs on Opus when the Fable or
  weekly allowance is used faster than it refills.** `run_agent` calls
  `fable_guard.decide` once before each step whose model is Fable or Mythos
  (`fable`, `claude-fable-*`, `claude-mythos-*`). It reads the subscription's
  usage from the OAuth usage endpoint (cached 60 s) and picks
  `FABLE_GUARD_FALLBACK` (default the current Opus) when Fable is at 80%, Fable
  is past 25% and on pace to run out before its weekly reset, the weekly
  allowance is past 50% and on pace to run out, or the five-hour window is at
  85%. It returns to Fable only once every pace is below 0.8. `FABLE_GUARD` in
  `multiplai.conf` is `off`, `monitor` (the default: logs what it would do and
  never switches) or `enforce`; the thresholds are `FABLE_GUARD_*` keys read on
  each decision. Each decision is one line in
  `skill_state_dir("fable-guard")/decisions.jsonl`; a switch also prints a
  `FABLE-GUARD:` line to stderr. `python -m multiplai_core.fable_guard status`
  prints the percentages, the paces and the next decision. Non-Fable models
  are not checked and cost nothing. Nothing to change unless you want
  `enforce`.
- **`AgentRunResult.model`**: the model the run was sent to, after the guard
  (`""` when the CLI default was used). Defaulted, so code that builds an
  `AgentRunResult` keeps working. Record this, not the model you asked for,
  when you ledger a step.

- **`multiplai_core.runs`: one shared record per pipeline run.** `make_row`
  builds a row, `append_row` appends it as one line to `<data_dir>/runs.jsonl`
  (under a `flock`, never raising), and `read_rows` reads back only rows of a
  `row_version` it knows. `producer(plugin_root, skill)` stamps the plugin
  version. `change_folder(repo, branch)` names a change's machine-data folder,
  `<data_dir>/changes/<repo>/<branch>/`. Review, buildme and pm-spec append a row
  when a run ends, so the review and pipeline viewers can list every run, and
  compare them by producer version, from one file. Additive: nothing changes for
  existing callers.

### Changed

- **`fable` now means Claude Fable 5.2** (`CURRENT_MODEL["fable"] ==
  "claude-fable-5-2"`), and `pricing.json` prices `claude-fable-5-2` and
  `claude-mythos-5-2` at $8 / $40 per MTok, cache reads $0.20 (cache writes from
  the multipliers). A config naming `claude-fable-5-1` keeps getting 5.1.

## [0.28.0] – 2026-11-02

### Added

- **The `pi` backend now gives agents web tools:** `WebSearch` and `WebFetch`
  in `allowed_tools` map onto the pi-web-access extension's `web_search` and
  `fetch_content` (they were dropped with a warning, so a `pi:` model in a
  search or fetch step ran with no tools). Needs `npm:pi-web-access` installed
  in Pi; its search provider comes from that extension's `web-search.json`.
  Not available under `MULTIPLAI_PI_GATE_EXT`, which runs Pi with
  `--no-extensions`.

### Changed

- **The `haiku`, `sonnet` and `opus` aliases now resolve to the 5.5
  generation:** `claude-haiku-5-5`, `claude-sonnet-5-5` and `claude-opus-5-5`
  (were `claude-haiku-4-5`, `claude-sonnet-5` and `claude-opus-4-8`).
  `model_client.DEFAULT_MODEL` follows `CURRENT_MODEL["sonnet"]`, so every call
  that names no model moves too. A caller that needs the old model must name
  its ID. `--thinking disabled` through the Agent SDK was checked live on all
  three new IDs; through `AnthropicAPIClient`, Sonnet 5.5 and Opus 5.5 reject
  `thinking={"type": "disabled"}` with a 400.
- **`pricing.json` lists the three 5.5 models:** Opus 5.5 $4/$20 per MTok
  (cache reads $0.20), Sonnet 5.5 $2/$10, Haiku 5.5 $0.10/$0.50 (the rate for
  prompts up to 100K tokens; longer prompts cost $0.50/$2.50 and are
  under-counted).

### Fixed

- **`extract_json` accepts a literal newline or tab inside a JSON string.** It
  parsed with the stdlib's strict default, so an answer containing one raised
  `Invalid control character`, and so did the reformat retry in
  `agent_structured`, stopping the caller (seen in pm-spec's component check).
  No action needed; answers that parsed before parse the same.

## [0.27.0] – 2026-10-30

### Added

- **`run_agent` retries connection errors and HTTP 5xx for up to 15 minutes.**
  When the CLI's error result says the request could not reach the API
  (`EAI_AGAIN`, `ENOTFOUND`, `ECONNRESET`, `EPIPE`, `ECONNABORTED`,
  `ENETUNREACH`, `ENETDOWN`, `EHOSTUNREACH`, `EHOSTDOWN`) or the server answered
  5xx (including "Repeated 529 Overloaded errors"), `run_agent` waits 10 s,
  doubling up to 60 s, and tries again, until 15 minutes have passed since the
  first such failure in that call. This happens with the default
  `max_attempts=1`, and these retries do not use up `max_attempts`. A usage
  limit still raises `UsageLimitError` at once, and every other failure
  (timeouts, 4xx, `ECONNREFUSED`, SSL errors) is retried only as
  `max_attempts` says, as before. A caller that wraps `run_agent` in its own
  retry loop may now wait up to 15 minutes longer before an outage reaches it.
  `AgentRunError.attempts` and the "after N attempt(s)" text now count every
  attempt made, network retries included. No signature changes.
- **`agent_prompt_cache_ttl` in `multiplai.conf`** sets
  `CLAUDE_CODE_PROMPT_CACHE_TTL` (for example `5m`) for every `run_agent`
  child on the Agent-SDK path. Unset by default, so nothing changes until you
  set it. A value passed in `env=`, or already in the process environment,
  wins over it, and `_HOOK_CHILD_SESSION` is still merged last.

## [0.26.2] – 2026-10-25

### Fixed

- **`apply_delta` removes or replaces only the requirement it names.** A
  REMOVED or MODIFIED entry for "Login" also matched "Login timeout", because
  the name was matched as a prefix of the heading; it now has to match the
  whole heading. A block also used to run to the next requirement or the end of
  the file, so removing or modifying the last requirement deleted any `## `
  section after it (`## Notes`, say). A block now ends at the next `## `
  heading too. No signature changes.

## [0.26.1] – 2026-10-23

### Fixed

- **`spec_files` / `spec_revision` no longer hash `plan.md` of an old-layout
  change.** 0.26.0 hashed `plan.md` everywhere, so a change in the
  `requirements/` layout with a `plan.md` beside it (pm-spec 0.7.2 epic
  children, `--plan-file` changes) that an older core marked ready read as
  stale, and buildme refused it. `plan.md` now counts only for a component
  (`change_root(d) != d`) or a change dir that holds a `specs.md`. Revisions of
  new-layout changes and components are unchanged; nothing to re-mark.

## [0.26.0] – 2026-10-23

### Added

- **`multiplai_core.specs`: the `specs/` directory format, for a plugin that
  writes a change's requirements or builds from them.** It is buildme's
  `change_manager.py` code, moved here with its behaviour unchanged, so two
  plugins can read and write the same change directory without one importing
  the other. All names below are also exported from `multiplai_core`.
  - Requirement files: `parse_requirements(text)` returns the
    `RequirementBlock`s (`name`, `section` such as `"ADDED"` or `None`,
    `body`, `scenarios` of `ScenarioBlock(name, body)`);
    `valid_requirement_text(text)` / `valid_requirement(path)` say whether
    every requirement has a name and, outside `## REMOVED Requirements`, a
    scenario with a `WHEN` and a `THEN`. `expected_capabilities(proposal)`
    lists the backticked names under the proposal's `## Capabilities`.
  - The registry: `apply_delta(main, delta)` applies a change's
    ADDED/MODIFIED/REMOVED sections to a registry file's text,
    `merge_delta_requirements(change_dir, registry_dir)` does it for every
    `requirements/*.md`, and `archive_change(change_dir, specs_dir, *,
    merge_specs=True, today=None)` merges, then moves the change to
    `specs/archive/YYYY-MM-DD-<name>/`. `archived_change_dirs(specs_dir, name)`
    and `normalize_change_name(name)` are the naming rules.
  - The ready record, four keys in `.change.yaml`: `spec_status` (`draft` |
    `ready`), `spec_revision`, `spec_checked_at` and `spec_issues`.
    `spec_revision(change_dir)` is a sha256 over `proposal.md`,
    `use-cases.md` and `requirements/*.md` (paths included, line endings
    normalised to LF; the docstring gives the exact algorithm).
    `mark_ready(change_dir, now=None)` records the files as they are;
    `is_ready(change_dir)` returns `(True, "")` only while they still hash
    to that revision, else `(False, reason)` with a one-line reason, including
    for a `.change.yaml` written before these keys existed. `mark_draft`,
    `set_spec_issues`, `clear_spec_issues`, `read_change_meta` and
    `write_change_meta` (which keeps every key it was not asked to set) are
    the rest.

  If you parse requirement files or merge them into `specs/registry/`
  yourself, you can switch to these; nothing you use today changes. No new
  dependency: `pyyaml` already was one.

- **`multiplai_core.specs` reads a change split into components, and a
  `specs.md` that holds every capability of a change or component.** A
  change with several components keeps each under
  `specs/changes/<change>/components/<id>/`, with its own `plan.md`,
  `specs.md` and `.change.yaml`, listed in `components.md`. A change with one
  component has `plan.md` and `specs.md` in its own directory. `specs.md` is
  one delta per capability, each under a `# Capability: <name>` heading. The
  `requirements/<cap>.md` layout is still read by every function. All names
  below are also exported from `multiplai_core`.
  - `component_dirs(change_dir)` lists the `components/*/` directories that
    hold a `plan.md`, sorted. `change_root(dir)` gives the change above a
    component, where its proposal, use cases and prototype are.
  - `split_capabilities(text)` splits a `specs.md` into
    `{capability: delta}`; a repeated or non-kebab-case name raises
    ValueError. `valid_specs_text(text)` is `valid_requirement_text` applied
    to each section. `requirement_texts(change_dir)` reads `specs.md`, or
    else `requirements/*.md`, and `capabilities(change_dir)` lists their
    names, falling back to the proposal's `## Capabilities`. **If you read
    `requirements/` yourself, switch to `requirement_texts` to read both
    layouts.**
  - `merge_delta_requirements` (and so `archive_change`) also merges each
    component, in `components.md` order, and reads every delta before
    writing any registry file.
  - `spec_files` / `spec_revision` also hash `plan.md` and `specs.md`. A
    component's revision includes its change's `proposal.md` and
    `use-cases.md`, hashed by path relative to the change, so editing either
    makes the component's ready record stale. **A change marked ready with a
    `plan.md` beside it reads as changed after you move to this commit; mark
    it ready again.** A change without those files hashes as before.

### Changed

- **Tooling only — no public API or behaviour change.** The code is now linted
  and formatted with ruff 0.17.1 under its default rules (`[tool.ruff]` in
  `pyproject.toml`; violations that predate it are ignored per file), CI runs
  `ruff check` and `ruff format --check`, and the test suite runs in parallel
  with pytest-xdist (`-n auto`, now in the `dev` extra) in CI and in
  `release.sh`'s test gate. `.git-blame-ignore-revs` lists the autofix and
  format commits.

## [0.25.0] – 2026-10-20

### Added

- **`UsageLimitError` and `is_usage_limit()`: a hit Claude usage limit is now
  its own error, and `run_agent` never retries it.** When the CLI reports
  `You've hit your session limit · resets 9:40am (UTC)` (or `weekly`, or any
  other kind), `run_agent` raises `UsageLimitError` on that attempt, whatever
  `max_attempts` says. Before, it was a plain `AgentRunError`: `run_agent`
  retried it, and so did every caller's own retry loop. That is how one
  `/multiplai-dev:review` run made hundreds of calls after a limit that reset
  hours later. The error carries `.limit`, the kind the CLI named,
  lower-cased: usually `"session"` or `"weekly"`, but the set is open
  (`"opus"`, `"monthly spend"`, ...), and `""` when it named none. It also
  carries `.resets`, the reset time as the CLI wrote it, or `""`. `.partial`
  and the cost-ledger entry work as for any other failure. Only the CLI's
  result text counts, matched at its start as the CLI itself does: a 429 the
  CLI retried, a debug line or a quoted phrase does not.

  `UsageLimitError` subclasses `AgentRunError`, so code that catches
  `AgentRunError` keeps catching it. **If you retry agent calls yourself,
  catch `UsageLimitError` first and stop**, saving whatever you can resume
  from. If you wrap `AgentRunError` in your own type, call
  `is_usage_limit(exc)`. It takes an exception or a message. A message
  counts when it starts with the CLI's limit text, alone or after the SDK's
  `Claude Code returned an error result:` prefix; the phrase anywhere else
  does not. An exception counts when it, or one reached from it as a
  traceback would show (`__cause__`, and `__context__` unless you raised
  `from None`), is a `UsageLimitError`, or is not an `AgentRunError` and
  has such a message (the SDK's own error). The text of any other
  `AgentRunError`, which carries the CLI's stderr, is not read.

### Changed

- **`model_client.SDKQueryError` has the `UsageLimitError` as its
  `__cause__` when a usage limit was hit** (before, the SDK's error), so
  `.limit` and `.resets` are reachable from it. If you check
  `isinstance(exc.__cause__, <an SDK error class>)` on that path, a usage
  limit no longer matches; use `is_usage_limit(exc)`. The cause is
  unchanged for any other failure.

## [0.24.1] – 2026-10-20

### Fixed

- **Plugin options now reach scripts that a skill runs, not only hooks.**
  Claude Code exports `CLAUDE_PLUGIN_OPTION_<KEY>` to hook processes only, so
  `option()`, `option_present()` and the typed accessors returned the default
  in every script a skill ran through Bash, whatever the user had configured.
  When the variable is absent or blank they now read the value Claude Code
  saved for the plugin in the user settings file
  (`$CLAUDE_CONFIG_DIR/settings.json`, else `~/.claude/settings.json`,
  `pluginConfigs["<plugin>@<marketplace>"].options`), stringified as the
  harness would export it (`true` -> `"true"`; a `null`, an object or a list
  holding non-strings counts as unset). A non-blank environment variable
  always wins; a blank one falls through to the saved value.

  The plugin is identified from `$CLAUDE_PLUGIN_ROOT`, else from the entry
  script's path, matched only against Claude Code's own records under the
  config dir (`plugins/installed_plugins.json`, then the
  `plugins/cache/<marketplace>/<plugin>/<version>/` layout). A development
  checkout or test run is never matched by name, so it keeps reading defaults.
  Sensitive options (kept in secure storage), managed-policy and `--settings`
  sources are not read. A missing or malformed file logs at debug and yields
  the default; nothing raises. Parsed once per process.

  What you gain: a script run from inside the installed plugin reads the same
  non-sensitive user-settings options its hooks do. Anywhere else (a dev
  checkout, `python -m`, `python -c`) it still reads defaults.

  What moves: path options read through `multiplai_core.paths`
  (`workspace_dir`, `data_dir`, the per-directory overrides) now take effect
  in skill scripts as they already did in hooks. So a skill script whose user
  saved `workspace_dir` now resolves under it even when `$WORKSPACE` says
  otherwise (the hooks' order), and its data, catalogs, logs and skill state
  land where the hooks put them. Anything a skill script wrote at the old
  default location stays there; nothing is moved. What you must change:
  nothing. If you passed options into a skill script yourself to work around
  this, you can drop that.

## [0.24.0] – 2026-10-16

### Changed

- **The `[sdk]` extra now requires `claude-agent-sdk>=0.2.168` (was
  `>=0.2.139`).** 0.2.168 bundles Claude CLI 2.1.301, so nested agent calls run
  the same CLI generation as an interactive session. The floor moves in step
  with multiplai-kit's venv floor, so the shared venv re-syncs to it.

  One behaviour changed underneath: since 0.2.140 a terminal error raises
  `claude_agent_sdk.ResultError` (a `ProcessError` subclass) instead of a bare
  "exit code 1" error. `run_agent` still wraps it in `AgentRunError`, so code
  that catches `AgentRunError` needs no change.

  What you must change: nothing, if you resolve fresh. If you pin
  `claude-agent-sdk` yourself below 0.2.168, `multiplai-core[sdk]` will no
  longer solve alongside it. The `<0.3` ceiling is unchanged.

## [0.23.0] – 2026-10-16

### Added

- **`run_agent(read_roots=[...])` limits the read tools to the folders you
  name.** When given, a `PreToolUse` hook denies `Read`, `Grep`, `Glob`, `LS`
  and `NotebookRead` calls whose path resolves outside those folders, after
  resolving `..`, `~` and symlinks. Agents run under `bypassPermissions`, so
  until now nothing stopped them reading any file the user can read through an
  absolute path. The hook's deny holds under `bypassPermissions` (checked with
  a real call on claude-agent-sdk 0.2.139). It limits those five tools only: a
  run that also opens `Bash` is not bounded by it. The `pi` backend accepts the
  argument but cannot enforce it, and logs a warning. If the installed SDK has
  no `HookMatcher`, `run_agent` refuses rather than run unlimited. The default,
  `None`, installs no hook.

### Security

- **A large prompt no longer gives the model a `Read` tool.** Before, a prompt
  over `MAX_PROMPT_BYTES` (80,000 bytes) was written to a temp file, and
  `run_agent` added `Read` to the allowed tools and raised `max_turns` to 3 so
  the model could open it. Every run is under `bypassPermissions`, so that
  `Read` could open any file the user can read. A plugin that asked for no
  tools (`allowed_tools=None` or `[]`) got a model with filesystem read access
  whenever its prompt grew past the limit. Now `run_agent` sends every prompt
  unchanged, at any size: the SDK writes it to the CLI's stdin, not onto the
  command line, so the old argument-length limit does not apply. It writes no
  temp file, adds no tool and leaves `max_turns` as given. Checked with a
  120,200-byte prompt on `claude-agent-sdk` 0.2.139. `MAX_PROMPT_BYTES` is
  still exported as 80,000, as a size hint for callers that split work.

### Deprecated

- `run_agent(prompt_file_fallback=...)` has no effect. Passing `True` emits a
  `DeprecationWarning`; passing `False` or omitting it does not. The argument
  will be removed in a later minor release. Remove it from your calls.

### Fixed

- The `log_utils` module docstring no longer says nothing is deleted by default;
  it describes the 365-day default that 0.22.0 introduced. Documentation only.

## [0.22.0] – 2026-10-16

### Changed

- **Logs are kept 365 days by default, and a pipeline reads the same setting as
  a hook.** `retention_days()` reads `MULTIPLAI_LOG_RETENTION_DAYS` from the
  environment, then from `multiplai.conf`, and falls back to `365` (it was `0`,
  keep forever). Before, only processes started by the kit's `run-hook-python`
  saw the setting, so a pipeline started with `uv run` never pruned. `0` still
  keeps every log forever.
- **`hook-errors.log` moves to `hook-errors-YYYY-MM-DD.log` each day.** The first
  `setup_logging()` on a new UTC day moves the earlier day's file to its dated
  name (a hard link, then an unlink, so two processes can never overwrite a
  dated file). Nothing is shortened. The dated files follow the retention above;
  before, the shared file grew without limit.

## [0.21.0] – 2026-10-16

### Added

- **`multiplai_core.session`: the model and effort for a step no config
  names.** `default_model()` returns `MULTIPLAI_MODEL` (environment, then
  `multiplai.conf`), else the Claude Code session's model; `default_effort()`
  does the same with `MULTIPLAI_EFFORT` and the session's effort. Model and
  effort are resolved separately. The session's model is the last assistant
  `model` in `$CLAUDE_CONFIG_DIR/projects/*/<CLAUDE_CODE_SESSION_ID>.jsonl`
  (read backwards, `<synthetic>` skipped); its effort is `CLAUDE_EFFORT`.
  `pin_session_settings()` writes both into the environment as
  `MULTIPLAI_SESSION_MODEL` / `MULTIPLAI_SESSION_EFFORT`, so a pipeline's
  child processes keep the values the run started with. Call it first thing
  in a pipeline's `__main__`. Also exported: `session_model()`,
  `session_effort()`, `default_model_source()`, `default_effort_source()`
  (the value plus where it came from, for a progress header).
- **`setup_logging(..., packages=…)`.** Names the packages whose module
  loggers land in the component's file. Defaults to the calling module's
  top-level package plus `multiplai_core`.

### Changed

- **Nothing caps a model or an effort any more.** `pick_model`,
  `pick_model_spec`, `resolve_model_spec` and `pick_effort` return what the
  call site or config asked for. `MULTIPLAI_MODEL` / `MULTIPLAI_EFFORT` are
  now the *default* for a step no config names, not a ceiling: they never
  change an explicit choice. If you relied on `MULTIPLAI_MODEL=sonnet` to
  force a budget run down, set the step models explicitly instead.
- **A dated model ID is used exactly as written.** Only the bare family
  aliases (`haiku`, `sonnet`, `opus`, `fable`) expand through `CURRENT_MODEL`;
  `claude-opus-4-6` used to be rewritten to the current opus ID and no longer
  is.
- **`run_agent` with no `model` / `effort` uses `default_model()` /
  `default_effort()`** instead of leaving the CLI child on its own default
  (which was not the session's model, because the child reads no settings).
  When neither finds a value the option is omitted, as before. A caller that
  passes a model or effort is unaffected.
- **Every module log line reaches the component file.** `setup_logging` now
  attaches its file and error handlers to the caller's package and
  `multiplai_core` by default, plus a stderr handler at WARNING with the
  standard format. Before, a package not listed in `propagate_loggers` lost its
  INFO lines and printed WARNING+ unformatted.
- **Logs are written straight to `<name>-YYYY-MM-DD.log`.** The undated
  `<name>.log` (and `activity.log` / `activity.jsonl`) is no longer written;
  the activity stream is `activity-YYYY-MM-DD.{log,jsonl}`. A day change opens
  the next day's file by name, and no file is renamed, merged or unlinked, so
  two processes crossing UTC midnight lose no line. A reader that opened
  `<name>.log` must glob `<name>-*.log` instead.
- **Nothing deletes or shortens a log by default.** `MULTIPLAI_LOG_RETENTION_DAYS`
  defaults to `0` (keep forever) and deletes dated files only when set to a
  positive number. `hook-errors.log` is no longer cut to its newest half when
  it passes 100 KB. Every SDK debug log under `logs/sdk/` is kept:
  `MULTIPLAI_SDK_DEBUG_KEEP_S` defaults to `0` and deletes a fast success's
  file only when set to a positive number.

### Deprecated

- `resolve_model()` and `resolve_effort()` return their input unchanged and
  warn; the `ceiling` argument of `resolve_model_spec()` is ignored and warns.
  `setup_logging(propagate_loggers=…)` is an alias of `packages=`. All stay
  importable until a later minor release removes them.
- `EFFORT_TIERS` no longer ranks anything that is enforced; use
  `KNOWN_EFFORTS` for membership.

## [0.20.0] – 2026-10-15

### Fixed

- **A `pi:` run no longer waits out its timeout when Pi handles the prompt
  without a run.** Since pi 0.99.0, a prompt that a Pi extension command or
  input handler consumes is answered with
  `{"type":"response","command":"prompt","success":true,"data":{"disposition":"handled"}}`,
  and no `agent_settled` follows (pi 1.2.0 `docs/rpc.md`, "Run lifecycle").
  `run_agent(..., model="pi:…")` used to wait for `agent_settled` until
  `timeout_s` and then raise `AgentRunTimeout`; it now returns at once with
  `turns == 0` and empty `text`. Nothing to change on your side; runs that
  start normally behave exactly as before. Pi 1.2.0 is the version this was
  checked against.

### Changed

- The pi backend's internal `PiRunOutcome` gains `settled_aborted`: the
  `aborted` flag pi 1.1.0+ puts on `agent_settled`, or `None` when Pi sends
  none. Internal only; `run_agent`'s result and the public API are unchanged.

## [0.19.0] – 2026-10-12

### Added

- **A model per step, and a Pi backend for `run_agent`.** Every change is an
  addition: with no new config, every call runs on the model and the code path
  it ran on before. No new dependency.
  - `fable` is a model family: `CURRENT_MODEL["fable"] == "claude-fable-5-1"`
    (checked against the `claude-api` skill's model catalog, cached
    2026-10-06). It ranks above `opus` against the `MULTIPLAI_MODEL` ceiling,
    so an `opus` ceiling turns a `fable` request into opus and only a `fable`
    ceiling lets it through. The `haiku`, `sonnet` and `opus` IDs are
    unchanged.
  - `parse_model_spec` reads `claude:` as an alias of `anthropic:`, so
    `claude:fable`, `anthropic:fable` and `fable` name the same model.
  - `resolve_model_spec(chain, *, ceiling=None) -> ModelSpec | None` resolves
    the first non-empty entry of an ordered list (most specific first). An
    Anthropic spec is normalised and capped exactly like `pick_model_spec`; any
    other spec passes through unchanged; an all-empty list returns `None` so
    the caller keeps its own default. Which keys go into the list stays in each
    plugin.
  - `run_agent(model=...)` accepts a `provider:model` spec. Anthropic specs
    (bare, `anthropic:`, `claude:`) take the Claude Agent SDK path unchanged,
    with the prefix removed; a Bedrock model ID or ARN, whose colon is part of
    the ID, also stays there. Any other provider runs on the backend added with
    `register_agent_backend(provider, runner)`, which receives the spec with
    the provider lower-cased and stripped (`PI: m@p` arrives as `pi:m@p`);
    `registered_agent_backends()`
    lists them, and an unknown provider raises `UnknownAgentBackendError` (an
    `AgentRunError`, so an existing `except AgentRunError` catches it).
  - `multiplai_core.pi`: the `pi` backend, for
    `model="pi:<model-id>@<provider>"`. It drives `pi --mode rpc` (`pi` on
    `PATH`, or `MULTIPLAI_PI_BIN`), maps `allowed_tools` onto Pi's `-t`
    allow-list (none means `--no-tools`), `effort` onto `--thinking` (`None`
    leaves it off), enforces `max_turns` and `timeout_s` (a hard limit: a Pi
    that has stopped reading stdin cannot hold the run past it plus a few
    seconds of cleanup), and returns the same
    `AgentRunResult`, usage and `tool_calls` included. Each tool call carries
    Claude Code's tool and argument names (`path` becomes `file_path`, an edit's
    `oldText`/`newText` become `old_string`/`new_string`, bash `timeout`
    becomes milliseconds); a Pi option with no Claude Code equivalent keeps
    Pi's name, and a Pi tool with no mapping keeps its own name and arguments.
    As on the SDK path,
    `files_changed` lists only the paths of write/edit tool calls (bash writes
    are not reported), and a run with no `cwd` runs in
    `$CLAUDE_CONFIG_DIR/hook-sessions`. Cost comes from Pi's own
    events; when Pi reports none the cost-ledger record has `cost_usd: 0` and
    `cost_unreported: true`. `MULTIPLAI_PI_GATE_EXT` names an optional Pi
    extension that gates bash. A missing binary raises `AgentRunError` with an
    install hint and never falls back to Claude. A Pi that exits mid-run (so a
    write to it fails with a broken pipe) raises `AgentRunError` with its
    stderr tail and the partial result, and is retried under `max_attempts`.
    So does a Pi that cannot be started (the spawn fails, e.g. a `cwd` that
    does not exist) and a Pi that rejects the prompt (a `response` with
    `success: false`, which carries Pi's error text); neither waits for
    `timeout_s`. It is imported the first time
    a `pi:` spec runs, so `import multiplai_core.agent_runner` does not load
    it. Installing and configuring Pi is not covered.

## [0.18.0] – 2026-10-11

### Added

- **A check that a cited `path:line` range at a commit contains a quote**, so
  a pipeline that drops claims whose citations do not reproduce stops carrying
  its own copy (`multiplai_core.citations`). The review and
  codebase-walkthrough gates in `multiplai-cc-mktplace` each held the same
  core; a fix to how quotes are matched now lands once. Standard library only,
  no model call, no `[sdk]` extra needed, and imported lazily. **Nothing needs
  to change to keep working:** every change is an addition.
  - `check_quote(repo, sha, path, start, end, quote)` returns `None` when the
    whitespace-normalised quote is inside lines `start..end` (1-based,
    inclusive) of `path` at `sha`. Otherwise it returns the reason the
    pipelines already use: `"empty quote"`, `"path not at commit"` or
    `"quote not at cited lines"`. The review pipeline's own reason for a
    missing path is `"path not at head"`; map it when you adopt this.
  - `file_at(repo, sha, path)` is the file's text at that commit (`git show`,
    decoded as UTF-8 with replacement), or `None` when the path is not there.
    It is cached per `(repo, sha, path)`, so pass a commit sha, not a ref such
    as `HEAD`; `file_at.cache_clear()` drops the cache.
  - `lines_at(repo, sha, path, start, end)` is those lines, split on `\n` the
    way git numbers them. An `end` past the end of the file returns the lines
    that exist. A range that is not valid (`start` below 1, or `end` before
    `start`) returns `[]`, so `check_quote` reports it as
    `"quote not at cited lines"`. The copies in the review and walkthrough
    gates slice without this guard, so a negative `start` there wraps round to
    the end of the file and can pass a quote that is not at the cited lines.
  - `normalise_ws(text)` collapses whitespace the way the check compares.
  - `GIT_ARGV` and `git_env()` are the git argv prefix (`color.ui=never`,
    `core.quotepath=off`) and environment (no `GIT_EXTERNAL_DIFF`,
    `GIT_TERMINAL_PROMPT=0`) the check runs git with, for a pipeline that wants
    its own git calls to match.

## [0.17.0] – 2026-10-11

### Added

- **Pipeline primitives, so a plugin pipeline stops carrying its own copy.**
  Five new modules, copied from the review and codebase-walkthrough pipelines
  in `multiplai-cc-mktplace`, where they were duplicated. All are imported
  lazily, so a bare `import multiplai_core` stays as light as before, and none
  adds a dependency (`pyyaml` was already one; nothing imports pydantic, the
  schemas are duck-typed). **Nothing needs to change to keep working:** every
  change is an addition.
  - `parse_answer(text, schema)`, `reformat_prompt(text, schema, error)` and
    `StructuredAnswerError` (`multiplai_core.structured`). `parse_answer`
    validates the JSON in an agent's answer against a pydantic schema; when the
    answer names none of the schema's fields it raises `StructuredAnswerError`,
    "the answer contains no JSON object with the field(s) …", instead of an
    error about a stray brace in the prose. `StructuredAnswerError` is a
    `ValueError`, so an `except (ValidationError, ValueError)` that drives a
    re-ask keeps catching it. There is no call loop: how a pipeline re-asks
    stays in the pipeline.
  - `SpendLedger` and `BudgetExceededError` (`multiplai_core.budget`). A token
    and cost ledger with a circuit breaker: `record(usage, label)` never
    raises; `check(label)` raises `BudgetExceededError` (carrying `cost_usd`,
    `tokens` and `diagnosis`) once `max_usd` **or** `max_tokens` is spent, and
    warns once at `warn_fraction` (0.8). `to_state()` / `load_state()` /
    `SpendLedger.from_state()` carry the spend through a checkpoint. The
    ContextVar helpers `multiplai_core.budget.start / get / record / check`
    keep one ledger per asyncio task; pass `ledger_cls=` to use a subclass
    (one with its own default ceiling, or `run_name` for the warning).
    `start()` forwards only the ceilings it is given: one left out keeps the
    subclass default, and one passed as `None` turns that ceiling off.
  - `save_model(model, dir, filename)` and `load_model(path, cls)`
    (`multiplai_core.checkpoint`). An atomic JSON checkpoint: a temp file in
    the same directory, then `os.replace`. `load_model` returns `None`, and
    logs, when the file is missing or does not validate.
  - `ProgressWriter(path)` (`multiplai_core.progress`), with `line`, `stage`,
    `done` and `failed`. It writes `[<UTC>Z] DONE …` lines, the exact format
    the review and walkthrough SKILL.md wait loops grep for. Each pipeline
    keeps its own `started` line in a subclass.
  - `conf_value`, `read_yaml_mapping`, `coerce_int` and `check_effort`
    (`multiplai_core.stage_config`): the shared half of a pipeline's
    `<out>/<name>.yaml` > `multiplai.conf` > defaults loader. The config
    dataclasses and their keys stay in the plugins.

## [0.16.0] – 2026-10-09

### Added

- **`AgentRunResult.tool_calls` — every tool call the agent made.** A tuple of
  the new `ToolCall(name, input)`, one per `ToolUseBlock` in the order the
  agent made them, `Write`/`Edit` included. `input` is a copy of the call's
  arguments (a `Read`'s `file_path`/`offset`/`limit`, a `Grep`'s `pattern` and
  `path`); the tool's *result* is never kept. It is filled on success and on
  the `partial` result an `AgentRunError`/`AgentRunTimeout` carries, so a
  timed-out run still reports what it did. `ToolCall` is exported from
  `multiplai_core`.
  **Nothing needs to change to keep working:** the field is last and defaults
  to `()`, so code that builds an `AgentRunResult` without it is unaffected,
  and `files_changed` is unchanged.

## [0.15.0] – 2026-09-28

### Added

- **`costing.refresh_pricing()` — list prices are fetched, not hand-copied.**
  It GETs the official pricing page (`PRICING_URL`, the docs site's markdown
  rendering), parses the model table with `parse_pricing_markdown()` and
  writes `<data_dir>/costs/pricing.json`; `load_pricing()` now prefers that
  file, merged over the bundled snapshot so retired models stay priced. The
  fetch is skipped while the cached file is under a day old and never raises:
  offline, the bundled table is used and a WARNING is logged. New helpers:
  `fetch_live_pricing()`, `model_id_from_display_name()`, `tier_prices()`,
  `pricing_cache_path()`, `pricing_age_days()`, `reset_pricing_cache()`.
- **Per-tier prices in `pricing.json`.** A model entry may state `cw5m`,
  `cw1h` and `cr` per MTok explicitly; the multipliers stay as the default.
  Needed because Claude Fable 5.1 and Mythos 5.1 read cache at 0.025× input
  ($0.25/MTok), not the 0.1× every other model uses.
- **`run_agent` writes each attempt's CLI debug output to disk as it
  arrives**, under `<logs_dir>/sdk/<time>-<component>-<label>-p<pid>-n<seq>-a<n>.log`.
  Until now that output lived only in memory and was summarized when an
  attempt ended, so a caller killed mid-call (a hook at its 30s ceiling) lost
  all of it. The file is line-buffered and survives a SIGKILL of the caller.
  It holds the CLI's own record of the call: auth check, the
  `x-client-request-id` of each API request, first stream chunk, retries. It
  is deleted after a successful attempt faster than
  `MULTIPLAI_SDK_DEBUG_KEEP_S` (default 10; `0` keeps all) and kept otherwise.
  `MULTIPLAI_SDK_DEBUG_LOG=off` disables it. Files older than
  `MULTIPLAI_LOG_RETENTION_DAYS` are deleted once per process. The path is
  logged at attempt start, in the retry warning and in the FAIL line, and is
  on `AgentRunError.debug_log_path` (new keyword, default `""`).
- **`run_agent` logs two timing lines per attempt**: `CLI ready after Ns
  child_session=<id>` on the first message from the CLI, and `first reply
  after Ns` on the first assistant message. A slow call now shows whether the
  time went to CLI startup or to the model request, and the child session id
  names its transcript under `hook-sessions/`. Consumers see these lines only
  if their logger setup forwards `multiplai_core` (`setup_logging(...,
  propagate_loggers=("multiplai_core",))`).
- **`hook_run(..., watchdog_s=, on_watchdog=)` leaves a line behind before a
  harness kill.** When the body is still running after `watchdog_s` seconds,
  a daemon timer writes `HOOK_WATCHDOG hook=… ms=… pid=… stage=<running>
  stages=<finished>` at WARNING. It then calls `on_watchdog(run)` for
  hook-specific diagnostics, and any exception from that callback is
  swallowed. A run that finishes after the line fired gets `watchdog=fired`
  on its EXIT line. Until now a hook killed at its timeout left only
  `HOOK_ENTRY`. New `HookRun.current_stage` returns the innermost stage still
  running. Both keywords default to off, so existing callers are unchanged.
- **Unknown models are warned about once per process** in
  `resolve_model_rates()`, on top of the existing `pricing_fallback` flag.

### Fixed

- **Bundled `pricing.json` was stale in three ways** (verified against the
  pricing page on 2026-09-13): `claude-sonnet-5` was listed at $3/$15, the
  Sonnet 4.6 rate — the real price is $2/$10, so every Sonnet 5 record was
  overstated by 50%; `claude-opus-5` was missing and priced at fallback (the
  fallback happens to equal its $5/$25 list price, so the flag was wrong but
  the number was right); `claude-fable-5-1` / `claude-mythos-5-1` were
  missing and their cache reads were priced at $1.00/MTok instead of $0.25.
  Existing ledger records keep the price they were written with.

## [0.14.0] – 2026-08-20

### Added

- **`tests/test_package_api.py` — the public surface now has a test.**
  `__all__`, the `TYPE_CHECKING` import block and the new `_LAZY_ATTRS` map
  each spell out the exported names, and a type checker reads only the first
  two. Dropping one name from `_LAZY_ATTRS` left all 499 tests passing while
  `from multiplai_core import <name>` raised `ImportError` — so every exported
  name is now asserted to resolve both as an attribute and through a real
  import in a fresh interpreter, the three lazy submodules are asserted to
  survive a bare `import multiplai_core`, and a subprocess check pins the
  headline claim that `asyncio` stays out of `sys.modules`.

- **`hook_run()` — two log lines that make a killed hook diagnosable.** New
  `hook_run(name, logger, *, session_id=None)` context manager and the `HookRun`
  it yields (`run.stage("router")`, `run.note(injected=3)`). Wrapping a hook's
  `main()` writes `HOOK_ENTRY hook=… pid=… startup_ms=… session=…` **before** the
  body runs and `HOOK_EXIT hook=… status=… ms=… startup_ms=… pid=… session=…
  stages=a:12,b:4400` after it.

  Why you would move a pin for this: when the harness kills a hook at its
  timeout, the process cannot log its own death — so a hook whose first log line
  comes after its work leaves *no trace at all*. This happened on 2026-08-10: a
  `UserPromptSubmit` hook was killed at 30 s, the prompt lost its injected
  context, and the component log had zero lines for that session. With
  `hook_run`, an `ENTRY` with no matching `EXIT` is the tombstone, and
  `startup_ms` separates interpreter/import cost from the hook body.

  Additive and self-defending: it never raises (a broken logger is swallowed),
  never suppresses (an exception is logged `status=error err=<type>` and
  re-raised), and reads a clean `SystemExit` as success, which is how hooks
  normally end.

  Four properties a consumer's parser can rely on:

  - **Both lines are written regardless of `MULTIPLAI_LOG_LEVEL`.** They go to
    the component log through the same level-independent principle as
    `log_event()` — a level that hides the tombstone would produce the exact
    zero-lines symptom this exists to diagnose. Level still governs the other
    sinks, so an `EXIT` with `status=error` also lands in the shared
    `hook-errors.log`, and a routine one does not.
  - **Pair on `(hook, session, pid)`.** Concurrent runs of the same hook append
    to one log; `pid=` is what tells two interleaved runs apart. `session=` is
    on the `ENTRY` line too — that is the line a killed run leaves behind.
  - **`startup_ms` is measured once per process** from the kernel's process
    start time (`/proc/self/stat`, falling back to module import time where
    that is unavailable). A second `hook_run` in the same process reports the
    same value rather than accumulating uptime.
  - **The record format owns `hook`, `status`, `ms`, `startup_ms`, `session`,
    `stages`, `pid` and `err`.** A `note()` using one of those keys is emitted
    prefixed `note_`, so a line never carries two `status=` tokens.

  Known limit, stated so nobody reads more into a silent log than is there: a
  run killed *before* Python reaches `hook_run()` — during interpreter start,
  `uv` resolution, or imports — writes no line at all. Detecting that needs a
  marker written outside the process, by the launcher.

- **`thinking` pass-through on the model path.** New keyword-only
  `thinking: dict | None = None` on `run_agent`, on the `ModelClient.query`
  protocol, and on both clients. Forwarded verbatim only when set, so passing
  nothing behaves exactly as before and an older `claude-agent-sdk` without the
  option keeps working (same tolerance as `effort`).

  Why you would move a pin for this: `thinking={"type": "disabled"}` takes a
  cold single-turn SDK call from **18.4 s to 2.9 s** (measured 2026-08-09). If
  you call a model from inside a Claude Code hook, that is the difference
  between fitting the budget and being killed mid-call. It buys latency by
  giving up reasoning depth — do not set it on work where the answer's quality
  matters more than its arrival time.

  Note the asymmetry with `effort`, which `AnthropicAPIClient` ignores because
  it is an Agent-SDK session knob: `thinking` *is* a Messages API parameter, so
  that client forwards it too and both backends behave the same way.

- **Memory banks — `multiplai_core.banks`.** `memory_dir` is now the first of an
  ordered list of memory corpora. New exports: `MemoryBank`, `load_banks`,
  `personal_bank`, `bank_ref`, `split_bank_ref`, `parse_bank_ref`,
  `PERSONAL_BANK`, `PERSONAL_MODE`, `BANK_MODES`, `DEFAULT_SHARED_MODE`,
  `BANKS_FILENAME`, `is_bank_name`; new accessors `Paths.memory_banks()` and
  `Paths.memory_banks_file()`.

  `is_bank_name(name)` is exported deliberately: a consumer's write floor has to
  answer "is this ref's first segment a bank name?" with exactly the same answer
  this module gives, and a re-declared copy of the regex is a copy that can
  drift.

  **Nothing changes for a consumer that does not configure a bank.** With no
  `memory-banks.yaml`, `Paths.memory_banks()` returns exactly one bank named
  `personal` at today's `memory_dir`, and `memory_dir` itself is untouched — so
  every existing call site keeps working with no edit. That equivalence is
  asserted by a test that sets no configuration at all.

  What a consumer gains: a declared list of corpora with a trust flag on each.
  `MemoryBank.is_shared` is the single question a rendering path should ask
  before injecting content (shared bank content is authored by other people and
  belongs in an `<untrusted-content>` fence), and `accepts_direct_writes` is
  `True` for the personal bank and nothing else, in any configuration —
  a config asking for `mode: rw` on a shared bank is coerced to `propose`
  (contribute by pull request) and warns. Banks are declared in
  `<workspace>/.multiplai/memory-banks.yaml`, beside `project-map.yaml`;
  a malformed, unreadable, or partly-invalid file yields the banks it could
  parse and always at least `personal`, so a typo can neither add a bank nor
  break a session.

  Three enforcement rules are worth knowing before you configure one, because
  each is a refusal you might otherwise read as a bug:

  - **`name: personal` relocates the corpus; it does not declare one.** The
    entry is honoured only if `path:` names a directory that already exists and
    no shared bank covers, and it can never change the bank's `mode`, `remote`
    or trust flags. Anything else keeps the configured `memory_dir`. The reason
    is that `is_shared` is `False` for this bank *by name alone*, so a config
    line that relocated it freely would point the trusted corpus at somebody
    else's repo — injected unfenced, written directly.
  - **No two banks may overlap**, in either direction, including two banks that
    resolve to the same directory by different routes. The check runs once over
    the fully-resolved list *after* parsing, so its answer does not depend on
    the order entries were written in, and every path is `resolve()`d so a
    symlinked `.multiplai/` cannot hide a nested bank. Where a directory is
    claimed by both a trusted and an untrusted bank, the untrusted bank wins.
  - **`MemoryBank` refuses to exist in a self-contradicting state.**
    `MemoryBank(name="team", mode="rw")` and
    `dataclasses.replace(shared, name="personal")` now raise `ValueError`, and
    `MemoryBank.file()` raises unless given a bare filename (it used to accept
    an absolute path, which `Path.__truediv__` treats as a total override).
    `load_banks` remains the only trusted factory and cannot produce any of
    these; the guard is for hand-built banks in consumer code.

  One behavioural note on refs: `split_bank_ref` lower-cases the bank segment
  (so `Team/dev.md` reaches a bank configured as `team` instead of resolving
  nowhere), and a ref whose bank segment is *empty* — `"/dev.md"`, `"//dev.md"`
  — now names **no** bank rather than `personal`. If you relied on `"/dev.md"`
  meaning `dev.md`, it is now a refusal; that spelling bypassed the
  bare-basename check consumers apply to `"dev.md"` itself.

### Changed

- **The `[sdk]` extra now requires `claude-agent-sdk>=0.2.139` (was
  `>=0.2.116`).** `run_agent` forwards `thinking` into
  `ClaudeAgentOptions(**opts_kwargs)`, and an SDK without that field raises
  `TypeError` on every call that sets it. The floor moves that failure from
  runtime to install time, where a resolver can refuse.

  Why you would move a pin for this: it lets you delete any code that detects
  the gap at runtime. Two plugins had grown a probe that inspects signatures
  before deciding whether to pass `thinking`, plus a warning naming a fix the
  person reading it could not perform. With the floor in place, an install
  either has the field or does not resolve, so the probe has nothing to decide.

  What you must change: nothing, if you resolve fresh — 0.2.139 is the newest
  release (2026-08-14). If you pin `claude-agent-sdk` yourself below 0.2.139,
  `multiplai-core[sdk]` will no longer solve alongside it. The `<0.3` ceiling is
  unchanged.

- **`import multiplai_core` no longer imports `asyncio` (lazy submodules).**
  The asyncio-heavy modules — `agent_runner`, `aio`, `model_client` — are now
  imported lazily via PEP 562. Every exported name still resolves through
  `from multiplai_core import X` exactly as before, and
  `multiplai_core.agent_runner` attribute access still works after a bare
  `import multiplai_core`; the import just happens on first use. Measured on
  the dev tree: package import drops ~35 ms → ~19 ms, which is real money
  inside a hook budget that only needs `get_paths()` / `option()` /
  `log_event()`. **What you must change:** nothing — unless you relied on
  `import multiplai_core` alone having already imported those submodules as a
  side effect (e.g. checking `sys.modules`), which was never documented.

  One consequence worth stating outright: `MULTIPLAI_SDK_CALL_TIMEOUT_S` is
  read once when `model_client` is first imported, and that moment is now the
  first use of the model path rather than `import multiplai_core`. The
  instruction changes from "set it before import" to "set it before your first
  model call" — strictly more forgiving, but a different moment than the old
  docstring named.

- **Internal simplification pass — no public API change.** One shared
  `_env_float` (model_client now imports agent_runner's), one atomic-write
  helper in `config`, one merge-or-rename helper in `log_utils` (rotation now
  streams via `shutil.copyfileobj` instead of slurping the old log into
  memory), the workspace-base cascade in `paths.resolve()` computed once
  instead of walking the marker discovery twice, `extract_json` rebuilt on
  `json.JSONDecoder.raw_decode` (unbalanced-JSON failures now raise
  `json.JSONDecodeError` — still a `ValueError`, message text differs),
  single-pass breaker replacement in `untrusted.defang`, and dead code removed
  (`model_client._DISALLOWED_TOOLS` no-op restatement, `env._EFFORT_TIERS`
  alias, an unused `deny_list` import). A failed `write_session_state` also no
  longer leaves a stale temp file behind — the cleanup `save_yaml` already had
  now applies to both writers, and the temp name carries pid + random suffix
  so two writers of the same file cannot delete each other's in-flight temp.

  Two behavior notes, because "no API change" is not the same as "nothing
  moved": `defang` and `Paths.resolve()` were checked exhaustively against the
  previous implementations (240,000 adversarial strings and 384 environment
  combinations respectively, zero differences), but **when
  `MULTIPLAI_SDK_CALL_TIMEOUT_S` is read has changed** — see the lazy-submodule
  entry above.

- **Workspace discovery now walks up to the nearest `.multiplai/` marker.**
  `Paths` resolution gains a third step between `$WORKSPACE` and the
  `~/.multiplai` standalone fallback: if `$CLAUDE_PROJECT_DIR` is set, its
  nearest ancestor containing a `.multiplai/` directory becomes the workspace
  base. This removes the coupling that made the workspace knowable only because
  a launcher exported `WORKSPACE` — a plugin installed on plain Claude Code
  inside an existing workspace previously wrote to `~/.multiplai` instead.

  **Explicit configuration still wins:** `workspace_dir` and `WORKSPACE` are
  both checked first. Two things are worth stating precisely, because the
  obvious reading of "only the fallback case is affected" is not quite right:

  - **`data_dir` ranks `CLAUDE_PLUGIN_DATA` *above* discovery** — the one place
    in this resolver that is not simply "most explicit first". A managed data
    dir is a fact about the install; a discovered marker is an inference. If
    discovery outranked it, `data_dir` — and with it `venv_dir`,
    `catalogs_dir`, logs and dream state — would move for **every** plugin
    install that has a managed data dir and no `WORKSPACE`, orphaning an
    already-bootstrapped venv and catalog set. Discovery exists to rescue the
    case that fell through to `~/.multiplai`, and that is the *last* step, not
    the `CLAUDE_PLUGIN_DATA` one. `memory_dir`, `diary_dir`, `now_dir` and
    `learnings_dir` do follow a discovered workspace — that is the point of the
    change, and none of them is runtime state.
  - **`$HOME` itself does not satisfy the marker test.** `~/.multiplai` is the
    standalone fallback layout, not a discovered workspace; counting it would
    fire for any session rooted at the home directory with no closer marker.

  The walk is bounded (12 levels, stops before `$HOME`) and **never starts from
  the cwd** — Claude shifts cwd between sub-projects of one workspace, so a
  cwd-rooted walk would make resolution depend on where a script happened to be
  run from. A **relative** `CLAUDE_PROJECT_DIR` (`.`, `..`) is therefore
  ignored rather than resolved, since resolving it re-introduces the cwd. If you
  test against `Paths`, scrub `CLAUDE_PROJECT_DIR` alongside `WORKSPACE`.

- **`model_client.DEFAULT_MODEL` and the default `MULTIPLAI_MODEL` ceiling now
  follow `env.CURRENT_MODEL["sonnet"]`** instead of the literal
  `claude-sonnet-4-6`. `CURRENT_MODEL` had already moved to `claude-sonnet-5`;
  these two defaults had not, so every caller that omitted `model=` — the whole
  extraction/dream/catalogs path — silently ran a generation behind and paid the
  older model's rate. Callers that pass an explicit `model=` are unaffected. If
  you relied on the old default, set `MULTIPLAI_MODEL=claude-sonnet-4-6` or pass
  `model=` at the call site.

  **This changes behaviour for every caller that omits `model=`, so it must ship
  in a `0.x.0` minor — never a patch.** See README → "Versioning and what a bump
  means".
- **`run_agent` is now fail-closed on tools.** `disallowed_tools=None` (the
  default) used to forward *nothing*, so under `permission_mode=
  "bypassPermissions"` every caller that did not pass a deny-list ran with the
  full tool set present and auto-approved — `Bash`, `Read`, `Write`, `WebFetch`
  included. Callers that feed untrusted text (fetched web pages, emails, logs)
  through `run_agent` were one injected instruction away from an auto-approved
  exfiltration chain.

  `allowed_tools` is now forwarded as the SDK's **`tools`** — the *base set* of
  tools that exist at all, which replaces the built-in set rather than adding
  to it — and paired with `disallowed_tools=deny_list(allowed_tools)` as a
  second layer. So a call naming no tools now runs with no tools, and a call
  naming `WebFetch` gets `WebFetch` and nothing else.

  **What you must change:** nothing, if you already pass `allowed_tools` for
  every tool you use — that is the supported way to open a tool and it keeps
  working. If you relied on the old behavior (tools available without naming
  them), name them in `allowed_tools`. `disallowed_tools=[]` opts out of the
  deny-list layer only; the base set still bounds the run to `allowed_tools`.
  There is deliberately no way to ask for the full built-in tool set back.

### Added

- **`multiplai_core.deny_list(allowed_tools)` and `TOOL_UNIVERSE`** — the
  complement helper and the tool list behind the deny-list layer, exported so
  consumers can compute the same list instead of copying it.
  `model_client._DISALLOWED_TOOLS` is now derived from it (`deny_list(None)`),
  so there is exactly one copy of the list in the repo.

  `TOOL_UNIVERSE` is a **tuple** (it is shared mutable state otherwise) and is
  **best-effort, not a safety floor** — `tools` is what makes the boundary a
  guarantee. It was re-derived on 2026-08-06 from the CLI's own generated
  schema list and grew from 18 names to 50, adding the egress tools
  (`Artifact`, `SendMessage`, `PushNotification`, `RemoteTrigger`), the
  deferred-execution tools (`Task*`, `Cron*`, `Workflow`, `ScheduleWakeup`,
  `Monitor`), `REPL`, `MultiEdit`, `NotebookRead`, `TodoWrite` and the MCP
  resource tools. The command to re-derive it is in the source comment.

- **A warning when `allowed_tools` names a tool outside `TOOL_UNIVERSE`** —
  either a typo (previously silent: the tool simply never appeared and the
  model improvised around it) or a tool newer than the list.

### Fixed

- **`plugin_options.option_var` (and every accessor built on it) now raises
  `ValueError` on a key that cannot name an environment variable.** A key
  containing `-`, `.`, a space, or a leading digit builds a
  `CLAUDE_PLUGIN_OPTION_<KEY>` name the harness never exports, so every read
  silently returned the default forever. The raise is deliberate where value
  parsing stays tolerant: a bad key is developer error caught by tests, not
  user config. If a consumer passes such a key today, that call site was
  already dead — rename the key in `plugin.json` to `[A-Za-z_][A-Za-z0-9_]*`
  form.

- **`run_agent` no longer leaks a raw `TypeError` when the installed
  `claude-agent-sdk` rejects an option.** `ClaudeAgentOptions(**kwargs)` sat
  outside the per-attempt error handling, so a signature mismatch (an older
  SDK without `tools`, `effort`, or `thinking`) escaped as `TypeError` —
  violating the documented contract that `run_agent` raises only
  `AgentRunError`/`AgentRunTimeout`, and bypassing every caller's
  `except AgentRunError`. It now raises `AgentRunError` carrying the
  original `TypeError` text.

- **`run_agent`'s `_HOOK_CHILD_SESSION` guard can no longer be cleared by a
  caller's `env`.** The child env was built `{"_HOOK_CHILD_SESSION": "1",
  **env}`, so `env={"_HOOK_CHILD_SESSION": ""}` (or any override) disabled the
  fork-bomb guard that stops hooks from re-firing inside SDK child sessions.
  The guard is now merged last and always wins. No caller passed an override
  in this repo or its consumer; if yours did, it was getting an unguarded
  child, which is the bug.

## [0.13.0] – 2026-08-05

### Added

- **`multiplai_core.plugin_options`** — one place that reads Claude Code plugin
  `userConfig` values under the name the harness actually exports. Exports
  `option`, `option_bool`, `option_int`, `option_float`, `option_present`,
  `option_var` and `OPTION_PREFIX`. Callers pass the **bare option name**
  (`option("enable_skills")`); the module uppercases it, because Claude Code
  exports `CLAUDE_PLUGIN_OPTION_<KEY>` with `<KEY>` **uppercased**
  ([plugins reference](https://code.claude.com/docs/en/plugins-reference.md)).
  Malformed values log a warning and yield the caller's default — these run
  inside hooks and must never raise.

### Fixed

- **Plugin options were read in the wrong case and therefore never read at
  all.** `paths.py` (`workspace_dir`, `data_dir`, `memory_dir`, `diary_dir`,
  `now_dir`, `learnings_dir`) and `model_client.py` (`anthropic_api_key`) all
  looked up `CLAUDE_PLUGIN_OPTION_<lowercase key>`, which the harness never
  sets, so every one of them silently fell through to its fallback.
  **What you gain:** these options take effect for the first time. **What to
  check before moving your pin:** if you were relying on the fallback path
  (`WORKSPACE`, `CLAUDE_PLUGIN_DATA`, `~/.multiplai`) while *also* having one of
  these options configured, the option now wins. Cascade order and defaults are
  otherwise unchanged — only the variable name consulted changed. There is
  deliberately **no lowercase fallback**; a regression test fails the build if a
  lowercase read reappears anywhere in `src/`.

## [0.12.1] – 2026-08-05

### Changed

- **`uv.lock` refreshed; no declared dependency range moved.** Notably
  `anthropic` 0.102.0 → 0.120.2, `claude-agent-sdk` 0.2.119 → 0.2.129 and
  `cryptography` 49.0.0 → 50.0.0 (the last carries advisories). **Nothing to do
  for a pin** — no export, signature or declared constraint changed, so this is
  invisible to anyone resolving fresh; it matters only if you vendor our lock.
- **Dependabot now runs with `versioning-strategy: increase-if-necessary`.** Its
  default strategy had been rewriting the *declared* floors in
  `pyproject.toml` to whatever it had just resolved — it proposed
  `anthropic>=0.40` → `>=0.120.2` and moved the deliberately-chosen
  `claude-agent-sdk>=0.2.116` floor to `>=0.2.128`. For a library those raised
  floors are a real cost to consumers: they narrow what you can resolve
  alongside us for no stated reason. `tests/test_pyproject_sdk_floor.py`
  caught it, which is what that guard is for. Dependabot will now touch a
  declared range only when a new version genuinely falls outside it.

## [0.12.0] – 2026-07-31

### Added

- **`run_agent` now logs an `alive` heartbeat while a call is in flight.**
  Between `START` and `DONE` a run emitted nothing, so a multi-minute call was
  indistinguishable from a wedged one — the only signal was a `DONE`/`FAIL`
  line that might be half an hour away. Every attempt now logs at INFO, every
  60 s by default:
  `run_agent [<label>] alive 120s attempt=1/2 turns=3 text=41252 bytes`.
  The byte count is the useful part: it separates "slow but producing" from
  "stalled with nothing". The task is cancelled and awaited when the attempt
  ends, so nothing keeps ticking past a return, a timeout, or into a retry
  backoff. **Nothing to do for a pin** — no signature or export changed. The
  interval is `MULTIPLAI_AGENT_HEARTBEAT_S`, read at *call* time (not import),
  so you can set it per run; **opt out with `MULTIPLAI_AGENT_HEARTBEAT_S=0`**
  (`0` or negative disables it) if your caller's log must stay quiet.
- **`ModelClient.query()` gains a keyword-only `timeout_s: float | None = None`**
  — a per-call override of the SDK hard timeout, on `AgentSDKClient` and (for
  interface parity, where it is accepted and ignored like `effort`)
  `AnthropicAPIClient`. `None` keeps today's behaviour exactly: the module
  default from `MULTIPLAI_SDK_CALL_TIMEOUT_S`. Until now the ceiling was
  reachable only as a module global read from the env at import, so a caller
  that needed a longer timeout for **one** oversized request had to patch
  `model_client._SDK_CALL_TIMEOUT_S` — private, and racy under
  `asyncio.gather`, where it changes the ceiling for every call in flight.
  Pass the keyword instead. **Action for pin-movers:** none if you only call
  `query()`; if you *implement* `ModelClient` out of tree (a registered
  provider backend), add `timeout_s: float | None = None` to your `query()`
  signature — ignoring it is fine, and `isinstance` against the runtime-checkable
  Protocol was never affected.

## [0.11.0] – 2026-07-27

### Added

- **`EFFORT_TIERS` and `KNOWN_EFFORTS` are now exported** — the effort-name
  table `pick_effort` caps against, previously private as `_EFFORT_TIERS`.
  Validate against these instead of mirroring the table: a drifted copy is
  worse than none, because `pick_effort` normalizes a name it does not
  recognize away and floors to `"high"`, so a caller that believes an unknown
  name is valid silently loses its own "unknown → default" fallback.
  `EFFORT_TIERS` is a read-only mapping name → rank (`low` 1 … `max` 5); treat
  membership as the question and the integers as relative order only, since a
  future release may add a tier. `KNOWN_EFFORTS` is `frozenset(EFFORT_TIERS)`
  for membership tests. **Action for pin-movers:** if you keep a hand-copied
  list of effort names (multiplai-cc-mktplace's buildme `KNOWN_EFFORTS` did),
  delete it and import this one. Purely additive — `_EFFORT_TIERS` still works.
- `SECURITY.md` — how to report a vulnerability (security@spikelab.org), what
  this code can reach, which versions get fixes, and how the immutable-tag
  delivery model (README → Availability guarantee) bounds the blast radius.
  No API change; nothing to do for a pin.

### Changed

- README intro no longer describes the suite as improving itself — the memory
  system learns what the user approves, and the docs now say exactly that.
  Docs only; no API change.

## [0.10.0] – 2026-07-27

### Added

- **`untrusted` module** — consolidated defang/fence primitives for
  externally-authored text, replacing the four diverged copies in
  `multiplai-cc-mktplace` (log-doctor's `defang`/`fence`/`contains_injection`,
  gmail's `defang`, slack's `_defang`, deep-research's `defang_untrusted`).
  New exports: `defang`, `fence`, `contains_injection`, `markdown_notice`,
  `bracket_notice`.
  - `defang(text, limit=None, *, markdown_fences=True, mark_injections=False)`
    always strips control/bidi/zero-width characters (including U+2028/U+2029),
    strips full ANSI sequences, and HTML-escapes the `<untrusted-content>`
    markers. `None`/falsy → `""`; non-str input is `str()`-coerced. The
    escaping path is idempotent, so chained defangs don't double-escape.
  - **`markdown_fences` defaults to `True`** — the safe behaviour is the
    default one, so a caller who never thinks about the flag still gets a
    fence the payload cannot break out of. If your output is *not* markdown
    (plain stdout, a JSON field), pass `markdown_fences=False` to keep
    ` ``` ` in the payload intact: that is the byte-for-byte equivalent of
    the gmail/slack/deep-research copies. `mark_injections` defaults to
    `False` and is an annotation, not a boundary; log-doctor's exact output is
    `defang(text, limit, mark_injections=True)`.
  - `fence(text, source, limit=None) -> list[str]` reproduces log-doctor's
    fenced-block contract: `[]` on empty body, ` ```text ` inner fence,
    defanged `source` attribute, injection spans marked `⟪INJECTION?⟫…⟪/⟫`.
  - `markdown_notice(what, channel, *, injection_marker=False)` and
    `bracket_notice(channel)` rebuild the two existing notice shapes
    byte-exactly (log-doctor's blockquote; gmail/slack's bracketed one-liner).

  For a plugin author: if your script carries a local defang copy, moving your
  pin to the release containing this lets you delete it and import from core.
  Two deliberate improvements on the copies, so output is *not* byte-identical
  in these two cases: `fence()` now escapes `"` in the `source` attribute (a
  label containing a quote could previously close the attribute and append
  attributes to our own tag), and the `ignore …` injection pattern now matches
  "ignore **the** previous instructions", which every copy missed. Both
  strictly widen protection; neither changes a signature.

### Added — documentation and tooling

- This `CHANGELOG.md`, a stated compatibility promise in `README.md`, a gated
  `release.sh`, CI on Python 3.11 and 3.12, and a `CLAUDE.md` for agents
  editing the library.

## [0.9.0] – 2026-07-26

### Added

- **Provider seam** for cross-family model clients. New exports:
  `ModelSpec`, `parse_model_spec`, `create_client_for`, `register_provider`,
  `unregister_provider`, `registered_providers`, `UnknownProviderError`,
  `DEFAULT_PROVIDER`. A bare model ID still resolves to Anthropic, so existing
  config values and call sites behave exactly as before. Non-Anthropic backends
  do **not** ship here — an out-of-tree factory joins the registry, because
  choosing a provider means choosing whose API key and whose bill.
  Parsing splits on the *first* colon only (`ollama:llama3:70b` →
  provider `ollama`, model `llama3:70b`).
- **`pick_effort(default, task=…)`** — effort becomes a first-class second axis
  next to `pick_model`, resolved per `multiplai.conf` task section with the same
  fallback shape and capped by the `MULTIPLAI_EFFORT` ceiling. Effort tiers rank
  `low < medium < high < xhigh < max`.
- **`pick_model_spec(default_tier, task=…)`** — the provider-qualified
  equivalent of `pick_model`, returning a `ModelSpec`.
- **Direct-API prompt caching.** `model_client.cacheable_system()` attaches an
  `ephemeral` cache breakpoint to long, stable system prompts on the
  Anthropic-API fallback path, which previously sent `system=` as a bare string
  and re-paid full input price on every call. Prompts below
  `MIN_CACHEABLE_SYSTEM_BYTES` (4096) pass through unchanged. This changes
  billing, not behaviour — responses are identical. The Agent-SDK path already
  cached on its own.

### Fixed

- `packaging` is declared as a direct `dev` dependency instead of being leaned
  on as a transitive dependency of pytest; a dead Python-version guard in the
  tests was dropped.

### Notes for consumers

- Purely additive at the export level: nothing exported by `0.8.1` was removed
  or renamed, so a pin bumped from `v0.8.1` needs no code changes.

## [0.8.1] – 2026-07-15

### Fixed

- **`[sdk]` extra now resolves a working Agent SDK.** The floor moved to
  `claude-agent-sdk>=0.2.116` (was `>=0.1,<0.2`): the 0.1.x line misparses the
  terminal result message emitted by modern Claude CLIs (>= 2.x) and raises
  `Claude Code returned an error result: success` after a full generation — a
  deterministic failure the retry wrapper cannot help with. The floor matches
  the one pinned by `multiplai-kit` / `multiplai-gui` so all SDK consumers
  resolve compatibly.
- Ceiling added: `claude-agent-sdk<0.3`, with a test guarding the constraint. A
  single minor bump (0.1 → 0.2) already shipped a breaking result-message parse
  change, so an uncapped consumer could silently re-break on a future release.

### Changed

- `log_utils.setup_logging(propagate_loggers=…)` caveats documented; a test
  fixture now restores the package logger level it changes.

### Notes for consumers

- Fixes only — no API change. Consumers on `v0.8.0` using the `[sdk]` extra
  should take this.

## [0.8.0] – 2026-07-15

### Added

- **`setup_logging(propagate_loggers=…)`** — opt in to capturing loggers from
  named third-party packages into the component log file, for scripts that need
  a dependency's output on disk alongside their own.

### Changed

- The README states the **availability guarantee** that the delivery model rests
  on: this repository stays public, release tags are immutable (never moved,
  deleted, or reused), and fixes ship as new tags.

## [0.7.0] – 2026-07-09

### Added

- **Semantic model tiers.** New exports `pick_model(default_tier, task=…)` and
  the `CURRENT_MODEL` registry: a consumer asks for a tier (`opus`, `sonnet`,
  `haiku`) and gets the current model ID for it, resolved per `multiplai.conf`
  task section and capped by the `MULTIPLAI_MODEL` env ceiling. Callers stop
  hard-coding dated model IDs that go stale on every model release.

## [0.6.0] – 2026-07-09

### Added

- **`multiplai_core.costing`** — a pricing table (`pricing.json`), cost math
  (`TokenCounts`, `resolve_model_rates`, `price_tokens`, `build_record`), and a
  monthly JSONL ledger under `<data_dir>/costs/ledger-YYYY-MM.jsonl`
  (`costs_dir`, `ledger_file`, `append_records`). Model IDs match by exact id,
  then date-suffix-stripped id, then longest known prefix, so a newly dated
  model still prices.
- **Cost-ledger tap in `run_agent`** via a new keyword-only
  `component="…"` argument: pass a component tag (e.g. `"buildme"`) and each
  agent run appends a priced record to the ledger. Defaults to `""`, which
  records nothing — existing calls are unaffected.

[Unreleased]: https://github.com/spikelab/multiplai-core/compare/v0.34.0...HEAD
[0.34.0]: https://github.com/spikelab/multiplai-core/compare/v0.33.0...v0.34.0
[0.33.0]: https://github.com/spikelab/multiplai-core/compare/v0.32.0...v0.33.0
[0.32.0]: https://github.com/spikelab/multiplai-core/compare/v0.31.2...v0.32.0
[0.31.2]: https://github.com/spikelab/multiplai-core/compare/v0.31.1...v0.31.2
[0.31.1]: https://github.com/spikelab/multiplai-core/compare/v0.31.0...v0.31.1
[0.31.0]: https://github.com/spikelab/multiplai-core/compare/v0.30.0...v0.31.0
[0.30.0]: https://github.com/spikelab/multiplai-core/compare/v0.29.1...v0.30.0
[0.29.1]: https://github.com/spikelab/multiplai-core/compare/v0.29.0...v0.29.1
[0.29.0]: https://github.com/spikelab/multiplai-core/compare/v0.28.0...v0.29.0
[0.28.0]: https://github.com/spikelab/multiplai-core/compare/v0.27.0...v0.28.0
[0.27.0]: https://github.com/spikelab/multiplai-core/compare/v0.26.2...v0.27.0
[0.26.2]: https://github.com/spikelab/multiplai-core/compare/v0.26.1...v0.26.2
[0.26.1]: https://github.com/spikelab/multiplai-core/compare/v0.26.0...v0.26.1
[0.26.0]: https://github.com/spikelab/multiplai-core/compare/v0.25.0...v0.26.0
[0.25.0]: https://github.com/spikelab/multiplai-core/compare/v0.24.1...v0.25.0
[0.24.1]: https://github.com/spikelab/multiplai-core/compare/v0.24.0...v0.24.1
[0.24.0]: https://github.com/spikelab/multiplai-core/compare/v0.23.0...v0.24.0
[0.23.0]: https://github.com/spikelab/multiplai-core/compare/v0.22.0...v0.23.0
[0.22.0]: https://github.com/spikelab/multiplai-core/compare/v0.21.0...v0.22.0
[0.21.0]: https://github.com/spikelab/multiplai-core/compare/v0.20.0...v0.21.0
[0.20.0]: https://github.com/spikelab/multiplai-core/compare/v0.19.0...v0.20.0
[0.19.0]: https://github.com/spikelab/multiplai-core/compare/v0.18.0...v0.19.0
[0.18.0]: https://github.com/spikelab/multiplai-core/compare/v0.17.0...v0.18.0
[0.17.0]: https://github.com/spikelab/multiplai-core/compare/v0.16.0...v0.17.0
[0.16.0]: https://github.com/spikelab/multiplai-core/compare/v0.15.0...v0.16.0
[0.15.0]: https://github.com/spikelab/multiplai-core/compare/v0.14.0...v0.15.0
[0.14.0]: https://github.com/spikelab/multiplai-core/compare/v0.13.0...v0.14.0
[0.13.0]: https://github.com/spikelab/multiplai-core/compare/v0.12.1...v0.13.0
[0.12.1]: https://github.com/spikelab/multiplai-core/compare/v0.12.0...v0.12.1
[0.12.0]: https://github.com/spikelab/multiplai-core/compare/v0.11.0...v0.12.0
[0.11.0]: https://github.com/spikelab/multiplai-core/compare/v0.10.0...v0.11.0
[0.10.0]: https://github.com/spikelab/multiplai-core/compare/v0.9.0...v0.10.0
[0.9.0]: https://github.com/spikelab/multiplai-core/compare/v0.8.1...v0.9.0
[0.8.1]: https://github.com/spikelab/multiplai-core/compare/v0.8.0...v0.8.1
[0.8.0]: https://github.com/spikelab/multiplai-core/compare/v0.7.0...v0.8.0
[0.7.0]: https://github.com/spikelab/multiplai-core/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/spikelab/multiplai-core/compare/v0.5.2...v0.6.0
