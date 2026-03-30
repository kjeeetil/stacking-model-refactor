import unittest
import pandas as pd
import logic_io
import os


class TestLogicIOExpanded(unittest.TestCase):

    def setUp(self):
        self.test_file = "test_config.xlsx"
        self.source_file = "test_source.xlsx"

    def tearDown(self):
        if os.path.exists(self.test_file):
            os.remove(self.test_file)
        if os.path.exists(self.source_file):
            os.remove(self.source_file)

    def test_get_data_from_inspector(self):
        # 1. Setup Mock Data
        schedule_df = pd.DataFrame({
            'Well': ['W1', 'W2'],
            'Profile': ['P1', 'P2']
        })

        # Profile 1: Normal
        df1 = pd.DataFrame({
            'Date': pd.date_range('2022-01-01', periods=3, freq='MS'),
            'Oil': [100, 100, 100],
            'Water': [0, 0, 0],
            'Gas': [10, 10, 10]
        })

        # Profile 2: With Availability
        df2 = pd.DataFrame({
            'Date': pd.date_range('2022-01-01', periods=3, freq='MS'),
            'Oil': [200, 200, 200]
        })

        inspector_data = {'P1': df1, 'P2': df2}

        inspector_map = {
            'P1': {'Date': 'Date', 'Oil': 'Oil',
                   'Water': 'Water', 'Gas': 'Gas'},
            'P2': {'Date': 'Date', 'Oil': 'Oil', 'Availability': '0.9'}
        }

        # 2. Run Function
        well_data, report = logic_io.get_data_from_inspector(
            schedule_df, inspector_data, inspector_map)

        # 3. Add more profiles to test edge cases
        # Missing 'Well' column -> should use idx_val as string
        schedule_df_missing_well = pd.DataFrame({
            'Profile': ['P1']
        })

        # Profile not in valid profiles
        schedule_df_invalid_profile = pd.DataFrame({
            'Well': ['W3'],
            'Profile': ['P3'] # P3 not in inspector_data
        })

        # Test cache hit by repeating P1
        schedule_df_cache = pd.DataFrame({
            'Well': ['W4'],
            'Profile': ['P1']
        })

        # Test QA warnings
        df_qa = pd.DataFrame({
            'Date': pd.date_range('2022-01-01', periods=3, freq='MS'),
            'Oil': [-100, 100, 100] # Negative value triggers QA warning
        })
        inspector_data['P_QA'] = df_qa
        inspector_map['P_QA'] = {'Date': 'Date', 'Oil': 'Oil'}
        schedule_df_qa = pd.DataFrame({'Well': ['W5'], 'Profile': ['P_QA']})

        # Test empty norm_df (e.g., completely unparseable or empty raw_df)
        df_empty = pd.DataFrame()
        inspector_data['P_Empty'] = df_empty
        inspector_map['P_Empty'] = {}
        schedule_df_empty = pd.DataFrame({'Well': ['W6'], 'Profile': ['P_Empty']})

        # Test exception handling (e.g. None as raw_df)
        inspector_data['P_Err'] = None
        schedule_df_err = pd.DataFrame({'Well': ['W7'], 'Profile': ['P_Err']})

        full_schedule = pd.concat([
            schedule_df,
            schedule_df_missing_well,
            schedule_df_invalid_profile,
            schedule_df_cache,
            schedule_df_qa,
            schedule_df_empty,
            schedule_df_err
        ], ignore_index=True)

        # 4. Run Function
        well_data, report = logic_io.get_data_from_inspector(
            full_schedule, inspector_data, inspector_map)

        # 5. Assertions
        self.assertIn('W1', well_data)
        self.assertIn('W2', well_data)

        w1 = well_data['W1']
        self.assertIn('Oil_Rate', w1.columns)
        self.assertEqual(w1['Oil_Rate'].iloc[0], 100.0)

        w2 = well_data['W2']
        self.assertIn('Availability_Raw', w2.columns)
        self.assertEqual(w2['Availability_Raw'].iloc[0], '0.9')

        self.assertEqual(report['W1']['status'], 'OK')
        self.assertEqual(report['W2']['status'], 'OK')

        # Assert missing well uses index as string
        # When concat happens, missing column is filled with NaN. So it gets converted to 'nan'
        # Let's change our test to check 'nan' or we can just make a separate DF call.
        self.assertIn('nan', well_data)
        self.assertEqual(report['nan']['status'], 'OK')

        # To hit line 36 correctly ("if 'Well' in row:"), we need to pass a Series or DataFrame row that DOES NOT have a 'Well' column at all
        # pd.concat added the 'Well' column to schedule_df_missing_well with NaN values.
        schedule_df_no_well_col = pd.DataFrame({'Profile': ['P1']}, index=[99])
        well_data_no_well, report_no_well = logic_io.get_data_from_inspector(schedule_df_no_well_col, inspector_data, inspector_map)
        self.assertIn('99', well_data_no_well)

        # Assert cache hit
        self.assertIn('W4', well_data)
        self.assertEqual(report['W4']['status'], 'OK')

        # Assert missing profile
        self.assertNotIn('W3', well_data)
        self.assertEqual(report['W3']['status'], 'Missing Profile')

        # Assert QA warning
        self.assertIn('W5', well_data)
        self.assertEqual(report['W5']['status'], 'OK')
        self.assertIn('qa_warnings', report['W5'])

        # Assert empty df
        self.assertNotIn('W6', well_data)
        self.assertEqual(report['W6']['status'], 'No Data')

        # Assert error handling
        self.assertNotIn('W7', well_data)
        self.assertEqual(report['W7']['status'], 'Error')

    def test_load_config_file_success(self):
        # Create Excel File with xlsxwriter
        with pd.ExcelWriter(self.test_file, engine='xlsxwriter') as writer:
            # Wells
            pd.DataFrame({'Well': ['W1'], 'Profile': ['P1']}).to_excel(
                writer, sheet_name='Wells', index=False)

            # Network
            pd.DataFrame({'id': ['FPSO'], 'name': ['FPSO'], 'parent': [None],
                          'wells': ['W1']}).to_excel(
                              writer, sheet_name='Network', index=False)

            # Economics
            pd.DataFrame({'Parameter': ['Oil Price', 'Discount Rate'],
                          'Value': [70, 0.1]}).to_excel(
                              writer, sheet_name='Economics', index=False)

            # Facilities
            pd.DataFrame({'Item': ['Plat'], 'Month': [-12],
                          'Capex': [100]}).to_excel(
                              writer, sheet_name='Facilities', index=False)

            # Profile Config (referencing a source file)
            # Create source file first
            with pd.ExcelWriter(self.source_file,
                                engine='xlsxwriter') as src_writer:
                pd.DataFrame({'Date': ['2022-01-01'], 'Oil': [1000]}).to_excel(
                    src_writer, sheet_name='Sheet1', index=False)

            pd.DataFrame({
                'Profile': ['P1', 'P2', 'P3', 'P4'],
                'Source_File': [
                    self.source_file,
                    f"{self.source_file}|Sheet1", # Pipe separator test
                    self.source_file,
                    "nonexistent.xlsx" # Error test
                ],
                'Sheet': ['Sheet1', None, 0.0, None], # 0.0 test float to int cast
                'Date': ['Date', 'Date', 'Date', 'Date'],
                'Oil': ['Oil', 'Oil', 'Oil', 'Oil']
            }).to_excel(writer, sheet_name='Profile_Config', index=False)

        # Run Load
        # Create a mock file-like object that has a 'name' attribute if needed
        class MockFile:
            def __init__(self, path):
                self.path = path
                self.name = path
                self._f = open(path, 'rb')

            def read(self, *args):
                return self._f.read(*args)

            def seek(self, *args):
                return self._f.seek(*args)

            def close(self):
                self._f.close()

            def __getattr__(self, name):
                return getattr(self._f, name)

        mock_f = MockFile(self.test_file)
        try:
            data, error = logic_io.load_config_file(mock_f)
        finally:
            mock_f.close()

        self.assertIsNone(error)
        self.assertIsNotNone(data)

        self.assertIn('cfg_wells', data)
        self.assertEqual(len(data['cfg_wells']), 1)

        self.assertIn('network', data)
        self.assertEqual(data['network'][0]['id'], 'FPSO')

        self.assertIn('cfg_econ', data)
        self.assertEqual(data['cfg_econ']['oil_price'], 70.0)

        self.assertIn('cfg_facs', data)  # Sum of capex
        self.assertEqual(data['cfg_facs'], 100.0)

        self.assertIn('inspector_column_map', data)
        self.assertIn('P1', data['inspector_column_map'])

        self.assertIn('inspector_loaded_data', data)
        self.assertIn('P1', data['inspector_loaded_data'])
        self.assertFalse(data['inspector_loaded_data']['P1'].empty)

        # Pipe separator test
        self.assertIn('P2', data['inspector_loaded_data'])

        # Sheet 0.0 conversion test
        self.assertIn('P3', data['inspector_loaded_data'])

        # Error handling test
        # nonexistent file should trigger missing cache error (line 392)
        # However, earlier logic_io sets source_cache[key] = {'error': err}
        # and line 388 catches this, throwing a load error.
        self.assertNotIn('P4', data['inspector_loaded_data'])
        self.assertTrue(any("Source loading error" in e for e in data['load_errors']))

    def test_load_config_file_profile_processing_errors(self):
        import unittest.mock as mock

        with pd.ExcelWriter(self.test_file, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1'], 'Profile': ['P1']}).to_excel(
                writer, sheet_name='Wells', index=False)

            # P1 valid file (but normalize throws exception -> 383-386)
            # P2 thread pool load_source Exception -> 330-331
            # P3 Missing in cache -> 392-393
            with pd.ExcelWriter(self.source_file, engine='xlsxwriter') as src_writer:
                pd.DataFrame({'Date': ['2022-01-01'], 'Oil': [1000]}).to_excel(
                    src_writer, sheet_name='Sheet1', index=False)

            pd.DataFrame({
                'Profile': ['P1', 'P2', 'P3', 'P4'],
                'Source_File': [self.source_file, self.source_file, self.source_file, self.source_file],
                'Sheet': ['Sheet1', 'Sheet2', 'Sheet3', 'Sheet4'],
                'Date': ['Date', 'Date', 'Date', 'Date'],
                'Oil': ['Oil', 'Oil', 'Oil', 'Oil']
            }).to_excel(writer, sheet_name='Profile_Config', index=False)

        class MockFile:
            def __init__(self, path):
                self.path = path
                self.name = path
                self._f = open(path, 'rb')
            def read(self, *args): return self._f.read(*args)
            def seek(self, *args): return self._f.seek(*args)
            def close(self): self._f.close()
            def __getattr__(self, name): return getattr(self._f, name)

        mock_f = MockFile(self.test_file)

        # 1. Mock normalize_profile to throw exception for P1 (Lines 383-386)
        # 2. Mock load_source for P2 (Exception) (Lines 330-331)
        # 3. Alter source_cache so P3 isn't there (Lines 392-393)

        orig_normalize = logic_io.units.normalize_profile
        def mock_normalize(df, cfg):
            if cfg.get('Sheet') == 'Sheet1':
                raise Exception("normalize error")
            return orig_normalize(df, cfg)

        orig_read_excel = pd.read_excel
        def mock_read_excel(io, sheet_name, **kwargs):
            if sheet_name == 'Sheet2':
                raise Exception("read excel exception")
            elif sheet_name == 'Sheet3':
                return orig_read_excel(io, sheet_name='Sheet1', **kwargs)
            return orig_read_excel(io, sheet_name, **kwargs)

        with mock.patch('logic_io.units.normalize_profile', side_effect=mock_normalize):
            with mock.patch('pandas.read_excel', side_effect=mock_read_excel):
                # Also mock ThreadPoolExecutor so we can pop P3 from cache and let P4 fail normally
                import concurrent.futures
                orig_executor = concurrent.futures.ThreadPoolExecutor

                class MockExecutor(orig_executor):
                    def submit(self, fn, *args, **kwargs):
                        # Wrapper to manipulate results
                        def wrapped(*a, **kw):
                            res = fn(*a, **kw)
                            if res[0][1] == 'Sheet3':
                                return (res[0], None, None) # simulate Missing in Cache
                            return res
                        return super().submit(wrapped, *args, **kwargs)

                with mock.patch('concurrent.futures.ThreadPoolExecutor', MockExecutor):
                    try:
                        data, error = logic_io.load_config_file(mock_f)
                    finally:
                        mock_f.close()

        self.assertIsNone(error)
        self.assertIsNotNone(data)
        errors_str = " ".join(data['load_errors'])

        # Check normalize error (P1)
        self.assertIn("config warning: normalize error", errors_str)

        # Check thread pool exception (P2)
        self.assertIn("Source loading error for 'P2'", errors_str)
        self.assertIn("read excel exception", errors_str)

        # Check missing cache (P3)
        self.assertIn("Source not found in cache for 'P3'", errors_str)


    def test_generate_config_file(self):
        session_state = {
            'cfg_wells': pd.DataFrame({'Well': ['W1'], 'Profile': ['P1']}),
            'network': [{'id': 'FPSO', 'name': 'FPSO', 'wells': ['W1']}],
            'cfg_econ': {'oil_price': 70, 'discount': 0.1, 'fixed': 0,
                         'var_oil': 0, 'var_wat': 0, 'cutoff_years': 20,
                         'availability': 1.0},
            'cfg_facs': 100.0,
            'cfg_facs_profile': pd.DataFrame({'Item': ['Plat'],
                                              'Month': [-12],
                                              'Capex': [100]}),
            'inspector_column_map': {'P1': {'Date': 'Date', 'Oil': 'Oil'}}
        }

        excel_bytes = logic_io.generate_config_file(session_state)
        self.assertIsInstance(excel_bytes, bytes)
        self.assertGreater(len(excel_bytes), 0)

    def test_convert_df_to_excel(self):
        res_df = pd.DataFrame({
            'Step': [1, 2],
            'Well': ['W1', 'W1'],
            'Actual_Oil': [100, 100],
            'Actual_Wat': [0, 0],
            'Actual_Gas': [10, 10]
        })

        deferment_df = pd.DataFrame({
            'Step': [1],
            'Well': ['W1'],
            'Constraint': ['None']
        })

        excel_bytes = logic_io.convert_df_to_excel(res_df, deferment_df)
        self.assertIsInstance(excel_bytes, bytes)
        self.assertGreater(len(excel_bytes), 0)

    def test_get_template_config(self):
        excel_bytes = logic_io.get_template_config()
        self.assertIsInstance(excel_bytes, bytes)
        self.assertGreater(len(excel_bytes), 0)

    def test_get_well_template(self):
        excel_bytes = logic_io.get_well_template()
        self.assertIsInstance(excel_bytes, bytes)
        self.assertGreater(len(excel_bytes), 0)


if __name__ == '__main__':
    unittest.main()
