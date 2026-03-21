import unittest
import pandas as pd
import numpy as np
import logic_io
import logic_qa
import logic_units
import os
import tempfile
import io
from unittest.mock import patch, MagicMock

class TestLogicIOMissing(unittest.TestCase):

    def setUp(self):
        # Create temp files for tests to use
        self.test_fd, self.test_file = tempfile.mkstemp(suffix='.xlsx')
        self.src_fd, self.src_file = tempfile.mkstemp(suffix='.xlsx')
        os.close(self.test_fd)
        os.close(self.src_fd)

    def tearDown(self):
        # Clean up temp files
        if os.path.exists(self.test_file):
            os.remove(self.test_file)
        if os.path.exists(self.src_file):
            os.remove(self.src_file)

    def test_get_data_from_inspector_cache_and_qa(self):
        schedule_df = pd.DataFrame({
            'Well': ['W1', 'W2', 'W3', 'W4'],
            'Profile': ['P1', 'P1', 'P2', 'P3']
        })

        df1 = pd.DataFrame({
            'Date': pd.date_range('2022-01-01', periods=3, freq='MS'),
            'Oil': [100, 100, 100],
            'Water': [0, 0, 0],
            'Gas': [10, 10, 10]
        })

        df2 = pd.DataFrame({
            'Date': pd.date_range('2022-01-01', periods=3, freq='MS'),
            'Oil': [-100, 100, 100],
            'Water': [0, 0, 0],
            'Gas': [10, 10, 10]
        })

        df3 = pd.DataFrame()

        inspector_data = {'P1': df1, 'P2': df2, 'P3': df3}
        inspector_map = {
            'P1': {'Date': 'Date', 'Oil': 'Oil', 'Water': 'Water', 'Gas': 'Gas'},
            'P2': {'Date': 'Date', 'Oil': 'Oil', 'Water': 'Water', 'Gas': 'Gas'},
            'P3': {}
        }

        well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)

        self.assertEqual(report['W2']['status'], 'OK')

        self.assertEqual(report['W3']['status'], 'OK')
        self.assertIn('qa_warnings', report['W3'])

        self.assertEqual(report['W4']['status'], 'No Data')

        schedule_df_missing = pd.DataFrame({'Well': ['W5'], 'Profile': ['P_Missing']})
        _, report_missing = logic_io.get_data_from_inspector(schedule_df_missing, inspector_data, inspector_map)
        self.assertEqual(report_missing['W5']['status'], 'Missing Profile')

        with patch('logic_units.normalize_profile', side_effect=Exception("Test Error")):
            _, error_report = logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)
            self.assertEqual(error_report['W1']['status'], 'Error')

    def test_load_config_file_calamine_fallback_openpyxl(self):
        with pd.ExcelWriter(self.test_file, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1'], 'Profile': ['P1']}).to_excel(writer, sheet_name='Wells', index=False)

        original = pd.ExcelFile
        def mock_excel_file(f, engine=None, **kwargs):
            if engine == 'calamine':
                raise ValueError("Calamine failed")
            else:
                return original(f, engine='openpyxl', **kwargs)

        with patch('pandas.ExcelFile', side_effect=mock_excel_file):
            with open(self.test_file, 'rb') as fp:
                data, err = logic_io.load_config_file(fp)
                self.assertIsNotNone(data)
                self.assertIn("⚠️ Optimized Excel loader (calamine) failed", data['warnings'][0])

    def test_load_config_file_read_errors(self):
        with pd.ExcelWriter(self.test_file, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({'id': ['N1'], 'name': ['N1']}).to_excel(writer, sheet_name='Network', index=False)

        with patch('pandas.ExcelFile') as MockExcel:
            mock_xl = MagicMock()
            mock_xl.sheet_names = ['Wells']
            mock_xl.parse.side_effect = Exception("Parse Error Wells")
            MockExcel.return_value = mock_xl

            with open(self.test_file, 'rb') as fp:
                data, err = logic_io.load_config_file(fp)
                self.assertIsNone(data)
                self.assertIn("Error reading 'Wells': Parse Error Wells", err)

        with patch('pandas.ExcelFile') as MockExcel:
            mock_xl = MagicMock()
            mock_xl.sheet_names = ['Wells', 'Network']
            def parse_side_effect(sheet_name, **kwargs):
                if sheet_name == 'Wells':
                    return pd.DataFrame({'Well': ['W1']})
                elif sheet_name == 'Network':
                    raise Exception("Parse Error Network")
            mock_xl.parse.side_effect = parse_side_effect
            MockExcel.return_value = mock_xl

            with open(self.test_file, 'rb') as fp:
                data, err = logic_io.load_config_file(fp)
                self.assertIsNone(data)
                self.assertIn("Error parsing 'Network': Parse Error Network", err)

    def test_load_config_file_econ_facs_edges(self):
        with pd.ExcelWriter(self.test_file, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)

            pd.DataFrame({
                'Param': ['Not Oil Price', 'Availability (%)'],
                'Value': [1, "Invalid_Avail_String"]
            }).to_excel(writer, sheet_name='Economics', index=False)

            pd.DataFrame({'Param': ['A']}).to_excel(writer, sheet_name='Economics_Bad_Cols', index=False)

            pd.DataFrame({
                'Month': [1],
                'Capex': [100]
            }).to_excel(writer, sheet_name='Facilities', index=False)

        with open(self.test_file, 'rb') as fp:
            data, err = logic_io.load_config_file(fp)
            self.assertIsNotNone(data)
            self.assertEqual(data['cfg_econ']['oil_price'], 70)
            self.assertEqual(data['cfg_econ']['availability'], 1.0)
            self.assertIn("Item 0", data['cfg_facs_profile']['Item'].values)

        with patch('pandas.ExcelFile') as MockExcel:
            mock_xl = MagicMock()
            mock_xl.sheet_names = ['Wells', 'Economics']
            def parse_side_effect(sheet_name, header=None, **kwargs):
                if sheet_name == 'Wells':
                    return pd.DataFrame({'Well': ['W1']})
                elif sheet_name == 'Economics':
                     raise ValueError("Economics Boom")
            mock_xl.parse.side_effect = parse_side_effect
            MockExcel.return_value = mock_xl

            with open(self.test_file, 'rb') as fp:
                data, err = logic_io.load_config_file(fp)
                self.assertIsNotNone(data)
                self.assertEqual(data['cfg_econ']['oil_price'], 70)

        with patch('pandas.ExcelFile') as MockExcel:
            mock_xl = MagicMock()
            mock_xl.sheet_names = ['Wells', 'Facilities']
            def parse_side_effect(sheet_name, header=None, **kwargs):
                if sheet_name == 'Wells':
                    return pd.DataFrame({'Well': ['W1']})
                elif sheet_name == 'Facilities':
                    if header is None:
                        return pd.DataFrame({'A': ['Item', 'Facilities Capex ($MM)'], 'B': ['Value', 'BadValue']})
                    return pd.DataFrame({'Item': ['Facilities Capex ($MM)'], 'Value': ['BadValue']})
            mock_xl.parse.side_effect = parse_side_effect
            MockExcel.return_value = mock_xl

            with open(self.test_file, 'rb') as fp:
                data, err = logic_io.load_config_file(fp)
                self.assertIsNotNone(data)
                self.assertEqual(data['cfg_facs'], 0.0)

        with patch('pandas.ExcelFile') as MockExcel:
            mock_xl = MagicMock()
            mock_xl.sheet_names = ['Wells', 'Facilities']
            def parse_side_effect(sheet_name, **kwargs):
                if sheet_name == 'Wells':
                    return pd.DataFrame({'Well': ['W1']})
                elif sheet_name == 'Facilities':
                    raise Exception("Facilities Big Error")
            mock_xl.parse.side_effect = parse_side_effect
            MockExcel.return_value = mock_xl

            with open(self.test_file, 'rb') as fp:
                data, err = logic_io.load_config_file(fp)
                self.assertIsNotNone(data)
                self.assertEqual(data['cfg_facs'], 0.0)

    def test_load_config_file_profile_edges(self):
        with pd.ExcelWriter(self.src_file, engine='xlsxwriter') as writer:
            pd.DataFrame({'Oil': [1]}).to_excel(writer, sheet_name='Sheet1', index=False)

        with pd.ExcelWriter(self.test_file, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)

            pd.DataFrame({
                'Profile': ['P1', 'P2', 'P3', 'P4', 'P5'],
                'Source_File': [self.src_file, f"{self.src_file}|Sheet1", self.src_file, 'missing.xlsx', 'valid_file_but_not_in_cache.xlsx'],
                'Sheet': [0.0, None, 'Sheet1', None, 'Sheet1'],
                'Oil': ['Oil', 'Oil', 'InvalidOil', 'Oil', 'Oil']
            }).to_excel(writer, sheet_name='profile_config', index=False)

        original_normalize = logic_units.normalize_profile
        def mock_normalize(df, cfg):
            if cfg.get('Oil') == 'InvalidOil':
                raise Exception("Normalize boom")
            return original_normalize(df, cfg)

        with patch('logic_units.normalize_profile', side_effect=mock_normalize):
            with open(self.test_file, 'rb') as fp:
                data, err = logic_io.load_config_file(fp)
                self.assertIsNotNone(data)

                self.assertIn('P1', data['inspector_column_map'])
                self.assertIn('P2', data['inspector_column_map'])
                self.assertIn('P3', data['inspector_loaded_data'])
                self.assertTrue(any("warning" in e for e in data['load_errors']))
                self.assertTrue(any("not found: missing.xlsx" in e.lower() for e in data['load_errors']))

        class FakeFuture:
            def __init__(self, key):
                self._key = key
            def result(self):
                return self._key, None, None

        class FakePool:
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def submit(self, fn, key):
                return FakeFuture(key)

        def mock_as_completed(fs):
            return fs

        with patch('concurrent.futures.ThreadPoolExecutor', return_value=FakePool()):
            with patch('concurrent.futures.as_completed', side_effect=mock_as_completed):
                with open(self.test_file, 'rb') as fp:
                    data, err = logic_io.load_config_file(fp)
                    self.assertIsNotNone(data)
                    self.assertTrue(any("source not found in cache for" in e.lower() for e in data['load_errors']))

        with patch('pandas.ExcelFile') as MockExcel:
            mock_xl = MagicMock()
            mock_xl.sheet_names = ['Wells', 'profile_config']
            def parse_side_effect(sheet_name, **kwargs):
                if sheet_name == 'Wells':
                    return pd.DataFrame({'Well': ['W1']})
                elif sheet_name == 'profile_config':
                    raise Exception("Profile big boom")
            mock_xl.parse.side_effect = parse_side_effect
            MockExcel.return_value = mock_xl

            with open(self.test_file, 'rb') as fp:
                data, err = logic_io.load_config_file(fp)
                self.assertIsNotNone(data)
                self.assertTrue(any("Profile config sheet parse error" in e for e in data['load_errors']))

        class BoomExcelFile:
            @property
            def sheet_names(self):
                raise RuntimeError("Unexpected Boom")

        with patch('pandas.ExcelFile', return_value=BoomExcelFile()):
            data, err = logic_io.load_config_file("dummy.xlsx")
            self.assertIsNone(data)
            self.assertIn("Unexpected Loader Error: Unexpected Boom", err)

    def test_convert_df_to_excel_pivot_gas_error(self):
        res_df = pd.DataFrame({
            'Step': [1, 1],
            'Well': ['W1', 'W1'],
            'Actual_Oil': [100, 100],
            'Actual_Wat': [0, 0],
            'Actual_Gas': [10, 20],
            'Deferred_Oil': [0, 0],
            'Deferred_Gas': [0, 0],
            'Potential_Oil': [100, 100],
            'Potential_Gas': [10, 20],
            'Actual_Liq': [100, 100]
        })

        excel_bytes = logic_io.convert_df_to_excel(res_df)
        self.assertIsNotNone(excel_bytes)

if __name__ == '__main__':
    unittest.main()
