import unittest
import pandas as pd
import numpy as np
import io
import os
from unittest.mock import patch, MagicMock

import logic_io
import logic_units

class TestCoverageIO(unittest.TestCase):

    def test_get_data_from_inspector_coverage(self):
        # 56-60 (Cache hit)
        schedule_df = pd.DataFrame({
            'Well': ['W1', 'W2'],
            'Profile': ['P1', 'P1']  # Same profile twice
        })

        # 109 (Empty dataframe after normalize)
        schedule_df.loc[2] = ['W3', 'P2']

        # 113-117 (Missing profile and exception)
        schedule_df.loc[3] = ['W4', 'P_MISSING']

        df1 = pd.DataFrame({
            'Unified_Date': pd.date_range('2022-01-01', periods=3),
            'Unified_Oil': [100, 100, 100],
            'Unified_Water': [0, 0, 0],
            'Unified_Gas': [10, 10, 10],
            'Availability_Raw': [1.0, 1.0, 1.0]
        })

        df2 = pd.DataFrame() # Empty to hit line 109

        inspector_data = {'P1': df1, 'P2': df2}
        inspector_map = {'P1': {}, 'P2': {}}

        schedule_df.loc[4] = ['W5', 'P_EXCEPTION']
        inspector_data['P_EXCEPTION'] = df1.copy()
        inspector_map['P_EXCEPTION'] = {}

        original_normalize = logic_io.units.normalize_profile
        def mock_normalize(raw_df, cfg):
            if raw_df is inspector_data['P_EXCEPTION']:
                raise ValueError("Test Exception")
            return original_normalize(raw_df, cfg)

        with patch('logic_io.units.normalize_profile', side_effect=mock_normalize):
            well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)

        self.assertIn('W1', well_data)
        self.assertIn('W2', well_data) # Cache hit
        self.assertEqual(report['W3']['status'], 'No Data') # Line 109
        self.assertEqual(report['W4']['status'], 'Missing Profile') # Line 114
        self.assertEqual(report['W5']['status'], 'Error') # Line 117
        self.assertIn('Test Exception', report['W5']['details'])

    @patch('pandas.ExcelFile')
    def test_load_config_file_calamine_fallback(self, mock_excel):
        def side_effect(*args, **kwargs):
            engine = kwargs.get('engine')
            if engine == 'calamine':
                raise ValueError("Calamine failed")
            elif engine == 'openpyxl':
                raise ImportError("Openpyxl missing")
            return MagicMock()

        mock_excel.side_effect = side_effect
        data, err = logic_io.load_config_file(io.BytesIO(b"dummy"))
        self.assertIsNone(data)
        self.assertEqual(err, "Missing dependency: openpyxl.")

        def side_effect_ex(*args, **kwargs):
            engine = kwargs.get('engine')
            if engine == 'calamine':
                raise ValueError("Calamine failed")
            elif engine == 'openpyxl':
                raise ValueError("Openpyxl format error")
            return MagicMock()

        mock_excel.side_effect = side_effect_ex
        data, err = logic_io.load_config_file(io.BytesIO(b"dummy"))
        self.assertIsNone(data)
        self.assertIn("File format error: Openpyxl format error", err)

        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Wells']
        mock_xl.parse.return_value = pd.DataFrame({'Well': ['W1']})

        def side_effect_success(*args, **kwargs):
            engine = kwargs.get('engine')
            if engine == 'calamine':
                raise ValueError("Calamine failed")
            elif engine == 'openpyxl':
                return mock_xl

        mock_excel.side_effect = side_effect_success
        data, err = logic_io.load_config_file(io.BytesIO(b"dummy"))
        self.assertIsNone(err)
        self.assertTrue(any("Optimized Excel loader" in w for w in data['warnings']))

    @patch('pandas.ExcelFile')
    def test_load_config_file_parse_errors(self, mock_excel):
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Wells']
        mock_xl.parse.side_effect = Exception("Wells parse error")
        mock_excel.return_value = mock_xl
        data, err = logic_io.load_config_file(io.BytesIO(b"dummy"))
        self.assertIsNone(data)
        self.assertEqual(err, "Error reading 'Wells': Wells parse error")

        mock_xl.sheet_names = ['Wells', 'Network']
        def parse_side_effect(sheet_name, **kwargs):
            if sheet_name.lower() == 'wells':
                return pd.DataFrame({'Well': ['W1']})
            elif sheet_name.lower() == 'network':
                raise Exception("Network parse error")
            return pd.DataFrame()
        mock_xl.parse.side_effect = parse_side_effect
        data, err = logic_io.load_config_file(io.BytesIO(b"dummy"))
        self.assertIsNone(data)
        self.assertEqual(err, "Error parsing 'Network': Network parse error")

        mock_xl.sheet_names = ['Wells', 'Economics']
        def parse_side_effect2(sheet_name, **kwargs):
            if sheet_name.lower() == 'wells':
                return pd.DataFrame({'Well': ['W1']})
            elif sheet_name.lower() == 'economics':
                return pd.DataFrame({'Param': ['Availability (%)'], 'Value': ['Invalid%'], 'Extra': ['']})
            return pd.DataFrame()
        mock_xl.parse.side_effect = parse_side_effect2
        data, err = logic_io.load_config_file(io.BytesIO(b"dummy"))
        self.assertEqual(data['cfg_econ']['availability'], 1.0)

        mock_xl.sheet_names = ['Wells', 'Economics']
        def parse_side_effect3(sheet_name, **kwargs):
            if sheet_name.lower() == 'wells':
                return pd.DataFrame({'Well': ['W1']})
            elif sheet_name.lower() == 'economics':
                raise Exception("Economics parse error")
            return pd.DataFrame()
        mock_xl.parse.side_effect = parse_side_effect3
        data, err = logic_io.load_config_file(io.BytesIO(b"dummy"))
        self.assertIsNone(err)
        self.assertEqual(data['cfg_econ']['oil_price'], 70)

        mock_xl.sheet_names = ['Wells', 'Facilities']
        def parse_side_effect4(sheet_name, **kwargs):
            if sheet_name.lower() == 'wells':
                return pd.DataFrame({'Well': ['W1']})
            elif sheet_name.lower() == 'facilities':
                header = kwargs.get('header')
                if header is None:
                    return pd.DataFrame({'0': ['Facilities Capex ($MM)'], '1': ['50.5']})
                return pd.DataFrame()
        mock_xl.parse.side_effect = parse_side_effect4
        data, err = logic_io.load_config_file(io.BytesIO(b"dummy"))
        self.assertEqual(data['cfg_facs'], 50.5)

        def parse_side_effect5(sheet_name, **kwargs):
            if sheet_name.lower() == 'wells':
                return pd.DataFrame({'Well': ['W1']})
            elif sheet_name.lower() == 'facilities':
                raise Exception("Fac error")
            return pd.DataFrame()
        mock_xl.parse.side_effect = parse_side_effect5
        data, err = logic_io.load_config_file(io.BytesIO(b"dummy"))
        self.assertIsNone(err)
        self.assertEqual(data['cfg_facs'], 0.0)

        mock_xl.sheet_names = ['Wells', 'Profile_Config']
        def parse_side_effect6(sheet_name, **kwargs):
            if sheet_name.lower() == 'wells':
                return pd.DataFrame({'Well': ['W1']})
            elif sheet_name.lower() == 'profile_config':
                raise Exception("Profile config error")
            return pd.DataFrame()
        mock_xl.parse.side_effect = parse_side_effect6
        data, err = logic_io.load_config_file(io.BytesIO(b"dummy"))
        self.assertIsNone(err)
        self.assertTrue(any("Profile config sheet parse error" in e for e in data['load_errors']))

        mock_xl_err = MagicMock()
        type(mock_xl_err).sheet_names = unittest.mock.PropertyMock(side_effect=Exception("Sheet names error"))
        def return_xl_err(*args, **kwargs):
            return mock_xl_err
        mock_excel.side_effect = return_xl_err
        data, err = logic_io.load_config_file(io.BytesIO(b"dummy"))
        self.assertIsNone(data)
        self.assertEqual(err, "Unexpected Loader Error: Sheet names error")

    @patch('pandas.ExcelFile')
    @patch('concurrent.futures.ThreadPoolExecutor')
    def test_load_config_file_profile_config(self, mock_executor, mock_excel):
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Wells', 'Profile_Config']

        prof_df = pd.DataFrame({
            'Profile': ['P1', 'P2', 'P3', 'P4'],
            'Source_File': ['dummy1.xlsx', 'dummy2.xlsx|Sheet1', 'dummy3.xlsx', 'dummy4.xlsx'],
            'Sheet': ['1.0', None, None, None],
            'Date': ['Date', 'Date', 'Date', 'Date']
        })

        def parse_side_effect(sheet_name, **kwargs):
            if sheet_name.lower() == 'wells':
                return pd.DataFrame({'Well': ['W1']})
            elif sheet_name.lower() == 'profile_config':
                return prof_df
            return pd.DataFrame()

        mock_xl.parse.side_effect = parse_side_effect
        mock_excel.return_value = mock_xl

        class FakeExecutor:
            def __enter__(self): return self
            def __exit__(self, exc_type, exc_val, exc_tb): pass
            def submit(self, fn, *args, **kwargs):
                key = args[0]
                if key[0] == 'dummy1.xlsx':
                    df = pd.DataFrame({'Date': [1], 'Oil': [100]})
                    return MagicMock(result=lambda: (key, df, None))
                elif key[0] == 'dummy2.xlsx':
                    df = pd.DataFrame({'Date': [1], 'Oil': [100]})
                    return MagicMock(result=lambda: (key, df, None))
                elif key[0] == 'dummy4.xlsx':
                    df = pd.DataFrame({'Date': ['2022-01-01'], 'Oil': [100]})
                    return MagicMock(result=lambda: (key, df, None))
                else:
                    return MagicMock(result=lambda: (('missing', 0), None, None))

        mock_executor.return_value = FakeExecutor()

        with patch('concurrent.futures.as_completed', lambda futures: futures):
            with patch('logic_units.normalize_profile', side_effect=lambda df, cfg: (_ for _ in ()).throw(Exception("Norm error")) if df.equals(pd.DataFrame({'Date': [1], 'Oil': [100]})) else df):
                data, err = logic_io.load_config_file(io.BytesIO(b"dummy"))

        self.assertIsNone(err)
        self.assertTrue(any("Source not found in cache for 'P3'" in e for e in data['load_errors']))
        self.assertTrue(any("Profile 'P2' config warning: Norm error" in e for e in data['load_errors']))

    def test_convert_df_to_excel_gas_pivot_error(self):
        df_dup = pd.DataFrame({
            'Step': [1, 1], 'Well': ['W1', 'W1'],
            'Actual_Oil': [100, 200],
            'Actual_Gas': [10, 20]
        })
        res = logic_io.convert_df_to_excel(df_dup)
        self.assertIsNotNone(res)

    def test_coverage_109(self):
        schedule_df = pd.DataFrame({'Well': ['W1'], 'Profile': ['P1']})
        df1 = pd.DataFrame({
            'Unified_Date': pd.to_datetime(['2022-01-01']),
            'Unified_Oil': [10.0],
            'Unified_Water': [0.0],
            'Unified_Gas': [0.0],
            'Availability_Raw': ['0.9']
        })

        with patch('logic_io.units.normalize_profile', return_value=df1):
            with patch('logic_io.logic_qa.check_profile_quality', return_value={'status': 'Warning', 'issues': ['Issue']}):
                well_data, report = logic_io.get_data_from_inspector(schedule_df, {'P1': pd.DataFrame()}, {'P1': {}})
                self.assertIn('qa_warnings', report['W1'])

    @patch('pandas.ExcelFile')
    def test_coverage_240(self, mock_excel):
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Wells', 'Facilities']

        def parse_fac(sheet_name, **kwargs):
            if sheet_name.lower() == 'wells': return pd.DataFrame({'Well': ['W1']})
            elif sheet_name.lower() == 'facilities':
                header = kwargs.get('header')
                if header is None:
                    return pd.DataFrame({
                        0: ['Month', '1'],
                        1: ['Capex', '100']
                    })
                else:
                    return pd.DataFrame({
                        'Month': ['1'],
                        'Capex': ['100']
                    })
            return pd.DataFrame()

        mock_xl.parse.side_effect = parse_fac
        mock_excel.return_value = mock_xl

        data, err = logic_io.load_config_file(io.BytesIO(b"dummy"))
        self.assertEqual(data['cfg_facs'], 100.0)
        self.assertEqual(data['cfg_facs_profile']['Item'].iloc[0], "Item 0")

    @patch('pandas.ExcelFile')
    def test_coverage_256(self, mock_excel):
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Wells', 'Facilities']

        def parse_fac_no_header(sheet_name, **kwargs):
            if sheet_name.lower() == 'wells': return pd.DataFrame({'Well': ['W1']})
            elif sheet_name.lower() == 'facilities':
                header = kwargs.get('header')
                if header is None:
                    return pd.DataFrame({
                        0: ['Facilities Capex'],
                        1: ['Not a float']
                    })
            return pd.DataFrame()

        mock_xl.parse.side_effect = parse_fac_no_header
        mock_excel.return_value = mock_xl

        data, err = logic_io.load_config_file(io.BytesIO(b"dummy"))
        self.assertEqual(data['cfg_facs'], 0.0)

if __name__ == '__main__':
    unittest.main()
