import unittest
import pandas as pd
import io
import os
from unittest.mock import patch, Mock
import logic_io

class TestLogicIOCoverage(unittest.TestCase):
    def test_get_data_from_inspector_availability_raw_and_cache(self):
        # Covers 56-60 (Cache branch) and 109 (QA warnings) and 113-117 (Exceptions/Missing)
        schedule_df = pd.DataFrame({'Well': ['W1', 'W2', 'W3', 'W4'], 'Profile': ['P1', 'P1', 'P_Missing', 'P_Err']})

        # P1 has Availability_Raw and QA warnings
        df1 = pd.DataFrame({'Unified_Date': pd.date_range('2022-01-01', periods=2, freq='MS'), 'Unified_Oil': [100, 200], 'Unified_Water': [0, 0], 'Unified_Gas': [0, 0], 'Availability_Raw': [0.9, 0.9]})

        inspector_data = {'P1': df1, 'P_Err': pd.DataFrame()}

        def mock_normalize(df, cfg):
            if cfg.get('id') == 'P1':
                return df1.copy()
            raise Exception("Mocked Error")

        with patch('logic_units.normalize_profile', side_effect=mock_normalize):
            with patch('logic_qa.check_profile_quality') as mock_qa:
                mock_qa.return_value = {'status': 'Warning', 'issues': ['Issue 1']}

                well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, {'P1': {'id': 'P1'}, 'P_Err': {'id': 'P_Err'}})

                self.assertEqual(report['W1']['status'], 'OK')
                self.assertIn('Issue 1', report['W1'].get('qa_warnings', []))

                self.assertEqual(report['W2']['status'], 'OK')

                self.assertEqual(report['W3']['status'], 'Missing Profile')

                self.assertEqual(report['W4']['status'], 'Error')
                self.assertIn("Mocked Error", report['W4']['details'])

    def test_get_data_from_inspector_empty_df(self):
        # Covers 113 (No Data branch)
        schedule_df = pd.DataFrame({'Well': ['W1'], 'Profile': ['P1']})
        df1 = pd.DataFrame()
        inspector_data = {'P1': df1}

        well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, {'P1': {'id': 'P1'}})
        self.assertEqual(report['W1']['status'], 'No Data')

    @patch('pandas.ExcelFile')
    def test_load_config_calamine_fallback_to_openpyxl(self, mock_excel_file):
        # Covers 136
        def side_effect(*args, **kwargs):
            if kwargs.get('engine') == 'calamine':
                raise Exception("Calamine failed")
            elif kwargs.get('engine') == 'openpyxl':
                mock_xl = Mock()
                mock_xl.sheet_names = ['Wells']
                mock_xl.parse.return_value = pd.DataFrame({'Well': ['W1']})
                return mock_xl
            return Mock()

        mock_excel_file.side_effect = side_effect

        class MockFile:
            def seek(self, *args): pass

        data, err = logic_io.load_config_file(MockFile())
        self.assertIsNone(err)
        self.assertTrue(any("calamine) failed" in w for w in data['warnings']))

    @patch('pandas.ExcelFile')
    def test_load_config_parsing_errors(self, mock_excel_file):
        # Covers 149, 172
        mock_xl = Mock()
        mock_xl.sheet_names = ['Wells']
        mock_xl.parse.side_effect = Exception("Wells parse error")
        mock_excel_file.return_value = mock_xl

        class MockFile:
            def seek(self, *args): pass

        data, err = logic_io.load_config_file(MockFile())
        self.assertIsNone(data)
        self.assertIn("Error reading 'Wells': Wells parse error", err)

        mock_xl.sheet_names = ['Wells', 'Network']
        def parse_side_effect(sheet_name, **kwargs):
            if sheet_name.lower() == 'wells': return pd.DataFrame({'Well': ['W1']})
            elif sheet_name.lower() == 'network': raise Exception("Network parse error")
            return pd.DataFrame()
        mock_xl.parse.side_effect = parse_side_effect

        data, err = logic_io.load_config_file(MockFile())
        self.assertIsNone(data)
        self.assertIn("Error parsing 'Network': Network parse error", err)

    @patch('pandas.ExcelFile')
    def test_load_config_economics_and_facilities_edge_cases(self, mock_excel_file):
        # Covers 205-206, 240, 250-258, 303, 307-310
        mock_xl = Mock()
        mock_xl.sheet_names = ['Wells', 'Economics', 'Facilities', 'Profile_Config']

        fac_df_no_header = pd.DataFrame([
            ['Facilities Capex ($MM)', 150.5, 'Other'],
            ['Some other item', 0.0, 'Other']
        ])

        econ_df = pd.DataFrame({
            'Param': ['Availability (%)', 'Other'],
            'Value': ['Invalid_Float', 0]
        })

        def parse_side_effect(sheet_name, **kwargs):
            if sheet_name.lower() == 'wells': return pd.DataFrame({'Well': ['W1']})
            elif sheet_name.lower() == 'economics': return econ_df.copy()
            elif sheet_name.lower() == 'facilities':
                if 'header' in kwargs and kwargs['header'] is None:
                    return pd.DataFrame([['random', 'stuff']])
                else:
                    return fac_df_no_header.copy()
            elif sheet_name.lower() == 'profile_config':
                return pd.DataFrame({
                    'Profile': ['P1', 'P2'],
                    'Sheet': [1.0, None],
                    'Source_File': ['file.xlsx', 'file2.xlsx|Sheet2']
                })
            return pd.DataFrame()

        mock_xl.parse.side_effect = parse_side_effect
        mock_excel_file.return_value = mock_xl

        class MockFile:
            def seek(self, *args): pass

        data, err = logic_io.load_config_file(MockFile())
        self.assertIsNone(err)
        self.assertEqual(data['cfg_econ']['availability'], 1.0)
        self.assertEqual(data['cfg_facs'], 150.5)

    @patch('pandas.ExcelFile')
    def test_load_config_economics_parse_error(self, mock_excel_file):
        # Covers 216
        mock_xl = Mock()
        mock_xl.sheet_names = ['Wells', 'Economics']

        def parse_side_effect(sheet_name, **kwargs):
            if sheet_name.lower() == 'wells': return pd.DataFrame({'Well': ['W1']})
            elif sheet_name.lower() == 'economics': raise Exception("Economics parse error")
            return pd.DataFrame()

        mock_xl.parse.side_effect = parse_side_effect
        mock_excel_file.return_value = mock_xl

        class MockFile:
            def seek(self, *args): pass

        data, err = logic_io.load_config_file(MockFile())
        self.assertIsNone(err)
        self.assertEqual(data['cfg_econ']['oil_price'], 70)

    @patch('pandas.ExcelFile')
    def test_facilities_missing_item_column(self, mock_excel_file):
        # Covers 240
        mock_xl = Mock()
        mock_xl.sheet_names = ['Wells', 'Facilities']

        fac_df_header = pd.DataFrame({
            'month': [1, 2],
            'capex ($mm)': [100, 200]
        })

        def parse_side_effect(sheet_name, **kwargs):
            if sheet_name.lower() == 'wells': return pd.DataFrame({'Well': ['W1']})
            elif sheet_name.lower() == 'facilities':
                if 'header' in kwargs and kwargs['header'] is None:
                    return pd.DataFrame([['month', 'capex ($mm)']])
                elif 'header' in kwargs and kwargs['header'] != -1:
                    return fac_df_header.copy()
            return pd.DataFrame()

        mock_xl.parse.side_effect = parse_side_effect
        mock_excel_file.return_value = mock_xl

        class MockFile:
            def seek(self, *args): pass

        data, err = logic_io.load_config_file(MockFile())
        self.assertIsNone(err)
        self.assertIn('cfg_facs_profile', data)
        self.assertEqual(list(data['cfg_facs_profile']['Item']), ['Item 0', 'Item 1'])

    @patch('pandas.ExcelFile')
    def test_load_config_facilities_parse_exceptions(self, mock_excel_file):
        # Covers 256, 258
        mock_xl = Mock()
        mock_xl.sheet_names = ['Wells', 'Facilities']

        def parse_side_effect(sheet_name, **kwargs):
            if sheet_name.lower() == 'wells': return pd.DataFrame({'Well': ['W1']})
            elif sheet_name.lower() == 'facilities':
                if 'header' in kwargs and kwargs['header'] is None:
                    return pd.DataFrame()
                else:
                    return pd.DataFrame([
                        ['Facilities Capex ($MM)', 'Not_A_Number', 'Other']
                    ])
            return pd.DataFrame()

        mock_xl.parse.side_effect = parse_side_effect
        mock_excel_file.return_value = mock_xl

        class MockFile:
            def seek(self, *args): pass

        data, err = logic_io.load_config_file(MockFile())
        self.assertIsNone(err)
        self.assertEqual(data['cfg_facs'], 0.0)

        def parse_side_effect_2(sheet_name, **kwargs):
            if sheet_name.lower() == 'wells': return pd.DataFrame({'Well': ['W1']})
            elif sheet_name.lower() == 'facilities':
                raise Exception("General facility error")
            return pd.DataFrame()

        mock_xl.parse.side_effect = parse_side_effect_2
        with patch('builtins.print') as mock_print:
            data, err = logic_io.load_config_file(MockFile())
            self.assertIsNone(err)
            mock_print.assert_called_with("Facilities parse warning: General facility error")

    @patch('pandas.ExcelFile')
    def test_load_config_profile_config_normalization_error(self, mock_excel_file):
        # Covers 383-386, 392-393
        mock_xl = Mock()
        mock_xl.sheet_names = ['Wells', 'Profile_Config']

        def parse_side_effect(sheet_name, **kwargs):
            if sheet_name.lower() == 'wells': return pd.DataFrame({'Well': ['W1']})
            elif sheet_name.lower() == 'profile_config':
                return pd.DataFrame({
                    'Profile': ['P1', 'P2', 'P3'],
                    'Source_File': ['file.xlsx', 'missing_file.xlsx', 'cache_miss.xlsx'],
                    'Sheet': [1.0, 1.0, 1.0],
                })
            return pd.DataFrame()

        mock_xl.parse.side_effect = parse_side_effect
        mock_excel_file.return_value = mock_xl

        class MockFile:
            def seek(self, *args): pass

        def mock_exists(path):
            return path == 'file.xlsx'

        def mock_read_excel(path, **kwargs):
            if path == 'file.xlsx': return pd.DataFrame({'Col1': [1]})
            raise Exception("File read error")

        with patch('os.path.exists', side_effect=mock_exists):
            with patch('pandas.read_excel', side_effect=mock_read_excel):
                class FakeExecutor:
                    def __init__(self, *args, **kwargs): pass
                    def __enter__(self): return self
                    def __exit__(self, *args): pass
                    def submit(self, fn, *args, **kwargs):
                        class FakeFuture:
                            def result(self):
                                key = args[0]
                                if key[0] == 'cache_miss.xlsx':
                                    return key, None, None
                                return fn(*args, **kwargs)
                        return FakeFuture()

                with patch('concurrent.futures.ThreadPoolExecutor', FakeExecutor):
                    with patch('concurrent.futures.as_completed', lambda futures: futures):
                        with patch('logic_units.normalize_profile', side_effect=Exception("Normalize Error")):
                            data, err = logic_io.load_config_file(MockFile())
                            self.assertIsNone(err)

                            self.assertTrue(any("config warning: Normalize Error" in e for e in data['load_errors']))
                            self.assertIn('P1', data['inspector_loaded_data'])

                            self.assertTrue(any("Source not found in cache for 'P3'" in e for e in data['load_errors']))

    @patch('pandas.ExcelFile')
    def test_profile_config_parse_error(self, mock_excel_file):
        # Covers 402, 405 (indirectly)
        mock_xl = Mock()
        mock_xl.sheet_names = ['Wells', 'Profile_Config']

        def parse_side_effect(sheet_name, **kwargs):
            if sheet_name.lower() == 'wells': return pd.DataFrame({'Well': ['W1']})
            elif sheet_name.lower() == 'profile_config': raise Exception("Profile parse error")
            return pd.DataFrame()

        mock_xl.parse.side_effect = parse_side_effect
        mock_excel_file.return_value = mock_xl

        class MockFile:
            def seek(self, *args): pass

        data, err = logic_io.load_config_file(MockFile())
        self.assertIsNone(err)
        self.assertIn("Profile config sheet parse error: Profile parse error", data['load_errors'][0])

    @patch('pandas.ExcelFile')
    def test_unexpected_loader_error(self, mock_excel_file):
        # Covers 405
        class BrokenFile:
            def seek(self, *args): pass

        mock_xl = Mock()
        type(mock_xl).sheet_names = property(lambda self: (_ for _ in ()).throw(Exception("Outer Exception")))
        mock_excel_file.return_value = mock_xl

        data, err = logic_io.load_config_file(BrokenFile())
        self.assertIsNone(data)
        self.assertIsNotNone(err)
        self.assertIn("Unexpected Loader Error", err)

    def test_convert_df_to_excel_gas_pivot_error(self):
        # Covers 473
        res_df = pd.DataFrame({
            'Step': [1, 1],
            'Well': ['W1', 'W1'],
            'Actual_Oil': [100, 200],
            'Actual_Wat': [0, 0],
            'Actual_Gas': [10, 20]
        })
        excel_bytes = logic_io.convert_df_to_excel(res_df)
        self.assertIsNotNone(excel_bytes)

if __name__ == '__main__':
    unittest.main()
