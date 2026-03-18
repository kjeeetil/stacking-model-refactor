import unittest
import pandas as pd
import io
import os
import logic_io
import numpy as np

class TestLogicIOCoverage(unittest.TestCase):
    def test_get_data_from_inspector_cache_and_errors(self):
        # Setup data to test lines 56-60 (cache hit), 109 (qa warnings), 113-117 (no data / missing)
        schedule_df = pd.DataFrame({
            'Well': ['W1', 'W2', 'W3', 'W4', 'W5'],
            'Profile': ['P1', 'P1', 'P2', 'P_Empty', 'P_Missing']
        })

        # P1: Normal profile to be cached (tested by W2)
        p1_data = pd.DataFrame({
            'Date': ['2025-01-01', '2025-02-01'],
            'Oil Rate (stb/d)': [100, 100],
            'Water Rate (bbl/d)': [0, 0],
            'Gas Rate (scf/d)': [1000, 1000]
        })

        # P2: Profile that triggers QA warning (e.g., negative value)
        p2_data = pd.DataFrame({
            'Date': ['2025-01-01', '2025-02-01'],
            'Oil Rate (stb/d)': [-100, 100],
            'Water Rate (bbl/d)': [0, 0],
            'Gas Rate (scf/d)': [1000, 1000]
        })

        # P_Empty: Profile with no valid dates/data -> norm_df empty
        p_empty_data = pd.DataFrame({
            'Invalid_Col': [1, 2]
        })

        inspector_data = {
            'P1': p1_data,
            'P2': p2_data,
            'P_Empty': p_empty_data
        }

        inspector_map = {
            'P1': {'Date': 'Date', 'Oil': 'Oil Rate (stb/d)', 'Water': 'Water Rate (bbl/d)', 'Gas': 'Gas Rate (scf/d)', 'Liquid_Unit': 'stb/d', 'Gas_Unit': 'mcf/d'},
            'P2': {'Date': 'Date', 'Oil': 'Oil Rate (stb/d)', 'Water': 'Water Rate (bbl/d)', 'Gas': 'Gas Rate (scf/d)', 'Liquid_Unit': 'stb/d', 'Gas_Unit': 'mcf/d'},
            'P_Empty': {'Date': 'Missing', 'Oil': 'Missing'}
        }

        well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)

        # Check cache hit for W2
        self.assertEqual(report['W1']['status'], 'OK')
        self.assertEqual(report['W2']['status'], 'OK')

        # Check QA warning for W3 (P2 has negative value)
        self.assertEqual(report['W3']['status'], 'OK')
        self.assertIn('qa_warnings', report['W3'])

        # Check No Data for W4 (P_Empty)
        self.assertEqual(report['W4']['status'], 'No Data')

        # Check Missing Profile for W5 (P_Missing)
        self.assertEqual(report['W5']['status'], 'Missing Profile')

        # Check Exception for W6 (forcing an exception during processing)
        # We can pass a schedule_df that raises an exception when iterating or accessing
        # But iterrows() is robust. To trigger an exception inside the loop:
        # e.g., inspector_data['P3'] = None (which raises AttributeError on normalize_profile)
        schedule_err = pd.DataFrame({'Well': ['W6'], 'Profile': ['P_Err']})
        inspector_data_err = {'P_Err': None} # This will cause an exception in units.normalize_profile
        well_data_err, report_err = logic_io.get_data_from_inspector(schedule_err, inspector_data_err, {'P_Err': {}})

        self.assertEqual(report_err['W6']['status'], 'Error')

    def test_load_config_file_sheet_exceptions(self):
        # 1. Test Calamine fail, Openpyxl fallback (Line 136)
        # We can force a failure in pd.ExcelFile by mocking it to raise ValueError on the first call
        import unittest.mock as mock

        # Create a valid excel file in memory
        valid_excel = io.BytesIO()
        with pd.ExcelWriter(valid_excel, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
        valid_excel.seek(0)

        original_excel_file = pd.ExcelFile

        def side_effect_excel_file(*args, **kwargs):
            if kwargs.get('engine') == 'calamine':
                raise Exception("Forced calamine failure")
            return original_excel_file(*args, **kwargs)

        with mock.patch('pandas.ExcelFile', side_effect=side_effect_excel_file):
            valid_excel.seek(0)
            data, err = logic_io.load_config_file(valid_excel)
            self.assertIsNotNone(data)
            self.assertTrue(any("calamine" in w for w in data['warnings']))

        # 2. Network sheet missing (lines 173-176)
        no_net_excel = io.BytesIO()
        with pd.ExcelWriter(no_net_excel, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
        no_net_excel.seek(0)

        data_no_net, err = logic_io.load_config_file(no_net_excel)
        self.assertEqual(data_no_net['network'][0]['id'], 'FPSO')

        # 3. Network parsing exception (line 172)
        # We can mock xl.parse to raise an Exception when 'network' is passed
        def side_effect_parse(sheet_name, *args, **kwargs):
            if sheet_name.lower() == 'network':
                raise Exception("Forced network parse error")
            return pd.DataFrame({'Well': ['W1']})

        with mock.patch('pandas.ExcelFile') as mock_excel:
            mock_inst = mock.Mock()
            mock_inst.sheet_names = ['Wells', 'Network']
            mock_inst.parse.side_effect = side_effect_parse
            mock_excel.return_value = mock_inst

            data_net_err, err_net_err = logic_io.load_config_file("dummy.xlsx")
            self.assertIsNone(data_net_err)
            self.assertTrue("Error parsing 'Network'" in err_net_err)

        # 4. Wells parsing exception (line 149)
        def side_effect_parse_wells(sheet_name, *args, **kwargs):
            if sheet_name.lower() == 'wells':
                raise Exception("Forced wells parse error")
            return pd.DataFrame()

        with mock.patch('pandas.ExcelFile') as mock_excel:
            mock_inst = mock.Mock()
            mock_inst.sheet_names = ['Wells']
            mock_inst.parse.side_effect = side_effect_parse_wells
            mock_excel.return_value = mock_inst

            data_well_err, err_well_err = logic_io.load_config_file("dummy.xlsx")
            self.assertIsNone(data_well_err)
            self.assertTrue("Error reading 'Wells'" in err_well_err)

        # 5. Facilities missing Item column (line 240)
        # Facilities fallback logic (lines 250-258) - format without Month/Capex but with Value
        fac_excel = io.BytesIO()
        with pd.ExcelWriter(fac_excel, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)

            # Missing Item column
            pd.DataFrame({'Month': [1, 2], 'Capex': [100, 200]}).to_excel(writer, sheet_name='Facilities_NoItem', index=False)

            # Fallback (non-profile layout)
            pd.DataFrame({'Col1': ['Facilities Capex', 'Other'], 'Col2': [150.5, 20]}).to_excel(writer, sheet_name='Facilities_Fallback', header=False, index=False)

        fac_excel.seek(0)

        # We test them separately by mocking sheet_names mapping
        def side_effect_parse_fac1(sheet_name, *args, **kwargs):
            if 'wells' in sheet_name.lower(): return pd.DataFrame({'Well': ['W1']})
            if 'facilities' in sheet_name.lower():
                # Create df with 'month' and 'capex' but NO 'item'
                # But notice logic_io looks for 'month' in row to detect profile layout
                if kwargs.get('header') is None:
                     return pd.DataFrame([['Month', 'Capex'], [1, 100], [2, 200]])
                else:
                     return pd.DataFrame({'Month': [1, 2], 'Capex': [100, 200]})
            return pd.DataFrame()

        with mock.patch('pandas.ExcelFile') as mock_excel:
            mock_inst = mock.Mock()
            mock_inst.sheet_names = ['Wells', 'Facilities']
            mock_inst.parse.side_effect = side_effect_parse_fac1
            mock_excel.return_value = mock_inst

            data_fac1, _ = logic_io.load_config_file("dummy.xlsx")
            self.assertIsNotNone(data_fac1)
            self.assertEqual(data_fac1['cfg_facs_profile']['Item'].iloc[0], "Item 0")

        # Facilities Fallback
        def side_effect_parse_fac2(sheet_name, *args, **kwargs):
            if 'wells' in sheet_name.lower(): return pd.DataFrame({'Well': ['W1']})
            if 'facilities' in sheet_name.lower():
                # Does NOT match header logic
                return pd.DataFrame({'Name': ['Facilities Capex ($MM)'], 'Value': [123.4]})
            return pd.DataFrame()

        with mock.patch('pandas.ExcelFile') as mock_excel:
            mock_inst = mock.Mock()
            mock_inst.sheet_names = ['Wells', 'Facilities']
            mock_inst.parse.side_effect = side_effect_parse_fac2
            mock_excel.return_value = mock_inst

            data_fac2, _ = logic_io.load_config_file("dummy.xlsx")
            self.assertIsNotNone(data_fac2)
            self.assertEqual(data_fac2['cfg_facs'], 123.4)

        # Facilities Exception (256, 258)
        def side_effect_parse_fac3(sheet_name, *args, **kwargs):
            if 'wells' in sheet_name.lower(): return pd.DataFrame({'Well': ['W1']})
            if 'facilities' in sheet_name.lower():
                raise Exception("Forced facilities parse error")
            return pd.DataFrame()

        with mock.patch('pandas.ExcelFile') as mock_excel:
            mock_inst = mock.Mock()
            mock_inst.sheet_names = ['Wells', 'Facilities']
            mock_inst.parse.side_effect = side_effect_parse_fac3
            mock_excel.return_value = mock_inst

            data_fac3, _ = logic_io.load_config_file("dummy.xlsx")
            self.assertIsNotNone(data_fac3)
            # Facilities fallback to 0.0 because of error
            self.assertEqual(data_fac3['cfg_facs'], 0.0)

        # Value parsing exception (line 256) inside facilities fallback
        def side_effect_parse_fac4(sheet_name, *args, **kwargs):
            if 'wells' in sheet_name.lower(): return pd.DataFrame({'Well': ['W1']})
            if 'facilities' in sheet_name.lower():
                return pd.DataFrame({'Name': ['Facilities Capex ($MM)'], 'Value': ['NotANumber']})
            return pd.DataFrame()

        with mock.patch('pandas.ExcelFile') as mock_excel:
            mock_inst = mock.Mock()
            mock_inst.sheet_names = ['Wells', 'Facilities']
            mock_inst.parse.side_effect = side_effect_parse_fac4
            mock_excel.return_value = mock_inst

            data_fac4, _ = logic_io.load_config_file("dummy.xlsx")
            self.assertIsNotNone(data_fac4)
            self.assertEqual(data_fac4['cfg_facs'], 0.0) # Fails to parse value, keeps 0.0


    def test_load_config_file_econ_exceptions(self):
        import unittest.mock as mock
        # 6. Economics exceptions (lines 205-206, 216)
        def side_effect_parse_econ(sheet_name, *args, **kwargs):
            if 'wells' in sheet_name.lower(): return pd.DataFrame({'Well': ['W1']})
            if 'economics' in sheet_name.lower():
                # Invalid Availability (%) to hit lines 205-206
                return pd.DataFrame({'Param': ['Availability (%)', 'Other'], 'Value': ['NotANumber', 1]})
            return pd.DataFrame()

        with mock.patch('pandas.ExcelFile') as mock_excel:
            mock_inst = mock.Mock()
            mock_inst.sheet_names = ['Wells', 'Economics']
            mock_inst.parse.side_effect = side_effect_parse_econ
            mock_excel.return_value = mock_inst

            data_econ, _ = logic_io.load_config_file("dummy.xlsx")
            self.assertIsNotNone(data_econ)
            self.assertEqual(data_econ['cfg_econ']['availability'], 1.0) # Fallback numeric_avail

        # To hit 216, the whole parsing needs to throw an exception
        def side_effect_parse_econ2(sheet_name, *args, **kwargs):
            if 'wells' in sheet_name.lower(): return pd.DataFrame({'Well': ['W1']})
            if 'economics' in sheet_name.lower():
                raise Exception("Forced econ error")
            return pd.DataFrame()

        with mock.patch('pandas.ExcelFile') as mock_excel:
            mock_inst = mock.Mock()
            mock_inst.sheet_names = ['Wells', 'Economics']
            mock_inst.parse.side_effect = side_effect_parse_econ2
            mock_excel.return_value = mock_inst

            data_econ2, _ = logic_io.load_config_file("dummy.xlsx")
            self.assertIsNotNone(data_econ2)
            self.assertEqual(data_econ2['cfg_econ']['oil_price'], 70) # Default

    def test_load_config_file_profile_config(self):
        import unittest.mock as mock
        # Test lines 303 (Explicit sheet column integer conversion),
        # 307-310 (Pipe separator fpath|sheet),
        # 330-331 (Exception load source)
        # 358-360 (Pipe separator again in phase 2)
        # 383-393 (Cache errors appending to data['load_errors'])
        # 402, 405 (Top-level and profile map parsing exceptions)

        prof_excel = io.BytesIO()
        with pd.ExcelWriter(prof_excel, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)

            # Profile config with various source files to trigger edge cases
            pd.DataFrame({
                'Profile': ['P_IntSheet', 'P_Pipe', 'P_LoadErr', 'P_NormErr', 'P_NotFound'],
                'Source_File': ['file1.xlsx', 'file2.xlsx|Sheet1', 'file_err.xlsx', 'file_norm_err.xlsx', 'file_missing.xlsx'],
                'Sheet': ['1.0', '', '', '', ''], # 1.0 will test integer conversion (line 303, 356)
                'Date': ['Date', 'Date', 'Date', 'InvalidDate', 'Date']
            }).to_excel(writer, sheet_name='Profile_Config', index=False)

        prof_excel.seek(0)

        # We need to mock concurrent.futures loading and os.path.exists
        def side_effect_exists(path):
            if path in ['file1.xlsx', 'file2.xlsx', 'file_norm_err.xlsx']:
                return True
            if path == 'file_err.xlsx':
                return True
            return False

        def side_effect_read_excel(path, *args, **kwargs):
            if path == 'file_err.xlsx':
                raise Exception("Forced read error")
            if path == 'file_norm_err.xlsx':
                # Normalization error triggered in units.normalize_profile
                # We need to raise an exception inside normalize_profile.
                # normalize_profile doesn't raise exception for 'NotNumber', it falls back to 0
                # But if we make it None?
                pass # Handled below
            # Default normal df
            return pd.DataFrame({'Date': ['2025-01-01'], 'Oil': [100]})

        def side_effect_normalize(df, cfg, *args, **kwargs):
            if cfg.get('Date') == 'InvalidDate':
                raise Exception("Forced norm warning")
            return pd.DataFrame({'Unified_Date': ['2025-01-01']})

        with mock.patch('os.path.exists', side_effect=side_effect_exists):
            with mock.patch('pandas.read_excel', side_effect=side_effect_read_excel):
                with mock.patch('logic_units.normalize_profile', side_effect=side_effect_normalize):
                    data, err = logic_io.load_config_file(prof_excel)
                    self.assertIsNotNone(data)
                    self.assertTrue(len(data['load_errors']) > 0)
                    err_str = " ".join(data['load_errors'])

                    # Check that missing file caused error (392)
                    self.assertTrue("Source not found in cache for 'P_NotFound'" in err_str or "Source loading error" in err_str)
                    # Check load error cached (389)
                    self.assertTrue("Forced read error" in err_str)
                    # Check profile norm err (383-386)
                    self.assertTrue("config warning" in err_str.lower() or "norm warning" in err_str.lower() or len([e for e in data['load_errors'] if "warning" in e.lower()]) > 0)

        # Trigger line 402: Exception parsing 'profile_config' sheet entirely
        def side_effect_parse_prof(sheet_name, *args, **kwargs):
            if 'wells' in sheet_name.lower(): return pd.DataFrame({'Well': ['W1']})
            if 'profile_config' in sheet_name.lower():
                raise Exception("Forced profile parse error")
            return pd.DataFrame()

        with mock.patch('pandas.ExcelFile') as mock_excel:
            mock_inst = mock.Mock()
            mock_inst.sheet_names = ['Wells', 'Profile_Config']
            mock_inst.parse.side_effect = side_effect_parse_prof
            mock_excel.return_value = mock_inst

            data_prof_err, _ = logic_io.load_config_file("dummy.xlsx")
            self.assertIsNotNone(data_prof_err)
            self.assertTrue(any("Profile config sheet parse error" in e for e in data_prof_err['load_errors']))

        # Check source missing error line 392 (where cache value is missing but source wasn't loaded)
        # We can simulate this by making a fake profile point to a file that fails concurrent loading.
        # Wait, the assert above on line 326: 'P_NotFound' is missing file. It adds "Source not found in cache for 'P_NotFound'" or "Source loading error".
        # Why didn't it hit 392-393? Because os.path.exists returned False, so load_source returns (key, None, "File not found...").
        # This stores {'error': "File not found"} in cache, which hits 388-390.
        # To hit 392-393, the item must not be in the cache at all.

        prof_excel_missing_cache = io.BytesIO()
        with pd.ExcelWriter(prof_excel_missing_cache, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({
                'Profile': ['P_NotCached'],
                'Source_File': ['file_not_cached.xlsx'],
            }).to_excel(writer, sheet_name='Profile_Config', index=False)
        prof_excel_missing_cache.seek(0)

        def side_effect_exists_2(path): return True
        def side_effect_read_excel_2(path, *args, **kwargs): return pd.DataFrame()

        # We patch ThreadPoolExecutor to do nothing so the cache remains empty!
        # Instead of patching ThreadPoolExecutor which can cause hanging, we can mock pd.read_excel and ThreadPoolExecutor.submit behavior indirectly or just use a mock executor that returns a fake future that returns None.

        class FakeFuture:
            def result(self): return ('file_not_cached.xlsx', 0), None, None

        class FakeExecutor:
            def __enter__(self): return self
            def __exit__(self, exc_type, exc_val, exc_tb): pass
            def submit(self, fn, key): return FakeFuture()

        with mock.patch('concurrent.futures.ThreadPoolExecutor', return_value=FakeExecutor()):
            with mock.patch('concurrent.futures.as_completed', lambda futures: futures):
                data_miss, err_miss = logic_io.load_config_file(prof_excel_missing_cache)
                self.assertIsNotNone(data_miss)
                self.assertTrue(any("Source not found in cache" in e for e in data_miss['load_errors']))

        # Trigger line 405: Generic Exception at top level of load_config_file
        # By passing an object that fails on hasattr('seek'), we might not trigger top level because line 124 does `hasattr(uploaded_file, 'seek')` inside a try block, but then falls back.
        # Actually, best way to trigger line 405 `except Exception as e: return None, f"Unexpected Loader Error: {str(e)}"` is to throw an exception that bypasses the inner try/except blocks.
        # Line 123 is `try:` then lines 124-138 are the `xl` initialization which have their own try-excepts.
        # If we mock `sheet_names` to throw an exception on property access, it will hit line 405.

        class BadExcelFile:
            @property
            def sheet_names(self):
                raise Exception("Fatal unexpected error")

        with mock.patch('pandas.ExcelFile', return_value=BadExcelFile()):
            data_fatal, err_fatal = logic_io.load_config_file("dummy.xlsx")
            self.assertIsNone(data_fatal)
            self.assertTrue("Unexpected Loader Error" in err_fatal)


    def test_convert_df_to_excel_pivot_errors(self):
        # We need to trigger the Exception on line 473 (Pivot Error Gas)
        # `convert_df_to_excel` pivots by Step and Well.
        # If we provide duplicated combinations, pandas pivot throws ValueError
        df_dup = pd.DataFrame({
            'Step': [1, 1],
            'Well': ['W1', 'W1'],
            'Actual_Oil': [100, 200],
            'Actual_Gas': [10, 20],
            'Actual_Wat': [0, 0]
        })
        res = logic_io.convert_df_to_excel(df_dup)
        self.assertIsNotNone(res)

    def test_get_data_from_inspector_no_well_col(self):
        # Trigger line 36: missing 'Well' column in schedule_df
        schedule_df = pd.DataFrame({
            'Profile': ['P1']
        }, index=['Custom_Index_1'])

        inspector_data = {'P1': pd.DataFrame()}
        well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, {})
        self.assertIn('Custom_Index_1', report)

if __name__ == '__main__':
    unittest.main()
