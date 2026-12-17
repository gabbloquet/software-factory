import os
import sys
import time
from pathlib import Path

from software_factory.execution import run_command

PARENT = """import subprocess, sys
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(20)"])
open("child.pid", "w").write(str(child.pid))
child.wait()
"""


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_a_timeout_stops_the_whole_family_of_processes(tmp_path: Path):
    (tmp_path / "parent.py").write_text(PARENT)
    started = time.monotonic()

    record = run_command("slow", f"{sys.executable} parent.py; true", tmp_path, timeout=2)

    assert record["outcome"] == "error"
    assert time.monotonic() - started < 10
    time.sleep(0.5)
    assert not alive(int((tmp_path / "child.pid").read_text()))
