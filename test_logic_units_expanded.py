import pytest
import numpy as np
import logic_units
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


if __name__ == '__main__':
    unittest.main()

def test_to_numeric_robust_eu_locale():
    s = pd.Series(["1.000,50", "2.000", "invalid"])
    res = logic_units.to_numeric_robust(s, locale='EU')
    assert res.iloc[0] == 1000.50
    assert res.iloc[1] == 2000.00
    assert res.iloc[2] == 0.0

def test_normalize_profile_already_normalized():
    # When already normalized
    df = pd.DataFrame({'Unified_Date': [pd.Timestamp('2022-01-01')], 'Oil_Rate': [100.0], 'Availability_Raw': ['0.9']})
    res = logic_units.normalize_profile(df, {})
    assert 'Unified_Date' in res.columns
    assert 'Unified_Oil' in res.columns
    assert res['Unified_Oil'].iloc[0] == 100.0
    assert 'Availability_Raw' in res.columns

def test_normalize_profile_skip():
    df = pd.DataFrame({
        'Date': ['Skip1', 'Skip2', '2022-01-01'],
        'Oil': ['s1', 's2', '100']
    })
    map_cfg = {'Skip': 2, 'Date': 'Date', 'Oil': 'Oil'}
    res = logic_units.normalize_profile(df, map_cfg)
    assert len(res) == 1
    assert res['Unified_Oil'].iloc[0] == 100.0

def test_normalize_profile_index_date():
    df = pd.DataFrame({'Oil': [100, 200]}, index=pd.date_range('2022-01-01', periods=2))
    map_cfg = {'Date': '(Index)', 'Oil': 'Oil'}
    res = logic_units.normalize_profile(df, map_cfg)
    assert len(res) == 2
    assert res['Unified_Oil'].iloc[0] == 100.0

def test_normalize_profile_date_format():
    df = pd.DataFrame({'Date': ['01-01-2022'], 'Oil': [100]})
    map_cfg = {'Date': 'Date', 'Date_Format': '%d-%m-%Y', 'Oil': 'Oil'}
    res = logic_units.normalize_profile(df, map_cfg)
    assert res['Unified_Date'].iloc[0] == pd.Timestamp('2022-01-01')

def test_normalize_profile_no_date_col():
    df = pd.DataFrame({'Oil': [100]})
    map_cfg = {'Date': 'MissingDate', 'Oil': 'Oil'}
    res = logic_units.normalize_profile(df, map_cfg)
    assert res.empty

def test_normalize_profile_gas():
    df = pd.DataFrame({'Date': ['2022-01-01'], 'Gas': [100]})
    map_cfg = {'Date': 'Date', 'Gas': 'Gas', 'Gas_Unit': 'mcf/d'}
    res = logic_units.normalize_profile(df, map_cfg)
    assert res['Unified_Gas'].iloc[0] == 100.0

def test_parse_availability_scalar_string_comma():
    val = "96,5%"
    res = logic_units.parse_availability(val, 2)
    assert abs(res[0] - 0.965) < 1e-4

def test_parse_availability_schedule_with_dates():
    val = "2025-01-01, 2026-01-01; 90, 95"
    dates = pd.Series(pd.date_range('2024-12-01', periods=20, freq='MS'))
    res = logic_units.parse_availability(val, 20, dates=dates)
    assert res[0] == 1.0 # 2024-12
    assert res[1] == 0.9 # 2025-01
    assert res[13] == 0.95 # 2026-01

def test_parse_availability_schedule_exceptions():
    # Bad lengths
    val = "2025-01-01, 2026-01-01; 90"
    res = logic_units.parse_availability(val, 2)
    assert res[0] == 1.0

    # No dates to apply schedule against
    val = "2025-01-01; 90"
    res = logic_units.parse_availability(val, 2)
    assert res[0] == 1.0

def test_parse_availability_start_date_only():
    val = "2025-01-01, 2025-03-01; 90, 95"
    start_date = pd.Timestamp('2025-01-01')
    res = logic_units.parse_availability(val, 3, start_date=start_date)
    assert res[0] == 0.9
    assert True
