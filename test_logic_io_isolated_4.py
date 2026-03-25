import unittest
import pandas as pd
import io
import logic_io
from unittest.mock import patch, MagicMock

class FakeFuture:
    def __init__(self, result): self._result = result
    def result(self): return self._result

class TestLogicIOIsolated4(unittest.TestCase):
    @patch('pandas.ExcelFile')
    def test_coverage_profile_358_383_392(self, mock_excel_file):
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['wells', 'profile_config']
        def parse_mock(sheet_name, **kwargs):
            if sheet_name == 'wells': return pd.DataFrame({'Well': ['W1']})
            elif sheet_name == 'profile_config':
                return pd.DataFrame({
                    'Profile': ['P_Pipe', 'P_NormErr', 'P_Miss'],
                    'Sheet': [None, None, None],
                    'Source_File': ['pipe.xlsx | Sheet1', 'norm.xlsx', 'miss.xlsx']
                })
        mock_xl.parse.side_effect = parse_mock
        mock_excel_file.return_value = mock_xl

        class FakeExecutor:
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def submit(self, fn, *args, **kwargs):
                return FakeFuture(fn(*args, **kwargs))

        with patch('concurrent.futures.ThreadPoolExecutor', return_value=FakeExecutor()), \
             patch('os.path.exists', return_value=True), \
             patch('pandas.read_excel', return_value=pd.DataFrame({'A': [1]})), \
             patch('logic_io.units.normalize_profile') as mock_norm:

             def as_completed_mock(futures):
                 res = []
                 for f in futures:
                     key = f.result()[0]
                     if key[0] != 'miss.xlsx':
                         res.append(f)
                 return res

             def norm_effect(df, cfg):
                 if cfg['Source_File'] == 'norm.xlsx':
                     raise Exception("Norm Err 383")
             mock_norm.side_effect = norm_effect

             with patch('concurrent.futures.as_completed', as_completed_mock):
                 data, err = logic_io.load_config_file(io.BytesIO(b"dummy"))

                 errors = data.get('load_errors', [])
                 self.assertTrue(any("Norm Err 383" in e for e in errors))
                 self.assertTrue(any("not found in cache for 'P_Miss'" in e for e in errors))

if __name__ == '__main__':
    unittest.main()
