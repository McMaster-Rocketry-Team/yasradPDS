# handles commands, routes inputs
"""
TODO: climage for yasradPDS image
"""

import click 
#import climage

@click.version_option(package_name="yasradPDS", prog_name="yasradPDS")
@click.group()
def cli():
    """SRAD Parachute Design System."""
    pass

from pathlib import Path
CONFIG_DIR = Path(__file__).parents[1] / "config" # absolute so commands work from any folder
DEFAULT_CONFIG = str(CONFIG_DIR / "system.json") # system inputs written by `config`, read by solve/analysis/export
DEFAULT_SITE = str(CONFIG_DIR / "site.json") # launch site written by `site`, read by analysis/export

# Dual deploy Config
@cli.command()
def config():
    """Open the dual deploy GUI to enter and save system inputs."""
    from yasradPDS.interface.dual_deploy_gui import prompt_inputs
    # the GUI's Save button picks the file and writes it
    if prompt_inputs() is None:
        click.echo("No changes made.")
        return
    click.echo("Inputs saved.")

# Shared loaders: turn bad files into a one-line click error instead of a traceback
def _load_json(path):
    import json
    with open(path) as f:
        try:
            return json.load(f)
        except json.JSONDecodeError as e:
            raise click.ClickException(f"{path} is not valid JSON: {e}")

def _to_meters(values: dict) -> dict:
    """Config values with the GUI's ft fields converted to m, including inside line dicts."""
    from yasradPDS.interface.dual_deploy_gui import FT_FIELDS
    from yasradPDS.utils.units import convert_ft_m
    return {key: _to_meters(value) if isinstance(value, dict)
            else convert_ft_m(value, "m") if key in FT_FIELDS
            else value
            for key, value in values.items()}

def _load_system(path):
    """Returns (name, system) built from a config file (lengths in ft, see dual_deploy_gui.FT_FIELDS)."""
    from yasradPDS.systems.system import new_system
    inputs = _to_meters(_load_json(path)) # config is in ft, system calculates in m
    name = inputs.pop("name", "") # System doesn't take name so remove it from the json
    try:
        system = new_system("dual_deploy", **inputs)
    except (TypeError, ValueError) as e:
        raise click.ClickException(str(e))
    _warn_drogue_shock(system)
    return name, system

def _warn_drogue_shock(system):
    """Warn if the drogue opens harder than its limit. The solver only enforces this for the main."""
    fos = system.get(0, "FOS")
    for side in ("upper", "lower"):
        actual, maximum = system.get(0, f"actual_shock_{side}"), system.get(0, f"max_shock_{side}")
        if actual > maximum / fos: # same limit the solver uses for the main
            click.secho(f"Warning: drogue opening shock ({side}) is {actual:.0f} N, over its limit of {maximum / fos:.0f} N "
                        f"(max {maximum:.0f} N / safety factor {fos:g})", fg = "yellow", err = True)

UNITS = {"deploy_altitude": "m", "main_diameter": "m", "spill_hole_diameter": "m", "length": "m",
         "deploy_velocity": "m/s", "target_velocity": "m/s", "mass_upper": "kg", "mass_lower": "kg",
         "max_shock_upper": "N", "max_shock_lower": "N", "actual_shock_upper": "N", "actual_shock_lower": "N",
         "break_strength": "N", "fabric_density": "kg/m^2", "density": "kg/m", "area": "m^2",
         "fill_time": "s", "canopy_mass": "kg"}

def _format_value(name, value) -> str:
    """One stage or line value, rounded and with units. Lengths entered in ft show ft first."""
    from numpy import ndarray
    from yasradPDS.interface.dual_deploy_gui import FT_FIELDS
    from yasradPDS.systems.system import _Line
    from yasradPDS.utils.units import convert_ft_m
    if value is None:
        return "not calculated"
    if isinstance(value, ndarray):
        return f"{len(value)} points"
    if isinstance(value, _Line):
        return ", ".join(f"{key} {_format_value(key, v)}" for key, v in vars(value).items())
    if isinstance(value, bool):
        return "yes" if value else "no"
    if not isinstance(value, (int, float)):
        return str(value)
    def number(v): # small values keep 3 significant figures, so 0.066 doesn't become 0.07
        return f"{v:.2f}".rstrip("0").rstrip(".") if abs(v) >= 1 else f"{v:.3g}"
    text = f"{number(value)} {UNITS.get(name, '')}".rstrip()
    return f"{number(convert_ft_m(value, 'ft'))} ft ({text})" if name in FT_FIELDS else text

def _format_system(system, inputs: dict) -> str:
    """Every stage's values, split into what was entered (inputs, in m) and what wasn't."""
    from dataclasses import fields
    from math import isclose
    from yasradPDS.systems.system import Stage, UnknownValueError
    out = []
    for i in range(system.stage_count):
        stage_name = system.get(i, "name")
        entered, calculated = [], []
        for field in fields(Stage):
            name = field.name
            if name.startswith("_") or name == "name":
                continue
            try:
                value = system.get(i, name)
            except UnknownValueError:
                value = None
            text = _format_value(name, value)
            given = inputs[stage_name].get(name)
            if isinstance(given, (int, float)) and isinstance(value, (int, float)) and not isclose(given, value):
                text = f"{_format_value(name, given)} -> {text}  (changed by solver)"
            (calculated if given is None else entered).append(f"    {name:<20} {text}")
        out += ["", f"[{stage_name}]", "  Entered", *entered, "  Calculated / defaults", *calculated]
    return "\n".join(out)

# Solves for System
@cli.command("solve")
@click.option("-i", "path", default = DEFAULT_CONFIG, show_default = True, type = click.Path(exists = True, dir_okay = False), help = "Inputs saved by config")
@click.option("--show", is_flag = True, help = "Print every stage's values after building.")
def create_system(path, show):
    """Build the system from the config file and check it solves."""
    name, system = _load_system(path)
    click.echo(f"Created system {name!r} with {system.stage_count} stages")
    if show:
        click.echo(_format_system(system, _to_meters(_load_json(path))))

def _load_site(path):
    """Returns (LaunchSite, atmosphere, date) saved by `site`. Older site files without weather keys load as standard/now."""
    from datetime import datetime, timezone
    from yasradPDS.utils.atmosphere import LaunchSite
    data = _load_json(path)
    atmosphere = data.pop("atmosphere", "standard")
    date = data.pop("date", None)
    try:
        return LaunchSite.from_dict(data), atmosphere, datetime.fromisoformat(date) if date else datetime.now(timezone.utc) # if date is not inputted, then default date is when analysis or export is ran; tz-aware, since a naive now() is PC-local time that RocketPy would read as the site's timezone
    except Exception as e: # ValueError, TypeError, or pytz's UnknownTimeZoneError
        raise click.ClickException(f"{path}: {e}")

from contextlib import contextmanager
@contextmanager
def _weather_errors(atmosphere):
    """One-line errors instead of tracebacks when downloaded weather fails (no internet, NOAA not
    published yet, date out of range). Standard atmosphere is offline, so its errors keep their traceback."""
    from urllib.error import URLError
    try:
        yield
    except URLError as e: # includes HTTPError, e.g. a 404 for a cycle NOAA hasn't published yet
        raise click.ClickException(f"Could not download {atmosphere} weather data: {e.reason}. Check your internet connection, or try again later.")
    except ValueError as e:
        if atmosphere == "standard":
            raise
        raise click.ClickException(f"{atmosphere} atmosphere: {e}")

# Save a LaunchSite for analyses
@cli.command()
@click.option("--name", required = True)
@click.option("--latitude", required = True, type = float, help = "deg, + north")
@click.option("--longitude", required = True, type = float, help = "deg, + east")
@click.option("--elevation", required = True, type = float, help = "m ASL")
@click.option("--timezone", default = "UTC", show_default = True)
@click.option("--atmosphere", type = click.Choice(["standard", "forecast", "ensemble"]), default = "standard", show_default = True, help = "forecast pulls GFS weather; ensemble averages NOAA GEFS members (both need internet)")
@click.option("--date", type = click.DateTime(["%Y-%m-%d", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M"]), default = None, help = "Launch date/time in the site's timezone, for forecast/ensemble (default: time of the run). Must be within ~1-2 weeks.")
@click.option("-o", "path", default = DEFAULT_SITE, show_default = True, type = click.Path(dir_okay = False), help = "Where to save the site")
def site(name, latitude, longitude, elevation, timezone, atmosphere, date, path):
    """Save a launch site (location, ground elevation and weather model) for analysis and export."""
    import json
    from dataclasses import asdict
    from yasradPDS.utils.atmosphere import LaunchSite
    if date and atmosphere != "forecast" and atmosphere != "ensemble":
        raise click.UsageError("--date only applies with --atmosphere forecast/ensemble")
    try:
        launch_site = LaunchSite(name, latitude, longitude, elevation, timezone) # validates lat/lon/elevation/timezone
    except Exception as e: # ValueError, or pytz's UnknownTimeZoneError
        raise click.ClickException(f"Invalid launch site: {e}")
    data = asdict(launch_site) | {"atmosphere": atmosphere}
    if date:
        data["date"] = date.isoformat() # Date format for site.json
    with open(path, "w") as f:
        json.dump(data, f, indent = 2)
    click.echo(f"Saved launch site {name!r} ({atmosphere} atmosphere) to {path}")

# Run analyses (plots only; use `export` to save results)
@cli.command()
@click.argument("run_type", type = click.Choice(["descent", "montecarlo", "stability"]))
@click.option("-i", "path", default = DEFAULT_CONFIG, show_default = True, type = click.Path(exists = True, dir_okay = False), help = "Inputs saved by config")
@click.option("-s", "site_path", default = DEFAULT_SITE, show_default = True, type = click.Path(exists = True, dir_okay = False), help = "Launch site saved by site")
def analysis(run_type, path, site_path):
    """Run an analysis on the system at the launch site and plot the results."""
    _, system = _load_system(path)
    if run_type == "descent":
        from yasradPDS.analysis.descent import descent_analysis
        launch_site, atmosphere, date = _load_site(site_path)
        with _weather_errors(atmosphere):
            descent_analysis(system, launch_site, date, atmosphere)
    elif run_type == "montecarlo":
        # from yasradPDS.analysis.dispersion import _
        # TODO: import monte carlo function
        raise click.ClickException("montecarlo is not implemented yet")
    elif run_type == "stability":
        # from yasradPDS.analysis.stability import _
        # TODO: import stability function
        raise click.ClickException("stability is not implemented yet")
    else:
        raise click.ClickException("Not a valid analysis.")

# Export results to file
@cli.command()
@click.argument("format", type = click.Choice(["csv", "pdf", "dxf"]))
# need to add argument for what kind of analysis for each csv, pdf, dxf, etc.
@click.option("-o", "path", required = True, type = click.Path(dir_okay = False), help = "Output file path")
@click.option("-i", "system_path", default = DEFAULT_CONFIG, show_default = True, type = click.Path(exists = True, dir_okay = False), help = "Inputs saved by config")
@click.option("-s", "site_path", default = DEFAULT_SITE, show_default = True, type = click.Path(exists = True, dir_okay = False), help = "Launch site saved by site")

#TODO: must be able to select stage in cli for pdf/dxf export
#TODO: have a togglable preview for pdf and dxf
def export(format, path, system_path, site_path):
    """Export results to a file. csv: descent altitude, velocity and acceleration vs time."""

    _, system = _load_system(system_path)

    if format == "csv": # shortcut: csv is descent data only; add an analysis-type argument when montecarlo exports exist
        from yasradPDS.analysis.descent import get_descent_flight_3_DOF
        from yasradPDS.export.csv_data import descent_csv
        # re-runs the descent without plotting; nothing is cached from `analysis`
        launch_site, atmosphere, date = _load_site(site_path)
        with _weather_errors(atmosphere):
            flight = get_descent_flight_3_DOF(system, launch_site, date, atmosphere)
        descent_csv(flight, path)
        click.echo(f"Saved descent data to {path}")
    elif format == "dxf":
        from yasradPDS.export.dxf_template import export_dxf
        from yasradPDS.config.defaults import SEAM_ALLOWANCE as SA
        export_dxf(system.get(0, "gore_outline"), path, allowance_m = SA, preview = True)
    elif format == "pdf":
        from yasradPDS.export.pdf_template import export_pdf
        export_pdf(system, 0, path)
    else:
        click.echo(f"Unsupported file type.")