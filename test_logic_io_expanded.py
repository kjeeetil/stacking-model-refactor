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

        # 3. Assertions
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

    def test_get_data_from_inspector_cache_and_edge_cases(self):
        # 1. Setup Mock Data
        schedule_df = pd.DataFrame({
            'Well': ['W1', 'W2', 'W3', 'W4', 'W5', 'W6'],
            'Profile': ['P1', 'P1', 'P_Empty', 'P_Missing', 'P_Error', 'P_QA']
        })

        # Profile 1: Normal
        df1 = pd.DataFrame({
            'Date': pd.date_range('2022-01-01', periods=3, freq='MS'),
            'Oil': [100, 100, 100],
            'Water': [0, 0, 0],
            'Gas': [10, 10, 10]
        })

        # Profile Empty (will become empty during normalization because it has no Date column etc if we configure it wrong, but empty df is usually caught before that. Wait, actually logic_units.normalize_profile on an empty df returns empty df).
        # Let's see what logic_io does. `if not norm_df.empty: ... else: report[w_name] = {'status': 'No Data', 'source': profile_name}`. So yes, if norm_df is empty.
        df_empty = pd.DataFrame()

        # Profile QA Warning
        df_qa = pd.DataFrame({
            'Date': pd.date_range('2022-01-01', periods=3, freq='MS'),
            'Oil': [-100, 100, 100],  # Negative triggers QA
            'Water': [0, 0, 0],
            'Gas': [10, 10, 10]
        })

        # Profile Error (will cause normalize_profile to fail or similar)
        # We can trigger an exception by making df_error a dict instead of DataFrame
        df_error = {"Invalid": "Data"}

        inspector_data = {'P1': df1, 'P_Empty': df_empty, 'P_Error': df_error, 'P_QA': df_qa}

        inspector_map = {
            'P1': {'Date': 'Date', 'Oil': 'Oil'},
            'P_Empty': {'Date': 'MissingCol'},  # Force it to become empty during normalization or similar
            'P_Error': {},
            'P_QA': {'Date': 'Date', 'Oil': 'Oil'}
        }

        # 2. Run Function
        well_data, report = logic_io.get_data_from_inspector(
            schedule_df, inspector_data, inspector_map)

        # 3. Assertions
        # W1 and W2 should be OK (W2 hits cache lines 56-60)
        self.assertEqual(report['W1']['status'], 'OK')
        self.assertEqual(report['W2']['status'], 'OK')

        # W3 should be No Data (line 113)
        self.assertEqual(report['W3']['status'], 'No Data')

        # W4 should be Missing Profile (line 113)
        self.assertEqual(report['W4']['status'], 'Missing Profile')

        # W5 should be Error (lines 116-117)
        self.assertEqual(report['W5']['status'], 'Error')

        # W6 should have qa_warnings
        self.assertEqual(report['W6']['status'], 'OK')
        self.assertIn('qa_warnings', report['W6'])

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
                'Profile': ['P1'],
                'Source_File': [self.source_file],
                'Sheet': ['Sheet1'],
                'Date': ['Date'],
                'Oil': ['Oil']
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

    def test_load_config_file_calamine_fallback(self):
        # Line 136: Openpyxl fallback when calamine fails
        class MockFileFallback:
            def __init__(self, path):
                self.path = path
                self.name = path
                self._f = open(path, 'rb')
                self.seek_count = 0

            def read(self, *args):
                return self._f.read(*args)

            def seek(self, *args):
                self.seek_count += 1
                return self._f.seek(*args)

            def close(self):
                self._f.close()

            def __getattr__(self, name):
                return getattr(self._f, name)

        with pd.ExcelWriter(self.test_file, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)

        mock_f = MockFileFallback(self.test_file)

        # Patch pd.ExcelFile so that it raises exception when engine='calamine'
        original_excel_file = pd.ExcelFile
        def side_effect(*args, **kwargs):
            if kwargs.get('engine') == 'calamine':
                raise ValueError("Calamine failed")
            return original_excel_file(*args, **kwargs)

        import unittest.mock
        with unittest.mock.patch('pandas.ExcelFile', side_effect=side_effect):
            try:
                data, error = logic_io.load_config_file(mock_f)
            finally:
                mock_f.close()

        self.assertIsNotNone(data)
        self.assertIn("⚠️ Optimized Excel loader", data['warnings'][0])

        self.assertIn('cfg_wells', data)
        self.assertEqual(len(data['cfg_wells']), 1)

        self.assertIn('network', data)
        self.assertEqual(data['network'][0]['id'], 'FPSO')

        self.assertIn('cfg_econ', data)
        self.assertEqual(data['cfg_econ']['oil_price'], 70.0)

        self.assertIn('cfg_facs', data)  # Sum of capex
        self.assertEqual(data['cfg_facs'], 0.0)

        # Removed asserts for inspector config because we did not include it in self.test_file above.

    def test_load_config_file_exceptions(self):
        import unittest.mock
        # 149, 172, 216 - Mock exceptions during parse
        class MockFileObj:
            def __init__(self, path):
                self._f = open(path, 'rb')
            def read(self, *args): return self._f.read(*args)
            def seek(self, *args): return self._f.seek(*args)
            def close(self): self._f.close()
            def __getattr__(self, name): return getattr(self._f, name)

        with pd.ExcelWriter(self.test_file, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({'id': ['FPSO']}).to_excel(writer, sheet_name='Network', index=False)
            pd.DataFrame({'Parameter': ['Oil Price'], 'Value': [70]}).to_excel(writer, sheet_name='Economics', index=False)

        # Test 1: Exception on Wells (line 149)
        original_excel_file = pd.ExcelFile
        def mock_parse_wells(self, sheet_name, **kwargs):
            if sheet_name.lower() == 'wells': raise ValueError("Wells parse error")
            return pd.DataFrame()

        with unittest.mock.patch('pandas.ExcelFile.parse', new=mock_parse_wells):
            f = MockFileObj(self.test_file)
            data, error = logic_io.load_config_file(f)
            f.close()
            self.assertIsNone(data)
            self.assertIn("Error reading 'Wells'", error)

        # Test 2: Exception on Network (line 172)
        def mock_parse_net(self, sheet_name, **kwargs):
            if sheet_name.lower() == 'wells': return pd.DataFrame({'Well': ['W1']})
            if sheet_name.lower() == 'network': raise ValueError("Network parse error")
            return pd.DataFrame()

        with unittest.mock.patch('pandas.ExcelFile.parse', new=mock_parse_net):
            f = MockFileObj(self.test_file)
            data, error = logic_io.load_config_file(f)
            f.close()
            self.assertIsNone(data)
            self.assertIn("Error parsing 'Network'", error)

        # Test 3: Exception on Economics and bad availability string (lines 205-206, 216)
        with pd.ExcelWriter(self.test_file, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({'Parameter': ['Availability (%)'], 'Value': ['Bad_String']}).to_excel(writer, sheet_name='Economics', index=False)

        f = MockFileObj(self.test_file)
        data, error = logic_io.load_config_file(f)
        f.close()
        self.assertIsNotNone(data)
        # It defaults to 1.0 when exception occurs during parsing availability (line 205)
        self.assertEqual(data['cfg_econ']['availability'], 1.0)

        # Now force exception on the entire Economics sheet parse (line 216)
        def mock_parse_econ(self, sheet_name, **kwargs):
            if sheet_name.lower() == 'wells': return pd.DataFrame({'Well': ['W1']})
            if sheet_name.lower() == 'economics': raise ValueError("Econ parse error")
            return pd.DataFrame()

        with unittest.mock.patch('pandas.ExcelFile.parse', new=mock_parse_econ):
            f = MockFileObj(self.test_file)
            data, error = logic_io.load_config_file(f)
            f.close()
            self.assertIsNotNone(data)
            self.assertEqual(data['cfg_econ']['oil_price'], 70) # Fallback default

    def test_load_config_file_facilities_fallback(self):
        # Lines 240, 250-258
        class MockFileObj:
            def __init__(self, path):
                self._f = open(path, 'rb')
            def read(self, *args): return self._f.read(*args)
            def seek(self, *args): return self._f.seek(*args)
            def close(self): self._f.close()
            def __getattr__(self, name): return getattr(self._f, name)

        # Case 1: Facilities with month/capex but no item column (line 240)
        with pd.ExcelWriter(self.test_file, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
            # Create facilities with month and capex headers, but no "item"
            pd.DataFrame({'Month': [-10], 'Capex': [50]}).to_excel(writer, sheet_name='Facilities', index=False)

        f = MockFileObj(self.test_file)
        data, error = logic_io.load_config_file(f)
        f.close()
        self.assertIsNotNone(data)
        self.assertEqual(data['cfg_facs_profile'].iloc[0]['Item'], "Item 0")

        # Case 2: Facilities without header_idx (lines 250-258)
        # This occurs if no month/capex headers are found in the first 10 rows
        with pd.ExcelWriter(self.test_file, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
            # Two column format: Item, Value
            pd.DataFrame({'Parameter': ['Facilities Capex', 'Facilities Capex Bad'], 'Amount': [500, 'BadValue']}).to_excel(writer, sheet_name='Facilities', index=False)

        f = MockFileObj(self.test_file)
        data, error = logic_io.load_config_file(f)
        f.close()
        self.assertIsNotNone(data)
        self.assertEqual(data['cfg_facs'], 500.0)

        # Test exception catching in 256, 258
        with pd.ExcelWriter(self.test_file, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({'Parameter': ['Facilities Capex'], 'Amount': ['Not_a_Float']}).to_excel(writer, sheet_name='Facilities', index=False)

        f = MockFileObj(self.test_file)
        data, error = logic_io.load_config_file(f)
        f.close()
        self.assertIsNotNone(data)
        self.assertEqual(data['cfg_facs'], 0.0)

        # Test 258 parse warning
        original_parse = pd.ExcelFile.parse
        def mock_parse_fac(self, sheet_name, **kwargs):
            if sheet_name.lower() == 'facilities': raise ValueError("Fac exception")
            return original_parse(self, sheet_name, **kwargs)

        with unittest.mock.patch('pandas.ExcelFile.parse', new=mock_parse_fac):
            with pd.ExcelWriter(self.test_file, engine='xlsxwriter') as writer:
                pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
                pd.DataFrame({'Parameter': ['Facilities Capex'], 'Amount': [500]}).to_excel(writer, sheet_name='Facilities', index=False)
            f = MockFileObj(self.test_file)
            data, error = logic_io.load_config_file(f)
            f.close()
            self.assertIsNotNone(data)

    def test_load_config_file_profile_config_parsing(self):
        # Lines 303, 307-310, 358-360, 383-386, 392-393, 402, 405
        class MockFileObj:
            def __init__(self, path):
                self._f = open(path, 'rb')
            def read(self, *args): return self._f.read(*args)
            def seek(self, *args): return self._f.seek(*args)
            def close(self): self._f.close()
            def __getattr__(self, name): return getattr(self._f, name)

        with pd.ExcelWriter(self.source_file, engine='xlsxwriter') as writer:
            pd.DataFrame({'Date': ['2022-01-01'], 'Oil': [1000]}).to_excel(writer, sheet_name='Sheet1', index=False)

        with pd.ExcelWriter(self.test_file, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)

            # Profile 1: Sheet as string ending in .0 (line 303), and another where Sheet is empty but Source_File has | (lines 307-310, 358-360)
            # Profile 2: Error during normalize_profile (lines 383-386)
            # Profile 3: Source not in cache (line 392-393) - file not found
            pd.DataFrame({
                'Profile': ['P1', 'P2', 'P3', 'P4'],
                'Source_File': [self.source_file, f"{self.source_file} | Sheet1", self.source_file, "MissingFile.xlsx"],
                'Sheet': ['0.0', '', 'Sheet1', ''], # 0.0 tests line 303, empty tests fallback to pipe
                'Date': ['Date', 'Date', 'MissingCol', 'Date'], # P3 MissingCol forces normalize_profile error
                'Oil': ['Oil', 'Oil', 'MissingCol', 'Oil'],
                'Date_Format': ['', '', 'Bad_Format', ''] # Force normalization error with bad format/columns
            }).to_excel(writer, sheet_name='Profile_Config', index=False)

        # Let's mock units.normalize_profile to raise an exception for P3 to guarantee lines 383-386
        import logic_units
        original_normalize = logic_units.normalize_profile
        def mock_normalize_profile(df, cfg):
            if cfg.get('Date') == 'MissingCol':
                raise ValueError("Normalization Error")
            return original_normalize(df, cfg)

        import unittest.mock
        with unittest.mock.patch('logic_units.normalize_profile', new=mock_normalize_profile):
            f = MockFileObj(self.test_file)
            data, error = logic_io.load_config_file(f)
            f.close()

            self.assertIsNotNone(data)

            # Check P3 generated a load error due to missing col (lines 383-386)
            errors = data.get('load_errors', [])
            found_config_warning = any("config warning" in e and "P3" in e for e in errors)
            self.assertTrue(found_config_warning, f"Expected config warning for P3, got: {errors}")

            # Check P4 generated a load error due to missing file
            found_cache_warning = any("Source loading error" in e and "P4" in e for e in errors)
            self.assertTrue(found_cache_warning, f"Expected source cache error for P4, got: {errors}")

        # Mock concurrent.futures to force cache missing item (lines 392-393)
        import concurrent.futures
        original_executor = concurrent.futures.ThreadPoolExecutor
        class MockFuture:
            def __init__(self, result):
                self._result = result
            def result(self):
                return self._result

        class MockExecutor:
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def submit(self, fn, *args):
                return MockFuture((args[0], None, None))

        with unittest.mock.patch('concurrent.futures.ThreadPoolExecutor', new=MockExecutor):
            # We need to mock concurrent.futures.as_completed as well since we aren't returning real futures
            original_as_completed = concurrent.futures.as_completed
            def mock_as_completed(fs):
                return fs
            with unittest.mock.patch('concurrent.futures.as_completed', new=mock_as_completed):
                f = MockFileObj(self.test_file)
                data, error = logic_io.load_config_file(f)
                f.close()
                self.assertIsNotNone(data)
                errors = data.get('load_errors', [])
                found_not_in_cache = any("Source not found in cache" in e and "P1" in e for e in errors)
                self.assertTrue(found_not_in_cache, f"Expected source not found in cache for P1, got: {errors}")

        # Force entire Profile_Config parse exception (line 402)
        import unittest.mock
        original_parse = pd.ExcelFile.parse
        def mock_parse_profile(self, sheet_name, **kwargs):
            if sheet_name.lower() == 'profile_config': raise ValueError("Profile Config Error")
            return original_parse(self, sheet_name, **kwargs)

        with unittest.mock.patch('pandas.ExcelFile.parse', new=mock_parse_profile):
            f = MockFileObj(self.test_file)
            data, error = logic_io.load_config_file(f)
            f.close()
            self.assertIsNotNone(data)
            self.assertTrue(any("Profile config sheet parse error" in e for e in data['load_errors']))

        # Force top-level Unexpected Loader Error (line 405)
        # This catch is outside `pd.ExcelFile`.
        # A good way to trigger this is to make `xl.sheet_names` throw an error
        # but mock ExcelFile to return an object that raises when sheet_names is accessed.
        class BadExcelFile:
            def __init__(self, *args, **kwargs):
                pass
            @property
            def sheet_names(self):
                raise RuntimeError("Catastrophic")

        with unittest.mock.patch('pandas.ExcelFile', new=BadExcelFile):
            f = MockFileObj(self.test_file)
            data, error = logic_io.load_config_file(f)
            f.close()
            self.assertIsNone(data)
            self.assertIn("Unexpected Loader Error", error)

    def test_convert_df_to_excel_pivot_error(self):
        # Line 473: Pivot Error (Gas) due to duplicates
        res_df = pd.DataFrame({
            'Step': [1, 1], # Duplicate Step + Well
            'Well': ['W1', 'W1'],
            'Actual_Oil': [100, 100],
            'Actual_Wat': [0, 0],
            'Actual_Gas': [10, 10]
        })

        # This should print a warning but not crash, returning bytes
        excel_bytes = logic_io.convert_df_to_excel(res_df, None)
        self.assertIsInstance(excel_bytes, bytes)
        self.assertGreater(len(excel_bytes), 0)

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
