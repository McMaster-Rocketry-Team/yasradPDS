# 2 dof pendulum for shroud line stiffness
from scipy.integrate import solve_ivp
import numpy as np
import numpy.typing as npt
import math
from yasradPDS.systems.system import UnknownValueError, System
from yasradPDS.utils.constants import PhysicalConstants
from dataclasses import dataclass
#this is just a general idea for now simulation Parameters are 100% going to change as we scale things

Vec = npt.NDArray[np.float64]  # float array; vectors are (x, y, z), z up


@dataclass
class MainSwingParams:
    canopy_mass: float
    rocket_mass: float
    drag_coefficient: float
    suspension_length: float
    drag_area: float
    air_density: float = PhysicalConstants.BASE_RHO
    gravity: float = PhysicalConstants.G


def build_simulation_params(
    system: System,
    stage: int,
    *,
    suspension_length: float,
    canopy_mass: float | None = None,
) -> MainSwingParams:
    """Read stage values and use the supplied suspension length in metres."""
    if canopy_mass is None:
        try:
            canopy_mass = float(system.get(stage, "canopy_mass"))
        except UnknownValueError as error:
            raise ValueError("Supply canopy_mass in kilograms for this stage.") from error
    rocket_mass = system.get(stage, "total_mass")
    drag_coefficient = system.get(stage, "CD")
    drag_area = drag_coefficient * system.get(stage, "area")

    for name, value in (
        ("canopy_mass", canopy_mass),
        ("rocket_mass", rocket_mass),
        ("suspension_length", suspension_length),
        ("drag_area", drag_area),
    ):
        if not math.isfinite(value) or value <= 0:
            raise ValueError(f"{name} must be positive and finite.")

    return MainSwingParams(
        canopy_mass=canopy_mass,
        rocket_mass=rocket_mass,
        suspension_length=suspension_length,
        drag_area=drag_area,
        drag_coefficient=drag_coefficient,
    )


def suspension_geometry(canopy_pos: npt.ArrayLike, rocket_pos: npt.ArrayLike) -> tuple[float, Vec]:
    canopy_pos = np.asarray(canopy_pos, dtype=float)
    rocket_pos = np.asarray(rocket_pos, dtype=float)

    displacement = rocket_pos - canopy_pos
    length = float(np.linalg.norm(displacement))

    if length == 0:
        raise ValueError("Canopy and rocket positions must be different.")

    return length, displacement / length


def canopy_drag(canopy_velocity: npt.ArrayLike, wind: npt.ArrayLike, air_density: float, drag_area: float) -> Vec:
    #calculates canopy drag vector
    canopy_velocity = np.asarray(canopy_velocity, dtype=float)
    wind = np.asarray(wind, dtype=float)

    u = canopy_velocity - wind
    speed = np.linalg.norm(u)
    force_drag = -0.5 * air_density * drag_area * speed * u

    return force_drag

def suspension_tension(length: float, n: Vec, relative_velocity: Vec, drag: Vec, canopy_mass: float, rocket_mass: float) -> float:
    speed_squared = float(np.dot(relative_velocity, relative_velocity))
    inward_acceleration = speed_squared / length
    drag_acceleration_along_line = float(np.dot(n, drag)) / canopy_mass
    inverse_mass_sum = 1/canopy_mass + 1/rocket_mass

    return (inward_acceleration - drag_acceleration_along_line) / inverse_mass_sum

def body_accelerations(n: npt.ArrayLike, tension: float, drag: npt.ArrayLike, canopy_mass: float, rocket_mass: float, gravity: float) -> tuple[Vec, Vec]:
    """Return the canopy and rocket accelerations in m/s²."""
    gravity_vector = np.array([0.0, 0.0, -gravity])
    drag = np.asarray(drag, dtype=float)

    # n points from the canopy toward the rocket.
    line_force_on_canopy = tension * np.asarray(n, dtype=float)
    line_force_on_rocket = -line_force_on_canopy

    canopy_acceleration = gravity_vector + (drag + line_force_on_canopy) / canopy_mass
    rocket_acceleration = gravity_vector + line_force_on_rocket / rocket_mass

    return canopy_acceleration, rocket_acceleration

def _wind_at(t: npt.ArrayLike, wind: npt.ArrayLike, gust: npt.ArrayLike | None, gust_period: float) -> Vec:
    """Wind vector at time t. A constant wind moves both bodies together and cannot change the relative
    swing angle, so `gust` supplies the time-varying part that perturbs the
    system. `gust` is a vector amplitude; the fluctuation is sinusoidal.
    """
    wind = np.asarray(wind, dtype=float)
    t = np.asarray(t, dtype=float)
    if gust is None:
        return wind if t.ndim == 0 else np.broadcast_to(wind, t.shape + (3,))
    if gust_period <= 0:
        raise ValueError("gust_period must be greater than zero.")
    gust = np.asarray(gust, dtype=float)
    phase = 2.0 * np.pi * t / gust_period
    return wind + gust * np.sin(phase)[..., None]


def sim(params: MainSwingParams, times: npt.ArrayLike, swing_deg: float = 0.0,
        wind: npt.ArrayLike = (0.0, 0.0, 0.0), gust: npt.ArrayLike | None = None,
        gust_period: float = 3.0) -> tuple[Vec, Vec, Vec, Vec]:
    """Simulate the canopy/rocket pendulum. swing_deg sets the initial angle. A steady `wind` only translates the
    system, so use `gust` (a vector amplitude in m/s) to drive the swing.
    """
    times = np.asarray(times, dtype=float)
    length = params.suspension_length

    angle = np.radians(swing_deg)
    canopy_start = np.zeros(3)
    rocket_start = length * np.array([np.sin(angle), 0.0, -np.cos(angle)])

    total_mass = params.canopy_mass + params.rocket_mass
    terminal_speed = np.sqrt(
        2 * total_mass * params.gravity / (params.air_density * params.drag_area)
    )
    start_velocity = _wind_at(0.0, wind, gust, gust_period) + np.array(
        [0.0, 0.0, -terminal_speed]
    )

    initial_state = np.concatenate(
        (canopy_start, start_velocity, rocket_start, start_velocity)
    )

    def line_loads(t: float, state: Vec) -> tuple[Vec, Vec, float]:
        canopy_pos, canopy_vel, rocket_pos, rocket_vel = state.reshape(4, 3)
        _, n = suspension_geometry(canopy_pos, rocket_pos)
        drag = canopy_drag(
            canopy_vel, _wind_at(t, wind, gust, gust_period),
            params.air_density, params.drag_area,
        )
        tension = suspension_tension(
            length, n, rocket_vel - canopy_vel, drag,
            params.canopy_mass, params.rocket_mass,
        )
        return n, drag, tension

    def rhs(t: float, state: Vec) -> Vec:
        _, canopy_vel, _, rocket_vel = state.reshape(4, 3)
        n, drag, tension = line_loads(t, state)
        canopy_accel, rocket_accel = body_accelerations(
            n, tension, drag, params.canopy_mass, params.rocket_mass, params.gravity
        )
        return np.concatenate((canopy_vel, canopy_accel, rocket_vel, rocket_accel))

    def slack_event(t: float, state: Vec) -> float:
        return line_loads(t, state)[2]

    # solve_ivp reads these attributes off the event function
    slack_event.terminal = True  # type: ignore[attr-defined]
    slack_event.direction = -1  # type: ignore[attr-defined]

    result = solve_ivp(
        rhs, (times[0], times[-1]), initial_state, t_eval=times,
        events=slack_event, rtol=1e-10, atol=1e-12,
    )
    if not result.success:
        raise RuntimeError(result.message)

    canopy_positions = result.y[0:3].T
    rocket_positions = result.y[6:9].T
    offset = rocket_positions - canopy_positions

    distances = np.linalg.norm(offset, axis=1)
    if not np.allclose(distances, length, rtol=1e-5, atol=1e-8):
        raise RuntimeError("The simulated separation drifted from the fixed length.")

    swing_angles = np.degrees(
        np.arctan2(np.linalg.norm(offset[:, :2], axis=1), -offset[:, 2])
    )
    return result.t, canopy_positions, rocket_positions, swing_angles


def stability_metrics(times: npt.ArrayLike, swing: npt.ArrayLike, threshold_deg: float = 1.0) -> dict[str, float | None]:
    """Summarize the swing response: peaks, residual motion and settling time."""
    times = np.asarray(times, dtype=float)
    swing = np.asarray(swing, dtype=float)
    abs_swing = np.abs(swing)

    above = np.flatnonzero(abs_swing > threshold_deg)
    settling_time: float | None
    if above.size == 0:
        settling_time = 0.0
    elif above[-1] == len(times) - 1:
        #still moving at the end of the run
        settling_time = None  
    else:
        settling_time = float(times[above[-1] + 1])

    tail = abs_swing[max(0, int(0.8 * len(abs_swing))):]
    return {
        "initial_deg": float(swing[0]),
        "max_deg": float(abs_swing.max()),
        "final_deg": float(abs_swing[-1]),
        "residual_rms_deg": float(np.sqrt(np.mean(tail**2))),
        "settling_time_s": settling_time,
    }


if __name__ == "__main__":
    from matplotlib import pyplot as plt
    from yasradPDS.interface.cli import DEFAULT_CONFIG, _load_system

    _, system = _load_system(DEFAULT_CONFIG)
    #the sample leaves these values unknown. Use illustrative inputs for this run.
    params = build_simulation_params(system, stage=1, canopy_mass=1.0, suspension_length=2.0)

    #change these to explore the stability.
    SWING_DEG = 0.0
    WIND = (3.0, 4.0, 3.0)     
    GUST = (1.0, 0.0, 0.0)    
    GUST_PERIOD = 2.8          

    t = np.linspace(0, 15, 301)
    times, _, _, swing = sim(
        params, t, swing_deg=SWING_DEG, wind=WIND,
        gust=GUST, gust_period=GUST_PERIOD,
    )
    if len(times) < len(t):
        print(f"Line went slack at t={times[-1]:.2f} s; simulation stopped early.")

    print("Stability metrics:")
    for name, value in stability_metrics(times, swing).items():
        print(f"  {name}: {value}")

    fig, (ax_swing, ax_wind) = plt.subplots(2, 1, sharex=True, figsize=(8, 6))

    ax_swing.plot(times, swing)
    ax_swing.axhline(0.0, color="black", linewidth=0.8)
    ax_swing.set_ylabel("Swing angle (degrees)")
    ax_swing.set_title("Illustrative main parachute swing")
    ax_swing.grid(True)

    ax_wind.plot(times, _wind_at(times, WIND, GUST, GUST_PERIOD)[:, 0], color="tab:orange")
    ax_wind.set_xlabel("Time (s)")
    ax_wind.set_ylabel("Wind x (m/s)")
    ax_wind.grid(True)

    fig.tight_layout()
    plt.show()
