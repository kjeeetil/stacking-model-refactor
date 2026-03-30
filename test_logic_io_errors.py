import unittest
import pandas as pd
import io
import os
import logic_io

class TestLogicIOErrors(unittest.TestCase):
    def test_load_config_file_errors(self):
        import unittest.mock as mock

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

        # 3. Test openpyxl fallback
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
        output.seek(0)

        orig_excel_file = pd.ExcelFile
        def mock_excel_file(file, engine):
            if engine == 'calamine':
                raise Exception("calamine error")
            return orig_excel_file(file, engine=engine)

        with mock.patch('pandas.ExcelFile', side_effect=mock_excel_file):
            data, err = logic_io.load_config_file(output)
            self.assertIsNotNone(data)
            self.assertIn("⚠️ Optimized Excel loader (calamine) failed", data['warnings'][0])

        # 4. Test missing sheet map exception handling (Wells, Network, Economics, Facilities)
        # 4a. Error reading Wells
        orig_parse = pd.ExcelFile.parse
        def mock_parse_error(self, sheet_name, **kwargs):
            if str(sheet_name).lower() == 'wells':
                raise Exception("wells parse error")
            return orig_parse(self, sheet_name, **kwargs)

        with mock.patch.object(pd.ExcelFile, 'parse', new=mock_parse_error):
            output.seek(0)
            data, err = logic_io.load_config_file(output)
            self.assertIsNotNone(err)
            self.assertIn("Error reading 'Wells'", err)

        # 4b. Error reading Network
        def mock_parse_network_error(self, sheet_name, **kwargs):
            if str(sheet_name).lower() == 'network':
                raise Exception("network parse error")
            return orig_parse(self, sheet_name, **kwargs)

        output2 = io.BytesIO()
        with pd.ExcelWriter(output2, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({'id': ['N1']}).to_excel(writer, sheet_name='Network', index=False)
        output2.seek(0)

        with mock.patch.object(pd.ExcelFile, 'parse', new=mock_parse_network_error):
            data, err = logic_io.load_config_file(output2)
            self.assertIsNotNone(err)
            self.assertIn("Error parsing 'Network'", err)

        # 4c. Economics exception handling
        output3 = io.BytesIO()
        with pd.ExcelWriter(output3, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({'Param': ['Availability (%)', 'Oil Price', 'NonExistent'], 'Value': ['invalid_float', 'invalid_float2', None]}).to_excel(writer, sheet_name='Economics', index=False)
        output3.seek(0)
        # Should gracefully handle invalid float
        data, err = logic_io.load_config_file(output3)
        self.assertIsNotNone(data)
        self.assertEqual(data['cfg_econ']['availability'], 1.0) # falls back to 1.0
        self.assertEqual(data['cfg_econ']['oil_price'], 70) # default value when string

        # Completely invalid economics dataframe
        def mock_parse_econ_error(self, sheet_name, **kwargs):
            if str(sheet_name).lower() == 'economics':
                raise Exception("econ error")
            return orig_parse(self, sheet_name, **kwargs)

        with mock.patch.object(pd.ExcelFile, 'parse', new=mock_parse_econ_error):
            output3.seek(0)
            data, err = logic_io.load_config_file(output3)
            self.assertIsNotNone(data)

        # 4d. Facilities fallback formats
        # Format 1: Header with Month and Capex but no Item
        output4 = io.BytesIO()
        with pd.ExcelWriter(output4, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({'Month': [1], 'Capex': [100]}).to_excel(writer, sheet_name='Facilities', index=False)
        output4.seek(0)
        data, err = logic_io.load_config_file(output4)
        self.assertIsNotNone(data)
        self.assertEqual(data['cfg_facs_profile'].iloc[0]['Item'], "Item 0")

        # Format 2: Old static fallback format without header but with "facilities capex"
        output5 = io.BytesIO()
        with pd.ExcelWriter(output5, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
            # 2 columns
            pd.DataFrame({
                'Col1': ['Other', 'Facilities Capex Invalid', 'Facilities Capex', 'Empty_val'],
                'Col2': [100, 'bad', 50, None],
            }).to_excel(writer, sheet_name='Facilities', header=False, index=False)
        output5.seek(0)
        data, err = logic_io.load_config_file(output5)
        self.assertIsNotNone(data)
        self.assertEqual(data['cfg_facs'], 50.0)

        # Empty fallback exception
        def mock_parse_fac_error(self, sheet_name, **kwargs):
            if str(sheet_name).lower() == 'facilities':
                raise Exception("facilities error")
            return orig_parse(self, sheet_name, **kwargs)

        with mock.patch.object(pd.ExcelFile, 'parse', new=mock_parse_fac_error):
            output5.seek(0)
            data, err = logic_io.load_config_file(output5)
            self.assertIsNotNone(data)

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
        import unittest.mock as mock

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
            'Step': [1, 1], 'Well': ['W1', 'W1'], 'Actual_Oil': [100, 200], 'Actual_Gas': [10, 20]
        })
        res4 = logic_io.convert_df_to_excel(df_dup)
        self.assertIsNotNone(res4)

        # 5. Profile config outer exception (Line 402)
        # Mocking xl.parse('profile_config') to throw an exception
        def mock_parse_profile_config_error(self, sheet_name, **kwargs):
            if str(sheet_name).lower() == 'profile_config':
                raise Exception("profile config error")
            return orig_parse(self, sheet_name, **kwargs)

        output6 = io.BytesIO()
        with pd.ExcelWriter(output6, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({'Profile': ['P1']}).to_excel(writer, sheet_name='Profile_Config', index=False)
        output6.seek(0)

        orig_parse = pd.ExcelFile.parse
        with mock.patch.object(pd.ExcelFile, 'parse', new=mock_parse_profile_config_error):
            data, err = logic_io.load_config_file(output6)
            self.assertIsNotNone(data)
            self.assertTrue(any("Profile config sheet parse error" in e for e in data['load_errors']))

        # 6. Outer unexpected loader error (Line 405)
        # Mock pd.ExcelFile initialization to throw an exception that is not caught by calamine/openpyxl fallback
        # Wait, the fallback catches Exception. So we need to raise it during sheet map processing
        # Wait, line 405 catches exceptions outside the fallback?
        # Let's mock xl.sheet_names to throw an exception
        # We need to properly mock the property to raise the exception upon access
        mock_excel = mock.Mock()
        type(mock_excel).sheet_names = mock.PropertyMock(side_effect=Exception("unexpected loader error"))
        with mock.patch('pandas.ExcelFile', return_value=mock_excel):
            data, err = logic_io.load_config_file("dummy.xlsx")
            self.assertIsNone(data)
            self.assertIn("Unexpected Loader Error", err)
            self.assertIn("unexpected loader error", err)

if __name__ == '__main__':
    unittest.main()
