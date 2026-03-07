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




    def test_load_exceptions(self):
        res, err = logic_io.load_config_file("non_existent_file.xlsx")
        self.assertIsNotNone(err)

    def test_generate_config_file_exceptions(self):
        # Empty missing columns
        session_state = {
            'cfg_wells': pd.DataFrame({'Well': ['W1']}),
            'network': [],
            'cfg_econ': {'oil_price': 70, 'discount': 0.1, 'fixed': 0, 'var_oil': 0, 'var_wat': 0, 'cutoff_years': 20, 'availability': 1.0},
            'cfg_facs': 100.0,
        }
        bytes_out = logic_io.generate_config_file(session_state)
        self.assertIsNotNone(bytes_out)


    def test_load_exceptions2(self):
        class MockFile:
            def __init__(self, path):
                self.name = path
            def read(self, *args):
                raise Exception("Test loader error")
            def seek(self, *args):
                pass

        # Unexpected loader error
        res, err = logic_io.load_config_file(MockFile("dummy.xlsx"))
        self.assertIsNotNone(err)

    def test_generate_config_file_no_profile_col(self):
        session_state = {
            'cfg_wells': pd.DataFrame({'Well': ['W1'], 'File': ['P1']}),
            'network': [{'id': 'FPSO', 'name': 'FPSO', 'wells': ['W1']}],
            'cfg_econ': {'oil_price': 70, 'discount': 0.1, 'fixed': 0, 'var_oil': 0, 'var_wat': 0, 'cutoff_years': 20, 'availability': 1.0},
            'cfg_facs': 100.0,
        }
        bytes_out = logic_io.generate_config_file(session_state)
        self.assertIsNotNone(bytes_out)


    def test_get_data_from_inspector_cache_and_errors(self):
        # 1. Setup Mock Data
        schedule_df = pd.DataFrame({
            'Well': ['W1', 'W2', 'W3', 'W4'],
            'Profile': ['P1', 'P1', 'P_Missing', 'P_Error']
        })

        # Profile 1: Normal
        df1 = pd.DataFrame({
            'Date': pd.date_range('2022-01-01', periods=3, freq='MS'),
            'Oil': [100, 100, 100],
            'Water': [0, 0, 0],
            'Gas': [10, 10, 10]
        })

        # P_Error will be configured but missing some things maybe to trigger exception or qa warnings
        df_err = pd.DataFrame({
            'Date': [pd.Timestamp('2022-01-01')],
            'Oil': [-100]
        })

        inspector_data = {'P1': df1, 'P_Error': df_err}

        inspector_map = {
            'P1': {'Date': 'Date', 'Oil': 'Oil', 'Water': 'Water', 'Gas': 'Gas'},
            'P_Error': {'Date': 'Date', 'Oil': 'Oil'}
        }

        # 2. Run Function
        well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)

        # 3. Assertions
        # W2 uses P1, should hit processed_cache (lines 56-60)
        self.assertEqual(report['W2']['status'], 'OK')

        # W3 missing profile
        self.assertEqual(report['W3']['status'], 'Missing Profile')

        # W4 should have QA warnings
        self.assertIn('qa_warnings', report['W4'])


    def test_load_exceptions3(self):
        class MockFileFallback:
            def __init__(self, path):
                self.name = path
            def read(self, *args):
                pass
            def seek(self, *args):
                pass

        # This will trigger fallback
        res, err = logic_io.load_config_file(MockFileFallback("dummy.xlsx"))
        self.assertIsNotNone(err)

    def test_generate_config_file_empty_state(self):
        session_state = {
            'cfg_wells': pd.DataFrame(),
            'network': [],
            'cfg_econ': {'oil_price': 70, 'discount': 0.1, 'fixed': 0, 'var_oil': 0, 'var_wat': 0, 'cutoff_years': 20, 'availability': 1.0},
            'cfg_facs': 100.0,
            'cfg_facs_profile': pd.DataFrame(),
            'inspector_column_map': {}
        }
        bytes_out = logic_io.generate_config_file(session_state)
        self.assertIsNotNone(bytes_out)


    def test_load_openpyxl_fallback(self):
        # We need an object that throws an exception when calamine tries to read,
        # but is readable by openpyxl, or we mock pd.ExcelFile.
        # It's easier to use a dummy file and cause an exception for the 'calamine' call if we can mock it.
        # But we can also test missing sheet 'Wells' by sending an empty DataFrame map?

        # Test 149-150: error reading 'Wells'
        # To hit except Exception as e: return None, f"Error reading 'Wells': {str(e)}"
        # We need xl.parse(sheet_map['wells']) to fail.
        class MockExcelFile:
            def __init__(self, *args, **kwargs):
                self.sheet_names = ['Wells']
            def parse(self, sheet_name):
                raise Exception("Forced parse error")

        import unittest.mock
        with unittest.mock.patch('pandas.ExcelFile', return_value=MockExcelFile()):
            class MockFile:
                def __init__(self):
                    self.name = 'dummy.xlsx'
                def seek(self, *args):
                    pass

            res, err = logic_io.load_config_file(MockFile())
            self.assertIn("Error reading 'Wells'", err)

    def test_load_facilities_item_value(self):
        # 248-258: hit the "Item", "Value" logic in Facilities sheet
        test_file_fac = "test_fac.xlsx"
        with pd.ExcelWriter(test_file_fac, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1'], 'Profile': ['P1']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({'id': ['FPSO'], 'name': ['FPSO'], 'parent': [None], 'wells': ['W1']}).to_excel(writer, sheet_name='Network', index=False)

            # Facilities with Item and Value only
            pd.DataFrame({
                'Item': ['Facilities Capex ($MM)', 'Other'],
                'Value': [250.0, 10.0]
            }).to_excel(writer, sheet_name='Facilities', index=False)

        class MockFile:
            def __init__(self, path):
                self.path = path
                self.name = path
                self._f = open(path, 'rb')
            def read(self, *args): return self._f.read(*args)
            def seek(self, *args): return self._f.seek(*args)
            def close(self): self._f.close()
            def __getattr__(self, name): return getattr(self._f, name)

        mock_f = MockFile(test_file_fac)
        try:
            data, error = logic_io.load_config_file(mock_f)
            self.assertEqual(data['cfg_facs'], 250.0)
        finally:
            mock_f.close()
            if os.path.exists(test_file_fac): os.remove(test_file_fac)


    def test_load_openpyxl_fallback_success(self):
        class MockFile:
            def __init__(self):
                self.name = 'dummy.xlsx'
            def seek(self, *args): pass
            def read(self, *args): pass

        # Force calamine to fail, and openpyxl to succeed
        import unittest.mock
        original_excel_file = pd.ExcelFile
        def mock_excel_file(file, engine=None):
            if engine == 'calamine':
                raise Exception("calamine fail")
            # For openpyxl, return a valid object that can be queried for sheet_names
            class MockValidExcelFile:
                def __init__(self):
                    self.sheet_names = ['Wells']
                def parse(self, sheet_name):
                    return pd.DataFrame({'Well': ['W1']})
            return MockValidExcelFile()

        with unittest.mock.patch('pandas.ExcelFile', side_effect=mock_excel_file):
            data, err = logic_io.load_config_file(MockFile())
            self.assertIsNone(err)
            self.assertIn("⚠️ Optimized Excel loader (calamine) failed", str(data['warnings']))

    def test_load_openpyxl_fallback_import_error(self):
        class MockFile:
            def __init__(self):
                self.name = 'dummy.xlsx'
            def seek(self, *args): pass
            def read(self, *args): pass

        import unittest.mock
        def mock_excel_file(file, engine=None):
            if engine == 'calamine':
                raise Exception("calamine fail")
            if engine == 'openpyxl':
                raise ImportError("mock import error")

        with unittest.mock.patch('pandas.ExcelFile', side_effect=mock_excel_file):
            data, err = logic_io.load_config_file(MockFile())
            self.assertIn("Missing dependency: openpyxl", err)


if __name__ == '__main__':
    unittest.main()
