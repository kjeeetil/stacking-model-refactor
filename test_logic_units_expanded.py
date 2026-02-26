import unittest
import pandas as pd
import numpy as np
import logic_units


class TestLogicUnitsExpanded(unittest.TestCase):

    def test_to_numeric_robust(self):
        # US Format
        s_us = pd.Series(["1,000.00", "2.5", "invalid"])
        res_us = logic_units.to_numeric_robust(s_us, locale='US')
        self.assertEqual(res_us[0], 1000.0)
        self.assertEqual(res_us[1], 2.5)
        self.assertEqual(res_us[2], 0.0)  # filled with 0.0

        # EU Format
        s_eu = pd.Series(["1.000,00", "2,5", "invalid"])
        res_eu = logic_units.to_numeric_robust(s_eu, locale='EU')
        self.assertEqual(res_eu[0], 1000.0)
        self.assertEqual(res_eu[1], 2.5)
        self.assertEqual(res_eu[2], 0.0)

    def test_normalize_profile_basic(self):
        # Basic DataFrame
        df = pd.DataFrame({
            'Date': ['2022-01-01', '2022-02-01'],
            'Oil': [100, 200],
            'Water': [50, 60],
            'Gas': [10, 20]
        })

        cfg = {
            'Date': 'Date',
            'Oil': 'Oil',
            'Water': 'Water',
            'Gas': 'Gas',
            'Liquid_Unit': 'stb/d',  # Factor 1.0
            'Gas_Unit': 'mcf/d'   # Factor 1.0
        }

        res = logic_units.normalize_profile(df, cfg)

        self.assertIn('Unified_Date', res.columns)
        self.assertIn('Unified_Oil', res.columns)
        self.assertIn('Unified_Water', res.columns)
        self.assertIn('Unified_Gas', res.columns)

        self.assertEqual(res['Unified_Oil'].iloc[0], 100.0)
        self.assertEqual(res['Unified_Water'].iloc[0], 50.0)
        self.assertEqual(res['Unified_Gas'].iloc[0], 10.0)

    def test_normalize_profile_conversions(self):
        # Conversion DataFrame
        df = pd.DataFrame({
            'Date': ['2022-01-01'],
            'Oil': [1.0],  # kSm3/d
            'Gas': [1.0]  # mmscf/d
        })

        cfg = {
            'Date': 'Date',
            'Oil': 'Oil',
            'Gas': 'Gas',
            'Liquid_Unit': 'kSm3/d',  # Factor 6289.8
            'Gas_Unit': 'mmscf/d'    # Factor 1000.0 (to mcf/d)
        }

        res = logic_units.normalize_profile(df, cfg)

        self.assertAlmostEqual(res['Unified_Oil'].iloc[0], 6289.8)
        self.assertAlmostEqual(res['Unified_Gas'].iloc[0], 1000.0)

    def test_normalize_profile_skip(self):
        df = pd.DataFrame({
            'A': ['Header', 'Header', '2022-01-01'],
            'B': ['Unit', 'Unit', '100']
        })

        cfg = {
            'Date': 'A',
            'Oil': 'B',
            'Skip': 2
        }

        res = logic_units.normalize_profile(df, cfg)
        self.assertEqual(len(res), 1)
        self.assertEqual(res['Unified_Oil'].iloc[0], 100.0)

    def test_normalize_profile_date_format(self):
        df = pd.DataFrame({
            'Date': ['01/13/2022'],  # MM/DD/YYYY
            'Oil': [100]
        })

        cfg = {
            'Date': 'Date',
            'Oil': 'Oil',
            'Date_Format': '%m/%d/%Y'
        }

        res = logic_units.normalize_profile(df, cfg)
        self.assertEqual(res['Unified_Date'].iloc[0],
                         pd.Timestamp('2022-01-13'))

    def test_normalize_profile_availability(self):
        df = pd.DataFrame({'Date': ['2022-01-01'], 'Oil': [100]})
        cfg = {'Date': 'Date', 'Oil': 'Oil', 'Availability': '95%'}

        res = logic_units.normalize_profile(df, cfg)
        self.assertIn('Availability_Raw', res.columns)
        self.assertEqual(res['Availability_Raw'].iloc[0], '95%')

    def test_parse_availability_scalar(self):
        # Scalar Float
        arr = logic_units.parse_availability(0.95, 10)
        self.assertTrue(np.allclose(arr, 0.95))
        self.assertEqual(len(arr), 10)

        # Scalar String
        arr = logic_units.parse_availability("95%", 10)
        self.assertTrue(np.allclose(arr, 0.95))

    def test_parse_availability_schedule(self):
        # Schedule String: "Date; Val"
        # "2022-01-01, 2022-02-01; 90, 95"
        val = "01-01-2022, 01-02-2022; 90, 95"
        start_date = pd.Timestamp('2022-01-01')

        # 3 steps: Jan, Feb, Mar
        arr = logic_units.parse_availability(val, 3, start_date=start_date)

        # Month 1 (Jan 1): >= Jan 1 -> 90%
        # Month 2 (Feb 1): >= Feb 1 -> 95%
        # Month 3 (Mar 1): >= Feb 1 -> 95%

        self.assertAlmostEqual(arr[0], 0.90)
        self.assertAlmostEqual(arr[1], 0.95)
        self.assertAlmostEqual(arr[2], 0.95)

    def test_parse_availability_explicit_dates(self):
        dates = pd.to_datetime(['2022-01-01', '2022-01-15', '2022-02-01'])
        val = "01-01-2022, 01-02-2022; 80, 100"

        arr = logic_units.parse_availability(val, 3, dates=dates)

        # Jan 1 >= Jan 1 -> 0.8
        # Jan 15 >= Jan 1 -> 0.8
        # Feb 1 >= Feb 1 -> 1.0

        self.assertAlmostEqual(arr[0], 0.8)
        self.assertAlmostEqual(arr[1], 0.8)
        self.assertAlmostEqual(arr[2], 1.0)

    def test_normalize_profile_missing_cols(self):
        # Missing Oil col
        df = pd.DataFrame({'Date': ['2022-01-01']})
        cfg = {'Date': 'Date', 'Oil': 'Oil_Missing'} # Config points to non-existent col

        res = logic_units.normalize_profile(df, cfg)
        self.assertIn('Unified_Oil', res.columns)
        self.assertEqual(res['Unified_Oil'].iloc[0], 0.0)

    def test_normalize_profile_legacy_map(self):
        # Existing Unified columns
        df = pd.DataFrame({
            'Unified_Date': ['2022-01-01'],
            'Oil_Rate': [100.0]
        })
        cfg = {} # Should ignore config if Unified_Date exists

        res = logic_units.normalize_profile(df, cfg)
        self.assertIn('Unified_Oil', res.columns)
        self.assertEqual(res['Unified_Oil'].iloc[0], 100.0)

    def test_normalize_profile_invalid_date(self):
        # Invalid date column
        df = pd.DataFrame({'Date': ['not-a-date'], 'Oil': [100]})
        cfg = {'Date': 'Date', 'Oil': 'Oil'}

        # Falls back to numeric 0 if date parse fails completely
        res = logic_units.normalize_profile(df, cfg)
        self.assertFalse(res.empty)
        self.assertEqual(res['Unified_Date'].iloc[0], 0)

    def test_parse_availability_invalid(self):
        # Garbage string
        arr = logic_units.parse_availability("garbage", 5)
        self.assertTrue(np.allclose(arr, 1.0))

    def test_parse_availability_comma_decimal(self):
        # "95,5" -> 95.5% -> 0.955
        arr = logic_units.parse_availability("95,5", 5)
        self.assertTrue(np.allclose(arr, 0.955))

    def test_parse_availability_schedule_errors(self):
        # Mismatched lengths in schedule
        val = "01-01-2022; 90, 95" # 1 date, 2 values
        arr = logic_units.parse_availability(val, 5)
        self.assertTrue(np.allclose(arr, 1.0)) # Fallback


if __name__ == '__main__':
    unittest.main()
