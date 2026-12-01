#
# Nomads API https://docs.nomad-lab.eu/howto/manage/program/download.html
# Data can be acsessed here https://nomads.ncep.noaa.gov/ 
#Info on rocketpy's requriements from netCDF4 can be found here https://docs.rocketpy.org/en/latest/notebooks/environment/environment_analysis_EuroC_example.html 
# TODO: GRIB files from earlier runs will be left in %TEMP% => need to delete/clear them

"""
https://nomads.ncep.noaa.gov/info.php?page=opendap_grib_migration - Since NOMAD is depreciating OpenDAP acsess, wed need to use the Grib Filter
and then convert to NetCDF for rocketpy 
"""
#https://docs.rocketpy.org/en/latest/notebooks/monte_carlo_analysis/monte_carlo_analysis.html 
#https://docs.rocketpy.org/en/latest/user/environment/3-further/other_apis.html 
#https://docs.rocketpy.org/en/latest/_modules/rocketpy/environment/environment.html 
import os
import tempfile
from urllib import request
from netCDF4 import Dataset
from datetime import datetime, timezone, timedelta
from rocketpy import Environment
import xarray as xr
import cfgrib
from time import sleep
from typing import Any, cast
from numpy import std, ndarray, mean
import numpy as np

def _get_grib_GEFS_Ensemble_URLs(date: datetime, num_ensembles : int) -> list[str]:
    """
    Returns a list URLs leading to each ensemble member's NOAA GEFS 0.5° Ensemble data. 
    Currently does not allow for past weather data/Data beyond 14 days of the present

    Date - Day of launch. Num ensembles - the number of ensembles desireed, max 31

    """

    #Look for NOMADS data from 5 hours earlier to prevent searching for nonexisting data
    init_time = datetime.now().astimezone(timezone.utc) - timedelta(hours=5)

    # Convert datetime to UTC time

    date = date.astimezone(timezone.utc)
    if(date - init_time >  timedelta(hours = 360)):
        raise ValueError("date must be within the next 14 days of current UTC time, otherwise ensemble data does not exist")
    if (date < init_time): # date < datetime.today().astimezone(timezone.utc) will always fail => by the time the check runs, that moment is slightly in the past
        raise ValueError("Getting past forecast data is currently unsupported")
    if(num_ensembles > 31):
        raise ValueError("NOAA GEFS 0.5° only has 31 Ensemble Members")
    if(num_ensembles < 1):
        raise ValueError("Must request at least 1 ensemble")

    


    

    # Determines which cycle of the day we use - Publishes new data at 0:00, 6:00, 12:00, 18:00 UTC
    cycle_hour = (init_time.hour // 6) * 6

    #The cycle dataset that is to be used based on when this function was called
    init_cycle_time = init_time.replace(
        hour=cycle_hour, minute=0, second=0, microsecond=0
    )
    

    #Cycle hours (from 0:00 utc every 6 hours), things just to create the correct url for the desired dataset
    cycle = f"t{cycle_hour:02d}z"
    cycle2 = f"{cycle_hour:02d}"

    # Url parts that dont really change, probably should rename parts to more meaningful variable names
    part1 = "https://nomads.ncep.noaa.gov/cgi-bin/filter_gefs_atmos_0p50a.pl?dir=%2Fgefs."
    part2 = f"%2F{cycle2}%2Fatmos%2Fpgrb2ap5&file="
    part3 = ".pgrb2a.0p50."

    #The data that we want
    values = "&var_HGT=on&var_TMP=on&var_UGRD=on&var_VGRD=on&lev_1000_mb=on&lev_925_mb=on&lev_850_mb=on&lev_700_mb=on&lev_500_mb=on&lev_300_mb=on&lev_250_mb=on&lev_200_mb=on&lev_100_mb=on&lev_50_mb=on&lev_10_mb=on"

    # The day
    date_part = init_cycle_time.strftime("%Y%m%d")

    # init_cycle_time already includes cycle_hour, so this is hours since the cycle started
    delta = date - init_cycle_time
    forecast_hours = delta.total_seconds() / 3600
    step = 3 if forecast_hours <= 240 else 6 # f240 GEFs publishes every 6h past day 10 (24 * 10), so rounding to 3h can request a file that doesn't exist
    hour = int(round(forecast_hours / step) * step)


    urls: list[str] = []

    for i in range(num_ensembles):

        ensemble_member = "gec00" if i == 0 else f"gep{i:02d}"
        forecast = f"f{hour:03d}"

        url = (
            part1 + date_part + part2
            + ensemble_member + "." + cycle
            + part3 + forecast + values
        )

        urls.append(url)
    # print(urls[0])
    return urls


def add_ensembles_to_env(env : Environment, num_ensembles : int = 10) -> None:
    """
    Appends ensemble data to the specified enviroment
    """
    # datetime_date is the launch time already converted to UTC with the env's timezone;
    # env.date is the raw input (naive datetime or tuple)
    if env.datetime_date is None:
        raise ValueError("env needs a launch date for ensemble data")
    #get GEFS data links
    urls = _get_grib_GEFS_Ensemble_URLs(env.datetime_date, num_ensembles)

    #Array of ensemble datasets in xarray format
    #Each file opens as a list of datasets (cfgrib splits them by level type)
    ensembles: list[list[xr.Dataset]] = []

    # Download into a folder that is deleted afterwards. load() reads each file into memory and
    # close() releases it, so Windows allows the folder to be removed.
    # Opt in to xarray's new merge defaults (silences cfgrib's FutureWarning; GEFS output is identical either way)
    with tempfile.TemporaryDirectory() as tmp, xr.set_options(use_new_combine_kwarg_defaults=True):
        #This will take a while as NOMADS requests a delay between requests
        for i, url in enumerate(urls):
            #Downloads the Grib files
            path, _ = request.urlretrieve(url, os.path.join(tmp, f"member{i:02d}.grib2"))
            member = cfgrib.open_datasets(path, backend_kwargs={"indexpath": ""})
            ensembles.append([ds.load() for ds in member])
            for ds in member:
                ds.close()

            #A Delay between requests is requested by NOMAD
            sleep(2)

    lat : float = cast(float, env.latitude)
    lon : float = env.longitude % 360

    #2d arrays of ensemble data
    heights: list[ndarray] = []
    wind_u: list[ndarray] = []
    wind_v: list[ndarray] = []
    temp: list[ndarray] = []
    for member in ensembles:
        for ds in member:
            #Select the specific region
            sliced = ds.sel(latitude = lat, longitude = lon, method = "nearest")
            if "u" in sliced.data_vars:
                wind_u.append(sliced["u"].values)
            if "v" in sliced.data_vars:
                wind_v.append(sliced["v"].values)
            if "gh" in sliced.data_vars:
                heights.append(sliced["gh"].values)
            if "t" in sliced.data_vars:
                temp.append(sliced["t"].values)

    #Height mappings for the other matrices
    mean_height : ndarray = mean(a=heights, axis=0)
    #NOMADS measurements correlate pressure levels to height mappings, not height mappings to pressure levels
    #these are the levels at which NOMADS measures values at, 1000mb, 925mb, 850mb, 700mb, 500mb, 300mb, 250mb, 200mb, 100mb, 50mb, 10mb
    #Should remain constant
    pressures: list[int] = [100000, 92500, 85000, 70000, 50000, 30000, 25000, 20000, 10000, 5000, 1000] #in Pa

    #The following are the lists of means and standard deviations 

    #Use these to create environment
    mean_u : ndarray = mean(a=wind_u, axis = 0)
    mean_v : ndarray= mean(a=wind_v, axis = 0)
    mean_t : ndarray= mean(a=temp, axis = 0)
    profile_u: list[tuple[float, float]] = []
    profile_v: list[tuple[float, float]] = []
    profile_t: list[tuple[float, float]] = []
    profile_p: list[tuple[float, float]] = []

    if len(mean_height) != len(mean_u):
        raise ValueError("NOMADS Data did not return 1:1 values for each height")

    #Create profiles
    for i in range(len(mean_height)):
        profile_u.append((mean_height[i], mean_u[i]))
        profile_v.append((mean_height[i], mean_v[i]))
        profile_p.append((mean_height[i], pressures[i]))

    #0.5 degree gefs ensemble doesn't contain temp data at the 300mb level (5th element)
    if len(mean_t) != len(mean_height): # avoid pairing temperatures with the wrong height above 300mb
        mean_height = np.delete(mean_height, 5)
    for i in range(len(mean_height)):
        profile_t.append((mean_height[i],mean_t[i] ))

    
    #Set the atmospheric model of the env
    # Typed as Any like custom_wind in atmosphere.py: RocketPy hints wind_u/wind_v as int (default 0)
    profile: dict[str, Any] = {"pressure": profile_p, "wind_u": profile_u, "wind_v": profile_v, "temperature": profile_t}
    env.set_atmospheric_model("custom_atmosphere", **profile)

    #Use these to append to stochiastic environment
    std_u = std(a=wind_u, axis = 0)
    std_v = std(a=wind_v, axis = 0)
    std_t = std(a=temp, axis = 0)

