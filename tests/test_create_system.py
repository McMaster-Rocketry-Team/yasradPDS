"""Runs `yasradPDS solve` on system.json and checks the system builds.

Run with: .venv/Scripts/python tests/test_create_system.py (replace slash with backslash)
"""
import json
import tempfile
from pathlib import Path

from click.testing import CliRunner

from yasradPDS.interface.cli import cli

SAMPLE = Path(__file__).parents[1] / "src/yasradPDS/config/system.json"


def run_create_system(inputs: dict | str):
    """Inputs as a dict, or raw file text to test unreadable files."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "system.json"
        path.write_text(inputs if isinstance(inputs, str) else json.dumps(inputs))
        return CliRunner().invoke(cli, ["solve", "-i", str(path), "--show"])


def sample() -> dict:
    return json.loads(SAMPLE.read_text())


def assert_clean_error(result, message: str):
    """Exit code 1 with a one-line 'Error: ...', not a traceback."""
    assert isinstance(result.exception, SystemExit), f"crashed: {result.exception!r}"
    assert result.exit_code == 1, result.output
    assert f"Error: {message}" in result.output, result.output


def test_old_geometry_spelling_builds():
    """Files saved before the semi_ellipsoid spelling fix must still load."""
    text = SAMPLE.read_text().replace("semi_ellipsoid", "semi_elipsoid")
    assert "semi_elipsoid" in text
    result = run_create_system(text)
    assert result.exit_code == 0, result.output


def test_sample_builds():
    inputs = sample()
    result = run_create_system(inputs)
    print(result.output)
    assert result.exit_code == 0, result.output
    assert f"Created system {inputs['name']!r} with 2 stages" in result.output
    assert "[drogue]" in result.output and "[main]" in result.output


def test_show_is_readable():
    output = run_create_system(sample()).output
    lines = [" ".join(line.split()) for line in output.splitlines()]
    assert "main_diameter 10 ft (3.05 m)" in lines, output
    assert "fabric_density 0.066 kg/m^2" in lines, output
    assert "canopy_mass not calculated" in lines, output
    assert any(line.startswith("deploy_velocity 25 m/s -> ") for line in lines), output
    assert "_Line(" not in output and "None" not in output, output


def test_drogue_shock_warning():
    inputs = sample()
    assert "Warning" not in run_create_system(inputs).output
    shock = 7.76  # sample drogue's opening shock, N
    inputs["drogue"]["max_shock_upper"] = shock * 2 * 1.1  # just inside the limit with FOS 2
    inputs["drogue"]["max_shock_lower"] = shock * 2 * 0.9  # just over it
    result = run_create_system(inputs)
    assert result.exit_code == 0, result.output  # warns, doesn't block
    assert "Warning: drogue opening shock (lower)" in result.output, result.output
    assert "shock (upper)" not in result.output, result.output


def test_bad_inputs_give_clean_error():
    inputs = sample()
    inputs["main"]["mass_upper"] += 1  # total mass no longer matches the drogue
    assert_clean_error(run_create_system(inputs), "total mass differs")


def test_missing_default_file():
    with tempfile.TemporaryDirectory() as tmp:
        result = CliRunner().invoke(cli, ["solve", "-i", str(Path(tmp) / "system.json")])
    assert result.exit_code == 2, result.output  # click's usage error
    assert "does not exist" in result.output


def test_broken_json():
    assert_clean_error(run_create_system("{not json"), "")
    assert "is not valid JSON" in run_create_system("{not json").output


def test_missing_line():
    inputs = sample()
    del inputs["main"]["shroud"]
    assert_clean_error(run_create_system(inputs), "")
    assert "shroud" in run_create_system(inputs).output


def test_negative_mass():
    inputs = sample()
    inputs["main"]["mass_upper"] = -1.0
    assert_clean_error(run_create_system(inputs), "main: mass_upper must be >= 0")


def test_zero_break_strength():
    inputs = sample()
    inputs["main"]["shroud"]["break_strength"] = 0.0
    assert_clean_error(run_create_system(inputs), "main.shroud: _Line.break_strength must be > 0")


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
    print("all passed")
