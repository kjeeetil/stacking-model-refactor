import unittest
import pandas as pd
import logic_io
import concurrent.futures
import os


class TestLogicIOEdgeCasesCoverage(unittest.TestCase):
    def test_get_data_from_inspector_cache_hit(self):
        schedule_df = pd.DataFrame({'Well': ['W1', 'W2'],
                                    'Profile': ['P1', 'P1']})
        inspector_data = {'P1': pd.DataFrame({'Date': ['2022-01-01'],
                                              'Oil': [100]})}
        inspector_map = {'P1': {'Date': 'Date', 'Oil': 'Oil'}}
        well_data, report = logic_io.get_data_from_inspector(
            schedule_df, inspector_data, inspector_map)
        self.assertIn('W2', well_data)

    def test_get_data_from_inspector_no_well_col(self):
        schedule_df = pd.DataFrame({'Profile': ['P1']}, index=[99])
        inspector_data = {'P1': pd.DataFrame({'Date': ['2022-01-01'],
                                              'Oil': [100]})}
        inspector_map = {'P1': {'Date': 'Date', 'Oil': 'Oil'}}
        well_data, report = logic_io.get_data_from_inspector(
            schedule_df, inspector_data, inspector_map)
        self.assertIn('99', well_data)

    def test_get_data_from_inspector_qa_warnings(self):
        schedule_df = pd.DataFrame({'Well': ['W1'], 'Profile': ['P1']})
        inspector_data = {'P1': pd.DataFrame(
            {'Date': ['2022-01-01', '2022-01-01'], 'Oil': [100, 200]})}
        inspector_map = {'P1': {'Date': 'Date', 'Oil': 'Oil'}}
        well_data, report = logic_io.get_data_from_inspector(
            schedule_df, inspector_data, inspector_map)
        self.assertIn('qa_warnings', report['W1'])

    def test_get_data_from_inspector_no_data(self):
        schedule_df = pd.DataFrame({'Well': ['W1'], 'Profile': ['P1']})
        well_data, report = logic_io.get_data_from_inspector(
            schedule_df, {'P1': pd.DataFrame()}, {'P1': {}})
        self.assertEqual(report['W1']['status'], 'No Data')

    def test_get_data_from_inspector_missing_profile(self):
        schedule_df = pd.DataFrame({'Well': ['W1'], 'Profile': ['P1']})
        well_data, report = logic_io.get_data_from_inspector(
            schedule_df, {}, {})
        self.assertEqual(report['W1']['status'], 'Missing Profile')

    def test_get_data_from_inspector_exception(self):
        schedule_df = pd.DataFrame({'Well': ['W1'], 'Profile': ['P1']})
        inspector_data = {'P1': pd.DataFrame({'Date': ['invalid']})}
        import logic_units
        original_normalize = logic_units.normalize_profile

        def fail_normalize(*args, **kwargs):
            raise RuntimeError("Mock Failure")
        logic_units.normalize_profile = fail_normalize
        try:
            well_data, report = logic_io.get_data_from_inspector(
                schedule_df, inspector_data, {})
            self.assertEqual(report['W1']['status'], 'Error')
        finally:
            logic_units.normalize_profile = original_normalize

    def test_load_config_file_calamine_fallback(self):
        class MockFile:
            def seek(self, pos): pass
        original_excel_file = pd.ExcelFile

        def mock_excel_file(file, engine=None):
            if engine == 'calamine':
                raise ValueError("Calamine Err")

            class FakeExcel:
                sheet_names = ['Wells']

                def parse(self, sheet_name, **kwargs):
                    return pd.DataFrame({'Well': ['W1']})
            return FakeExcel()
        pd.ExcelFile = mock_excel_file
        try:
            data, error = logic_io.load_config_file(MockFile())
            self.assertIn("Optimized Excel loader (calamine) failed.",
                          data['warnings'][0])
        finally:
            pd.ExcelFile = original_excel_file

    def test_load_config_file_wells_parse_error(self):
        class MockFile:
            def seek(self, pos): pass
        original_excel_file = pd.ExcelFile

        def mock_excel_file(file, engine=None):
            class FakeExcel:
                sheet_names = ['Wells']

                def parse(self, sheet_name, **kwargs):
                    raise ValueError("Parse error")
            return FakeExcel()
        pd.ExcelFile = mock_excel_file
        try:
            data, error = logic_io.load_config_file(MockFile())
            self.assertEqual(error, "Error reading 'Wells': Parse error")
        finally:
            pd.ExcelFile = original_excel_file

    def test_load_config_file_network_parse_error(self):
        class MockFile:
            def seek(self, pos): pass
        original_excel_file = pd.ExcelFile

        def mock_excel_file(file, engine=None):
            class FakeExcel:
                sheet_names = ['Wells', 'Network']

                def parse(self, sheet_name, **kwargs):
                    if sheet_name == 'Wells':
                        return pd.DataFrame({'Well': ['W1']})
                    if sheet_name == 'Network':
                        raise ValueError("Net error")
            return FakeExcel()
        pd.ExcelFile = mock_excel_file
        try:
            data, error = logic_io.load_config_file(MockFile())
            self.assertEqual(error, "Error parsing 'Network': Net error")
        finally:
            pd.ExcelFile = original_excel_file

    def test_load_config_file_economics_no_value(self):
        class MockFile:
            def seek(self, pos): pass
        original_excel_file = pd.ExcelFile

        def mock_excel_file(file, engine=None):
            class FakeExcel:
                sheet_names = ['Wells', 'Economics']

                def parse(self, sheet_name, **kwargs):
                    if sheet_name == 'Wells':
                        return pd.DataFrame({'Well': ['W1']})
                    if sheet_name == 'Economics':
                        raise ValueError("Fake Error")
            return FakeExcel()
        pd.ExcelFile = mock_excel_file
        try:
            data, error = logic_io.load_config_file(MockFile())
            self.assertEqual(data['cfg_econ']['oil_price'], 70)
        finally:
            pd.ExcelFile = original_excel_file

    def test_load_config_file_economics_percent_error(self):
        class MockFile:
            def seek(self, pos): pass
        original_excel_file = pd.ExcelFile

        def mock_excel_file(file, engine=None):
            class FakeExcel:
                sheet_names = ['Wells', 'Economics']

                def parse(self, sheet_name, **kwargs):
                    if sheet_name == 'Wells':
                        return pd.DataFrame({'Well': ['W1']})
                    if sheet_name == 'Economics':
                        return pd.DataFrame({
                            'A': ['Availability (%)', 'Oil Price'],
                            'B': ['not_a_float%', 70]
                        })
            return FakeExcel()
        pd.ExcelFile = mock_excel_file
        try:
            data, error = logic_io.load_config_file(MockFile())
            self.assertEqual(data['cfg_econ']['availability'], 1.0)
        finally:
            pd.ExcelFile = original_excel_file

    def test_load_config_file_facilities_value_error(self):
        class MockFile:
            def seek(self, pos): pass
        original_excel_file = pd.ExcelFile

        def mock_excel_file(file, engine=None):
            class FakeExcel:
                sheet_names = ['Wells', 'Facilities']

                def parse(self, sheet_name, **kwargs):
                    if sheet_name == 'Wells':
                        return pd.DataFrame({'Well': ['W1']})
                    if sheet_name == 'Facilities':
                        return pd.DataFrame({
                            'A': ['Facilities Capex'],
                            'B': ['not_a_float']
                        })
            return FakeExcel()
        pd.ExcelFile = mock_excel_file
        try:
            data, error = logic_io.load_config_file(MockFile())
            self.assertEqual(data['cfg_facs'], 0.0)
        finally:
            pd.ExcelFile = original_excel_file

    def test_load_config_file_facilities_old_format(self):
        test_file = "test_facilities_old.xlsx"
        with pd.ExcelWriter(test_file, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(
                writer, sheet_name='Wells', index=False)
            pd.DataFrame({
                0: ['Other', 'Facilities Capex'],
                1: [100, 500]
            }).to_excel(
                writer, sheet_name='facilities', index=False, header=False)

        class MockFile:
            def __init__(self, path):
                self._f = open(path, 'rb')

            def read(self, *args): return self._f.read(*args)
            def seek(self, *args): return self._f.seek(*args)
            def close(self): self._f.close()
            def __getattr__(self, name): return getattr(self._f, name)

        mock_f = MockFile(test_file)
        try:
            data, error = logic_io.load_config_file(mock_f)
            self.assertEqual(data['cfg_facs'], 500.0)
        finally:
            mock_f.close()
            if os.path.exists(test_file):
                os.remove(test_file)

    def test_load_config_file_facilities_parse_warning(self):
        class MockFile:
            def seek(self, pos): pass
        original_excel_file = pd.ExcelFile

        def mock_excel_file(file, engine=None):
            class FakeExcel:
                sheet_names = ['Wells', 'Facilities']

                def parse(self, sheet_name, **kwargs):
                    if sheet_name == 'Wells':
                        return pd.DataFrame({'Well': ['W1']})
                    if sheet_name == 'Facilities':
                        raise ValueError("Facilities parse warning")
            return FakeExcel()
        pd.ExcelFile = mock_excel_file
        try:
            data, error = logic_io.load_config_file(MockFile())
            self.assertEqual(data['cfg_facs'], 0.0)
        finally:
            pd.ExcelFile = original_excel_file

    def test_load_config_file_facilities_item_fallback(self):
        test_file = "test_facilities_item.xlsx"
        with pd.ExcelWriter(test_file, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(
                writer, sheet_name='Wells', index=False)
            pd.DataFrame({
                'Month': [1],
                'Capex': [100]
            }).to_excel(writer, sheet_name='facilities', index=False)

        class MockFile:
            def __init__(self, path):
                self._f = open(path, 'rb')

            def read(self, *args): return self._f.read(*args)
            def seek(self, *args): return self._f.seek(*args)
            def close(self): self._f.close()
            def __getattr__(self, name): return getattr(self._f, name)

        mock_f = MockFile(test_file)
        try:
            data, error = logic_io.load_config_file(mock_f)
            self.assertEqual(
                data['cfg_facs_profile']['Item'].iloc[0], 'Item 0')
        finally:
            mock_f.close()
            if os.path.exists(test_file):
                os.remove(test_file)

    def test_load_config_file_profile_source_sheet(self):
        test_file = "test_profile_parsing.xlsx"
        source_file = "test_profile_source.xlsx"
        with pd.ExcelWriter(test_file, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(
                writer, sheet_name='Wells', index=False)
            pd.DataFrame({
                'Profile': ['P1', 'P2', 'P3', 'P4'],
                'Source_File': [source_file, f"{source_file}|Sheet1",
                                'missing.xlsx', source_file],
                'Sheet': ['1', None, None, 'MissingSheet'],
            }).to_excel(writer, sheet_name='profile_config', index=False)
        with pd.ExcelWriter(source_file, engine='xlsxwriter') as src_writer:
            pd.DataFrame({'Date': ['2022-01-01']}).to_excel(
                src_writer, sheet_name='1', index=False)
            pd.DataFrame({'Date': ['2022-01-01']}).to_excel(
                src_writer, sheet_name='Sheet1', index=False)

        class MockFile:
            def __init__(self, path):
                self._f = open(path, 'rb')

            def read(self, *args): return self._f.read(*args)
            def seek(self, *args): return self._f.seek(*args)
            def close(self): self._f.close()
            def __getattr__(self, name): return getattr(self._f, name)
        mock_f = MockFile(test_file)
        try:
            import logic_units
            original_normalize = logic_units.normalize_profile

            def fail_normalize(df, cfg):
                raise ValueError("Norm Err")
            logic_units.normalize_profile = fail_normalize
            try:
                data, error = logic_io.load_config_file(mock_f)
            finally:
                logic_units.normalize_profile = original_normalize
            errors = str(data.get('load_errors', []))
            self.assertIn("File not found: missing.xlsx", errors)
            self.assertIn("config warning: Norm Err", errors)
        finally:
            mock_f.close()
            if os.path.exists(test_file):
                os.remove(test_file)
            if os.path.exists(source_file):
                os.remove(source_file)

    def test_load_config_file_profile_config_parse_error(self):
        class MockFile:
            def seek(self, pos): pass
        original_excel_file = pd.ExcelFile

        def mock_excel_file(file, engine=None):
            class FakeExcel:
                sheet_names = ['Wells', 'profile_config']

                def parse(self, sheet_name, **kwargs):
                    if sheet_name == 'Wells':
                        return pd.DataFrame({'Well': ['W1']})
                    if sheet_name == 'profile_config':
                        raise ValueError("Profile parse error")
            return FakeExcel()
        pd.ExcelFile = mock_excel_file
        try:
            data, error = logic_io.load_config_file(MockFile())
            self.assertTrue(any("Profile config sheet parse error" in e
                                for e in data['load_errors']))
        finally:
            pd.ExcelFile = original_excel_file

    def test_load_config_file_unexpected_loader_error(self):
        original_excel_file = pd.ExcelFile

        def mock_excel_file(file, engine=None):
            class FakeExcel:
                @property
                def sheet_names(self):
                    raise RuntimeError("Outer crash")
            return FakeExcel()
        pd.ExcelFile = mock_excel_file
        try:
            class DummyFile:
                def seek(self, pos): pass
            data, error = logic_io.load_config_file(DummyFile())
            self.assertIn("Unexpected Loader Error: Outer crash", error)
        finally:
            pd.ExcelFile = original_excel_file

    def test_load_config_file_profile_source_not_found_cache(self):
        test_file = "test_profile_not_found_cache.xlsx"
        with pd.ExcelWriter(test_file, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(
                writer, sheet_name='Wells', index=False)
            pd.DataFrame({
                'Profile': ['P1'],
                'Source_File': ['test_cache_miss.xlsx'],
                'Sheet': ['1']
            }).to_excel(writer, sheet_name='profile_config', index=False)

        class MockFile:
            def __init__(self, path):
                self._f = open(path, 'rb')

            def read(self, *args): return self._f.read(*args)
            def seek(self, *args): return self._f.seek(*args)
            def close(self): self._f.close()
            def __getattr__(self, name): return getattr(self._f, name)

        original_executor = concurrent.futures.ThreadPoolExecutor

        class MockExecutor:
            def __enter__(self): return self
            def __exit__(self, *args): pass

            def submit(self, fn, *args, **kwargs):
                class DummyFuture:
                    def result(self): return args[0], None, None
                return DummyFuture()

        concurrent.futures.ThreadPoolExecutor = MockExecutor
        original_as_completed = concurrent.futures.as_completed

        def mock_as_completed(futures): return futures
        concurrent.futures.as_completed = mock_as_completed

        mock_f = MockFile(test_file)
        try:
            data, error = logic_io.load_config_file(mock_f)
            self.assertIn("Source not found in cache for 'P1'",
                          str(data['load_errors']))
        finally:
            concurrent.futures.ThreadPoolExecutor = original_executor
            concurrent.futures.as_completed = original_as_completed
            mock_f.close()
            if os.path.exists(test_file):
                os.remove(test_file)

    def test_convert_df_to_excel_pivot_gas_error(self):
        res_df = pd.DataFrame({
            'Step': [1, 1],
            'Well': ['W1', 'W1'],
            'Actual_Gas': [10, 20]
        })
        excel_bytes = logic_io.convert_df_to_excel(res_df)
        self.assertIsInstance(excel_bytes, bytes)
