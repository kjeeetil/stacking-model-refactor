import unittest
import pandas as pd
import io
import logic_io
import unittest.mock


class TestLogicIOMissing(unittest.TestCase):
    def test_calamine_fallback(self):
        # 136: Fallback to openpyxl
        original_ExcelFile = pd.ExcelFile

        def mock_ExcelFile(*args, **kwargs):
            if kwargs.get('engine') == 'calamine':
                raise Exception("Calamine failed")
            return original_ExcelFile(*args, **kwargs)

        with unittest.mock.patch('pandas.ExcelFile', side_effect=mock_ExcelFile):
            output = io.BytesIO()
            with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
                pd.DataFrame({'Well': ['W1']}).to_excel(
                    writer, sheet_name='Wells', index=False)
            output.seek(0)
            data, err = logic_io.load_config_file(output)
            self.assertIsNotNone(data)
            self.assertTrue(any("calamine" in w for w in data['warnings']))

    def test_wells_parse_error(self):
        # 149
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(
                writer, sheet_name='Wells', index=False)
        output.seek(0)

        with unittest.mock.patch('pandas.ExcelFile.parse', side_effect=Exception("Wells parse error")):
            data, err = logic_io.load_config_file(output)
            self.assertIsNone(data)
            self.assertIn("Error reading 'Wells'", err)

    def test_network_parse_error(self):
        # 172
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(
                writer, sheet_name='Wells', index=False)
            pd.DataFrame({'id': ['N1']}).to_excel(
                writer, sheet_name='Network', index=False)
        output.seek(0)

        original_parse = pd.ExcelFile.parse

        def mock_parse(self, sheet_name, **kwargs):
            if sheet_name == 'Network':
                raise Exception("Network parse error")
            return original_parse(self, sheet_name, **kwargs)

        with unittest.mock.patch('pandas.ExcelFile.parse', mock_parse):
            data, err = logic_io.load_config_file(output)
            self.assertIsNone(data)
            self.assertIn("Error parsing 'Network'", err)

    def test_economics_errors(self):
        # 205-206, 216
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(
                writer, sheet_name='Wells', index=False)
            pd.DataFrame({
                'Parameter': ['Availability (%)', 'Oil Price'],
                'Value': ['invalid_string', 70]
            }).to_excel(writer, sheet_name='Economics', index=False)
        output.seek(0)
        data, err = logic_io.load_config_file(output)
        self.assertIsNotNone(data)
        self.assertEqual(data['cfg_econ']['availability'],
                         1.0)  # Fallback to 1.0

        # Now test 216 by raising exception during parse
        output.seek(0)
        original_parse = pd.ExcelFile.parse

        def mock_parse(self, sheet_name, **kwargs):
            if sheet_name == 'Economics':
                raise Exception("Econ parse error")
            return original_parse(self, sheet_name, **kwargs)

        with unittest.mock.patch('pandas.ExcelFile.parse', mock_parse):
            data, err = logic_io.load_config_file(output)
            # It handles it silently and uses default
            self.assertIsNotNone(data)

    def test_facilities_errors(self):
        # 240 (header but no item col), 250-258 (no header)
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(
                writer, sheet_name='Wells', index=False)
            # Sheet 1: Header but no item
            pd.DataFrame({
                'Month': [-12],
                'Capex': [100]
            }).to_excel(writer, sheet_name='Fac1', index=False)
            # Sheet 2: No header
            pd.DataFrame({
                'Col1': ['Facilities Capex'],
                'Col2': [250.0]
            }).to_excel(writer, sheet_name='Fac2', index=False)

        # We need to test them by mocking sheet names or creating multiple files
        output1 = io.BytesIO()
        with pd.ExcelWriter(output1, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(
                writer, sheet_name='Wells', index=False)
            pd.DataFrame({
                'Month': [-12],
                'Capex': [100]
            }).to_excel(writer, sheet_name='Facilities', index=False)
        output1.seek(0)
        data1, err1 = logic_io.load_config_file(output1)
        self.assertIsNotNone(data1)
        self.assertIn("Item 0", data1['cfg_facs_profile']['Item'].values)

        output2 = io.BytesIO()
        with pd.ExcelWriter(output2, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(
                writer, sheet_name='Wells', index=False)
            pd.DataFrame({
                'Col1': ['Facilities Capex'],
                'Col2': [250.0]
            }).to_excel(writer, sheet_name='Facilities', index=False)
        output2.seek(0)
        data2, err2 = logic_io.load_config_file(output2)
        self.assertIsNotNone(data2)
        self.assertEqual(data2['cfg_facs'], 250.0)

    def test_profile_config_parsing(self):
        # 303, 307-310, 358-360, 383-386, 392-393, 402

        # Create a mock source file
        source_df = pd.DataFrame({'Date': ['2022-01-01'], 'Oil': [100]})

        class FakeExecutor:
            def __enter__(self): return self
            def __exit__(self, *args): pass

            def submit(self, fn, *args):
                class Future:
                    def result(self): return fn(*args)
                return Future()

        def mock_as_completed(fs):
            return fs

        with unittest.mock.patch('concurrent.futures.ThreadPoolExecutor', FakeExecutor), \
                unittest.mock.patch('concurrent.futures.as_completed', mock_as_completed), \
                unittest.mock.patch('pandas.read_excel', return_value=source_df), \
                unittest.mock.patch('os.path.exists', return_value=True):

            # Test 303, 307-310 (float sheet, pipe separator)
            output = io.BytesIO()
            with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
                pd.DataFrame({'Well': ['W1']}).to_excel(
                    writer, sheet_name='Wells', index=False)
                pd.DataFrame({
                    'Profile': ['P1', 'P2'],
                    'Source_File': ['file.xlsx', 'file2.xlsx|Sheet2'],
                    'Sheet': ['1.0', '']
                }).to_excel(writer, sheet_name='Profile_Config', index=False)
            output.seek(0)
            data, err = logic_io.load_config_file(output)
            self.assertIsNotNone(data)
            self.assertIn('P1', data['inspector_loaded_data'])
            self.assertIn('P2', data['inspector_loaded_data'])

            # Test 383-386 (normalize fails but saves to loaded_data)
            with unittest.mock.patch('logic_io.units.normalize_profile', side_effect=Exception("Normalize failed")):
                output.seek(0)
                data, err = logic_io.load_config_file(output)
                self.assertTrue(
                    any("config warning" in e for e in data['load_errors']))
                # Still stored
                self.assertIn('P1', data['inspector_loaded_data'])

        # Real way to test 392-393: make ThreadPoolExecutor.submit return nothing or not populate cache
        class EmptyCacheExecutor:
            def __enter__(self): return self
            def __exit__(self, *args): pass

            def submit(self, fn, *args):
                # Don't call fn, just return a dummy error
                class Future:
                    # This populates error!
                    def result(self): return (args[0], None, "Mock Error")
                return Future()

        def mock_as_completed_empty(fs): return fs

        with unittest.mock.patch('concurrent.futures.ThreadPoolExecutor', EmptyCacheExecutor), \
                unittest.mock.patch('concurrent.futures.as_completed', mock_as_completed_empty):
            output.seek(0)
            data, err = logic_io.load_config_file(output)
            self.assertTrue(
                any("Source loading error for 'P1'" in e for e in data['load_errors']))

        # Wait, if we return `key, None, None`, it won't be in cache!
        class MissingCacheExecutor:
            def __enter__(self): return self
            def __exit__(self, *args): pass

            def submit(self, fn, *args):
                class Future:
                    def result(self): return (args[0], None, None)
                return Future()

        with unittest.mock.patch('concurrent.futures.ThreadPoolExecutor', MissingCacheExecutor), \
                unittest.mock.patch('concurrent.futures.as_completed', mock_as_completed_empty):
            output.seek(0)
            data, err = logic_io.load_config_file(output)
            self.assertTrue(
                any("Source not found in cache for 'P1'" in e for e in data['load_errors']))

        # Test 402: Profile config sheet parse error
        original_parse = pd.ExcelFile.parse

        def mock_parse_prof(self, sheet_name, **kwargs):
            if sheet_name.lower() == 'profile_config':  # <---- Use lowercase just in case
                raise Exception("Prof config error")
            return original_parse(self, sheet_name, **kwargs)

        with unittest.mock.patch('pandas.ExcelFile.parse', mock_parse_prof):
            # create file with 'profile_config' sheet name explicitly since that's what's in sheet_map
            output3 = io.BytesIO()
            with pd.ExcelWriter(output3, engine='xlsxwriter') as writer:
                pd.DataFrame({'Well': ['W1']}).to_excel(
                    writer, sheet_name='Wells', index=False)
                pd.DataFrame({'Profile': ['P1']}).to_excel(
                    writer, sheet_name='profile_config', index=False)
            output3.seek(0)
            data, err = logic_io.load_config_file(output3)
            self.assertTrue(
                any("Profile config sheet parse error" in e for e in data['load_errors']))

    def test_unexpected_loader_error(self):
        # 405
        # Mock pd.ExcelFile to succeed but then fail on sheet_names
        original_ExcelFile = pd.ExcelFile

        class MockExcelFile:
            def __init__(self, *args, **kwargs): pass

            @property
            def sheet_names(self):
                raise Exception("Unexpected sheet error")

        with unittest.mock.patch('pandas.ExcelFile', MockExcelFile):
            output = io.BytesIO()
            with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
                pd.DataFrame({'Well': ['W1']}).to_excel(
                    writer, sheet_name='Wells', index=False)
            output.seek(0)
            data, err = logic_io.load_config_file(output)
            self.assertIsNone(data)
            self.assertIn("Unexpected Loader Error", err)

    def test_pivot_error_gas(self):
        # 473
        df_dup = pd.DataFrame({
            'Step': [1, 1],
            'Well': ['W1', 'W1'],
            'Actual_Oil': [100, 200],
            'Actual_Gas': [10, 20]
        })
        res = logic_io.convert_df_to_excel(df_dup)
        self.assertIsNotNone(res)

    def test_missing_well_column(self):
        # 36
        schedule_df = pd.DataFrame({'Profile': ['P1']})
        inspector_data = {'P1': pd.DataFrame(
            {'Date': ['2022-01-01'], 'Oil': [100]})}
        well_data, report = logic_io.get_data_from_inspector(
            schedule_df, inspector_data, {})
        self.assertIn('0', report)  # idx_val

    def test_facilities_parse_warning(self):
        # 256, 258
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(
                writer, sheet_name='Wells', index=False)
            # Facilities with no header but unparseable value
            pd.DataFrame({
                'Col1': ['Facilities Capex'],
                'Col2': ['invalid_val']
            }).to_excel(writer, sheet_name='Facilities', index=False)
        output.seek(0)
        data, err = logic_io.load_config_file(output)
        self.assertIsNotNone(data)
        self.assertEqual(data['cfg_facs'], 0.0)

        # Raise generic exception for facilities block 258
        output.seek(0)
        original_parse = pd.ExcelFile.parse

        def mock_parse(self, sheet_name, **kwargs):
            if sheet_name == 'Facilities':
                raise Exception("Facilities generic error")
            return original_parse(self, sheet_name, **kwargs)
        with unittest.mock.patch('pandas.ExcelFile.parse', mock_parse):
            data, err = logic_io.load_config_file(output)
            self.assertIsNotNone(data)  # Exception caught and continues

    def test_load_source_exception(self):
        # 330-331
        class FakeExecutor:
            def __enter__(self): return self
            def __exit__(self, *args): pass

            def submit(self, fn, *args):
                class Future:
                    def result(self):
                        # To hit 330-331, `fn` needs to be `load_source` and raise Exception
                        # The `os.path.exists` will be True but `pd.read_excel` will fail
                        return fn(*args)
                return Future()

        def mock_as_completed(fs): return fs

        with unittest.mock.patch('concurrent.futures.ThreadPoolExecutor', FakeExecutor), \
                unittest.mock.patch('concurrent.futures.as_completed', mock_as_completed), \
                unittest.mock.patch('pandas.read_excel', side_effect=Exception("Read excel failed")), \
                unittest.mock.patch('os.path.exists', return_value=True):

            output = io.BytesIO()
            with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
                pd.DataFrame({'Well': ['W1']}).to_excel(
                    writer, sheet_name='Wells', index=False)
                pd.DataFrame({
                    'Profile': ['P1'],
                    'Source_File': ['file.xlsx']
                }).to_excel(writer, sheet_name='Profile_Config', index=False)
            output.seek(0)
            data, err = logic_io.load_config_file(output)
            self.assertIsNotNone(data)
            self.assertTrue(any(
                "Source loading error for 'P1': Read excel failed" in e for e in data['load_errors']))


if __name__ == '__main__':
    unittest.main()
