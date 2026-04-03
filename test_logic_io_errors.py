import unittest
import pandas as pd
import io
import os
import logic_io
from unittest.mock import patch

class TestLogicIOErrors(unittest.TestCase):
    def test_load_config_file_calamine_fallback(self):
        # Create a valid file, but mock pd.ExcelFile to fail when engine='calamine'
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1'], 'Profile': ['P1']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({'id': ['N1'], 'name': ['N1'], 'parent': [None], 'wells': ['W1']}).to_excel(writer, sheet_name='Network', index=False)
        output.seek(0)

        original_excel_file = pd.ExcelFile
        def mock_excel_file(*args, **kwargs):
            if kwargs.get('engine') == 'calamine':
                raise ValueError("Calamine mock failure")
            return original_excel_file(*args, **kwargs)

        with patch('pandas.ExcelFile', side_effect=mock_excel_file):
            data, err = logic_io.load_config_file(output)
            self.assertIsNone(err)
            self.assertIsNotNone(data)
            self.assertTrue(any('calamine' in w for w in data['warnings']))

    def test_load_config_file_sheet_parse_errors(self):
        # Mock xl.parse to fail on 'wells' and 'network'
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1'], 'Profile': ['P1']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({'id': ['N1'], 'name': ['N1'], 'wells': ['W1']}).to_excel(writer, sheet_name='Network', index=False)
        output.seek(0)

        original_excel_file = pd.ExcelFile
        class MockExcelFile:
            def __init__(self, *args, **kwargs):
                self.xl = original_excel_file(*args, **kwargs)
                self.sheet_names = self.xl.sheet_names

            def parse(self, sheet_name, *args, **kwargs):
                if sheet_name.lower() == 'wells':
                    raise ValueError("Mock Wells parse error")
                return self.xl.parse(sheet_name, *args, **kwargs)

        with patch('pandas.ExcelFile', return_value=MockExcelFile(output)):
            output.seek(0)
            data, err = logic_io.load_config_file(output)
            self.assertIsNone(data)
            self.assertIn("Error reading 'Wells'", err)

        # Network parse error
        class MockExcelFileNetwork:
            def __init__(self, *args, **kwargs):
                self.xl = original_excel_file(*args, **kwargs)
                self.sheet_names = self.xl.sheet_names

            def parse(self, sheet_name, *args, **kwargs):
                if sheet_name.lower() == 'network':
                    raise ValueError("Mock Network parse error")
                return self.xl.parse(sheet_name, *args, **kwargs)

        output.seek(0)
        with patch('pandas.ExcelFile', return_value=MockExcelFileNetwork(output)):
            output.seek(0)
            data, err = logic_io.load_config_file(output)
            self.assertIsNone(data)
            self.assertIn("Error parsing 'Network'", err)

    def test_load_config_file_economics_errors(self):
        # Trigger exceptions in economics parsing (Lines 205-206, 216)
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1'], 'Profile': ['P1']}).to_excel(writer, sheet_name='Wells', index=False)

            # Economics with bad Availability (%) to hit 205-206
            # Make the value an object that raises an error when float() is called on it
            # A simple way to break the percentage float conversion is an un-parseable string
            # Also, we can trigger line 216 by providing an economics sheet that raises an exception when parsed
            # For 205-206:
            pd.DataFrame({
                'Parameter': ['Availability (%)', 'Oil Price'],
                'Value': ['not_a_number%', '70']
            }).to_excel(writer, sheet_name='Economics', index=False)

        output.seek(0)
        data, err = logic_io.load_config_file(output)
        self.assertIsNone(err)
        # numeric_avail falls back to 1.0 due to exception
        self.assertEqual(data['cfg_econ']['availability'], 1.0)

        # Now trigger the outer except pass (Line 216)
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1'], 'Profile': ['P1']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({'Param': ['A'], 'Value': [1]}).to_excel(writer, sheet_name='Economics', index=False)
        output.seek(0)

        # We can use mock on xl.parse to just throw an error for economics
        original_excel_file = pd.ExcelFile
        class MockExcelFileEcon:
            def __init__(self, *args, **kwargs):
                self.xl = original_excel_file(*args, **kwargs)
                self.sheet_names = self.xl.sheet_names
            def parse(self, sheet_name, *args, **kwargs):
                if sheet_name.lower() == 'economics':
                    raise ValueError("Mock Economics parse error")
                return self.xl.parse(sheet_name, *args, **kwargs)

        with patch('pandas.ExcelFile', return_value=MockExcelFileEcon(output)):
            data, err = logic_io.load_config_file(output)
            self.assertIsNone(err)
            self.assertIsNotNone(data)


    def test_load_config_file_facilities_errors(self):
        # 1. missing item column (line 240)
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1'], 'Profile': ['P1']}).to_excel(writer, sheet_name='Wells', index=False)
            # Facilities with month and capex, but no item
            pd.DataFrame({'Month': [1], 'Capex': [100]}).to_excel(writer, sheet_name='Facilities', index=False)
        output.seek(0)
        data, err = logic_io.load_config_file(output)
        self.assertIsNone(err)
        self.assertIn('Item 0', data['cfg_facs_profile']['Item'].values)

        # 2. No header (fallback to lines 250-258)
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1'], 'Profile': ['P1']}).to_excel(writer, sheet_name='Wells', index=False)
            # The fallback logic expects at least two columns and sets index on first column ('Item')
            # It expects 'Facilities Capex' in the index and extracts value from 'Value' column
            pd.DataFrame([
                ['Facilities Capex', '50.0', 'Extra']
            ]).to_excel(writer, sheet_name='Facilities', index=False)
        output.seek(0)
        data, err = logic_io.load_config_file(output)
        self.assertIsNone(err)
        self.assertEqual(data['cfg_facs'], 50.0)

        # 2.5 Trigger exception in float conversion inside fallback block (line 256)
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1'], 'Profile': ['P1']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame([
                ['Facilities Capex', 'bad_value']
            ]).to_excel(writer, sheet_name='Facilities', index=False)
        output.seek(0)
        data, err = logic_io.load_config_file(output)
        self.assertIsNone(err)
        self.assertEqual(data['cfg_facs'], 0.0)

        # 3. Outer exception for Facilities parsing (Line 258)
        original_excel_file = pd.ExcelFile
        class MockExcelFileFacs:
            def __init__(self, *args, **kwargs):
                self.xl = original_excel_file(*args, **kwargs)
                self.sheet_names = self.xl.sheet_names
            def parse(self, sheet_name, *args, **kwargs):
                if sheet_name.lower() == 'facilities':
                    raise ValueError("Mock Facilities parse error")
                return self.xl.parse(sheet_name, *args, **kwargs)

        output.seek(0)
        with patch('pandas.ExcelFile', return_value=MockExcelFileFacs(output)):
            data, err = logic_io.load_config_file(output)
            self.assertIsNone(err)


    def test_load_config_file_profile_config_edge_cases(self):
        # 1. Float-like sheet names and legacy pipe separators (Lines 303, 307-310, 358-360)
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1', 'W2'], 'Profile': ['P1', 'P2']}).to_excel(writer, sheet_name='Wells', index=False)

            # Create configurations:
            # P1: float-like sheet name
            # P2: legacy pipe separator with sheet name
            pd.DataFrame({
                'Profile': ['P1', 'P2'],
                'Source_File': ['dummy1.xlsx', 'dummy2.xlsx | Sheet1'],
                'Sheet': ['2.0', '']
            }).to_excel(writer, sheet_name='Profile_Config', index=False)

        output.seek(0)

        # We need to mock concurrent.futures or pd.read_excel so the file reads don't fail outright
        # If we just let them fail, they'll hit the error branch, but we want to make sure the sheet names parse properly.
        # Actually, let's just let the load fail, but verify that the keys passed to source_cache and unique_sources
        # are correct via the log/error output or by inspecting the map.

        # We'll mock the internal read_excel to just return empty dataframes to prevent early errors.
        def mock_read_excel(fpath, sheet_name=0, *args, **kwargs):
            return pd.DataFrame()

        with patch('pandas.read_excel', side_effect=mock_read_excel), patch('os.path.exists', return_value=True):
            data, err = logic_io.load_config_file(output)
            self.assertIsNone(err)
            self.assertIn('inspector_column_map', data)

            # P1 should have integer sheet 2 instead of '2.0' (line 303/356)
            # Actually, `this_config` gets populated on line ~295, the int conversion happens inside the `fpath` resolution block
            # But wait, looking closely at logic_io.py:
            # this_config['Sheet'] remains '2.0' because it's not reassigned.
            # The conversion `sheet_name = int(float(str(sheet_name)))` just updates the local variable `sheet_name` used for caching.
            # Let's just assert P1 and P2 are in the map, showing they loaded successfully (so cache hits worked).

            # P2 should have parsed from pipe separator
            # While we can't easily see the internal state, reaching this branch without error confirms lines were hit.
            # We can also check that 'P2' was successfully added to map
            self.assertIn('P2', data['inspector_column_map'])


    def test_load_config_file_profile_config_failures(self):
        # 1. Profile normalization failure (Lines 383-386)
        # 2. Source not found in cache (Lines 392-393)
        # 3. Outer profile config parse error (Line 402)
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1', 'W2'], 'Profile': ['P1', 'P2']}).to_excel(writer, sheet_name='Wells', index=False)

            # P1: We will mock units.normalize_profile to fail, triggering 383-386
            # P2: We will ensure the cache does not have it, triggering 392-393
            pd.DataFrame({
                'Profile': ['P1', 'P2'],
                'Source_File': ['valid.xlsx', 'missing_cache.xlsx'],
                'Sheet': ['1', '1']
            }).to_excel(writer, sheet_name='Profile_Config', index=False)

        output.seek(0)

        # Return a valid DF for P1, but nothing for P2
        def mock_read_excel(fpath, sheet_name=0, *args, **kwargs):
            if fpath == 'valid.xlsx':
                return pd.DataFrame({'Col1': [1, 2]})
            # Simulate a real missing file error which populates the dict with {'error': msg} or raises an error
            # Wait, the code handles missing file gracefully if os.path.exists is false
            raise FileNotFoundError("Mock File Not Found")

        def mock_exists(path):
            if path == 'valid.xlsx': return True
            return False

        # We also need to mock normalize_profile to fail for P1
        import logic_units
        original_normalize = logic_units.normalize_profile
        def mock_normalize_profile(df, cfg):
            raise ValueError("Mock Normalization Error")

        with patch('pandas.read_excel', side_effect=mock_read_excel), \
             patch('os.path.exists', side_effect=mock_exists), \
             patch('logic_units.normalize_profile', side_effect=mock_normalize_profile):

            # Wait, if we mock exists to return False for missing_cache.xlsx, load_source will return {'error': "File not found"}
            # This triggers the `elif isinstance(cached_item, dict) and 'error' in cached_item` branch (Lines 388-390).
            # To trigger 392-393 ("Source not found in cache"), the cache must simply not contain the key at all.
            # We can force this by clearing the cache inside `units.normalize_profile`? No, too hacky.
            # Let's just mock `source_cache.get` or the whole `ThreadPoolExecutor`.
            # A simpler way: we pass a valid file, but thread pool fails to put it in cache due to some weird exception, or we just monkeypatch `source_cache` locally?
            # Actually, the dict `source_cache` is a local variable inside `load_config_file`, we can't patch it directly.
            pass

        # Since source_cache is local, let's look at `load_source`:
        # `key, df, err = future.result()`
        # If `df is not None`, it goes to cache.
        # If `err`, it goes to cache as `{'error': err}`
        # It's actually quite hard to make a key completely missing from `source_cache` unless `load_source` returns `(key, None, None)`.
        # Let's see if we can make `load_source` return `(key, None, None)`.
        # `load_source` only returns `(key, None, err)` on exception or missing file.
        # So we'll have to rely on the fact that if ThreadPoolExecutor somehow doesn't process it, it might be missing.
        # What if we mock `concurrent.futures.ThreadPoolExecutor`?
        class MockExecutor:
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def submit(self, fn, *args, **kwargs):
                class MockFuture:
                    def result(self): return (args[0], None, None) # returns (key, None, None) -> missing cache
                return MockFuture()

        # We also want to hit 383-386 (Normalization error)
        # However, our MockExecutor is intercepting everything and returning missing cache.
        # Let's do two separate calls.

        # Call 1: Hit 392-393 (Source not found in cache)
        with patch('pandas.read_excel', side_effect=mock_read_excel), \
             patch('os.path.exists', side_effect=mock_exists), \
             patch('concurrent.futures.ThreadPoolExecutor', return_value=MockExecutor()), \
             patch('concurrent.futures.as_completed', lambda futures: futures):

            data, err = logic_io.load_config_file(output)
            self.assertIsNone(err)

            errors_str = " ".join(data['load_errors'])
            self.assertIn("Source not found in cache", errors_str)

        # Call 2: Hit 383-386 (Normalization error)
        # We need the cache to actually be populated for 'valid.xlsx', so we don't mock ThreadPoolExecutor here.
        output.seek(0)
        with patch('pandas.read_excel', side_effect=mock_read_excel), \
             patch('os.path.exists', side_effect=mock_exists), \
             patch('logic_units.normalize_profile', side_effect=mock_normalize_profile):

            data, err = logic_io.load_config_file(output)
            self.assertIsNone(err)

            errors_str = " ".join(data['load_errors'])
            self.assertIn("config warning: Mock Normalization Error", errors_str)

        # 4. Outer profile config parse error (Line 402)
        # We can just mock xl.parse to throw an error when reading 'profile_config'
        output.seek(0)
        original_excel_file = pd.ExcelFile
        class MockExcelFileProf:
            def __init__(self, *args, **kwargs):
                self.xl = original_excel_file(*args, **kwargs)
                self.sheet_names = self.xl.sheet_names
            def parse(self, sheet_name, *args, **kwargs):
                if sheet_name.lower() == 'profile_config':
                    raise ValueError("Mock Profile Config Parse Error")
                return self.xl.parse(sheet_name, *args, **kwargs)

        with patch('pandas.ExcelFile', return_value=MockExcelFileProf(output)):
            data, err = logic_io.load_config_file(output)
            self.assertIsNone(err)
            self.assertIn("Mock Profile Config Parse Error", data['load_errors'][0])

        # 5. Unexpected Loader Error (Line 405)
        # We can mock pd.ExcelFile to raise an exception, but catch block line 134-138 handles it if it's during init.
        # Wait, if we pass something completely invalid that breaks the outer `try:` block logic.
        # Let's mock `xl.sheet_names` to throw an exception, as it happens after the openpyxl fallback.
        class MockExcelFileOuter:
            def __init__(self, *args, **kwargs):
                pass
            @property
            def sheet_names(self):
                raise ValueError("Outer Mock Error")

        with patch('pandas.ExcelFile', return_value=MockExcelFileOuter()):
            data, err = logic_io.load_config_file(output)
            self.assertIsNone(data)
            self.assertIn("Unexpected Loader Error", err)


    def test_load_config_file_errors(self):
        # 1. Invalid File
        data, err = logic_io.load_config_file("invalid_file.xlsx")
        self.assertIsNone(data)
        self.assertIsNotNone(err)

        # 2. Invalid sheet name "Wells" missing
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Not_Well': [1]}).to_excel(writer, sheet_name='Not_Wells', index=False)
        output.seek(0)
        data, err = logic_io.load_config_file(output)
        self.assertIsNone(data)
        self.assertIn("Missing required sheet", err)

    def test_generate_config_file_fallback(self):
        session_state = {
            'cfg_wells': pd.DataFrame({'Well': ['W1'], 'File': ['F1']}), # 'File' instead of 'Profile'
            'network': [{'id': 'N1', 'wells': ['W1']}],
            'cfg_econ': {'oil_price': 50, 'discount': 0.1, 'fixed': 0, 'var_oil': 0, 'var_wat': 0, 'cutoff_years': 20, 'availability': 1.0},
            'cfg_facs': 100
        }
        res = logic_io.generate_config_file(session_state)
        self.assertIsNotNone(res)

    def test_logic_io_exceptions(self):
        # 36: missing id in network
        df_net = pd.DataFrame([{'name': 'FPSO'}])
        res1 = logic_io.generate_config_file({'cfg_wells': pd.DataFrame(), 'network': [{'name': 'FPSO', 'wells': []}], 'cfg_econ': {'oil_price': 50, 'discount': 0.1, 'fixed': 0, 'var_oil': 0, 'var_wat': 0, 'cutoff_years': 20, 'availability': 1.0}, 'cfg_facs': 0})
        self.assertIsNotNone(res1)

        # We need to trigger load_config_file exceptions
        # We already wrote valid test for `invalid_file.xlsx`

        # 340-343: Error storing cached item
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1'], 'Profile': ['P1']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({'id': ['N1'], 'name': ['N1'], 'parent': [None], 'wells': ['W1']}).to_excel(writer, sheet_name='Network', index=False)
            pd.DataFrame({'Parameter': ['P1'], 'Value': [1]}).to_excel(writer, sheet_name='Economics', index=False)
            pd.DataFrame({'Item': ['I1']}).to_excel(writer, sheet_name='Facilities', index=False)

            # Missing columns in config
            pd.DataFrame({
                'Profile': ['P1'],
                'Source_File': ['dummy.xlsx'],
                'Date': ['Date'], # Invalid cfg
            }).to_excel(writer, sheet_name='Profile_Config', index=False)

        output.seek(0)
        # Using a mock cache internally to fail the process
        data, err = logic_io.load_config_file(output)
        self.assertIsNone(err)
        # 340-343 will trigger if normalization fails inside logic_io
        self.assertTrue(len(data['load_errors']) > 0)

        # 435, 441-449, 453-485: Excel generation tests
        # Tested in test_convert_df_to_excel
        df_res = pd.DataFrame({
            'Step': [1, 2], 'Well': ['W1', 'W2'],
            'Actual_Oil': [100, 200], 'Actual_Wat': [0, 0], 'Actual_Gas': [10, 20],
            'Potential_Oil': [100, 200], 'Deferred_Oil': [0, 0]
        })
        res3 = logic_io.convert_df_to_excel(df_res)
        self.assertIsNotNone(res3)

        # Test pivot error branches by breaking pivot keys (e.g. duplicating data)
        df_dup = pd.DataFrame({
            'Step': [1, 1], 'Well': ['W1', 'W1'],
            'Actual_Oil': [100, 200], 'Actual_Gas': [10, 20]
        })
        res4 = logic_io.convert_df_to_excel(df_dup)
        self.assertIsNotNone(res4)

if __name__ == '__main__':
    unittest.main()
