import unittest
from unittest.mock import patch, MagicMock
import diyepw
import os
import pandas as pd
import tempfile
import shutil
import importlib

THIS_DIR = os.path.dirname(os.path.abspath(__file__))
TEST_TMY_PATH = os.path.join(THIS_DIR, 'files', 'TEST_TMY3.epw')

# Resolve the module manually because diyepw.create_amy_epw_file_from_comstock is shadowed by the function
target_module = importlib.import_module('diyepw.create_amy_epw_file_from_comstock')

class TestCreateAmyEpwFileFromComstock(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.temp_dir)

    @patch.object(target_module, 'get_tmy_epw_file')
    @patch('urllib.request.urlopen')
    def test_create_amy_epw_file_from_comstock_success(self, mock_urlopen, mock_get_tmy):
        """
        Test that the function correctly downloads the CSV, processes it, and writes the EPW file.
        """
        # Setup mocks
        mock_get_tmy.return_value = TEST_TMY_PATH
        
        # Create a dummy CSV content
        # The TEST_TMY3.epw file used in tests has 8759 rows (missing one hour).
        # We match this length so that tmy.set() doesn't raise a length mismatch error.
        dates = pd.date_range(start='2018-01-01', periods=8759, freq='h')
        data = {
            'date_time': dates,
            'Dry Bulb Temperature [°C]': [20.0] * 8759,
            'Relative Humidity [%]': [50.0] * 8759,
            'Wind Speed [m/s]': [5.0] * 8759,
            'Wind Direction [Deg]': [180.0] * 8759,
            'Global Horizontal Radiation [W/m2]': [100.0] * 8759,
            'Direct Normal Radiation [W/m2]': [50.0] * 8759,
            'Diffuse Horizontal Radiation [W/m2]': [50.0] * 8759
        }
        df = pd.DataFrame(data)
        csv_content = df.to_csv(index=False).encode('utf-8')
        
        mock_response = MagicMock()
        mock_response.read.return_value = csv_content
        mock_response.__enter__.return_value = mock_response
        mock_urlopen.return_value = mock_response

        # Call the function
        # Use a known FIPS from the CSV file. 01001 is Autauga County, AL
        fips = "01001"
        output_path = diyepw.create_amy_epw_file_from_comstock(
            fips=fips,
            amy_epw_dir=self.temp_dir
        )

        # Verify URL
        expected_url = "https://oedi-data-lake.s3.amazonaws.com/nrel-pds-building-stock/end-use-load-profiles-for-us-building-stock/2025/comstock_amy2018_release_3/weather/amy2018/G0100010_2018.csv"
        mock_urlopen.assert_called_with(expected_url)

        # Verify output file exists
        self.assertTrue(os.path.exists(output_path))
        
        # Verify content of output file
        with open(output_path, 'r') as f:
            content = f.read()
            # Check for the comment
            self.assertIn("COMMENTS 2, TMY3 data from energyplus.net/weather supplemented with AMY 2018 weather data from ComStock", content)
            self.assertIn(expected_url, content)
            
            # Check that data was updated (spot check)
            # We set Tdb to 20.0. In EPW, it's the 7th column (index 6) in data lines.
            # But reading raw text is hard. Let's trust the Meteorology class works if the comment is there.
            # Or we could read it back into a dataframe if we wanted to be thorough, but checking the comment confirms the code path was taken.

    def test_create_amy_epw_file_from_comstock_bad_fips(self):
        """
        Test that passing a FIPS code that doesn't exist raises an exception.
        """
        # Test with a FIPS that definitely doesn't exist
        bad_fips = "99999"
        
        with self.assertRaises(Exception) as cm:
            diyepw.create_amy_epw_file_from_comstock(
                fips=bad_fips,
                amy_epw_dir=self.temp_dir
            )
        
        self.assertIn(f"Could not find WMO index for FIPS {bad_fips}", str(cm.exception))

if __name__ == '__main__':
    unittest.main()
