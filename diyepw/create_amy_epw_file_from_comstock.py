import os
import tempfile
import urllib.request as request
import pandas as pd
import numpy as np
import importlib_resources
import pvlib
from .meteorology import Meteorology
from .get_tmy_epw_file import get_tmy_epw_file
from ._logging import _logger

def create_amy_epw_file_from_comstock(
    fips: str,
    amy_epw_dir: str = None,
    tmy_epw_dir: str = None
) -> str:
    """
    Create an AMY EPW file using ComStock 2018 weather data for a given FIPS code.
    
    :param fips: The 5-digit FIPS code for the county (e.g. "01001").
    :param amy_epw_dir: Directory to save the generated EPW file.
    :param tmy_epw_dir: Directory containing TMY3 files (or where to download them).
    :return: Path to the generated EPW file.
    """
    # Ensure FIPS is a 5-digit string
    fips = str(fips).zfill(5)
    state_fips = fips[:2]
    county_fips = fips[2:]

    # 1. Get WMO from FIPS
    wmo_index = _get_wmo_from_fips(fips)
    if not wmo_index:
        raise Exception(f"Could not find WMO index for FIPS {fips}")

    # 2. Get TMY EPW file
    # We need to allow downloads for TMY file as it's a dependency
    tmy_epw_file_path = get_tmy_epw_file(wmo_index, tmy_epw_dir, allow_downloads=True)
    tmy = Meteorology.from_tmy3_file(tmy_epw_file_path)

    # 3. Download ComStock data
    url = f"https://oedi-data-lake.s3.amazonaws.com/nrel-pds-building-stock/end-use-load-profiles-for-us-building-stock/2025/comstock_amy2018_release_3/weather/amy2018/G{state_fips}0{county_fips}0_2018.csv"
    
    # Use a temporary file for the download
    fd, tmp_file_path = tempfile.mkstemp(suffix=".csv")
    os.close(fd)
    
    try:
        _logger.info(f"Downloading ComStock weather data from {url}")
        try:
            with request.urlopen(url) as response:
                with open(tmp_file_path, 'wb') as f:
                    f.write(response.read())
        except Exception as e:
            raise Exception(f"Failed to download ComStock data from {url}: {e}")
            
        # 4. Read ComStock data
        comstock_df = pd.read_csv(tmp_file_path)
    finally:
        if os.path.exists(tmp_file_path):
            os.remove(tmp_file_path)

    # 5. Process ComStock data
    # Expected columns: date_time, Dry Bulb Temperature [°C], Relative Humidity [%], 
    # Wind Speed [m/s], Wind Direction [Deg], Global Horizontal Radiation [W/m2], 
    # Direct Normal Radiation [W/m2], Diffuse Horizontal Radiation [W/m2]
    
    # Verify length matches TMY (8760 hours)
    if len(comstock_df) != 8760:
        _logger.warning(f"ComStock data has {len(comstock_df)} rows, expected 8760. Proceeding with caution.")
        # If it's 8760, we assume it matches the TMY non-leap year structure.
        # If TMY is leap year (unlikely for standard TMY3, but possible if modified), we might have issues.
        # TMY3 files are usually typical years, not specific years, so 8760.
        # ComStock 2018 is not a leap year.
    
    # Update fields
    tmy.set('year', 2018)
    tmy.set('Tdb', comstock_df['Dry Bulb Temperature [°C]'])
    tmy.set('RH', comstock_df['Relative Humidity [%]'])
    tmy.set('Wspeed', comstock_df['Wind Speed [m/s]'])
    tmy.set('Wdir', comstock_df['Wind Direction [Deg]'])
    tmy.set('GHRad', comstock_df['Global Horizontal Radiation [W/m2]'])
    tmy.set('DNRad', comstock_df['Direct Normal Radiation [W/m2]'])
    tmy.set('DHRad', comstock_df['Diffuse Horizontal Radiation [W/m2]'])
    
    # Calculate Dew Point
    # pvlib expects temperature in C and RH in % (0-100)
    dew_point = pvlib.atmosphere.tdew_from_rh(
        comstock_df['Dry Bulb Temperature [°C]'],
        comstock_df['Relative Humidity [%]']
    )
    tmy.set('Tdew', dew_point)

    # Note: Pressure is not in ComStock. We keep TMY pressure.
    
    # Set AMY comment
    tmy.amy_comment = f"COMMENTS 2, TMY3 data from energyplus.net/weather supplemented with AMY 2018 weather data from ComStock ({url}). Fields updated: Dry Bulb Temperature, Relative Humidity, Wind Speed, Wind Direction, Global Horizontal Radiation, Direct Normal Radiation, Diffuse Horizontal Radiation, Dew Point Temperature."

    # 6. Write Output
    if amy_epw_dir is None:
        amy_epw_dir = tempfile.mkdtemp()
        _logger.info(f"No amy_epw_dir was specified - generated AMY EPWs will be stored in {amy_epw_dir}")
        
    amy_epw_file_name = f"{tmy.country}_{tmy.state}_{tmy.city}.{tmy.station_number}_ComStock_AMY_2018.epw"
    amy_epw_file_name = amy_epw_file_name.replace(" ", "-")
    amy_epw_file_path = os.path.join(amy_epw_dir, amy_epw_file_name)
    
    # Validate before writing?
    tmy.validate_against_epw_rules() # This might fail if ComStock data is out of bounds, but let's try.
    
    tmy.write_epw(amy_epw_file_path)
    
    return amy_epw_file_path

def _get_wmo_from_fips(fips: str) -> int:
    path = importlib_resources.files("diyepw") / "data/Weather_Stations_by_County.csv"
    # Read FIPS as string to preserve leading zeros
    df = pd.read_csv(path, dtype={'FIPS': str})
    row = df[df['FIPS'] == fips]
    if not row.empty:
        return int(row.iloc[0]['Station WMO Identifier'])
    return None
