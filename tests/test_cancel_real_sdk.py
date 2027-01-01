"""Cancelling ``run_agent`` ends the CLI process, with the real claude-agent-sdk.

The CLI is a script that answers the SDK's handshake, reports a cost and then
works forever. Needs the ``sdk`` extra: ``uv run --extra dev --extra sdk pytest``.
"""

import os
import subprocess
import sys

import pytest

pytest.importorskip("claude_agent_sdk")

CLI = """\
#!{python}
import json, os, signal, sys, time
if "-v" in sys.argv or "--version" in sys.argv:
    sys.exit(print("2.1.301 (Claude Code)"))
if {ignores_sigterm}:
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
def out(**message):
    print(json.dumps(message), flush=True)
for line in sys.stdin:
    message = json.loads(line)
    if message["type"] == "control_request":
        out(type="control_response", response={{"subtype": "success",
            "request_id": message["request_id"], "response": {{}}}})
    elif message["type"] == "user":
        break
out(type="system", subtype="init", session_id="s")
out(type="result", subtype="error_during_execution", is_error=True, duration_ms=1,
    duration_api_ms=1, num_turns=1, session_id="s", total_cost_usd=0.25,
    usage={{"input_tokens": 1, "output_tokens": 1}})
with open({pid_file!r} + ".tmp", "w") as f:
    f.write(str(os.getpid()))
os.rename({pid_file!r} + ".tmp", {pid_file!r})
while True:
    time.sleep(1)
"""

# A program of its own, because the end of its event loop is part of the test:
# asyncio.run cancels every task that is left. That stopped the CLI before
# run_agent did, and on SDK 0.2.168 it cuts short a stop that has begun.
PROGRAM = """\
import asyncio, functools, os, sys, time
import claude_agent_sdk as sdk
from multiplai_core.agent_runner import run_agent
from multiplai_core.costing import iter_ledger

cli, pid_file = sys.argv[1:]
sdk.ClaudeAgentOptions = functools.partial(sdk.ClaudeAgentOptions, cli_path=cli)

async def main():
    task = asyncio.ensure_future(run_agent("hi", component="t"))
    while not os.path.exists(pid_file):
        await asyncio.sleep(0.01)
    await asyncio.sleep(0.2)  # let the SDK read the cost
    start = time.monotonic()
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        seconds = time.monotonic() - start
    try:
        os.kill(int(open(pid_file).read()), 0)
    except ProcessLookupError:
        return seconds
    sys.exit("the CLI still runs after the cancelled call ended")

print(asyncio.run(main()), *[r["cost_usd"] for r in iter_ledger()])
"""


@pytest.mark.parametrize("ignores_sigterm", [False, True])
def test_a_cancelled_default_run_ends_its_process(ignores_sigterm, tmp_path):
    cli, pid_file = tmp_path / "cli", tmp_path / "pid"
    cli.write_text(
        CLI.format(
            python=sys.executable,
            ignores_sigterm=ignores_sigterm,
            pid_file=str(pid_file),
        )
    )
    cli.chmod(0o755)
    try:
        done = subprocess.run(
            [sys.executable, "-c", PROGRAM, str(cli), str(pid_file)],
            env={**os.environ, "WORKSPACE": str(tmp_path)},
            check=False,
            capture_output=True,
            text=True,
            timeout=60,
        )
    finally:
        try:
            os.kill(int(pid_file.read_text()), 9)
            alive = True
        except ProcessLookupError:
            alive = False
    assert not alive
    assert done.returncode == 0, done.stderr
    seconds, *costs = map(float, done.stdout.split())
    assert costs == [0.25]
    assert seconds < 20  # the SDK's two waits of 5 s, with room for a slow machine
