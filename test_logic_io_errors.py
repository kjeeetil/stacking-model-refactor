import unittest
import pandas as pd
import io
import os
import logic_io

class TestLogicIOErrors(unittest.TestCase):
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
            'Step': [1, 1], 'Well': ['W1', 'W1'], 'Actual_Oil': [100, 200]
        })
        res4 = logic_io.convert_df_to_excel(df_dup)
        self.assertIsNotNone(res4)

if __name__ == '__main__':
    unittest.main()
