# rocketpy monte carlo dispersion analysis
import datetime

from rocketpy import Environment, Flight, Function, MonteCarlo, Rocket, SolidMotor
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

from yasradPDS.systems.system import System

"""
"""






def dispersion_analysis(sys : System):
    rocket : Rocket
    
    for i in range(sys.stage_count):
            chute_name = sys.get(i, "name")
            radius = sys.get(i, "main_diameter")/2
            cd_s = sys.get(i, "CD") * sys.get(i, "area")
            trigger_altitude = sys.get(i, "deploy_altitude")
            fill_time = sys.get(i, "fill_time")
    
            rocket.add_parachute(name=chute_name, cd_s = cd_s, trigger=trigger_altitude, radius=radius, lag= fill_time)
    pass