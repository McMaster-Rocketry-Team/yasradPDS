# rocketpy monte carlo dispersion analysis
import datetime

from rocketpy import Environment, Flight, Function, MonteCarlo, Rocket, SolidMotor, PointMassRocket
from rocketpy.stochastic import (
    StochasticEnvironment,
    StochasticFlight,
    StochasticNoseCone,
    StochasticParachute,
    StochasticRailButtons,
    StochasticRocket,
    StochasticSolidMotor,
    StochasticTail,
    StochasticTrapezoidalFins,
)
from yasradPDS.config.defaults import (
    STD_CD_ELLIPSOID,
    ROCKET_RADIUS,
    STD_DEPLOYMENT_LAG,
    RAIL_LENGTH,
    DISPERSION_FILE_PATH
    )
from yasradPDS.systems.system import System
from yasradPDS.utils.atmosphere import LaunchSite, ensemble_forecast
"""
"""






def dispersion_analysis(sys : System, site : LaunchSite, date : datetime):
    """Runs rocketpy's monte carlo implementation to generate dispersion graphs"""


    #Create objects
    env = ensemble_forecast(site=site, date=date)
    stoch_env = StochasticEnvironment(env)

    rocket : Rocket = Rocket(
        radius=ROCKET_RADIUS,
        mass=sys.get(0, "total_mass"),
        inertia=(0, 0, 0),
        power_off_drag=0,
        power_on_drag=0
        )
    stoch_rocket = StochasticRocket(rocket=rocket)

    

    apogee : float = sys.get(0, "deploy_altitude")
    #Add appropriate chutes to stochiastic and normal rocket objects
    for i in range(sys.stage_count):
        chute_name = sys.get(i, "name")
        radius = sys.get(i, "main_diameter")/2
        cd_s = sys.get(i, "CD") * sys.get(i, "area")
        trigger_altitude = sys.get(i, "deploy_altitude")
        fill_time = sys.get(i, "fill_time")
        
        #Add chute to stocket
        chute = rocket.add_parachute(
            name=chute_name,
            cd_s = cd_s,
            trigger=trigger_altitude,
            radius=radius,
            lag= fill_time
            )

        #Create and add stochiastic chute to stochiastic rocket
        stoch_chute = StochasticParachute(
                parachute=chute,
                cd_s = STD_CD_ELLIPSOID,
                lag = STD_DEPLOYMENT_LAG
                )
        stoch_rocket.add_parachute(stoch_chute)

    initial_state : list = [
        0, #Initial Time
        0, 0, apogee, #x, y, z
        0, 0, 0, #Velocity Components
        1, 0, 0, 0, #Quaternion Rotations - Irrelevant for 3dof
        0, 0, 0 #Angular velocities - Irrelevant for 3dof
    ]

    flight : Flight = Flight(
        rocket=rocket,
        environment=env,
        rail_length=RAIL_LENGTH,
        initial_solution=initial_state
        )
    stoch_flight = StochasticFlight(flight)

    dispersion = MonteCarlo(
        filename=DISPERSION_FILE_PATH,
        environment=stoch_env,
        rocket=stoch_rocket,
        flight=stoch_flight
    )

    dispersion.simulate(
        number_of_simulations=1000,
        append=False,
        parallel=True,
        n_workers=2
    )

    dispersion.plots.ellipses(
        background="satellite",
        xlim=(-200, 3500),
        ylim=(-200, 3500)
    )

    
    pass