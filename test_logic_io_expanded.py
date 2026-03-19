import unittest
from unittest.mock import patch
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

    def test_get_data_from_inspector_cache_and_errors(self):
        # Schedule with duplicate profiles, missing profiles, and empty profiles
        schedule_df = pd.DataFrame({
            'Well': ['W1', 'W2', 'W3', 'W4', 'W5'],
            'Profile': ['P1', 'P1', 'Missing_P', 'Empty_P', 'Error_P']
        })

        # P1: Normal
        df1 = pd.DataFrame({
            'Date': pd.date_range('2022-01-01', periods=3, freq='MS'),
            'Oil': [100, 100, 100],
            'Water': [0, 0, 0],
            'Gas': [10, 10, 10]
        })

        # Empty_P: Empty
        df_empty = pd.DataFrame({'Date': [], 'Oil': []})

        # Error_P: Malformed to cause QA warnings (e.g., negative production)
        df_error = pd.DataFrame({
            'Date': pd.date_range('2022-01-01', periods=2, freq='MS'),
            'Oil': [-50, -10],
            'Water': [0, 0],
            'Gas': [0, 0]
        })

        inspector_data = {'P1': df1, 'Empty_P': df_empty, 'Error_P': df_error}

        inspector_map = {
            'P1': {'Date': 'Date', 'Oil': 'Oil', 'Water': 'Water', 'Gas': 'Gas'},
            'Empty_P': {'Date': 'Date', 'Oil': 'Oil'},
            'Error_P': {'Date': 'Date', 'Oil': 'Oil', 'Water': 'Water', 'Gas': 'Gas'}
        }

        # Mock exception by giving an unsupported datatype that raises exception
        schedule_df_error = pd.DataFrame({
            'Well': ['W_Err'],
            'Profile': [None]  # Might trigger TypeError in stringification if not careful, or let's patch something to raise
        })

        # Test the function
        well_data, report = logic_io.get_data_from_inspector(
            schedule_df, inspector_data, inspector_map)

        # Cache check: W2 should use the cached P1
        self.assertIn('W1', well_data)
        self.assertIn('W2', well_data)
        self.assertEqual(report['W1']['source'], 'P1')
        self.assertEqual(report['W2']['source'], 'P1')
        self.assertTrue(well_data['W1'].equals(well_data['W2']))

        # Missing Profile
        self.assertEqual(report['W3']['status'], 'Missing Profile')

        # Empty Data
        self.assertEqual(report['W4']['status'], 'No Data')

        # QA Warnings
        self.assertEqual(report['W5']['status'], 'OK')
        self.assertIn('qa_warnings', report['W5'])

        # Test Error path
        class ExplodingRow:
            def __contains__(self, item):
                raise ValueError("Explosion")

        # We can simulate an exception by passing a bad schedule
        bad_schedule = pd.DataFrame([{'Well': 'Bad'}])
        # Override iterrows to yield a bad row
        def bad_iterrows():
            yield 0, ExplodingRow()
        bad_schedule.iterrows = bad_iterrows

        _, report_err = logic_io.get_data_from_inspector(bad_schedule, inspector_data, inspector_map)
        self.assertEqual(report_err['Unknown']['status'], 'Error')
        self.assertIn('Explosion', report_err['Unknown']['details'])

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

    def test_load_config_file_calamine_fallback(self):
        # We need a proper path, so we use self.test_file created in setUp or mock everything
        # Just mock pd.ExcelFile to raise Exception when engine='calamine'

        # Save original ExcelFile to use it for openpyxl fallback
        original_excelfile = pd.ExcelFile

        def excelfile_side_effect(*args, **kwargs):
            if kwargs.get('engine') == 'calamine':
                raise Exception("calamine error")
            return original_excelfile(*args, **kwargs)

        patcher = patch('pandas.ExcelFile', side_effect=excelfile_side_effect)
        patcher.start()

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

        # Create Excel File with xlsxwriter
        with pd.ExcelWriter(self.test_file, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1'], 'Profile': ['P1']}).to_excel(
                writer, sheet_name='Wells', index=False)

        mock_f = MockFile(self.test_file)
        try:
            data, error = logic_io.load_config_file(mock_f)
        finally:
            mock_f.close()
            patcher.stop()

        self.assertIsNone(error)
        self.assertIsNotNone(data)
        self.assertTrue(any("Optimized Excel loader (calamine) failed" in w for w in data['warnings']))

    def test_load_config_file_sheet_errors(self):
        original_excelfile = pd.ExcelFile
        class MockExcelFile(original_excelfile):
            def parse(self, sheet_name, *args, **kwargs):
                if sheet_name == 'Wells':
                    raise Exception("Mock Wells Error")
                return super().parse(sheet_name, *args, **kwargs)

        with patch('pandas.ExcelFile', MockExcelFile):
            with pd.ExcelWriter(self.test_file, engine='xlsxwriter') as writer:
                pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)

            with open(self.test_file, 'rb') as f:
                data, error = logic_io.load_config_file(f)
                self.assertIsNone(data)
                self.assertIn("Error reading 'Wells': Mock Wells Error", error)

        class MockExcelFileNet(original_excelfile):
            def parse(self, sheet_name, *args, **kwargs):
                if sheet_name == 'Network':
                    raise Exception("Mock Network Error")
                return super().parse(sheet_name, *args, **kwargs)

        with patch('pandas.ExcelFile', MockExcelFileNet):
            with pd.ExcelWriter(self.test_file, engine='xlsxwriter') as writer:
                pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
                pd.DataFrame({'id': ['FPSO']}).to_excel(writer, sheet_name='Network', index=False)

            with open(self.test_file, 'rb') as f:
                data, error = logic_io.load_config_file(f)
                self.assertIsNone(data)
                self.assertIn("Error parsing 'Network': Mock Network Error", error)

    def test_load_config_file_economics_errors(self):
        # Create Excel File with xlsxwriter
        with pd.ExcelWriter(self.test_file, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(
                writer, sheet_name='Wells', index=False)
            # Economics with invalid availability percentage
            pd.DataFrame({'Parameter': ['Oil Price', 'Availability (%)'],
                          'Value': [70, 'invalid']}).to_excel(
                              writer, sheet_name='Economics', index=False)

        with open(self.test_file, 'rb') as f:
            data, error = logic_io.load_config_file(f)

        self.assertIsNone(error)
        self.assertIsNotNone(data)
        self.assertIn('cfg_econ', data)
        self.assertEqual(data['cfg_econ']['availability'], 1.0) # Default value
        self.assertEqual(data['cfg_econ']['availability_raw'], 'invalid')

        # Economics that triggers broader exception block (line 216)
        # e.g., missing parameter 'Value' column
        # To trigger line 216 exception block, we can throw an exception during renaming or indexing
        original_excelfile = pd.ExcelFile
        class MockExcelFileEcon(original_excelfile):
            def parse(self, sheet_name, *args, **kwargs):
                if sheet_name == 'economics':
                    # Raise exception after sheet is parsed but during logic_io processing
                    # Or simpler: return a mock dataframe that raises an exception on .columns assignment
                    df = super().parse(sheet_name, *args, **kwargs)
                    class ExplodingIndex(pd.Index):
                        def __len__(self):
                            raise Exception("Massive Econ Failure")
                    # In python pandas 2.x, raising exception inside __len__ breaks pandas
                    raise Exception("Mock Econ Error")
                return super().parse(sheet_name, *args, **kwargs)

        with patch('pandas.ExcelFile', MockExcelFileEcon):
            with pd.ExcelWriter(self.test_file, engine='xlsxwriter') as writer:
                pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
                pd.DataFrame({'Parameter': ['Oil Price'], 'Value': [70]}).to_excel(writer, sheet_name='Economics', index=False)

            with open(self.test_file, 'rb') as f:
                data, error = logic_io.load_config_file(f)

            self.assertIsNone(error)
            self.assertIsNotNone(data)
            self.assertIn('cfg_econ', data)
            self.assertEqual(data['cfg_econ']['oil_price'], 70) # Default fallback

        # Test exception pass in general Economics reading
        # by having a completely malformed sheet
        with pd.ExcelWriter(self.test_file, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(
                writer, sheet_name='Wells', index=False)
            # Create a dataframe with 2 columns to pass len(econ_df.columns) >= 2
            # But making it fail on column renaming or set_index
            pd.DataFrame([1, 2]).T.to_excel(
                writer, sheet_name='Economics', index=False, header=False)

        # We will use the same strategy to raise an exception by replacing set_index
        original_set_index = pd.DataFrame.set_index
        def mock_set_index(*args, **kwargs):
            raise Exception("Mock Set Index Error")

        with patch.object(pd.DataFrame, 'set_index', side_effect=mock_set_index):
            with open(self.test_file, 'rb') as f:
                data, error = logic_io.load_config_file(f)

        self.assertIsNone(error)
        self.assertIsNotNone(data)
        # Should fallback to default cfg_econ
        self.assertEqual(data['cfg_econ']['oil_price'], 70)

    def test_load_config_file_facilities(self):
        # Create Excel File with xlsxwriter
        with pd.ExcelWriter(self.test_file, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(
                writer, sheet_name='Wells', index=False)

            # Facilities with missing 'Item' column
            pd.DataFrame({'Month': [-12, -6],
                          'Capex': [100, 50]}).to_excel(
                              writer, sheet_name='Facilities', index=False)

        with open(self.test_file, 'rb') as f:
            data, error = logic_io.load_config_file(f)

        self.assertIsNone(error)
        self.assertIsNotNone(data)
        self.assertIn('cfg_facs_profile', data)
        self.assertEqual(data['cfg_facs_profile']['Item'].iloc[0], 'Item 0')
        self.assertEqual(data['cfg_facs_profile']['Item'].iloc[1], 'Item 1')
        self.assertEqual(data['cfg_facs'], 150)

    def test_load_config_file_facilities_legacy(self):
        # Create Excel File with xlsxwriter
        with pd.ExcelWriter(self.test_file, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(
                writer, sheet_name='Wells', index=False)

            # Legacy Facilities
            pd.DataFrame({
                'Param': ['Facilities Capex', 'Other'],
                'Val': [250.0, 10.0]
            }).to_excel(writer, sheet_name='Facilities', index=False)

        with open(self.test_file, 'rb') as f:
            data, error = logic_io.load_config_file(f)

        self.assertIsNone(error)
        self.assertIsNotNone(data)
        self.assertEqual(data['cfg_facs'], 250.0)

        # Legacy Facilities without 'facilities capex' string
        with pd.ExcelWriter(self.test_file, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(
                writer, sheet_name='Wells', index=False)
            pd.DataFrame({
                'Param': ['Some Capex'],
                'Val': [100.0]
            }).to_excel(writer, sheet_name='Facilities', index=False)

        with open(self.test_file, 'rb') as f:
            data, error = logic_io.load_config_file(f)

        self.assertIsNone(error)
        self.assertIsNotNone(data)
        self.assertEqual(data['cfg_facs'], 0.0) # Not found

        # Legacy Facilities that hit the 'except: pass' (line 256)
        with pd.ExcelWriter(self.test_file, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(
                writer, sheet_name='Wells', index=False)
            pd.DataFrame({
                'Param': ['Facilities Capex'],
                'Val': ['Not a number'] # Fails float() cast
            }).to_excel(writer, sheet_name='Facilities', index=False)

        with open(self.test_file, 'rb') as f:
            data, error = logic_io.load_config_file(f)

        self.assertIsNone(error)
        self.assertIsNotNone(data)
        self.assertEqual(data['cfg_facs'], 0.0)

        # Malformed legacy facilities
        original_excelfile = pd.ExcelFile
        class MockExcelFileFac(original_excelfile):
            def parse(self, sheet_name, *args, **kwargs):
                if sheet_name == 'Facilities' and 'header' not in kwargs:
                    raise Exception("Mock Facilities Error")
                return super().parse(sheet_name, *args, **kwargs)

        with patch('pandas.ExcelFile', MockExcelFileFac):
            with pd.ExcelWriter(self.test_file, engine='xlsxwriter') as writer:
                pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
                pd.DataFrame({'Param': ['Facilities Capex']}).to_excel(writer, sheet_name='Facilities', index=False)

            with open(self.test_file, 'rb') as f:
                # Should print a warning but not fail
                data, error = logic_io.load_config_file(f)
                self.assertIsNone(error)

    def test_load_config_file_profile_source_variants(self):
        # Create source file
        with pd.ExcelWriter(self.source_file, engine='xlsxwriter') as src_writer:
            pd.DataFrame({'Date': ['2022-01-01'], 'Oil': [1000]}).to_excel(
                src_writer, sheet_name='Sheet1', index=False)

        # Profile 1 uses explicit sheet as string ".0" - wait, openpyxl raises error if sheet not found. "Sheet1.0" doesn't exist, it's "Sheet1".
        # If we want to test replace('.0', ''), we should pass an index like "0.0".
        # Let's use "0.0" for P1 and Pipe separator for P2
        with pd.ExcelWriter(self.test_file, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)

            pd.DataFrame({
                'Profile': ['P1', 'P2'],
                'Source_File': [self.source_file, f"{self.source_file}|Sheet1"],
                'Sheet': ['0.0', ''],
                'Date': ['Date', 'Date'],
                'Oil': ['Oil', 'Oil']
            }).to_excel(writer, sheet_name='Profile_Config', index=False)

        with open(self.test_file, 'rb') as f:
            data, error = logic_io.load_config_file(f)

        self.assertIsNone(error)
        self.assertIsNotNone(data)
        self.assertIn('inspector_column_map', data)
        self.assertIn('P1', data['inspector_column_map'])
        self.assertIn('P2', data['inspector_column_map'])

        # We can't easily assert on the integer conversion of the sheet directly
        # since it's an internal detail to read_excel, but if the data loaded, it means
        # the int('Sheet1.0') -> ValueError wasn't hit, or rather we check if it handles
        # float strings as digits. Wait, 'Sheet1.0' has characters.
        # Let's see the code logic:
        # if str(sheet_name).replace('.0', '').isdigit():
        #   sheet_name = int(float(str(sheet_name)))

        # Test 3: Profile 3 uses explicit integer sheet index
        # Let's recreate
        with pd.ExcelWriter(self.test_file, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)

            pd.DataFrame({
                'Profile': ['P3'],
                'Source_File': [self.source_file],
                'Sheet': ['0.0'], # First sheet
                'Date': ['Date'],
                'Oil': ['Oil']
            }).to_excel(writer, sheet_name='Profile_Config', index=False)

        with open(self.test_file, 'rb') as f:
            data, error = logic_io.load_config_file(f)

        self.assertIsNone(error)
        self.assertIsNotNone(data)
        self.assertIn('inspector_column_map', data)
        self.assertIn('P3', data['inspector_column_map'])

    def test_load_config_file_profile_loading_errors(self):
        # We need to test normalization failure, cache loading error, and source not found

        # 1. Normalization failure -> Invalid date column or something to raise exception in normalize
        with pd.ExcelWriter(self.source_file, engine='xlsxwriter') as src_writer:
            # P1 valid source
            pd.DataFrame({'Date': ['2022-01-01'], 'Oil': [1000]}).to_excel(
                src_writer, sheet_name='Sheet1', index=False)

        with pd.ExcelWriter(self.test_file, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)

            # P1 will fail normalization if we give a config with an invalid date string format
            # to raise an Exception inside units.normalize_profile, or just let normalize_profile
            # fail on some edge case. Wait, normalize_profile might just fallback to default
            # without raising Exception. Let's mock units.normalize_profile to raise Exception.
            pd.DataFrame({
                'Profile': ['P1', 'P2', 'P3'],
                'Source_File': [self.source_file, self.source_file, 'missing_file.xlsx'],
                'Sheet': ['Sheet1', 'MissingSheet', 'Sheet1'],
                'Date': ['Date', 'Date', 'Date'],
                'Oil': ['Oil', 'Oil', 'Oil']
            }).to_excel(writer, sheet_name='Profile_Config', index=False)

        with patch('logic_units.normalize_profile', side_effect=Exception("Mock Normalization Error")):
            with open(self.test_file, 'rb') as f:
                data, error = logic_io.load_config_file(f)

        self.assertIsNone(error)
        self.assertIsNotNone(data)

        # P1: normalize_profile should throw exception
        self.assertIn('P1', data['inspector_loaded_data'])
        self.assertTrue(any("config warning: Mock Normalization Error" in e and 'P1' in e for e in data['load_errors']))

        # P2: sheet not found -> error stored in cache
        self.assertNotIn('P2', data.get('inspector_column_map', {}))
        self.assertTrue(any("loading error for 'P2'" in e for e in data['load_errors']))

        # P3: file not found -> error stored in cache
        self.assertNotIn('P3', data.get('inspector_column_map', {}))
        self.assertTrue(any("loading error for 'P3'" in e for e in data['load_errors']))

        # P4: key not in cache, no error key (line 392-393)
        with patch('logic_io.concurrent.futures.as_completed', return_value=[]): # Empty generator so source_cache is empty
            with pd.ExcelWriter(self.test_file, engine='xlsxwriter') as writer:
                pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
                pd.DataFrame({
                    'Profile': ['P4'],
                    'Source_File': [self.source_file],
                    'Sheet': ['Sheet1'],
                    'Date': ['Date'],
                    'Oil': ['Oil']
                }).to_excel(writer, sheet_name='Profile_Config', index=False)

            with open(self.test_file, 'rb') as f:
                data, error = logic_io.load_config_file(f)

            self.assertIsNone(error)
            self.assertIsNotNone(data)
            self.assertTrue(any("Source not found in cache for 'P4'" in e for e in data['load_errors']))

        # Malformed profile_config sheet
        with patch('pandas.ExcelFile') as mock_excel:
            mock_xl = mock_excel.return_value
            # We want openpyxl fallback not to hit, so mock normal engine
            mock_xl.sheet_names = ['Wells', 'profile_config']
            def parse_mock(sheet_name, *args, **kwargs):
                if sheet_name == 'Wells':
                    return pd.DataFrame({'Well': ['W1']})
                elif sheet_name == 'profile_config':
                    raise Exception("Mock Profile Error")
                return pd.DataFrame()
            mock_xl.parse = parse_mock

            with open(self.test_file, 'rb') as f:
                data, error = logic_io.load_config_file(f)
                self.assertIsNone(error)
                self.assertTrue(any("Profile config sheet parse error: Mock Profile Error" in e for e in data['load_errors']))

        # Overall unexpected exception handling
        # Since ExcelFile catches the first errors, we can patch logic_io.pd to raise something
        # that breaks pd.ExcelFile initialization entirely, but let's just assert on the message
        # we actually get. Or we can just mock a built-in function that is called outside the try block.
        # Wait, the `Unexpected Loader Error` block surrounds everything inside `load_config_file`.
        # What if we pass `None` as uploaded_file and mock `hasattr`?
        # Actually, `pd.ExcelFile(None, engine='calamine')` raises ValueError which is caught
        # by the try-except and falls back to openpyxl.
        # `pd.ExcelFile(None, engine='openpyxl')` raises ValueError which is caught as `File format error`.
        # To hit the very outer exception block, we need something after the pd.ExcelFile try/excepts to fail,
        # or we can mock pd.ExcelFile again to return a mock `xl` object that throws an exception when `.sheet_names` is accessed.

        with patch('pandas.ExcelFile') as mock_excel:
            mock_xl = mock_excel.return_value
            # We want openpyxl fallback not to hit, so mock normal engine
            type(mock_xl).sheet_names = unittest.mock.PropertyMock(side_effect=Exception("Massive Failure"))

            with open(self.test_file, 'rb') as f:
                data, error = logic_io.load_config_file(f)
                self.assertIsNone(data)
                self.assertIn("Unexpected Loader Error: Massive Failure", error)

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

        # Test pivot exceptions
        # A pivot fails if there are duplicate entries for the index/columns combination
        res_df_dup = pd.DataFrame({
            'Step': [1, 1], # Duplicate step/well
            'Well': ['W1', 'W1'],
            'Actual_Oil': [100, 200],
            'Actual_Wat': [0, 0],
            'Actual_Gas': [10, 20]
        })

        # Capture stdout to assert on the print statements, or just ensure it doesn't crash
        excel_bytes_dup = logic_io.convert_df_to_excel(res_df_dup, None)
        self.assertIsInstance(excel_bytes_dup, bytes)
        self.assertGreater(len(excel_bytes_dup), 0)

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
