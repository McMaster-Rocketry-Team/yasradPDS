# rocketpy monte carlo dispersion analysis
import datetime
import math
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
    RAIL_INCLINATION,
    RAIL_HEADING,
    FILE_PATH,
    SIMULATIONS,
    SIMULATION_WORKERS
    )
from yasradPDS.systems.system import System
from yasradPDS.utils.atmosphere import LaunchSite, ensemble_forecast
"""
"""






def dispersion_analysis(sys : System, site : LaunchSite, date : datetime):
    """Runs rocketpy's monte carlo implementation to generate dispersion plots. Returns monte carlo object"""
    print("Running Monte Carlo Simulation")

    #Create objects
    env = ensemble_forecast(site=site, date=date)
    stoch_env = StochasticEnvironment(env)

    rocket : Rocket = Rocket(
        radius=ROCKET_RADIUS,
        mass=sys.get(0, "total_mass"),
        inertia=(1, 1, 1),
        power_off_drag=0,
        power_on_drag=0,
        center_of_mass_without_motor=0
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
                cd_s = STD_CD_ELLIPSOID * sys.get(i, "area"),
                lag = STD_DEPLOYMENT_LAG
                )
        stoch_rocket.add_parachute(stoch_chute)

    apogee_est = apogee /math.tan(math.radians(RAIL_INCLINATION))
    headingVec : tuple = (math.cos(math.radians(RAIL_HEADING-90)),math.sin(math.radians(RAIL_HEADING-90)))


    initial_state : list = [
        0, #Initial Time
        headingVec[0]*apogee_est, headingVec[1]*apogee_est, apogee, #x, y, z
        0, 0, 0, #Velocity Components
        1, 0, 0, 0, #Quaternion Rotations
        0, 0, 0 #Angular velocities
    ]

    flight : Flight = Flight(
        rocket=rocket,
        environment=env,
        rail_length=RAIL_LENGTH,
        initial_solution=initial_state,
        inclination=RAIL_INCLINATION
        )
    stoch_flight = StochasticFlight(flight)

    dispersion = MonteCarlo(
        filename=FILE_PATH + "Dispersion",
        environment=stoch_env,
        rocket=stoch_rocket,
        flight=stoch_flight
    )

    dispersion.simulate(
        number_of_simulations=SIMULATIONS,
        append=False,
        parallel=True,
        n_workers=SIMULATION_WORKERS
    )


    dispersion.plots.ellipses(
        background="satellite"
    )

    return dispersion