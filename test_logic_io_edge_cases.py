import unittest
import pandas as pd
import io
import os
import unittest.mock
import logic_io

class TestLogicIOEdgeCases(unittest.TestCase):

    def test_get_data_from_inspector_empty(self):
        # Line 109: empty dataframe response -> "No Data"
        schedule_df = pd.DataFrame({'Well': ['W1'], 'Profile': ['P1']})
        inspector_data = {'P1': pd.DataFrame()}
        inspector_map = {'P1': {}}
        well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)
        self.assertEqual(report['W1']['status'], 'No Data')

    def test_get_data_from_inspector_missing_lines(self):
        # Lines 56-60, 115-117
        schedule_df = pd.DataFrame({
            'Well': ['W2', 'W3', 'W5'],
            'Profile': ['P1', 'P_MISSING', 'P_ERROR']
        })

        df1 = pd.DataFrame({
            'Date': pd.date_range('2022-01-01', periods=3, freq='MS'),
            'Oil': [100, 100, 100],
            'Water': [0, 0, 0],
            'Gas': [10, 10, 10]
        })

        inspector_data = {
            'P1': df1,
            'P_ERROR': None # Causes Exception inside logic_units or here
        }

        inspector_map = {
            'P1': {'Date': 'Date', 'Oil': 'Oil'}
        }

        well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)

        # Test line 115 (Missing Profile) and 117 (Error)
        self.assertEqual(report['W3']['status'], 'Missing Profile')
        self.assertEqual(report['W5']['status'], 'Error')

        # Now test 56-60 by requesting P1 again (cached)
        schedule_df2 = pd.DataFrame({'Well': ['W_CACHE'], 'Profile': ['P1']})
        well_data2, report2 = logic_io.get_data_from_inspector(schedule_df2, inspector_data, inspector_map)
        self.assertEqual(report2['W_CACHE']['status'], 'OK')

    def test_load_config_file_openpyxl_missing(self):
        # Line 136: Openpyxl import error fallback
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)

        output.seek(0)

        with unittest.mock.patch('pandas.ExcelFile', side_effect=[Exception("calamine error"), ImportError("openpyxl missing")]):
            data, err = logic_io.load_config_file(output)
            self.assertIsNone(data)
            self.assertIn("Missing dependency", err)

    def test_load_config_file_missing_wells(self):
        # Line 149: Missing Wells sheet
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Data': [1]}).to_excel(writer, sheet_name='Not_Wells', index=False)

        output.seek(0)
        data, err = logic_io.load_config_file(output)
        self.assertIsNone(data)
        self.assertIn("Missing required sheet", err)

    def test_load_config_file_network_parsing_error(self):
        # Line 172
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({'id': ['N1']}).to_excel(writer, sheet_name='Network', index=False)

        output.seek(0)
        with unittest.mock.patch('pandas.ExcelFile') as mock_excel:
            mock_xl = unittest.mock.MagicMock()
            mock_xl.sheet_names = ['Wells', 'Network']
            def mock_parse(sheet_name, **kwargs):
                if sheet_name == 'Wells':
                    return pd.DataFrame({'Well': ['W1']})
                if sheet_name == 'Network':
                    raise Exception("parse error")
            mock_xl.parse = mock_parse
            mock_excel.return_value = mock_xl

            data, err = logic_io.load_config_file(output)
            self.assertIsNone(data)
            self.assertIn("Error parsing 'Network'", err)

    def test_load_config_file_economics_parsing_error(self):
        # Lines 205-206, 216
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({'Parameter': ['Availability (%)'], 'Value': ['invalid']}).to_excel(writer, sheet_name='Economics', index=False)

        output.seek(0)
        with unittest.mock.patch('pandas.ExcelFile') as mock_excel:
            mock_xl = unittest.mock.MagicMock()
            mock_xl.sheet_names = ['Wells', 'Economics']
            def mock_parse(sheet_name, **kwargs):
                if sheet_name == 'Wells':
                    return pd.DataFrame({'Well': ['W1']})
                if sheet_name == 'Economics':
                    raise Exception("econ error")
            mock_xl.parse = mock_parse
            mock_excel.return_value = mock_xl

            data, err = logic_io.load_config_file(output)
            self.assertIsNone(err)
            self.assertEqual(data['cfg_econ']['oil_price'], 70)

        # Test invalid availability
        output.seek(0)
        data, err = logic_io.load_config_file(output)
        self.assertIsNone(err)
        self.assertEqual(data['cfg_econ']['availability'], 1.0)

    def test_load_config_file_facilities_parse_error(self):
        # Line 240
        with unittest.mock.patch('pandas.ExcelFile') as mock_excel:
            mock_xl = unittest.mock.MagicMock()
            mock_xl.sheet_names = ['Wells', 'Facilities']
            def mock_parse(sheet_name, **kwargs):
                if sheet_name == 'Wells':
                    return pd.DataFrame({'Well': ['W1']})
                if sheet_name == 'Facilities':
                    raise Exception("fac error")
            mock_xl.parse = mock_parse
            mock_excel.return_value = mock_xl

            output = io.BytesIO()
            data, err = logic_io.load_config_file(output)
            self.assertIsNone(err)
            self.assertEqual(data['cfg_facs'], 0.0)

    def test_load_config_file_facilities_loop_exception(self):
        # Line 250-257
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({'Item': ['Facilities Capex', 'Other']}).to_excel(writer, sheet_name='Facilities', index=False)

        output.seek(0)
        data, err = logic_io.load_config_file(output)
        self.assertIsNone(err)
        self.assertEqual(data['cfg_facs'], 0.0)

    def test_load_config_file_profile_config_legacy_pipe(self):
        # Line 303: Legacy Pipe Separator
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({
                'Profile': ['P1'],
                'Source_File': ['source.xlsx|Sheet1']
            }).to_excel(writer, sheet_name='Profile_Config', index=False)

        output.seek(0)
        data, err = logic_io.load_config_file(output)
        self.assertIsNone(err)

    def test_load_config_file_profile_source_not_found(self):
        # Line 392-393
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({
                'Profile': ['P1'],
                'Source_File': ['not_in_cache_test.xlsx'],
            }).to_excel(writer, sheet_name='Profile_Config', index=False)

        output.seek(0)

        with unittest.mock.patch('concurrent.futures.ThreadPoolExecutor') as mock_executor:
            mock_executor.return_value.__enter__.return_value.submit.side_effect = lambda *args, **kwargs: unittest.mock.MagicMock()
            mock_executor.return_value.__enter__.return_value.submit.return_value.result.return_value = (('not_in_cache_test.xlsx', 0), None, None)

            with unittest.mock.patch('concurrent.futures.as_completed', return_value=[]):
                data, err = logic_io.load_config_file(output)
                self.assertIsNone(err)
                self.assertTrue(any("Source not found in cache" in e for e in data['load_errors']))

    def test_load_config_file_profile_source_not_found_in_cache_error(self):
        # Lines 383-386: Handling of load_source error in cache logic
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({
                'Profile': ['P1'],
                'Source_File': ['not_in_cache.xlsx'],
            }).to_excel(writer, sheet_name='Profile_Config', index=False)

        output.seek(0)

        # Test error caching directly
        with unittest.mock.patch('concurrent.futures.ThreadPoolExecutor') as mock_executor:
            mock_executor.return_value.__enter__.return_value.submit.side_effect = lambda *args, **kwargs: unittest.mock.MagicMock()
            # Return an error tuple to trigger 383-386
            mock_executor.return_value.__enter__.return_value.submit.return_value.result.return_value = (('not_in_cache.xlsx', 0), None, "Simulated Error")

            with unittest.mock.patch('concurrent.futures.as_completed', return_value=[mock_executor.return_value.__enter__.return_value.submit.return_value]):
                data, err = logic_io.load_config_file(output)
                self.assertIsNone(err)
                self.assertTrue(any("Source loading error" in e for e in data['load_errors']))

    def test_load_config_file_profile_config_parse_error(self):
        # Line 405: Exception in profile config parse block
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({'Profile': ['P1']}).to_excel(writer, sheet_name='Profile_Config', index=False)

        output.seek(0)
        with unittest.mock.patch('pandas.ExcelFile') as mock_excel:
            mock_xl = unittest.mock.MagicMock()
            mock_xl.sheet_names = ['Wells', 'Profile_Config']
            def mock_parse(sheet_name, **kwargs):
                if sheet_name == 'Wells':
                    return pd.DataFrame({'Well': ['W1']})
                if sheet_name == 'profile_config':
                    raise Exception("prof config error")
            mock_xl.parse = mock_parse
            mock_excel.return_value = mock_xl

            data, err = logic_io.load_config_file(output)
            self.assertIsNone(err)
            self.assertTrue(any("Profile config sheet parse error" in e for e in data['load_errors']))

    def test_convert_df_to_excel_gas_pivot_error(self):
        # Line 473
        res_df = pd.DataFrame({
            'Step': [1, 1], 'Well': ['W1', 'W1'], # duplicate to cause pivot error
            'Actual_Gas': [10, 20]
        })
        res = logic_io.convert_df_to_excel(res_df)
        self.assertIsNotNone(res)

    def test_get_data_from_inspector_missing_lines_part_2(self):
        # Lines 56-60
        df1 = pd.DataFrame({
            'Date': pd.date_range('2022-01-01', periods=3, freq='MS'),
            'Oil': [100, 100, 100],
            'Water': [0, 0, 0],
            'Gas': [10, 10, 10]
        })

        inspector_data = {
            'P1': df1
        }

        inspector_map = {
            'P1': {'Date': 'Date', 'Oil': 'Oil'}
        }

        schedule_df2 = pd.DataFrame({'Well': ['W_CACHE1', 'W_CACHE2'], 'Profile': ['P1', 'P1']})
        well_data2, report2 = logic_io.get_data_from_inspector(schedule_df2, inspector_data, inspector_map)
        self.assertEqual(report2['W_CACHE1']['status'], 'OK')
        self.assertEqual(report2['W_CACHE2']['status'], 'OK')

if __name__ == '__main__':
    unittest.main()
