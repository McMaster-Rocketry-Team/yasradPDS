# 2 dof pendulum for shroud line stiffness
from scipy.integrate import solve_ivp
import numpy as np
import math
from yasradPDS.systems.system import UnknownValueError, System
from yasradPDS.utils.constants import PhysicalConstants
from dataclasses import dataclass
#this is just a general idea for now simulation Parameters are 100% going to change as we scale things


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
    """Read stage values and use the supplied taut suspension length in metres."""
    if canopy_mass is None:
        try:
            canopy_mass = system.get(stage, "canopy_mass")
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


def suspension_geometry(canopy_pos, rocket_pos):
    canopy_pos = np.asarray(canopy_pos, dtype=float)
    rocket_pos = np.asarray(rocket_pos, dtype=float)

    displacement = rocket_pos - canopy_pos
    length = np.linalg.norm(displacement)

    if length == 0:
        raise ValueError("Canopy and rocket positions must be different.")

    return length, displacement / length


def canopy_drag(canopy_velocity, wind, air_density, drag_area):
    canopy_velocity = np.asarray(canopy_velocity, dtype=float)
    wind = np.asarray(wind, dtype=float)

    u = canopy_velocity - wind
    speed = np.linalg.norm(u)
    force_drag = -0.5 * air_density * drag_area * speed * u

    return force_drag

def suspension_tension(length, n, relative_velocity, drag, canopy_mass, rocket_mass):
    speed_squared = np.dot(relative_velocity, relative_velocity)
    inward_acceleration = speed_squared / length
    drag_acceleration_along_line = np.dot(n, drag) / canopy_mass
    inverse_mass_sum = 1/canopy_mass + 1/rocket_mass

    return (inward_acceleration - drag_acceleration_along_line) / inverse_mass_sum

def body_accelerations(n, tension, drag, canopy_mass, rocket_mass, gravity):
    """Return the canopy and rocket accelerations in m/s²."""
    gravity_vector = np.array([0.0, 0.0, -gravity])
    drag = np.asarray(drag, dtype=float)

    # n points from the canopy toward the rocket.
    line_force_on_canopy = tension * np.asarray(n, dtype=float)
    line_force_on_rocket = -line_force_on_canopy

    canopy_acceleration = gravity_vector + (drag + line_force_on_canopy) / canopy_mass
    rocket_acceleration = gravity_vector + line_force_on_rocket / rocket_mass

    return canopy_acceleration, rocket_acceleration

def sim(params, times, swing_deg=0.0, wind=(0.0, 0.0, 0.0)):
    times = np.asarray(times, dtype=float)
    wind = np.asarray(wind, dtype=float)
    length = params.suspension_length

    angle = np.radians(swing_deg)
    canopy_start = np.zeros(3)
    rocket_start = length * np.array([np.sin(angle), 0.0, -np.cos(angle)])

    total_mass = params.canopy_mass + params.rocket_mass
    terminal_speed = np.sqrt(
        2 * total_mass * params.gravity / (params.air_density * params.drag_area)
    )
    start_velocity = wind + np.array([0.0, 0.0, -terminal_speed])

    initial_state = np.concatenate(
        (canopy_start, start_velocity, rocket_start, start_velocity)
    )

    def line_loads(state):
        canopy_pos, canopy_vel, rocket_pos, rocket_vel = state.reshape(4, 3)
        _, n = suspension_geometry(canopy_pos, rocket_pos)
        drag = canopy_drag(canopy_vel, wind, params.air_density, params.drag_area)
        tension = suspension_tension(
            length, n, rocket_vel - canopy_vel, drag,
            params.canopy_mass, params.rocket_mass,
        )
        return n, drag, tension

    def rhs(t, state):
        _, canopy_vel, _, rocket_vel = state.reshape(4, 3)
        n, drag, tension = line_loads(state)
        canopy_accel, rocket_accel = body_accelerations(
            n, tension, drag, params.canopy_mass, params.rocket_mass, params.gravity
        )
        return np.concatenate((canopy_vel, canopy_accel, rocket_vel, rocket_accel))

    def slack_event(t, state):
        return line_loads(state)[2]

    slack_event.terminal = True
    slack_event.direction = -1

    result = solve_ivp(
        rhs, (times[0], times[-1]), initial_state, t_eval=times,
        events=slack_event, rtol=1e-8, atol=1e-10,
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


if __name__ == "__main__":
    from matplotlib import pyplot as plt
    from yasradPDS.interface.cli import _load_system

    _, system = _load_system("system.json")
    # The sample leaves these values unknown. Use illustrative inputs for this run.
    params = build_simulation_params(system, stage=1, canopy_mass=1.0, suspension_length=2.0)

    t, _, _, swing = sim(params, np.linspace(0, 15, 301), swing_deg=70 ,(5.0,4.0,3.0))
    plt.plot(t, swing)
    plt.title("Illustrative main parachute swing")
    plt.xlabel("Time (s)")
    plt.ylabel("Swing angle (degrees)")
    plt.show()
