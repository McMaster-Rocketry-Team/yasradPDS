# loads defaults.json and exposes default values. 
# unlike constants.py, this should be used for constants which might change based on
# our source (material properites, safety factors, drag coefficients, etc.).



POINTS_PER_METER = 1181
# target density of points along a gore outline, in points per metre of curve length.
# 800-2000 is the goal (roughly 20-50 per inch); 1181 is about 30 per inch.


SEAM_ALLOWANCE = 0.02 # m

SEMI_ELIPSOID_CD = 1.6
#industry standard for semi-ellipsoid drag coefficient, used for drogue and main parachutes.

FILE_PATH : str = ""

#Dummy site values for analyses, these do not affect anything
RAIL_LENGTH : float = 1 # RocketPy doesn't accept <= 0 for rail_length
RAIL_INCLINATION : float = 80 #Angle from the horizontal
RAIL_HEADING : float = 90 #0 degrees is north, 90 degrees is east etc


##MONTE CARLO SPECIFIC STUFF

#The number of simulations the monte carlo analysis runs
SIMULATIONS : int = 10

#Number of parallel workers for monte carlo dispersion analaysis
SIMULATION_WORKERS : int = 4
#Rocket Values for monte carlo analysis
ROCKET_RADIUS = 5

#Default uncertainties for monte carlo analysis
STD_CD_ELLIPSOID = 0.3 
STD_DEPLOYMENT_LAG = 0.01 
