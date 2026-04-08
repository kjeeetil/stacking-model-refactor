import unittest
import pandas as pd
import io
import os
import unittest.mock as mock

import logic_io


class TestLogicIOCoverage(unittest.TestCase):

    def test_get_data_from_inspector_branches(self):
        # 56-60: cached valid profile, QA warnings logic, No Data, Missing Profile
        schedule_df = pd.DataFrame([
            {'Well': 'W1', 'Profile': 'P1'},
            {'Well': 'W1_again', 'Profile': 'P1'},  # to hit 56-60 caching
            {'Well': 'W2', 'Profile': 'P2'},       # Profile returning No Data
            {'Well': 'W3', 'Profile': 'P_missing'},  # Missing Profile
        ])

        df_p1 = pd.DataFrame({
            'Unified_Date': ['2025-01-01', '2025-02-01'],
            'Unified_Oil': [100, -200],  # Negative triggers QA warning
            'Unified_Water': [10, 20],
            'Unified_Gas': [5, 10]
        })
        df_p1['Unified_Date'] = pd.to_datetime(df_p1['Unified_Date'])

        df_p2 = pd.DataFrame()

        inspector_data = {
            'P1': df_p1,
            'P2': df_p2
        }

        inspector_map = {
            'P1': {},
            'P2': {}
        }

        def mock_normalize(df, cfg):
            if len(df) == 0:
                return df
            return df

        with mock.patch('logic_io.units.normalize_profile', side_effect=mock_normalize):
            well_data, report = logic_io.get_data_from_inspector(
                schedule_df, inspector_data, inspector_map)

            self.assertIn('W1_again', well_data)
            self.assertEqual(report['W2']['status'], 'No Data')
            self.assertEqual(report['W3']['status'], 'Missing Profile')
            self.assertIn('qa_warnings', report['W1'])

        bad_schedule_df = pd.DataFrame([{'Well': 'W_ERR', 'Profile': 'P1'}])

        with mock.patch('logic_io.units.normalize_profile', side_effect=Exception("Test Error")):
            well_data_err, report_err = logic_io.get_data_from_inspector(
                bad_schedule_df, inspector_data, inspector_map)
            self.assertEqual(report_err['W_ERR']['status'], 'Error')

    @mock.patch('pandas.ExcelFile')
    def test_load_config_fallback_openpyxl(self, mock_excel):
        def fake_init(*args, **kwargs):
            if kwargs.get('engine') == 'calamine':
                raise Exception("Calamine failed")
            mock_xl = mock.MagicMock()
            mock_xl.sheet_names = ['Wells']
            mock_xl.parse.return_value = pd.DataFrame({'Well': ['W1']})
            return mock_xl

        mock_excel.side_effect = fake_init

        file_mock = io.BytesIO(b"dummy")
        data, err = logic_io.load_config_file(file_mock)
        self.assertIsNotNone(data)
        self.assertIsNone(err)
        # Check actual warning message
        self.assertTrue(any("calamine" in w.lower() for w in data['warnings']))

        # 137: ImportError openpyxl
        def fake_init_import_err(*args, **kwargs):
            if kwargs.get('engine') == 'calamine':
                raise Exception("Calamine failed")
            raise ImportError("No module named openpyxl")
        mock_excel.side_effect = fake_init_import_err
        data2, err2 = logic_io.load_config_file(file_mock)
        self.assertIn("openpyxl", err2)

        # 138: other Exception
        def fake_init_err(*args, **kwargs):
            raise Exception("Some other error")
        mock_excel.side_effect = fake_init_err
        data3, err3 = logic_io.load_config_file(file_mock)
        self.assertIn("File format error", err3)

    def test_load_config_sheet_errors(self):
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(
                writer, sheet_name='Wells', index=False)

        with mock.patch('pandas.ExcelFile.parse', side_effect=Exception("Read Error")):
            output.seek(0)
            data, err = logic_io.load_config_file(output)
            self.assertIsNone(data)
            self.assertIn("Error reading 'Wells'", err)

        output2 = io.BytesIO()
        with pd.ExcelWriter(output2, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(
                writer, sheet_name='Wells', index=False)
            pd.DataFrame({'id': ['N1']}).to_excel(
                writer, sheet_name='Network', index=False)

        original_parse = pd.ExcelFile.parse

        def mock_parse(self, sheet_name, **kwargs):
            if sheet_name == 'Wells':
                return original_parse(self, sheet_name, **kwargs)
            if sheet_name == 'Network':
                raise Exception("Net Error")
            return pd.DataFrame()

        with mock.patch('pandas.ExcelFile.parse', autospec=True, side_effect=mock_parse):
            output2.seek(0)
            data2, err2 = logic_io.load_config_file(output2)
            self.assertIsNone(data2)
            self.assertIn("Error parsing 'Network'", err2)

        output3 = io.BytesIO()
        with pd.ExcelWriter(output3, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(
                writer, sheet_name='Wells', index=False)
            pd.DataFrame({'Parameter': ['Availability (%)', 'Oil Price'], 'Value': [
                         'Not_a_number', 70]}).to_excel(writer, sheet_name='Economics', index=False)
            pd.DataFrame({'Item': ['Platform'], 'Capex': [100]}).to_excel(
                writer, sheet_name='Facilities', index=False)

        output3.seek(0)
        data3, err3 = logic_io.load_config_file(output3)
        self.assertIsNotNone(data3)
        self.assertEqual(data3['cfg_econ']['availability'], 1.0)

        output4 = io.BytesIO()
        with pd.ExcelWriter(output4, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(
                writer, sheet_name='Wells', index=False)
            pd.DataFrame({'Item': ['Facilities Capex ($MM)'], 'Value': ['bad_val']}).to_excel(
                writer, sheet_name='Facilities', index=False)
        output4.seek(0)
        data4, err4 = logic_io.load_config_file(output4)
        self.assertEqual(data4['cfg_facs'], 0.0)

    def test_load_config_profile_config(self):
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
        with mock.patch('os.path.exists', return_value=False):
            data, err = logic_io.load_config_file(output)
            self.assertIsNotNone(data)

        output2 = io.BytesIO()
        with pd.ExcelWriter(output2, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(
                writer, sheet_name='Wells', index=False)
            pd.DataFrame({
                'Profile': ['P1'],
                'Source_File': ['dummy.xlsx|Sheet2']
            }).to_excel(writer, sheet_name='Profile_Config', index=False)
        output2.seek(0)

        mock_df = pd.DataFrame({'Bad_Col': [1, 2]})

        original_read_excel = pd.read_excel

        def fake_read_excel(fpath, sheet_name=None):
            if fpath == 'dummy.xlsx':
                return mock_df
            return original_read_excel(fpath, sheet_name=sheet_name)

        with mock.patch('pandas.read_excel', side_effect=fake_read_excel):
            with mock.patch('os.path.exists', return_value=True):
                with mock.patch('logic_io.units.normalize_profile', side_effect=Exception("Normalize Error")):
                    data2, err2 = logic_io.load_config_file(output2)
                    self.assertIsNotNone(data2)
                    self.assertTrue(
                        any("Normalize Error" in e for e in data2['load_errors']))

        original_parse2 = pd.ExcelFile.parse

        def mock_parse2(self, sheet_name, **kwargs):
            if sheet_name.lower() == 'wells':
                return pd.DataFrame({'Well': ['W1']})
            if sheet_name.lower() == 'profile_config':
                raise Exception("Parse error")
            return pd.DataFrame()

        with mock.patch('pandas.ExcelFile.parse', autospec=True, side_effect=mock_parse2):
            output3 = io.BytesIO()
            with pd.ExcelWriter(output3, engine='xlsxwriter') as writer:
                pd.DataFrame({'Well': ['W1']}).to_excel(
                    writer, sheet_name='Wells', index=False)
                pd.DataFrame({'Profile': ['P1']}).to_excel(
                    writer, sheet_name='Profile_Config', index=False)
            output3.seek(0)
            data3, err3 = logic_io.load_config_file(output3)
            self.assertIsNotNone(data3)
            self.assertTrue(
                any("Parse error" in e for e in data3['load_errors']))

    def test_convert_df_to_excel_gas_pivot_error(self):
        df = pd.DataFrame({
            'Step': [1, 1], 'Well': ['W1', 'W1'], 'Actual_Gas': [100, 200]
        })
        res = logic_io.convert_df_to_excel(df)
        self.assertIsNotNone(res)

    def test_unexpected_loader_error(self):
        # Trigger line 405 by making load_config_file crash before it finishes successfully
        # But `pd.ExcelFile` and `try/except Exception as e2:` catches anything inside the init
        # What if we pass something that fails during dictionary initialization?
        # The easiest is passing an object that fails on an operation before the inner try-catch,
        # but there is no operation before `xl = None` and the inner try block.
        # Let's mock a function that is definitely called inside the main outer try, AFTER the inner block.
        # E.g. `pd.DataFrame.iterrows` or something similar, or `pd.ExcelFile.sheet_names` but that was hard.
        # How about patching `isinstance` locally if it's called?
        # Actually `sheet_map = {s.lower().strip(): s for s in xl.sheet_names}` is a good candidate.
        # Let's mock `xl.sheet_names` to raise an error.

        # We need `xl` to be a mocked object returned from `pd.ExcelFile`
        with mock.patch('pandas.ExcelFile') as mock_excel:
            mock_instance = mock.MagicMock()
            type(mock_instance).sheet_names = mock.PropertyMock(
                side_effect=Exception("Top level error"))
            mock_excel.return_value = mock_instance

            file_mock = io.BytesIO(b"dummy")
            data, err = logic_io.load_config_file(file_mock)
            self.assertIsNone(data)
            self.assertIn("Unexpected Loader Error", err)

    def test_source_not_found_in_cache(self):
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(
                writer, sheet_name='Wells', index=False)
            pd.DataFrame({
                'Profile': ['P1'],
                'Source_File': ['file.xlsx']
            }).to_excel(writer, sheet_name='Profile_Config', index=False)
        output.seek(0)

        with mock.patch('concurrent.futures.ThreadPoolExecutor') as MockExecutor:
            mock_executor_instance = mock.MagicMock()
            MockExecutor.return_value.__enter__.return_value = mock_executor_instance
            mock_executor_instance.submit.return_value = None

            with mock.patch('concurrent.futures.as_completed', return_value=[]):
                data, err = logic_io.load_config_file(output)
                self.assertIsNotNone(data)
                self.assertTrue(any("not found in cache" in str(e)
                                for e in data['load_errors']))

    def test_availability_in_inspector(self):
        schedule_df = pd.DataFrame([{'Well': 'W1', 'Profile': 'P1'}])

        df_p1 = pd.DataFrame({
            'Unified_Date': ['2025-01-01', '2025-02-01'],
            'Unified_Oil': [100, 200],
            'Unified_Water': [10, 20],
            'Unified_Gas': [5, 10],
            'Availability_Raw': ['90%', '90%']
        })
        df_p1['Unified_Date'] = pd.to_datetime(df_p1['Unified_Date'])

        inspector_data = {'P1': df_p1}
        inspector_map = {'P1': {}}

        def mock_normalize(df, cfg):
            return df

        with mock.patch('logic_io.units.normalize_profile', side_effect=mock_normalize):
            with mock.patch('logic_io.logic_qa.check_profile_quality', return_value={'status': 'OK'}):
                well_data, report = logic_io.get_data_from_inspector(
                    schedule_df, inspector_data, inspector_map)
                self.assertIn('Availability_Raw', well_data['W1'].columns)
                self.assertEqual(
                    well_data['W1']['Availability_Raw'].iloc[0], '90%')

    def test_economics_parsing_exception(self):
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(
                writer, sheet_name='Wells', index=False)
            pd.DataFrame({'Param': ['A', 'A'], 'Value': [1, 2]}).to_excel(
                writer, sheet_name='Economics', index=False)

        original_parse = pd.ExcelFile.parse

        def mock_parse_2(self, sheet_name, **kwargs):
            if sheet_name.lower() == 'economics':
                raise Exception("Economics Error")
            return original_parse(self, sheet_name, **kwargs)

        with mock.patch('pandas.ExcelFile.parse', autospec=True, side_effect=mock_parse_2):
            output.seek(0)
            data, err = logic_io.load_config_file(output)
            self.assertIsNotNone(data)
            self.assertEqual(data['cfg_econ']['oil_price'], 70)

    def test_facilities_parsing(self):
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(
                writer, sheet_name='Wells', index=False)
            fac_df = pd.DataFrame([
                ['Some info', 'More info'],
                ['Month', 'Capex'],
                [1, 100],
                [2, 200]
            ])
            fac_df.to_excel(writer, sheet_name='Facilities',
                            header=False, index=False)

        output.seek(0)
        data, err = logic_io.load_config_file(output)
        self.assertIsNotNone(data)
        self.assertFalse(data['cfg_facs_profile'].empty)
        self.assertEqual(data['cfg_facs'], 300)

        original_parse = pd.ExcelFile.parse

        def mock_parse_3(self, sheet_name, **kwargs):
            if sheet_name.lower() == 'facilities':
                raise Exception("Facilities Error")
            return original_parse(self, sheet_name, **kwargs)

        output2 = io.BytesIO()
        with pd.ExcelWriter(output2, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(
                writer, sheet_name='Wells', index=False)
            fac_df.to_excel(writer, sheet_name='Facilities',
                            header=False, index=False)

        with mock.patch('pandas.ExcelFile.parse', autospec=True, side_effect=mock_parse_3):
            output2.seek(0)
            data2, err2 = logic_io.load_config_file(output2)
            self.assertIsNotNone(data2)
            self.assertEqual(data2['cfg_facs'], 0.0)

    def test_generate_config_file_facs_profile(self):
        session_state = {
            'cfg_wells': pd.DataFrame({'Well': ['W1'], 'Profile': ['P1']}),
            'network': [{'id': 'N1', 'wells': ['W1']}],
            'cfg_econ': {'oil_price': 50, 'discount': 0.1, 'fixed': 0, 'var_oil': 0, 'var_wat': 0, 'cutoff_years': 20, 'availability': 1.0},
            'cfg_facs': 100,
            'cfg_facs_profile': pd.DataFrame({'Month': [1], 'Capex': [100]})
        }
        res = logic_io.generate_config_file(session_state)
        self.assertIsNotNone(res)

    def test_convert_df_to_excel_deferment(self):
        df_res = pd.DataFrame(
            {'Step': [1], 'Well': ['W1'], 'Actual_Oil': [100]})
        df_def = pd.DataFrame({'Log': ['Some issue']})
        res = logic_io.convert_df_to_excel(df_res, deferment_df=df_def)
        self.assertIsNotNone(res)

    def test_templates(self):
        res1 = logic_io.get_template_config()
        self.assertIsNotNone(res1)
        res2 = logic_io.get_well_template()
        self.assertIsNotNone(res2)

    def test_missing_well_column(self):
        # A schedule_df without a 'Well' column but with a 'Profile' column
        schedule_df = pd.DataFrame({'Profile': ['P1']})
        schedule_df.index = ['Row_0']  # to test idx_val mapping

        inspector_data = {'P1': pd.DataFrame()}
        inspector_map = {'P1': {}}

        well_data, report = logic_io.get_data_from_inspector(
            schedule_df, inspector_data, inspector_map)

        self.assertIn('Row_0', report)
        self.assertEqual(report['Row_0']['status'], 'No Data')


if __name__ == '__main__':
    unittest.main()
