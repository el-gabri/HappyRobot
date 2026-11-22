"""scripts/scan-secrets.sh must find any secret value from an env file in the repository, and name only its key.

The values these tests look for are built at run time, so this file never contains them.
"""

import os
import shutil
import subprocess
import uuid
from pathlib import Path

import pytest

REPO = Path(__file__).parents[3]
SCRIPT = REPO / "scripts" / "scan-secrets.sh"
TRACKED_VALUE = "https://carrier-api-production-407540e8.up.railway.app"  # in README.md


def _bash() -> str | None:
    git_bash = Path(r"C:\Program Files\Git\bin\bash.exe")  # not WSL's bash.exe, which PATH may find first
    if os.name == "nt" and git_bash.exists():
        return str(git_bash)
    return shutil.which("bash")


BASH = _bash()
pytestmark = pytest.mark.skipif(BASH is None, reason="needs bash")


def scan(tmp_path: Path, env_text: str) -> subprocess.CompletedProcess:
    env_file = tmp_path / "scan.env"
    env_file.write_text(env_text, encoding="utf-8")
    return subprocess.run(
        [BASH, SCRIPT.as_posix()], cwd=REPO, env={**os.environ, "ENV_FILE": env_file.as_posix()},
        capture_output=True, text=True, timeout=300,
    )


def unused_value() -> str:
    return f"unused-{uuid.uuid4().hex}"


def test_a_value_in_a_tracked_file_is_reported_by_its_key_only(tmp_path):
    result = scan(tmp_path, f"SELF_CHECK={TRACKED_VALUE}\n")
    assert result.returncode == 1
    assert "HIT SELF_CHECK in README.md" in result.stdout
    assert TRACKED_VALUE not in result.stdout + result.stderr


def test_public_keys_and_short_values_are_skipped(tmp_path):
    result = scan(tmp_path, f"SHORT=abc\nCARRIER_API_URL={TRACKED_VALUE}\n# A comment\n\nUNUSED={unused_value()}\n")
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip() == "clean: 1 values checked"


def test_each_comma_separated_value_is_checked(tmp_path):
    result = scan(tmp_path, f"KEYS={unused_value()}, {TRACKED_VALUE}\n")
    assert result.returncode == 1
    assert "HIT KEYS in README.md" in result.stdout


def test_a_missing_env_file_is_an_error(tmp_path):
    result = subprocess.run(
        [BASH, SCRIPT.as_posix()], cwd=REPO, env={**os.environ, "ENV_FILE": (tmp_path / "none.env").as_posix()},
        capture_output=True, text=True, timeout=60,
    )
    assert result.returncode != 0 and "clean" not in result.stdout
