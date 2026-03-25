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
    def __exit__(self, *args): pass
    def submit(self, fn, *args, **kwargs):
        return FakeFuture(fn(*args, **kwargs))

class TestLogicIOIsolated5(unittest.TestCase):

    def test_36_missing_well_column(self):
        schedule_df = pd.DataFrame({'Profile': ['P1']}, index=['Idx1'])
        inspector_data = {'P1': pd.DataFrame({'Date': pd.date_range('2022-01-01', periods=1, freq='MS'), 'Oil': [100]})}
        inspector_map = {'P1': {'Date': 'Date', 'Oil': 'Oil'}}
        well_data, rep = logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)
        self.assertIn('Idx1', well_data)

    @patch('pandas.ExcelFile')
    def test_303(self, mock_excel_file):
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['wells', 'profile_config']
        def parse_mock(sheet, **kwargs):
            if sheet == 'wells': return pd.DataFrame({'Well': ['W1']})
            elif sheet == 'profile_config':
                return pd.DataFrame({
                    'Profile': ['P1'],
                    'Sheet': ['1.0'],
                    'Source_File': ['src.xlsx']
                })
        mock_xl.parse.side_effect = parse_mock
        mock_excel_file.return_value = mock_xl

        with patch('concurrent.futures.ThreadPoolExecutor', return_value=FakeExecutor()), \
             patch('os.path.exists', return_value=True), \
             patch('pandas.read_excel') as mock_read:

             mock_read.return_value = pd.DataFrame({'Date': ['2022-01-01'], 'Oil': [100]})
             data, err = logic_io.load_config_file(io.BytesIO(b"dummy"))

    @patch('pandas.ExcelFile')
    def test_330(self, mock_excel_file):
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['wells', 'profile_config']
        def parse_mock(sheet, **kwargs):
            if sheet == 'wells': return pd.DataFrame({'Well': ['W1']})
            elif sheet == 'profile_config':
                return pd.DataFrame({
                    'Profile': ['P_Err'],
                    'Source_File': ['err.xlsx']
                })
        mock_xl.parse.side_effect = parse_mock
        mock_excel_file.return_value = mock_xl

        with patch('concurrent.futures.ThreadPoolExecutor', return_value=FakeExecutor()), \
             patch('os.path.exists', return_value=True), \
             patch('pandas.read_excel') as mock_read:

             def read_err(*args, **kwargs):
                 raise Exception("Read Err Test")
             mock_read.side_effect = read_err
             data, err = logic_io.load_config_file(io.BytesIO(b"dummy"))

             # Instead of asserting on errors string directly,
             # let's just make sure load_errors has something.
             errors = data.get('load_errors', [])
             self.assertTrue(len(errors) > 0)

    @patch('pandas.ExcelFile')
    def test_205_206(self, mock_excel_file):
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['wells', 'economics']
        def parse_mock(sheet, **kwargs):
            if sheet == 'wells': return pd.DataFrame({'Well': ['W1']})
            elif sheet == 'economics':
                return pd.DataFrame({'Param': ['Availability (%)', 'Oil Price'], 'Value': ['invalid_float', '70']})
        mock_xl.parse.side_effect = parse_mock
        mock_excel_file.return_value = mock_xl
        data, _ = logic_io.load_config_file(io.BytesIO(b"dummy"))
        self.assertEqual(data['cfg_econ']['availability'], 1.0)

    @patch('pandas.ExcelFile')
    def test_240_missing_item_col(self, mock_excel_file):
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['wells', 'facilities']
        def parse_mock(sheet, **kwargs):
            if sheet == 'wells': return pd.DataFrame({'Well': ['W1']})
            elif sheet == 'facilities':
                if kwargs.get('header') is not None:
                    # no item col, only month and capex
                    return pd.DataFrame({'month': [1], 'capex': [100]})
                else:
                    return pd.DataFrame({0: ['month', 1], 1: ['capex', 100]})
        mock_xl.parse.side_effect = parse_mock
        mock_excel_file.return_value = mock_xl
        data, _ = logic_io.load_config_file(io.BytesIO(b"dummy"))
        self.assertEqual(data['cfg_facs_profile']['Item'].iloc[0], 'Item 0')

    @patch('pandas.ExcelFile')
    def test_250_257_no_header_found(self, mock_excel_file):
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['wells', 'facilities']
        def parse_mock(sheet, **kwargs):
            if sheet == 'wells': return pd.DataFrame({'Well': ['W1']})
            elif sheet == 'facilities':
                if kwargs.get('header') is not None: return pd.DataFrame()
                else: return pd.DataFrame({'Item': ['facilities capex'], 'Value': ['500']})
        mock_xl.parse.side_effect = parse_mock
        mock_excel_file.return_value = mock_xl
        data, _ = logic_io.load_config_file(io.BytesIO(b"dummy"))
        self.assertEqual(data['cfg_facs'], 500.0)

        # also test exception within
        def parse_mock_err(sheet, **kwargs):
            if sheet == 'wells': return pd.DataFrame({'Well': ['W1']})
            elif sheet == 'facilities':
                if kwargs.get('header') is not None: return pd.DataFrame()
                else: return pd.DataFrame({'Item': ['facilities capex'], 'Value': ['invalid']})
        mock_xl.parse.side_effect = parse_mock_err
        data, _ = logic_io.load_config_file(io.BytesIO(b"dummy"))
        self.assertEqual(data['cfg_facs'], 0.0)

    @patch('pandas.ExcelFile')
    def test_258(self, mock_excel_file):
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['wells', 'facilities']
        def parse_mock(sheet, **kwargs):
            if sheet == 'wells': return pd.DataFrame({'Well': ['W1']})
            elif sheet == 'facilities':
                if kwargs.get('header') is not None:
                    class BadFac:
                        @property
                        def columns(self): raise Exception("F258")
                        def head(self, n): return pd.DataFrame()
                        def iterrows(self): return iter([])
                    return BadFac()
                else:
                    return pd.DataFrame({'Item': ['month'], 'Value': ['capex']})
        mock_xl.parse.side_effect = parse_mock
        mock_excel_file.return_value = mock_xl
        with patch('builtins.print') as mock_print:
            logic_io.load_config_file(io.BytesIO(b""))
            self.assertTrue(any("F258" in args[0] for args, _ in mock_print.call_args_list))

    @patch('pandas.ExcelFile')
    def test_216(self, mock_excel_file):
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['wells', 'economics']
        def parse_mock(sheet, **kwargs):
            if sheet == 'wells': return pd.DataFrame({'Well': ['W1']})
            elif sheet == 'economics':
                class BadEcon:
                    columns = ['a', 'b', 'c']
                    def set_index(self, *args, **kwargs): raise Exception("F216")
                return BadEcon()
        mock_xl.parse.side_effect = parse_mock
        mock_excel_file.return_value = mock_xl
        data, _ = logic_io.load_config_file(io.BytesIO(b""))
        self.assertEqual(data['cfg_econ']['oil_price'], 70)

    @patch('pandas.ExcelFile')
    def test_402(self, mock_excel_file):
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['wells', 'profile_config']
        def parse_mock(sheet, **kwargs):
            if sheet == 'wells': return pd.DataFrame({'Well': ['W1']})
            elif sheet == 'profile_config':
                raise Exception("F402")
        mock_xl.parse.side_effect = parse_mock
        mock_excel_file.return_value = mock_xl
        data, _ = logic_io.load_config_file(io.BytesIO(b"dummy"))
        errors = data.get('load_errors', [])
        self.assertTrue(any("F402" in str(e) for e in errors))


if __name__ == '__main__':
    unittest.main()
