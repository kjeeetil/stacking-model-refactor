import unittest
import pandas as pd
import io
import unittest.mock
import logic_io
import concurrent.futures

class FakeFuture(concurrent.futures.Future):
    def __init__(self, fn, *args, **kwargs):
        super().__init__()
        try:
            res = fn(*args, **kwargs)
            self.set_result(res)
        except Exception as e:
            self.set_exception(e)

class FakeExecutor(concurrent.futures.Executor):
    def submit(self, fn, /, *args, **kwargs):
        return FakeFuture(fn, *args, **kwargs)

class TestLogicIOFacs(unittest.TestCase):
    @unittest.mock.patch('pandas.ExcelFile')
    def test_load_config_file_facilities_missing_item_col(self, mock_excel_file):
        mock_xl = unittest.mock.MagicMock()
        mock_xl.sheet_names = ['wells', 'facilities']
        def parse_side_effect(sheet_name, header=None, **kwargs):
            if sheet_name == 'wells': return pd.DataFrame({'Well': ['A']})
            elif sheet_name == 'facilities':
                if header is None:
                    # Provide an empty DataFrame so header_idx is set correctly,
                    # wait, logic_io checks `if any('month' in s ... )` to find header_idx
                    # Let's return the row that matches 'month' and 'capex'
                    return pd.DataFrame({0: ['Month'], 1: ['Capex ($MM)']})
                else:
                    return pd.DataFrame({'Month': [1, 2], 'Capex ($MM)': [100, 200]}) # NO 'item' col
        mock_xl.parse.side_effect = parse_side_effect
        mock_excel_file.return_value = mock_xl

        file = io.BytesIO(b"fake")
        data, err = logic_io.load_config_file(file)
        self.assertIn('Item', data['cfg_facs_profile'].columns)
        self.assertEqual(data['cfg_facs_profile']['Item'].iloc[0], "Item 0")

    @unittest.mock.patch('pandas.ExcelFile')
    def test_load_config_file_facilities_legacy_format_exact(self, mock_excel_file):
        mock_xl = unittest.mock.MagicMock()
        mock_xl.sheet_names = ['wells', 'facilities']
        def parse_side_effect(sheet_name, header=None, **kwargs):
            if sheet_name == 'wells': return pd.DataFrame({'Well': ['A']})
            elif sheet_name == 'facilities':
                if header is None:
                    return pd.DataFrame({0: ['Facilities Capex ($MM)']})
                else:
                    return pd.DataFrame({'Item': ['Facilities Capex ($MM)'], 'Value': [500]})
        mock_xl.parse.side_effect = [
            pd.DataFrame({'Well': ['A']}), # Wells
            pd.DataFrame({0: ['Facilities Capex ($MM)']}), # Facilities first check
            pd.DataFrame({'Item': ['Facilities Capex ($MM)'], 'Value': [500]}) # Legacy fetch
        ]
        mock_excel_file.return_value = mock_xl

        file = io.BytesIO(b"fake")
        data, err = logic_io.load_config_file(file)
        self.assertEqual(data['cfg_facs'], 500.0)

    @unittest.mock.patch('pandas.ExcelFile')
    def test_load_config_file_network_success(self, mock_excel_file):
        mock_xl = unittest.mock.MagicMock()
        mock_xl.sheet_names = ['wells', 'network']
        def parse_side_effect(sheet_name, **kwargs):
            if sheet_name == 'wells': return pd.DataFrame({'Well': ['A']})
            elif sheet_name == 'network': return pd.DataFrame({'id': ['N1'], 'name': ['Net 1'], 'parent': [None], 'lim_oil': [1], 'lim_wat': [1], 'lim_liq': [1], 'lim_gas': [1], 'lim_sink': [0], 'wells': ['A']})
        mock_xl.parse.side_effect = parse_side_effect
        mock_excel_file.return_value = mock_xl
        file = io.BytesIO(b"fake")
        data, err = logic_io.load_config_file(file)
        self.assertIsNone(err)
        self.assertEqual(data['network'][0]['id'], 'N1')

    def test_convert_df_to_excel_no_actual_gas(self):
        df = pd.DataFrame({'Step': [1], 'Well': ['A'], 'Actual_Oil': [100], 'Actual_Wat': [50]})
        res = logic_io.convert_df_to_excel(df)
        self.assertIsInstance(res, bytes)

    def test_convert_df_to_excel_wat_error(self):
        res_df = pd.DataFrame({'Step': [1, 1], 'Well': ['W1', 'W1'], 'Actual_Oil': [100, 100], 'Actual_Wat': [0, 0], 'Actual_Gas': [10, 10]})
        excel_bytes = logic_io.convert_df_to_excel(res_df)
        self.assertIsInstance(excel_bytes, bytes)

if __name__ == '__main__':
    unittest.main()
