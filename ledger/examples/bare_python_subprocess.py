import subprocess
import sys
from pathlib import Path


def test_入口から起動して出たURLで課題を読める(directory: Path, tmp_path: Path) -> None:
    command = (sys.executable, "-m", "yurecheck.rating.serve", str(directory), "--rater", "r01", "--group", "creator")
    given = ("--out", str(tmp_path / "s01.jsonl"), "--port", "0")
    with subprocess.Popen((*command, *given), stdout=subprocess.PIPE, encoding="utf-8") as process:
        try:
            assert process.stdout is not None
            assert process.stdout.readline().startswith("http://127.0.0.1:")
        finally:
            process.terminate()


def test_読み込みは重い依存を呼ばない() -> None:
    script = "import sys, yurecheck.search.optimize; sys.exit('igl' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", script], check=False).returncode == 0
