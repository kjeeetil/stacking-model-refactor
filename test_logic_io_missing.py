import unittest
import unittest.mock as mock
import pandas as pd
import logic_io
import io

class TestLogicIOMissing(unittest.TestCase):
    def test_load_config_file_calamine_openpyxl_fallback_error(self):
        output = io.BytesIO()
        with mock.patch('pandas.ExcelFile', side_effect=Exception("Calamine Error")):
            with mock.patch('pandas.ExcelFile', side_effect=Exception("Openpyxl Error")):
                data, err = logic_io.load_config_file(output)
                self.assertIsNone(data)
                self.assertIn("File format error", err)

    def test_load_config_file_econ_parse_issues(self):
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({'Param': ['Dummy'], 'Value': [1]}).to_excel(writer, sheet_name='Economics', index=False)
        output.seek(0)
        data, err = logic_io.load_config_file(output)
        self.assertIsNotNone(data)
        self.assertEqual(data['cfg_econ']['oil_price'], 70)

    def test_load_config_file_facilities_parse_warning(self):
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({'Facilities Capex ($MM)': [1]}).to_excel(writer, sheet_name='Facilities', index=False)
        output.seek(0)
        def mock_parse(sheet_name, *args, **kwargs):
            if sheet_name == 'facilities':
                raise Exception("Mock Facilities Error")
            return pd.DataFrame({'Well': ['W1']})
        with mock.patch('pandas.ExcelFile.parse', side_effect=mock_parse):
            data, err = logic_io.load_config_file(output)
            self.assertIsNotNone(data)
            self.assertEqual(data['cfg_facs'], 0.0)

    def test_load_config_file_profile_config_missing_source(self):
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({
                'Profile': ['P1', 'P2'],
                'Source_File': ['file1.xlsx|Sheet2', 'file2.xlsx'],
                'Sheet': [None, 1.0]
            }).to_excel(writer, sheet_name='profile_config', index=False)
        output.seek(0)
        data, err = logic_io.load_config_file(output)
        self.assertIsNotNone(data)
        self.assertTrue(len(data['load_errors']) > 0)

    def test_load_config_file_profile_config_cache_error(self):
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({
                'Profile': ['P1'],
                'Source_File': ['dummy_not_exist.xlsx']
            }).to_excel(writer, sheet_name='profile_config', index=False)
        output.seek(0)
        data, err = logic_io.load_config_file(output)
        self.assertIsNotNone(data)
        error_logs = [e for e in data['load_errors'] if "Source loading error" in e or "File not found" in e]
        self.assertTrue(len(error_logs) > 0)

    def test_load_config_file_profile_config_parse_error(self):
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({'Profile': ['P1']}).to_excel(writer, sheet_name='profile_config', index=False)
        output.seek(0)
        def mock_parse(sheet_name, *args, **kwargs):
            if sheet_name == 'profile_config':
                raise Exception("Mock Profile Config Error")
            return pd.DataFrame({'Well': ['W1']})
        with mock.patch('pandas.ExcelFile.parse', side_effect=mock_parse):
            data, err = logic_io.load_config_file(output)
            self.assertIsNotNone(data)
            error_logs = [e for e in data['load_errors'] if "Profile config sheet parse error" in e]
            self.assertTrue(len(error_logs) > 0)

    def test_convert_df_to_excel_wat_error(self):
        df_res = pd.DataFrame({
            'Step': [1, 1],
            'Well': ['W1', 'W1'],
            'Actual_Wat': [100, 200]
        })
        res = logic_io.convert_df_to_excel(df_res)
        self.assertIsNotNone(res)

    def test_get_data_from_inspector_missing_cache(self):
        schedule_df = pd.DataFrame({
            'Well': ['W1', 'W2', 'W3'],
            'Profile': ['P1', 'P1', 'P_missing']
        })

        df1 = pd.DataFrame({
            'Date': pd.date_range('2022-01-01', periods=3, freq='MS'),
            'Oil': [100, 100, 100]
        })

        inspector_data = {'P1': df1}
        inspector_map = {'P1': {'Date': 'Date', 'Oil': 'Oil'}}

        well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)
        self.assertIn('W1', well_data)
        self.assertIn('W2', well_data)
        self.assertEqual(report['W3']['status'], 'Missing Profile')

    def test_get_data_from_inspector_qa_warnings(self):
        schedule_df = pd.DataFrame({'Well': ['W_warn', 'W_empty'], 'Profile': ['P_warn', 'P_empty']})
        df_warn = pd.DataFrame({'Date': pd.date_range('2022-01-01', periods=2, freq='MS'), 'Oil': [-100, 100]})
        df_empty = pd.DataFrame({'Date': [], 'Oil': []})

        inspector_data = {'P_warn': df_warn, 'P_empty': df_empty}
        inspector_map = {'P_warn': {'Date': 'Date', 'Oil': 'Oil'}, 'P_empty': {'Date': 'Date', 'Oil': 'Oil'}}

        well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)
        self.assertEqual(report['W_warn']['status'], 'OK')
        self.assertEqual(report['W_empty']['status'], 'No Data')

    def test_get_data_from_inspector_exception(self):
        schedule_df = pd.DataFrame({'Well': ['W_err'], 'Profile': ['P_err']})
        inspector_data = {'P_err': None}
        inspector_map = {'P_err': {}}
        well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)
        self.assertEqual(report['W_err']['status'], 'Error')

    def test_load_config_file_wells_parsing_error(self):
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells')
        output.seek(0)
        with mock.patch('pandas.ExcelFile.parse', side_effect=Exception("Mock Parse Error")):
            data, err = logic_io.load_config_file(output)
            self.assertIsNone(data)
            self.assertIn("Error reading 'Wells'", err)

    def test_load_config_file_network_parsing_error(self):
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({'id': ['FPSO']}).to_excel(writer, sheet_name='Network', index=False)
        output.seek(0)
        def mock_parse(sheet_name, *args, **kwargs):
            if sheet_name == 'network':
                raise Exception("Mock Network Error")
            return pd.DataFrame({'Well': ['W1']})
        with mock.patch('pandas.ExcelFile.parse', side_effect=mock_parse):
            data, err = logic_io.load_config_file(output)
            self.assertIsNone(data)
            self.assertIn("Error parsing 'Network'", err)

if __name__ == '__main__':
    unittest.main()
