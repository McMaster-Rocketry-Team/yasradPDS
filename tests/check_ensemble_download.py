"""Live NOAA GEFS ensemble check: downloads real data, builds the ensemble atmosphere, runs descent on it.

Not named test_*.py on purpose: CI runs every test_*.py and this needs NOMADS up (slow, flaky).
Run by hand with: .venv/Scripts/python tests/check_ensemble_download.py (replace slash with backslash)
Takes about a minute (NOMADS asks for 2 s between downloads).
"""
import json
import math
import re
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")  # no window, so plt.show() returns instead of blocking

from click.testing import CliRunner

from yasradPDS.interface.cli import cli
from yasradPDS.utils.atmosphere import LaunchSite, build
from yasradPDS.utils.atmosphericDataFetch import _get_grib_GEFS_Ensemble_URLs

ROOT = Path(__file__).parents[1] / "src/yasradPDS/config"


def at(profile: Any, height: float) -> float:
    """Value of an env profile (env.pressure, ...) at a height ASL. RocketPy is untyped and
    Function.__call__ can also return plot() -> None, so Pylance needs the float pinned here."""
    return float(profile(height))


def check_file_time_matches_launch():
    """The GEFS file picked (cycle start + forecast hour) must be the one nearest the launch time."""
    now = datetime.now(timezone.utc)
    for launch, tolerance_h in ((now, 1.5), (now + timedelta(days=1), 1.5), (now + timedelta(days=12), 3)):
        url = _get_grib_GEFS_Ensemble_URLs(launch, 1)[0]
        match = re.search(r"gefs\.(\d{8})%2F(\d\d).*\.f(\d{3})", url)
        assert match, f"unexpected URL format: {url}"
        day, cycle, hour = match.groups()
        valid = datetime.strptime(day + cycle, "%Y%m%d%H").replace(tzinfo=timezone.utc) + timedelta(hours=int(hour))
        off_h = abs((valid - launch).total_seconds()) / 3600
        assert off_h <= tolerance_h, f"launch {launch} got file valid {valid} ({off_h:.1f} h off)"


def check_ensemble_atmosphere():
    """Download 3 members and sanity-check the resulting atmosphere against real-world ranges."""
    site = LaunchSite.from_dict({k: v for k, v in json.loads((ROOT / "site.json").read_text()).items()
                                 if k not in ("atmosphere", "date")})
    env = build(site, "ensemble", date=datetime.now(timezone.utc) + timedelta(days=1), num_ensembles=3)
    ground = site.elevation

    p_low, p_5km, p_10km = at(env.pressure, ground + 100), at(env.pressure, 5000), at(env.pressure, 10000)
    assert 85_000 < p_low < 105_000, f"near-ground pressure {p_low:.0f} Pa"
    assert 50_000 < p_5km < 60_000, f"5 km pressure {p_5km:.0f} Pa"  # 500 mb sits near 5.5 km
    assert p_low > p_5km > p_10km, "pressure must drop with height"

    t_low, t_10km = at(env.temperature, ground + 100), at(env.temperature, 10000)
    assert 230 < t_low < 320, f"near-ground temperature {t_low:.1f} K"
    assert 190 < t_10km < 245, f"10 km temperature {t_10km:.1f} K"
    assert t_10km < t_low, "troposphere must cool with height"

    for h in (ground + 100, 3000, 10000):
        speed = math.hypot(at(env.wind_velocity_x, h), at(env.wind_velocity_y, h))
        assert math.isfinite(speed) and speed < 150, f"wind {speed:.1f} m/s at {h} m"


def check_descent_runs_on_ensemble():
    """`analysis descent` with an ensemble site and no --date (defaults to now), as a user would run it."""
    site = json.loads((ROOT / "site.json").read_text()) | {"atmosphere": "ensemble"}
    site.pop("date", None)
    with tempfile.TemporaryDirectory() as tmp:
        site_path = Path(tmp) / "site.json"
        site_path.write_text(json.dumps(site))
        result = CliRunner().invoke(cli, ["analysis", "descent", "-i", str(ROOT / "system.json"), "-s", str(site_path)])
    assert result.exit_code == 0, f"{result.output}\n{result.exception!r}"


if __name__ == "__main__":
    for check in (check_file_time_matches_launch, check_ensemble_atmosphere, check_descent_runs_on_ensemble):
        check()
        print(f"ok  {check.__name__}")
