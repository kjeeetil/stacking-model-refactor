import unittest
import pandas as pd
import io
import logic_io
from unittest.mock import patch, MagicMock

class FakeFuture:
    def __init__(self, result): self._result = result
    def result(self): return self._result

class FakeExecutor:
    def __enter__(self): return self
    def __exit__(self, exc_type, exc_val, exc_tb): pass
    def submit(self, fn, *args, **kwargs):
        return FakeFuture(fn(*args, **kwargs))

class TestLogicIOIsolated3(unittest.TestCase):

    def test_get_data_from_inspector_cache_qa_empty_err(self):
        # 56-60, 109, 113, 114-115, 116-117
        schedule_df = pd.DataFrame({
            'Well': ['W1', 'W2', 'W3', 'W4', 'W5'],
            'Profile': ['P1', 'P1', 'P_Empty', 'P_Miss', 'P_Err']
        })

        df1 = pd.DataFrame({'Date': pd.date_range('2022-01-01', periods=2, freq='MS'), 'Oil': [100, -50]})
        df_empty = pd.DataFrame()

        inspector_data = {'P1': df1, 'P_Empty': df_empty, 'P_Err': df1}
        inspector_map = {'P1': {'Date': 'Date', 'Oil': 'Oil'}, 'P_Empty': {}, 'P_Err': {}}

        # Let's not patch normalize_profile, just let it run. It will naturally hit QA for W1/W2 (-50).
        well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)

        self.assertIn('W1', well_data)
        self.assertIn('W2', well_data)
        self.assertIn('qa_warnings', report['W1'])
        self.assertEqual(report['W3']['status'], 'No Data')
        self.assertEqual(report['W4']['status'], 'Missing Profile')

        # Test 116-117 directly
        with patch('logic_io.units.normalize_profile') as mock_norm:
            mock_norm.side_effect = Exception("Norm Error")
            _, rep2 = logic_io.get_data_from_inspector(schedule_df.iloc[[0]], inspector_data, inspector_map)
            self.assertEqual(rep2['W1']['status'], 'Error')
            self.assertIn('Norm Error', rep2['W1']['details'])

    def test_convert_df_to_excel_gas_pivot_error(self):
        # 473 Gas pivot error
        res_df = pd.DataFrame({
            'Step': [1, 1],
            'Well': ['W1', 'W1'],
            'Actual_Oil': [100, 100],
            'Actual_Wat': [0, 0],
            'Actual_Gas': [10, 10]
        })
        with patch('builtins.print') as mock_print:
            excel_bytes = logic_io.convert_df_to_excel(res_df)
            self.assertTrue(any("Pivot Error (Gas)" in args[0] for args, _ in mock_print.call_args_list))

    @patch('pandas.ExcelFile')
    def test_load_config_errors_1(self, mock_excel_file):
        # 136 calamine fallback, 149 wells parse
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['wells', 'network']

        def parse_mock(sheet, **kwargs):
            if sheet == 'wells': raise Exception("Wells Err")
            elif sheet == 'network': raise Exception("Net Err")

        mock_xl.parse.side_effect = parse_mock

        def side_effect(*args, **kwargs):
            if kwargs.get('engine') == 'calamine': raise Exception("Calamine failed")
            return mock_xl

        mock_excel_file.side_effect = side_effect

        data, err = logic_io.load_config_file(io.BytesIO(b"dummy"))
        self.assertIsNone(data) # It returns None, err!
        self.assertTrue("Error reading 'Wells': Wells Err" in err)

    @patch('pandas.ExcelFile')
    def test_load_config_errors_2(self, mock_excel_file):
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['wells', 'network']
        def parse_mock(sheet, **kwargs):
            if sheet == 'wells': return pd.DataFrame({'Well': ['W1']})
            elif sheet == 'network': raise Exception("Net Err")

        mock_xl.parse.side_effect = parse_mock
        mock_excel_file.return_value = mock_xl

        data, err = logic_io.load_config_file(io.BytesIO(b"dummy"))
        self.assertIsNone(data)
        self.assertTrue("Error parsing 'Network': Net Err" in err)

    @patch('pandas.ExcelFile')
    def test_load_config_unexpected_error(self, mock_excel_file):
        # 405 Outer exception
        mock_xl = MagicMock()
        type(mock_xl).sheet_names = property(lambda self: (_ for _ in ()).throw(Exception("Total fail")))
        mock_excel_file.return_value = mock_xl

        data, err = logic_io.load_config_file(io.BytesIO(b"dummy"))
        self.assertIsNone(data)
        self.assertTrue("Unexpected Loader Error: Total fail" in err)

if __name__ == '__main__':
    unittest.main()
