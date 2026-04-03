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

    def test_get_data_from_inspector_qa_warning(self):
        # 1. Setup Mock Data
        schedule_df = pd.DataFrame({
            'Well': ['W1', 'W2', 'W3'],
            'Profile': ['P1', 'P2', 'P1']
        })

        # Profile 1: Normal, but negative values to trigger QA Warning
        df1 = pd.DataFrame({
            'Date': pd.date_range('2022-01-01', periods=3, freq='MS'),
            'Oil': [-100, 100, 100],
            'Water': [0, 0, 0],
            'Gas': [10, 10, 10]
        })

        inspector_data = {'P1': df1}

        inspector_map = {
            'P1': {'Date': 'Date', 'Oil': 'Oil',
                   'Water': 'Water', 'Gas': 'Gas'}
        }

        # 2. Run Function
        well_data, report = logic_io.get_data_from_inspector(
            schedule_df, inspector_data, inspector_map)

        # 3. Assertions
        self.assertEqual(report['W1']['status'], 'OK')
        self.assertIn('qa_warnings', report['W1'])
        self.assertEqual(report['W3']['status'], 'OK')
        self.assertTrue(any('Negative' in w for w in report['W1']['qa_warnings']))


    def test_get_data_from_inspector_missing_and_empty(self):
        # 1. Setup Mock Data
        schedule_df = pd.DataFrame({
            'Well': ['W1', 'W2', 'W3'],
            'Profile': ['MissingProf', 'EmptyProf', 'MalformedProf']
        })

        # Empty Profile (no valid data left after normalization)
        df_empty = pd.DataFrame()

        # Malformed Profile (cause exception in units.normalize_profile)
        # normalize_profile raises exception if inputs are completely bad
        # Since logic_units might be robust, we'll try something really bad, or just an object that raises when .copy() or .columns is accessed
        class BadDF:
            def copy(self):
                raise ValueError("Intentional crash")
        df_malformed = BadDF()

        inspector_data = {'EmptyProf': df_empty, 'MalformedProf': df_malformed}
        inspector_map = {'EmptyProf': {}}

        # 2. Run Function
        well_data, report = logic_io.get_data_from_inspector(
            schedule_df, inspector_data, inspector_map)

        # 3. Assertions
        self.assertEqual(report['W1']['status'], 'Missing Profile')
        self.assertEqual(report['W1']['source'], 'MissingProf')

        self.assertEqual(report['W2']['status'], 'No Data')
        self.assertEqual(report['W2']['source'], 'EmptyProf')

        self.assertEqual(report['W3']['status'], 'Error')
        self.assertIn('details', report['W3'])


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


if __name__ == '__main__':
    unittest.main()
