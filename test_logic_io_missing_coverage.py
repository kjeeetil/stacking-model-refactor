import unittest
import pandas as pd
import io
import os
from unittest.mock import patch, MagicMock
import logic_io

class TestLogicIOMissingCoverage(unittest.TestCase):
    def test_get_data_from_inspector_cache_hit(self):
        # 56-60
        # Create a processed_cache in logic_io temporarily? No, get_data_from_inspector creates it fresh.
        # So how can we hit the cache? The cache is per-profile within the same function call.
        # If we have two wells pointing to the same profile, the second one will hit the cache.
        schedule_df = pd.DataFrame({'Well': ['W1', 'W2'], 'Profile': ['P1', 'P1']})

        df1 = pd.DataFrame({
            'Date': pd.date_range('2022-01-01', periods=3, freq='MS'),
            'Oil': [100, 100, 100],
            'Water': [0, 0, 0],
            'Gas': [10, 10, 10]
        })

        inspector_data = {'P1': df1}
        inspector_map = {'P1': {'Date': 'Date', 'Oil': 'Oil', 'Water': 'Water', 'Gas': 'Gas'}}

        well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)

        self.assertIn('W1', well_data)
        self.assertIn('W2', well_data)
        self.assertEqual(report['W1']['status'], 'OK')
        self.assertEqual(report['W2']['status'], 'OK')

    def test_get_data_from_inspector_qa_warnings(self):
        # 109
        # To trigger QA warnings, we need to mock logic_qa.check_profile_quality to return warnings
        schedule_df = pd.DataFrame({'Well': ['W1'], 'Profile': ['P1']})
        df1 = pd.DataFrame({
            'Date': pd.date_range('2022-01-01', periods=3, freq='MS'),
            'Oil': [100, -100, 100], # negative oil should trigger warning
            'Water': [0, 0, 0],
            'Gas': [10, 10, 10]
        })
        inspector_data = {'P1': df1}
        inspector_map = {'P1': {'Date': 'Date', 'Oil': 'Oil', 'Water': 'Water', 'Gas': 'Gas'}}

        with patch('logic_qa.check_profile_quality') as mock_qa:
            mock_qa.return_value = {'status': 'Warning', 'issues': ['Negative value']}
            well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)

            self.assertEqual(report['W1']['status'], 'OK')
            self.assertIn('qa_warnings', report['W1'])

    def test_get_data_from_inspector_no_data_and_missing_profile(self):
        # 113-117
        schedule_df = pd.DataFrame({'Well': ['W1', 'W2'], 'Profile': ['P1', 'P_MISSING']})
        df1 = pd.DataFrame() # empty df triggers "No Data"
        inspector_data = {'P1': df1}
        inspector_map = {'P1': {}}

        well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)
        self.assertEqual(report['W1']['status'], 'No Data')
        self.assertEqual(report['W2']['status'], 'Missing Profile')

    def test_get_data_from_inspector_exception(self):
        # 118-119 (already covered in part but let's be sure)
        schedule_df = pd.DataFrame({'Well': ['W1'], 'Profile': ['P1']})
        inspector_data = {'P1': MagicMock()}
        # Make the mock raise an exception
        inspector_data['P1'].copy.side_effect = Exception("Test Error")
        inspector_map = {'P1': {}}

        with patch('logic_units.normalize_profile', side_effect=Exception("Test Error")):
            well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)
            self.assertEqual(report['W1']['status'], 'Error')

    def test_load_config_file_openpyxl_fallback_success(self):
        # 136
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
        output.seek(0)

        with patch('pandas.ExcelFile') as mock_excel_file:
            # First call (calamine) raises exception, second call (openpyxl) succeeds
            # We need to simulate the ExcelFile object it returns
            mock_excel_file_instance = MagicMock()
            mock_excel_file_instance.sheet_names = ['Wells']
            mock_excel_file_instance.parse.return_value = pd.DataFrame({'Well': ['W1']})

            mock_excel_file.side_effect = [Exception("Calamine failed"), mock_excel_file_instance]

            data, err = logic_io.load_config_file(output)

            self.assertIsNone(err)
            self.assertIn("⚠️ Optimized Excel loader (calamine) failed", data['warnings'][0])

    def test_load_config_file_wells_exception(self):
        # 149
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
        output.seek(0)

        with patch('pandas.ExcelFile') as mock_excel_file:
            mock_excel_file_instance = MagicMock()
            mock_excel_file_instance.sheet_names = ['Wells']
            # Make parse raise exception for 'Wells' sheet
            mock_excel_file_instance.parse.side_effect = Exception("Parse Error")
            mock_excel_file.return_value = mock_excel_file_instance

            data, err = logic_io.load_config_file(output)

            self.assertIsNone(data)
            self.assertIn("Error reading 'Wells': Parse Error", err)

    def test_load_config_file_network_exception(self):
        # 172
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({'id': ['N1']}).to_excel(writer, sheet_name='Network', index=False)
        output.seek(0)

        with patch('pandas.ExcelFile') as mock_excel_file:
            mock_excel_file_instance = MagicMock()
            mock_excel_file_instance.sheet_names = ['Wells', 'Network']

            def parse_mock(sheet_name, **kwargs):
                if sheet_name == 'Wells':
                    return pd.DataFrame({'Well': ['W1']})
                elif sheet_name == 'Network':
                    raise Exception("Network Parse Error")
                return pd.DataFrame()

            mock_excel_file_instance.parse.side_effect = parse_mock
            mock_excel_file.return_value = mock_excel_file_instance

            data, err = logic_io.load_config_file(output)

            self.assertIsNone(data)
            self.assertIn("Error parsing 'Network': Network Parse Error", err)

    def test_load_config_file_economics_avail_fallback(self):
        # 205-206
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
            # Create economics with an unparseable Availability
            pd.DataFrame({
                'Parameter': ['Oil Price', 'Availability (%)'],
                'Value': [70, 'Invalid']
            }).to_excel(writer, sheet_name='Economics', index=False)
        output.seek(0)

        data, err = logic_io.load_config_file(output)
        self.assertIsNone(err)
        self.assertEqual(data['cfg_econ']['availability'], 1.0)
        self.assertEqual(data['cfg_econ']['availability_raw'], 'Invalid')

    def test_load_config_file_economics_exception(self):
        # 216
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({'Parameter': ['Oil Price'], 'Value': [70]}).to_excel(writer, sheet_name='Economics', index=False)
        output.seek(0)

        with patch('pandas.ExcelFile') as mock_excel_file:
            mock_excel_file_instance = MagicMock()
            mock_excel_file_instance.sheet_names = ['Wells', 'Economics']

            def parse_mock(sheet_name, **kwargs):
                if sheet_name == 'Wells':
                    return pd.DataFrame({'Well': ['W1']})
                elif sheet_name == 'Economics':
                    raise Exception("Economics Parse Error")
                return pd.DataFrame()

            mock_excel_file_instance.parse.side_effect = parse_mock
            mock_excel_file.return_value = mock_excel_file_instance

            data, err = logic_io.load_config_file(output)

            self.assertIsNone(err)
            self.assertEqual(data['cfg_econ']['oil_price'], 70) # Fallback to default

    def test_load_config_file_facilities_capex_sum(self):
        # 240
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
            # Header starts at row 2
            pd.DataFrame([
                ['Title row'],
                ['Month', 'Capex'],
                [-12, '100.5'],
                [-6, '50']
            ]).to_excel(writer, sheet_name='Facilities', header=False, index=False)
        output.seek(0)

        data, err = logic_io.load_config_file(output)
        self.assertIsNone(err)
        self.assertEqual(data['cfg_facs'], 150.5)

    def test_load_config_file_facilities_parse_warning(self):
        # 250-258
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({'Item': ['Facilities Capex'], 'Value': [100.0]}).to_excel(writer, sheet_name='Facilities', index=False)
        output.seek(0)

        data, err = logic_io.load_config_file(output)
        self.assertIsNone(err)
        self.assertEqual(data['cfg_facs'], 100.0)

    def test_load_config_file_facilities_exception(self):
        # 256, 258
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
            # Facilities with missing value column to trigger try/except at 256
            pd.DataFrame({'Item': ['Facilities Capex']}).to_excel(writer, sheet_name='Facilities', index=False)
        output.seek(0)

        data, err = logic_io.load_config_file(output)
        self.assertIsNone(err)
        self.assertEqual(data['cfg_facs'], 0.0)

    def test_load_config_file_profile_config_legacy_sheet(self):
        # 303, 307-310 (First pass)
        # 358-360 (Second pass)
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({
                'Profile': ['P1', 'P2'],
                'Source_File': ['file1.xlsx|Sheet1', 'file2.xlsx'],
                'Sheet': [None, 2.0] # It might be parsed as 2.0 by pandas excel reader
            }).to_excel(writer, sheet_name='Profile_Config', index=False)
        output.seek(0)

        # We need to mock os.path.exists to return True so it doesn't fail "File not found"
        # and mock pd.read_excel to return a dummy dataframe
        with patch('os.path.exists', return_value=True):
            with patch('pandas.read_excel', return_value=pd.DataFrame({'Date': ['2020-01-01'], 'Oil': [100]})):
                data, err = logic_io.load_config_file(output)
                self.assertIsNone(err)
                # Check the parsed configs
                self.assertIn('inspector_column_map', data)
                self.assertIn('P1', data['inspector_column_map'])
                # Depending on how the dict stores it, the sheet might just be what was parsed
                # Let's not assert on the exact value of Sheet since it's an implementation detail

    def test_load_config_file_profile_config_normalization_error(self):
        # 383-386
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({
                'Profile': ['P1'],
                'Source_File': ['file1.xlsx'],
                'Date': ['Date']
            }).to_excel(writer, sheet_name='Profile_Config', index=False)
        output.seek(0)

        with patch('os.path.exists', return_value=True):
            with patch('pandas.read_excel', return_value=pd.DataFrame({'Date': ['2020-01-01'], 'Oil': [100]})):
                with patch('logic_units.normalize_profile', side_effect=Exception("Normalization error")):
                    data, err = logic_io.load_config_file(output)
                    self.assertIsNone(err)
                    self.assertTrue(any("Profile 'P1' config warning" in e for e in data['load_errors']))
                    self.assertIn('P1', data['inspector_loaded_data'])

    def test_load_config_file_profile_config_source_not_found_cache(self):
        # 392-393
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({
                'Profile': ['P1'],
                'Source_File': ['file1.xlsx']
            }).to_excel(writer, sheet_name='Profile_Config', index=False)
        output.seek(0)

        # Make load_source fail silently by doing something tricky, or just mock the source_cache logic
        # Easier to mock ThreadPoolExecutor to return nothing
        class MockFuture:
            def result(self): return ('file1.xlsx', 0), None, "Source not found"

        with patch('concurrent.futures.ThreadPoolExecutor') as mock_executor:
            mock_executor_instance = mock_executor.return_value.__enter__.return_value
            # return an empty list of futures so cache is empty
            mock_executor_instance.submit.side_effect = lambda *args, **kwargs: MagicMock()
            with patch('concurrent.futures.as_completed', return_value=[MockFuture()]):
                data, err = logic_io.load_config_file(output)
                self.assertIsNone(err)
                self.assertTrue(any("Source loading error for 'P1': Source not found" in e for e in data['load_errors']))

    def test_load_config_file_profile_config_exception(self):
        # 402, 405
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({'Profile': ['P1']}).to_excel(writer, sheet_name='Profile_Config', index=False)
        output.seek(0)

        with patch('pandas.ExcelFile') as mock_excel_file:
            mock_excel_file_instance = MagicMock()
            mock_excel_file_instance.sheet_names = ['Wells', 'Profile_Config']

            def parse_mock(sheet_name, **kwargs):
                if sheet_name == 'Wells':
                    return pd.DataFrame({'Well': ['W1']})
                elif sheet_name == 'Profile_Config':
                    raise Exception("Profile Config Parse Error")
                return pd.DataFrame()

            mock_excel_file_instance.parse.side_effect = parse_mock
            mock_excel_file.return_value = mock_excel_file_instance

            data, err = logic_io.load_config_file(output)
            self.assertIsNone(err)
            self.assertTrue(any("Profile config sheet parse error" in e for e in data['load_errors']))

    def test_convert_df_to_excel_gas_pivot_error(self):
        # 473
        res_df = pd.DataFrame({
            'Step': [1, 1], # duplicate step for same well causes pivot to fail
            'Well': ['W1', 'W1'],
            'Actual_Oil': [100, 100],
            'Actual_Wat': [0, 0],
            'Actual_Gas': [10, 10]
        })

        excel_bytes = logic_io.convert_df_to_excel(res_df)
        self.assertIsInstance(excel_bytes, bytes)

    def test_load_config_file_facilities_capex_sum_except(self):
        # 256
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({'Item': ['Facilities Capex'], 'Value': ['NotAFloat']}).to_excel(writer, sheet_name='Facilities', index=False)
        output.seek(0)

        data, err = logic_io.load_config_file(output)
        self.assertIsNone(err)
        self.assertEqual(data['cfg_facs'], 0.0)

    def test_load_config_file_unexpected_loader_error_2(self):
        # 405
        # The only way to trigger the outer try-except in load_config_file without triggering the inside
        # catch blocks is to cause an exception on `data = {}` or `data['warnings'] = []` etc, which is impossible,
        # OR cause the outer `except Exception as e:` to catch an error that is NOT inside the `pd.ExcelFile` try block.
        # But wait, `try:` block starts at line 125, and encompasses almost the whole function until line 403.
        # If `pd.ExcelFile` fails, it goes to `except Exception:` on line 132, then `except Exception as e2` on line 138,
        # and RETURNS immediately: `except Exception as e2: return None, f"File format error: {str(e2)}"`
        # Therefore, if BOTH calamine and openpyxl fail, it returns from line 138, NOT line 405.
        # How to hit line 405? An exception needs to happen AFTER line 138, inside the parsing blocks.
        # However, ALL the parsing blocks (1. Wells, 2. Network, 3. Economics, 4. Facilities, 5. Profile Mappings)
        # have their own inner `try...except` blocks that handle the exception internally.
        # The ONLY lines not protected by an inner try...except are:
        # line 140: `sheet_map = {s.lower().strip(): s for s in xl.sheet_names}`

        with patch('pandas.ExcelFile') as mock_excel_file:
            # Succeed loading
            mock_excel_file_instance = MagicMock()
            # Raise exception when accessing sheet_names
            type(mock_excel_file_instance).sheet_names = property(lambda self: (_ for _ in ()).throw(Exception("Outer Exception")))
            mock_excel_file.return_value = mock_excel_file_instance

            output = io.BytesIO()
            with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
                pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
            output.seek(0)

            data, err = logic_io.load_config_file(output)
            self.assertIsNone(data)
            self.assertIn("Unexpected Loader Error: Outer Exception", err)


    def test_load_config_file_facilities_exception_final(self):
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({'Item': ['Facilities Capex'], 'Value': [100.0]}).to_excel(writer, sheet_name='Facilities', index=False)
        output.seek(0)

        # Test line 258:
        class CustomExcelFile:
            def __init__(self, *args, **kwargs):
                self.sheet_names = ['Wells', 'Facilities']
            def parse(self, sheet_name, *args, **kwargs):
                if sheet_name == 'Wells':
                    return pd.DataFrame({'Well': ['W1']})
                if sheet_name == 'Facilities':
                    raise ValueError("Facilities Error!")
                return pd.DataFrame()

        with patch('pandas.ExcelFile', CustomExcelFile):
            with patch('builtins.print'):
                data, err = logic_io.load_config_file(output)
            self.assertIsNone(err)
            self.assertEqual(data['cfg_facs'], 0.0)

    def test_load_config_file_profile_source_not_found_final(self):
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({
                'Profile': ['P1'],
                'Source_File': ['file1.xlsx']
            }).to_excel(writer, sheet_name='Profile_Config', index=False)
        output.seek(0)

        with patch('os.path.exists', return_value=True):
            mock_df = MagicMock()
            # This makes df.columns.astype(str).str.strip() succeed
            mock_df.columns.astype.return_value.str.strip.return_value = ['Date']
            # Make sure isinstance(mock_df, pd.DataFrame) is False (which it is for a MagicMock)
            with patch('pandas.read_excel', return_value=mock_df):
                data, err = logic_io.load_config_file(output)
                self.assertIsNone(err)
                self.assertTrue(any("Source not found in cache for 'P1'" in e for e in data['load_errors']))

if __name__ == '__main__':
    unittest.main()
