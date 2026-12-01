"""Weather download failures in `analysis descent` should give a one-line error, not a traceback.

Offline: the NOAA download is faked, so this runs in CI.
Run with: .venv/Scripts/python tests/test_weather_errors.py (replace slash with backslash)
"""
import json
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
from urllib.error import URLError

import matplotlib
matplotlib.use("Agg")

from click.testing import CliRunner

from yasradPDS.interface.cli import cli

ROOT = Path(__file__).parents[1] / "src/yasradPDS/config"


def run_descent(site_changes: dict):
    site = json.loads((ROOT / "site.json").read_text()) | site_changes
    with tempfile.TemporaryDirectory() as tmp:
        site_path = Path(tmp) / "site.json"
        site_path.write_text(json.dumps(site))
        return CliRunner().invoke(cli, ["analysis", "descent", "-i", str(ROOT / "system.json"), "-s", str(site_path)])


def assert_clean_error(result, message: str):
    """Exit code 1 with a one-line 'Error: ...', not a traceback."""
    assert isinstance(result.exception, SystemExit), f"crashed: {result.exception!r}"
    assert result.exit_code == 1 and message in result.output, result.output


def test_no_internet():
    with mock.patch("urllib.request.urlretrieve", side_effect=URLError("no route to host")):
        result = run_descent({"atmosphere": "ensemble"})
    assert_clean_error(result, "Could not download ensemble weather data: no route to host")


def test_date_too_far_ahead():
    far = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
    result = run_descent({"atmosphere": "ensemble", "date": far})
    assert_clean_error(result, "ensemble atmosphere: date must be within the next 14 days")


if __name__ == "__main__":
    test_no_internet()
    test_date_too_far_ahead()
    print("all passed")
