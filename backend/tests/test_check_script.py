"""scripts/check.sh is the gate shared by agents and CI; keep its contract stable."""

import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check.sh"


def test_script_is_executable_and_parses() -> None:
    assert SCRIPT.stat().st_mode & 0o111
    subprocess.run(["bash", "-n", str(SCRIPT)], check=True)


def test_unknown_mode_is_a_usage_error() -> None:
    result = subprocess.run(
        [str(SCRIPT), "bogus"], capture_output=True, text=True, check=False, timeout=30
    )
    assert result.returncode == 64
    assert "usage" in result.stderr


def test_require_pg_turns_a_missing_database_into_a_failure() -> None:
    from tests import conftest

    source = Path(conftest.__file__).read_text()
    assert 'os.environ.get("REQUIRE_PG") == "1"' in source
