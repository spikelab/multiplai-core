"""`reserve_id` across processes: every number handed out is distinct, so
two runs sharing one decisions.md never write the same D<n> (review finding
H10: the number was written after the lock was released)."""

from __future__ import annotations

import subprocess
import sys

CHILD = """
import sys
from pathlib import Path
from multiplai_core.decisions import reserve_id
path = Path(sys.argv[1])
print(" ".join(str(reserve_id(path)) for _ in range(int(sys.argv[2]))))
"""


def test_processes_reserving_at_once_never_get_the_same_number(tmp_path):
    path = tmp_path / "decisions.md"
    procs, each = 8, 120
    children = [
        subprocess.Popen(
            [sys.executable, "-c", CHILD, str(path), str(each)],
            stdout=subprocess.PIPE,
            text=True,
        )
        for _ in range(procs)
    ]
    numbers = []
    for child in children:
        out, _ = child.communicate(timeout=120)
        assert child.returncode == 0
        numbers += [int(n) for n in out.split()]
    assert len(numbers) == procs * each
    assert len(set(numbers)) == len(numbers), "a number was handed out twice"
    assert sorted(numbers) == list(range(1, procs * each + 1))
