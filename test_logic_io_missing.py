import unittest
import pandas as pd
import numpy as np
import io
import os
import tempfile
from unittest.mock import patch, MagicMock
from logic_io import get_data_from_inspector, load_config_file, generate_config_file, convert_df_to_excel

class TestLogicIOMissing(unittest.TestCase):
    def test_get_data_from_inspector_cache_and_errors(self):
        schedule_df = pd.DataFrame({
            'Well': ['W1', 'W2', 'W3', 'W4'],
            'Profile': ['P1', 'P1', 'P2', 'P3']
        })
        raw_df = pd.DataFrame({'Unified_Date': ['2025-01-01'], 'Unified_Oil': [100], 'Unified_Water': [10], 'Unified_Gas': [50]})
        inspector_data = {'P1': raw_df, 'P2': pd.DataFrame()}
        inspector_map = {'P1': {'Date': 'Date', 'Oil': 'Oil'}}

        with patch('logic_units.normalize_profile') as mock_norm:
            def fake_norm(df, cfg):
                if df.empty: return df
                res = df.copy()
                res['Unified_Date'] = pd.to_datetime(res['Unified_Date'])
                return res
            mock_norm.side_effect = fake_norm

            with patch('logic_qa.check_profile_quality') as mock_qa:
                mock_qa.return_value = {'status': 'Warning', 'issues': ['Some warning']}

                well_data, report = get_data_from_inspector(schedule_df, inspector_data, inspector_map)
                self.assertIn('W1', well_data)
                self.assertIn('W2', well_data)
                self.assertNotIn('W3', well_data)
                self.assertNotIn('W4', well_data)

        with patch('logic_units.normalize_profile', side_effect=Exception("Test Error")):
            well_data, report = get_data_from_inspector(schedule_df, inspector_data, inspector_map)
            self.assertEqual(report['W1']['status'], 'Error')

    def test_load_config_file_calamine_fallback(self):
        class MockFile:
            def seek(self, pos): pass
            def __getattr__(self, name):
                if name == 'read': return lambda: b''
                raise AttributeError

        with patch('pandas.ExcelFile') as mock_excel:
            mock_xl = MagicMock()
            mock_xl.sheet_names = ['Wells']
            mock_xl.parse.return_value = pd.DataFrame({'Well': ['W1']})
            mock_excel.side_effect = [Exception("Calamine failed"), mock_xl]

            data, err = load_config_file(MockFile())
            self.assertIsNotNone(data)
            self.assertIn("⚠️ Optimized Excel loader (calamine) failed", data['warnings'][0])

        with patch('pandas.ExcelFile') as mock_excel:
            mock_excel.side_effect = ImportError("Missing dependency")
            data, err = load_config_file(MockFile())
            self.assertEqual(err, "Missing dependency: openpyxl.")

        with patch('pandas.ExcelFile') as mock_excel:
            mock_excel.side_effect = [Exception("Calamine failed"), Exception("Format error")]
            data, err = load_config_file(MockFile())
            self.assertEqual(err, "File format error: Format error")

    def test_load_config_file_sheet_errors(self):
        class MockFile:
            def seek(self, pos): pass

        with patch('pandas.ExcelFile') as mock_excel:
            mock_xl = MagicMock()
            mock_xl.sheet_names = ['Wells']
            mock_xl.parse.side_effect = Exception("Parse error")
            mock_excel.return_value = mock_xl
            data, err = load_config_file(MockFile())
            self.assertEqual(err, "Error reading 'Wells': Parse error")

            mock_xl.sheet_names = ['Wells', 'Network']
            mock_xl.parse.side_effect = [pd.DataFrame({'Well': ['W1']}), Exception("Parse error")]
            data, err = load_config_file(MockFile())
            self.assertEqual(err, "Error parsing 'Network': Parse error")

    def test_load_config_file_economics(self):
        class MockFile:
            def seek(self, pos): pass

        with patch('pandas.ExcelFile') as mock_excel:
            mock_xl = MagicMock()
            mock_xl.sheet_names = ['Wells', 'Economics']
            mock_xl.parse.side_effect = [
                pd.DataFrame({'Well': ['W1']}),
                Exception("Generic error")
            ]
            mock_excel.return_value = mock_xl
            data, err = load_config_file(MockFile())
            self.assertEqual(data['cfg_econ']['oil_price'], 70)

            mock_xl.parse.side_effect = [
                pd.DataFrame({'Well': ['W1']}),
                pd.DataFrame({
                    0: ['Availability (%)'],
                    1: ['Invalid']
                })
            ]
            data, err = load_config_file(MockFile())
            self.assertEqual(data['cfg_econ']['availability'], 1.0)

    def test_load_config_file_facilities(self):
        class MockFile:
            def seek(self, pos): pass

        with patch('pandas.ExcelFile') as mock_excel:
            mock_xl = MagicMock()
            mock_xl.sheet_names = ['Wells', 'Facilities']

            fac_df1 = pd.DataFrame(columns=['month', 'capex'])
            fac_df1.loc[0] = [1, 10]
            raw_fac_df = pd.DataFrame([['month', 'capex'], [1, 10]])
            mock_xl.parse.side_effect = [pd.DataFrame({'Well': ['W1']}), raw_fac_df, fac_df1]
            mock_excel.return_value = mock_xl
            data, err = load_config_file(MockFile())
            self.assertTrue(all(item.startswith("Item ") for item in data['cfg_facs_profile']['Item']))

            fac_df2 = pd.DataFrame({
                0: ['Facilities Capex', 'Other'],
                1: [150.0, 50.0],
                2: ['Extra', 'Info']
            })
            mock_xl.parse.side_effect = [pd.DataFrame({'Well': ['W1']}), fac_df2, fac_df2]
            data, err = load_config_file(MockFile())
            self.assertEqual(data['cfg_facs'], 150.0)

            # Test 256 exception inside float
            fac_df3 = pd.DataFrame({
                0: ["Facilities Capex", "Other"],
                1: ["NOT_A_NUMBER", 10]
            })
            mock_xl.parse.side_effect = [pd.DataFrame({'Well': ['W1']}), fac_df3, fac_df3]
            data, err = load_config_file(MockFile())
            self.assertEqual(data['cfg_facs'], 0.0)

            mock_xl.parse.side_effect = [pd.DataFrame({'Well': ['W1']}), Exception("Facilities Parse Error")]
            with patch('sys.stdout', new_callable=io.StringIO) as mock_stdout:
                data, err = load_config_file(MockFile())
                self.assertIn("Facilities parse warning", mock_stdout.getvalue())

    def test_load_config_file_profile_config(self):
        class MockFile:
            def seek(self, pos): pass

        with patch('pandas.ExcelFile') as mock_excel:
            mock_xl = MagicMock()
            mock_xl.sheet_names = ['Wells', 'Profile_Config']
            mock_excel.return_value = mock_xl

            mock_xl.parse.side_effect = [
                pd.DataFrame({'Well': ['W1']}),
                pd.DataFrame({
                    'Profile': ['P1'],
                    'Source_File': ['file.xlsx|1.0'],
                    'Date': ['Date'], 'Oil': ['Oil']
                })
            ]
            with patch('os.path.exists', return_value=True):
                with patch('pandas.read_excel', return_value=pd.DataFrame({'A': [1]})):
                    with patch('logic_units.normalize_profile', side_effect=Exception("Norm error")):
                        data, err = load_config_file(MockFile())
                        self.assertTrue(any("Norm error" in msg for msg in data['load_errors']))

            mock_xl.parse.side_effect = [
                pd.DataFrame({'Well': ['W1']}),
                Exception("Profile Error")
            ]
            data, err = load_config_file(MockFile())
            self.assertTrue(any("Profile Error" in msg for msg in data['load_errors']))

            prof_df = pd.DataFrame({
                'Profile': ['P1', 'P2', 'P3'],
                'Sheet': [1.0, None, 'Sheet|Part'],
                'Source_File': ['file1.xlsx', 'file2.xlsx|Sheet2', 'file3.xlsx|']
            })
            mock_xl.parse.side_effect = [
                pd.DataFrame({'Well': ['W1']}),
                prof_df
            ]

            class DummyExecutor:
                def __enter__(self): return self
                def __exit__(self, exc_type, exc_val, exc_tb): pass
                def submit(self, fn, *args):
                    m = MagicMock()
                    m.result.return_value = (args[0], None, None)
                    return m

            with patch('concurrent.futures.ThreadPoolExecutor', DummyExecutor):
                with patch('concurrent.futures.as_completed', return_value=[DummyExecutor().submit(None, ('file1.xlsx', 0))]):
                    data, err = load_config_file(MockFile())
                    self.assertTrue(any("Source not found in cache" in msg for msg in data['load_errors']))

    def test_unexpected_error(self):
        class FileWithBadExcel:
            def seek(self, pos): pass

        with patch('pandas.ExcelFile') as mock_excel:
            mock_xl = MagicMock()
            type(mock_xl).sheet_names = property(lambda self: int(1))
            mock_excel.return_value = mock_xl

            data, err = load_config_file(FileWithBadExcel())
            self.assertIn("Unexpected Loader Error", err)

    def test_convert_df_to_excel_pivot_errors(self):
        res_df = pd.DataFrame({
            'Step': [1, 1],
            'Well': ['W1', 'W1'],
            'Actual_Gas': [100, 200],
            'Actual_Oil': [10, 20],
            'Actual_Wat': [1, 2],
            'Actual_Liq': [11, 22]
        })
        with patch('sys.stdout', new_callable=io.StringIO) as mock_stdout:
            excel_bytes = convert_df_to_excel(res_df)
            out = mock_stdout.getvalue()
            self.assertIn("Pivot Error (Gas)", out)
            self.assertIn("Pivot Error (Oil)", out)

if __name__ == '__main__':
    unittest.main()
