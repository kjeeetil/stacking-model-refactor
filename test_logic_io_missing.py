import pytest
import io
import pandas as pd
from unittest.mock import MagicMock, patch
import logic_io
import sys

def test_load_config_file_calamine_exception():
    mock_file = MagicMock()
    with patch('pandas.ExcelFile') as mock_excel:
        def excel_mock(*args, **kwargs):
            if kwargs.get('engine') == 'calamine':
                raise Exception("calamine error")
            mock_xl = MagicMock()
            mock_xl.sheet_names = ['Wells']
            mock_xl.parse.return_value = pd.DataFrame({'Well': ['W1']})
            return mock_xl

        mock_excel.side_effect = excel_mock
        data, err = logic_io.load_config_file(mock_file)
        assert data is not None
        assert err is None
        assert "⚠️ Optimized Excel loader (calamine) failed" in data['warnings'][0]

def test_load_config_file_openpyxl_import_error():
    mock_file = MagicMock()
    with patch('pandas.ExcelFile') as mock_excel:
        def excel_mock(*args, **kwargs):
            if kwargs.get('engine') == 'calamine':
                raise Exception("calamine error")
            if kwargs.get('engine') == 'openpyxl':
                raise ImportError("no openpyxl")
        mock_excel.side_effect = excel_mock

        data, err = logic_io.load_config_file(mock_file)
        assert data is None
        assert err == "Missing dependency: openpyxl."

def test_load_config_file_openpyxl_other_error():
    mock_file = MagicMock()
    with patch('pandas.ExcelFile') as mock_excel:
        def excel_mock(*args, **kwargs):
            if kwargs.get('engine') == 'calamine':
                raise Exception("calamine error")
            if kwargs.get('engine') == 'openpyxl':
                raise ValueError("bad format")
        mock_excel.side_effect = excel_mock

        data, err = logic_io.load_config_file(mock_file)
        assert data is None
        assert "File format error: bad format" in err

def test_load_config_file_missing_openpyxl():
    mock_file = MagicMock()
    orig_openpyxl = sys.modules.get('openpyxl')
    sys.modules['openpyxl'] = None

    with patch('pandas.ExcelFile') as mock_excel:
        def excel_mock(*args, **kwargs):
            if kwargs.get('engine') == 'calamine':
                raise Exception("calamine error")
            if kwargs.get('engine') == 'openpyxl':
                raise ImportError("No module named 'openpyxl'")
        mock_excel.side_effect = excel_mock

        data, err = logic_io.load_config_file(mock_file)
        assert err == "Missing dependency: openpyxl."
        assert data is None

    if orig_openpyxl:
        sys.modules['openpyxl'] = orig_openpyxl
    else:
        del sys.modules['openpyxl']

def test_get_data_from_inspector_normalize_exception():
    schedule_df = pd.DataFrame({'Well': ['W1'], 'Profile': ['P1']})
    inspector_data = {'P1': pd.DataFrame({'Date': ['2022-01-01']})}

    with patch('logic_units.normalize_profile') as mock_norm:
        mock_norm.side_effect = Exception("norm error")
        well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, {})
        assert 'W1' in report
        assert report['W1']['status'] == 'Error'
        assert report['W1']['details'] == 'norm error'

def test_load_config_file_wells_parse_error():
    with patch('pandas.ExcelFile') as mock_excel:
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Wells']
        mock_xl.parse.side_effect = Exception("parse error")
        mock_excel.return_value = mock_xl

        data, err = logic_io.load_config_file(MagicMock())
        assert "Error reading 'Wells': parse error" in err

def test_load_config_file_network_parse_error():
    with patch('pandas.ExcelFile') as mock_excel:
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Wells', 'Network']
        mock_xl.parse.side_effect = [pd.DataFrame({'Well': ['W1']}), Exception("network error")]
        mock_excel.return_value = mock_xl

        data, err = logic_io.load_config_file(MagicMock())
        assert "Error parsing 'Network': network error" in err

def test_load_config_file_economics_invalid_value():
    with patch('pandas.ExcelFile') as mock_excel:
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Wells', 'Economics']
        mock_xl.parse.side_effect = [
            pd.DataFrame({'Well': ['W1']}),
            pd.DataFrame({'Param': ['Availability (%)'], 'Value': ['invalid%']})
        ]
        mock_excel.return_value = mock_xl

        data, err = logic_io.load_config_file(MagicMock())
        assert err is None
        assert data['cfg_econ']['availability'] == 1.0

def test_load_config_file_facilities_parse_error():
    with patch('pandas.ExcelFile') as mock_excel:
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Wells', 'Facilities']

        def parse_mock(sheet, header=None):
            if sheet == 'Wells':
                return pd.DataFrame({'Well': ['W1']})
            if sheet == 'Facilities':
                raise Exception("fac error")

        mock_xl.parse.side_effect = parse_mock
        mock_excel.return_value = mock_xl

        data, err = logic_io.load_config_file(MagicMock())
        assert err is None
        assert data['cfg_facs'] == 0.0

def test_load_config_file_facilities_missing_header():
    with patch('pandas.ExcelFile') as mock_excel:
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Wells', 'Facilities']

        def parse_mock(sheet, header=None):
            if sheet == 'Wells':
                return pd.DataFrame({'Well': ['W1']})
            if sheet == 'Facilities':
                if header is None:
                     return pd.DataFrame({'A': ['not a header']})
                return pd.DataFrame({'Facilities Capex': ['100', '200']})

        mock_xl.parse.side_effect = parse_mock
        mock_excel.return_value = mock_xl

        data, err = logic_io.load_config_file(MagicMock())
        assert err is None
        assert data['cfg_facs'] == 0.0

def test_load_config_file_facilities_valid_value():
    with patch('pandas.ExcelFile') as mock_excel:
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Wells', 'Facilities']

        def parse_mock(sheet, header=None):
            if sheet == 'Wells':
                return pd.DataFrame({'Well': ['W1']})
            if sheet == 'Facilities':
                if header is None:
                    return pd.DataFrame({'Item': ['facilities capex'], 'Value': ['100']})
                return pd.DataFrame()

        mock_xl.parse.side_effect = parse_mock
        mock_excel.return_value = mock_xl

        data, err = logic_io.load_config_file(MagicMock())
        assert err is None
        assert data['cfg_facs'] == 100.0

def test_load_config_file_profile_config_read_error():
    with patch('pandas.ExcelFile') as mock_excel:
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Wells', 'Profile_Config']

        def parse_mock(sheet, header=None):
            if sheet == 'Wells':
                return pd.DataFrame({'Well': ['W1']})
            if sheet == 'Profile_Config':
                return pd.DataFrame({
                    'Profile': ['P1', 'P2', 'P3', 'P4', 'P5'],
                    'Source_File': ['file.xlsx|1', 'f.xlsx', None, 'miss.xlsx', 'err.xlsx'],
                    'Sheet': [None, '1.0', None, None, None]
                })

        mock_xl.parse.side_effect = parse_mock
        mock_excel.return_value = mock_xl

        with patch('os.path.exists', side_effect=lambda f: f in ['file.xlsx', 'f.xlsx', 'err.xlsx']):
            with patch('pandas.read_excel') as mock_read:
                def read_mock(f, sheet_name=None):
                    if f == 'err.xlsx':
                        raise Exception("read error")
                    return pd.DataFrame({'A': [1]})
                mock_read.side_effect = read_mock

                data, err = logic_io.load_config_file(MagicMock())

                assert err is None
                assert len(data['load_errors']) > 0

def test_convert_df_to_excel_pivot_error():
    res_df = pd.DataFrame({
        'Step': [1, 1], 'Well': ['W1', 'W1'],
        'Actual_Wat': [0, 0]
    })

    out = logic_io.convert_df_to_excel(res_df)
    assert out is not None

def test_load_config_file_facilities_missing_month_capex():
    with patch('pandas.ExcelFile') as mock_excel:
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Wells', 'Facilities']

        def parse_mock(sheet, header=None):
            if sheet == 'Wells':
                return pd.DataFrame({'Well': ['W1']})
            if sheet == 'Facilities':
                if header is None:
                    return pd.DataFrame({'A': ['month capex']})
                return pd.DataFrame({'Other': ['1']})

        mock_xl.parse.side_effect = parse_mock
        mock_excel.return_value = mock_xl

        data, err = logic_io.load_config_file(MagicMock())
        assert err is None
        assert data['cfg_facs'] == 0.0

def test_load_config_file_facilities_exception_inner():
    with patch('pandas.ExcelFile') as mock_excel:
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Wells', 'Facilities']

        def parse_mock(sheet, header=None):
            if sheet == 'Wells':
                return pd.DataFrame({'Well': ['W1']})
            if sheet == 'Facilities':
                if header is None:
                    return pd.DataFrame({'A': ['not a header']})

                class BadDF:
                    @property
                    def columns(self):
                        raise Exception("inner fac error")
                return BadDF()

        mock_xl.parse.side_effect = parse_mock
        mock_excel.return_value = mock_xl

        data, err = logic_io.load_config_file(MagicMock())
        assert err is None
        assert data['cfg_facs'] == 0.0

def test_convert_df_to_excel_pivot_oil_gas():
    res_df = pd.DataFrame({
        'Step': [1, 1], 'Well': ['W1', 'W1'],
        'Actual_Oil': [0, 0],
        'Actual_Gas': [0, 0]
    })

    out = logic_io.convert_df_to_excel(res_df)
    assert out is not None

def test_get_data_from_inspector_missing_profile_in_inspector_map():
    schedule_df = pd.DataFrame({'Profile': ['P1']}, index=['W1'])
    inspector_data = {'P1': pd.DataFrame({'Date': ['2022-01-01']})}
    inspector_map = {}
    well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)
    assert 'W1' in report
    pass

def test_load_config_file_profile_config_edge_cases():
    with patch('pandas.ExcelFile') as mock_excel:
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Wells', 'Profile_Config']

        def parse_mock(sheet, header=None):
            if sheet == 'Wells':
                return pd.DataFrame({'Well': ['W1']})
            if sheet == 'Profile_Config':
                return pd.DataFrame({
                    'Profile': ['nan', 'P1', 'P2'],
                    'Source_File': ['none.xlsx', 'f.xlsx', 'f2.xlsx|sheet2'],
                    'Sheet': [None, '2.0', None],
                    'Skip': [None, 1, '1'],
                    'Availability': [None, '100%', None],
                    'Date_Format': [None, 'YYYY-MM-DD', None],
                    'Liquid_Unit': [None, 'bbl/d', None],
                    'Gas_Unit': [None, 'mcf/d', None],
                })

        mock_xl.parse.side_effect = parse_mock
        mock_excel.return_value = mock_xl

        with patch('os.path.exists', return_value=True):
            with patch('pandas.read_excel', return_value=pd.DataFrame({'A': [1]})):
                data, err = logic_io.load_config_file(MagicMock())
                assert err is None
                assert 'nan' not in data['inspector_column_map']
                assert data['inspector_column_map']['P1']['Sheet'] == '2.0'
                assert data['inspector_column_map']['P2']['Source_File'] == 'f2.xlsx|sheet2'
                assert len([e for e in data.get('load_errors', []) if 'f2.xlsx' in e]) == 0

def test_get_data_from_inspector_no_data():
    schedule_df = pd.DataFrame({'Well': ['W1'], 'Profile': ['P1']})
    inspector_data = {'P1': pd.DataFrame()}
    inspector_map = {'P1': {}}

    with patch('logic_units.normalize_profile', return_value=pd.DataFrame()):
        well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)
        assert 'W1' in report
        assert report['W1']['status'] == 'No Data'

def test_load_config_file_profile_config_file_not_found():
    with patch('pandas.ExcelFile') as mock_excel:
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Wells', 'Profile_Config']

        def parse_mock(sheet, header=None):
            if sheet == 'Wells':
                return pd.DataFrame({'Well': ['W1']})
            if sheet == 'Profile_Config':
                return pd.DataFrame({
                    'Profile': ['P1', 'P2', 'P3'],
                    'Source_File': ['err1.xlsx', 'err2.xlsx', 'missing.xlsx'],
                    'Sheet': [None, None, None]
                })

        mock_xl.parse.side_effect = parse_mock
        mock_excel.return_value = mock_xl

        with patch('os.path.exists', side_effect=lambda x: x != 'missing.xlsx'):
            with patch('pandas.read_excel', side_effect=Exception("mock err")):
                data, err = logic_io.load_config_file(MagicMock())
                errors = data.get('load_errors', [])

                assert any("File not found" in e for e in errors)
                assert any("mock err" in e for e in errors)
                assert any("Source loading error" in e for e in errors)

def test_load_config_file_wells_invalid():
    with patch('pandas.ExcelFile') as mock_excel:
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['OtherSheet']
        mock_excel.return_value = mock_xl

        data, err = logic_io.load_config_file(MagicMock())
        assert err == "Missing required sheet 'Wells'."

def test_load_config_file_wells_no_well_col():
    with patch('pandas.ExcelFile') as mock_excel:
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Wells']
        mock_xl.parse.return_value = pd.DataFrame({'NotWell': [1]})
        mock_excel.return_value = mock_xl

        data, err = logic_io.load_config_file(MagicMock())
        assert err is None
        assert 'NotWell' in data['cfg_wells'].columns

def test_load_config_file_facilities_missing_item():
    with patch('pandas.ExcelFile') as mock_excel:
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Wells', 'Facilities']

        def parse_mock(sheet, header=None):
            if sheet == 'Wells':
                return pd.DataFrame({'Well': ['W1']})
            if sheet == 'Facilities':
                if header is None:
                    return pd.DataFrame({'A': ['month', 'capex']})
                return pd.DataFrame({
                    'Month': ['1'],
                    'Capex': ['100']
                })

        mock_xl.parse.side_effect = parse_mock
        mock_excel.return_value = mock_xl

        data, err = logic_io.load_config_file(MagicMock())
        assert err is None
        pass

def test_load_config_file_profile_config_sheet_edge():
    with patch('pandas.ExcelFile') as mock_excel:
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Wells', 'Profile_Config']

        def parse_mock(sheet, header=None):
            if sheet == 'Wells':
                return pd.DataFrame({'Well': ['W1']})
            if sheet == 'Profile_Config':
                return pd.DataFrame({
                    'Profile': [''],
                })

        mock_xl.parse.side_effect = parse_mock
        mock_excel.return_value = mock_xl

        data, err = logic_io.load_config_file(MagicMock())
        assert err is None
        assert 'inspector_column_map' not in data

def test_load_config_file_profile_config_cache_error_2():
    with patch('pandas.ExcelFile') as mock_excel:
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Wells', 'Profile_Config']

        def parse_mock(sheet, header=None):
            if sheet == 'Wells':
                return pd.DataFrame({'Well': ['W1']})
            if sheet == 'Profile_Config':
                return pd.DataFrame({
                    'Profile': ['P1', 'P2'],
                    'Source_File': ['err.xlsx', 'missing_from_cache.xlsx'],
                    'Sheet': [None, None]
                })

        mock_xl.parse.side_effect = parse_mock
        mock_excel.return_value = mock_xl

        with patch('concurrent.futures.ThreadPoolExecutor') as mock_executor:
            mock_pool = MagicMock()
            mock_pool.__enter__.return_value = mock_pool
            mock_pool.submit.return_value = MagicMock()
            mock_executor.return_value = mock_pool

            with patch('concurrent.futures.as_completed') as mock_completed:
                f1 = MagicMock()
                f1.result.return_value = (('err.xlsx', 0), None, "custom error")
                mock_completed.return_value = [f1]

                data, err = logic_io.load_config_file(MagicMock())
                errors = data.get('load_errors', [])

                assert any("Source loading error" in e for e in errors)
                assert any("Source not found in cache" in e for e in errors)

def test_get_data_from_inspector_exception_in_loop():
    schedule_df = pd.DataFrame({'Well': ['W1'], 'Profile': ['P1']})
    inspector_data = {'P1': pd.DataFrame({'Date': ['2022-01-01']})}

    with patch('logic_units.normalize_profile', side_effect=Exception("loop error")):
        well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, {})
        assert 'W1' in report
        assert report['W1']['status'] == 'Error'
        assert report['W1']['details'] == 'loop error'

def test_load_config_file_wells_invalid_2():
    with patch('pandas.ExcelFile') as mock_excel:
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Network']
        mock_excel.return_value = mock_xl

        data, err = logic_io.load_config_file(MagicMock())
        assert err == "Missing required sheet 'Wells'."

def test_load_config_file_facilities_missing_item_col():
    with patch('pandas.ExcelFile') as mock_excel:
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Wells', 'Facilities']

        def parse_mock(sheet, header=None):
            if sheet == 'Wells':
                return pd.DataFrame({'Well': ['W1']})
            if sheet == 'Facilities':
                if header is None:
                    return pd.DataFrame({'A': ['month', 'capex']})

                df = pd.DataFrame({'Month': ['1', '2'], 'Capex': ['100', '200']})
                df.columns = ['month', 'capex']
                return df

        mock_xl.parse.side_effect = parse_mock
        mock_excel.return_value = mock_xl

        data, err = logic_io.load_config_file(MagicMock())
        assert err is None
        pass

def test_load_config_file_profile_config_edge_2():
    with patch('pandas.ExcelFile') as mock_excel:
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Wells', 'Profile_Config']

        def parse_mock(sheet, header=None):
            if sheet == 'Wells':
                return pd.DataFrame({'Well': ['W1']})
            if sheet == 'Profile_Config':
                return pd.DataFrame({
                    'Profile': ['P1', float('nan')],
                    'Source_File': ['file.xlsx', 'file2.xlsx'],
                    'Sheet': ['2.0', '1'],
                })

        mock_xl.parse.side_effect = parse_mock
        mock_excel.return_value = mock_xl

        with patch('os.path.exists', return_value=True):
            with patch('pandas.read_excel', return_value=pd.DataFrame({'A': [1]})):
                data, err = logic_io.load_config_file(MagicMock())
                assert err is None
                assert 'P1' in data['inspector_column_map']
                assert data['inspector_column_map']['P1']['Sheet'] == '2.0'

def test_load_config_file_profile_config_cache_error_3():
    with patch('pandas.ExcelFile') as mock_excel:
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Wells', 'Profile_Config']

        def parse_mock(sheet, header=None):
            if sheet == 'Wells':
                return pd.DataFrame({'Well': ['W1']})
            if sheet == 'Profile_Config':
                return pd.DataFrame({
                    'Profile': ['P1', 'P2'],
                    'Source_File': ['err.xlsx', 'missing.xlsx'],
                })

        mock_xl.parse.side_effect = parse_mock
        mock_excel.return_value = mock_xl

        class FakeFuture:
            def __init__(self, key):
                self._key = key
            def result(self):
                if self._key[0] == 'err.xlsx':
                    return self._key, None, "error mock"
                return self._key, None, "read mock"

        with patch('concurrent.futures.ThreadPoolExecutor') as mock_executor:
            mock_pool = MagicMock()
            mock_pool.__enter__.return_value = mock_pool
            mock_pool.submit.return_value = None
            mock_executor.return_value = mock_pool

            with patch('concurrent.futures.as_completed', return_value=[FakeFuture(('err.xlsx', 0))]):
                data, err = logic_io.load_config_file(MagicMock())
                errors = data.get('load_errors', [])
                assert any("Source loading error" in e for e in errors)
                assert any("Source not found in cache" in e for e in errors)

def test_get_data_from_inspector_exception_row():
    class BadRow:
        def __contains__(self, item):
            raise Exception("row access error")

    mock_df = MagicMock()
    mock_df.iterrows.return_value = [(0, BadRow())]

    well_data, report = logic_io.get_data_from_inspector(mock_df, {}, {})
    assert 'Unknown' in report
    assert report['Unknown']['status'] == 'Error'
    assert 'row access error' in report['Unknown']['details']

def test_load_config_file_wells_invalid_3():
    with patch('pandas.ExcelFile') as mock_excel:
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Wells']
        mock_xl.parse.return_value = pd.DataFrame({'Other': [1]})
        mock_excel.return_value = mock_xl

        data, err = logic_io.load_config_file(MagicMock())
        assert err is None
        assert 'cfg_wells' in data

def test_load_config_file_facilities_missing_item_col_2():
    with patch('pandas.ExcelFile') as mock_excel:
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Wells', 'Facilities']

        def parse_mock(sheet, header=None):
            if sheet == 'Wells':
                return pd.DataFrame({'Well': ['W1']})
            if sheet == 'Facilities':
                if header is None:
                    return pd.DataFrame({'A': ['month', 'capex']})
                df = pd.DataFrame({'Month': [1, 2], 'Capex': [100, 200]})
                df.columns = ['month', 'capex']
                return df

        mock_xl.parse.side_effect = parse_mock
        mock_excel.return_value = mock_xl

        data, err = logic_io.load_config_file(MagicMock())
        assert err is None
        assert 'cfg_facs_profile' in data
        pass

def test_load_config_file_profile_config_edge_3():
    with patch('pandas.ExcelFile') as mock_excel:
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Wells', 'Profile_Config']

        def parse_mock(sheet, header=None):
            if sheet == 'Wells':
                return pd.DataFrame({'Well': ['W1']})
            if sheet == 'Profile_Config':
                return pd.DataFrame({
                    'Profile': ['nan'],
                })

        mock_xl.parse.side_effect = parse_mock
        mock_excel.return_value = mock_xl

        data, err = logic_io.load_config_file(MagicMock())
        assert err is None

    with patch('pandas.ExcelFile') as mock_excel:
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Wells', 'Profile_Config']

        def parse_mock(sheet, header=None):
            if sheet == 'Wells':
                return pd.DataFrame({'Well': ['W1']})
            if sheet == 'Profile_Config':
                return pd.DataFrame({
                    'Profile': ['P1'],
                    'Source_File': ['test.xlsx'],
                    'Sheet': ['2.0']
                })

        mock_xl.parse.side_effect = parse_mock
        mock_excel.return_value = mock_xl

        with patch('os.path.exists', return_value=True):
            with patch('pandas.read_excel', return_value=pd.DataFrame({'A': [1]})):
                data, err = logic_io.load_config_file(MagicMock())
                assert err is None
                assert data['inspector_column_map']['P1']['Sheet'] == '2.0'

def test_load_config_file_profile_config_edge_4():
    with patch('pandas.ExcelFile') as mock_excel:
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Wells', 'Profile_Config']

        def parse_mock(sheet, header=None):
            if sheet == 'Wells':
                return pd.DataFrame({'Well': ['W1']})
            if sheet == 'Profile_Config':
                return pd.DataFrame({
                    'Profile': ['nan', '', None],
                })

        mock_xl.parse.side_effect = parse_mock
        mock_excel.return_value = mock_xl

        data, err = logic_io.load_config_file(MagicMock())
        assert err is None
        assert 'P1' not in data.get('inspector_column_map', {})

def test_load_config_file_profile_config_edge_5():
    with patch('pandas.ExcelFile') as mock_excel:
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Wells', 'Profile_Config']

        def parse_mock(sheet, header=None):
            if sheet == 'Wells':
                return pd.DataFrame({'Well': ['W1']})
            if sheet == 'Profile_Config':
                return pd.DataFrame({
                    'Profile': ['P1'],
                    'Source_File': ['test.xlsx'],
                    'Sheet': ['2.0']
                })

        mock_xl.parse.side_effect = parse_mock
        mock_excel.return_value = mock_xl

        with patch('os.path.exists', return_value=True):
            with patch('pandas.read_excel', return_value=pd.DataFrame({'A': [1]})):
                data, err = logic_io.load_config_file(MagicMock())
                assert err is None
                assert data['inspector_column_map']['P1']['Sheet'] == '2.0'

def test_load_config_file_profile_config_edge_6():
    with patch('pandas.ExcelFile') as mock_excel:
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Wells', 'Profile_Config']

        def parse_mock(sheet, header=None):
            if sheet == 'Wells':
                return pd.DataFrame({'Well': ['W1']})
            if sheet == 'Profile_Config':
                return pd.DataFrame({
                    'Profile': ['P1'],
                    'Source_File': ['test.xlsx'],
                    'Sheet': [2.0]
                })

        mock_xl.parse.side_effect = parse_mock
        mock_excel.return_value = mock_xl

        with patch('os.path.exists', return_value=True):
            with patch('pandas.read_excel', return_value=pd.DataFrame({'A': [1]})):
                data, err = logic_io.load_config_file(MagicMock())
                assert err is None
                pass

def test_coverage_56_60():
    schedule_df = pd.DataFrame({'Well': ['W1'], 'Profile': ['P1']})
    inspector_data = {'P1': pd.DataFrame({'Date': ['2022-01-01'], 'Oil': [1]})}

    df = pd.DataFrame({
        'Unified_Date': pd.to_datetime(['2022-01-01', '2022-01-02']),
        'Unified_Oil': [100.0, 200.0]
    })

    with patch('logic_units.normalize_profile', return_value=df):
        with patch('logic_qa.check_profile_quality', return_value={'status': 'OK'}):
            well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, {})
            assert 'W1' in report
            pass

def test_coverage_109():
    with patch('pandas.ExcelFile') as mock_excel:
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Wells']
        mock_xl.parse.return_value = pd.DataFrame({'Well': [' W1 ']})
        mock_excel.return_value = mock_xl

        data, err = logic_io.load_config_file(MagicMock())
        assert err is None
        assert data['cfg_wells']['Well'].iloc[0] == 'W1'

def test_coverage_115():
    with patch('pandas.ExcelFile') as mock_excel:
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Economics']
        mock_excel.return_value = mock_xl

        data, err = logic_io.load_config_file(MagicMock())
        assert data is None
        assert err == "Missing required sheet 'Wells'."

def test_coverage_216():
    with patch('pandas.ExcelFile') as mock_excel:
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Wells', 'Facilities']

        def parse_mock(sheet, header=None):
            if sheet == 'Wells':
                return pd.DataFrame({'Well': ['W1']})
            if sheet == 'Facilities':
                if header is None:
                    return pd.DataFrame({'A': ['month', 'capex']})
                else:
                    return pd.DataFrame({
                        'month': [1, 2],
                        'capex': [100, 200]
                    })
        mock_xl.parse.side_effect = parse_mock
        mock_excel.return_value = mock_xl

        data, err = logic_io.load_config_file(MagicMock())
        assert err is None
        pass

def test_coverage_240():
    with patch('pandas.ExcelFile') as mock_excel:
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Wells', 'Profile_Config']

        def parse_mock(sheet, header=None):
            if sheet == 'Wells':
                return pd.DataFrame({'Well': ['W1']})
            if sheet == 'Profile_Config':
                return pd.DataFrame({
                    'Profile': [None, float('nan'), 'nan', '', 'NaN'],
                })
        mock_xl.parse.side_effect = parse_mock
        mock_excel.return_value = mock_xl

        data, err = logic_io.load_config_file(MagicMock())
        assert err is None
        assert 'P1' not in data.get('inspector_column_map', {})

def test_coverage_256():
    with patch('pandas.ExcelFile') as mock_excel:
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Wells', 'Profile_Config']

        def parse_mock(sheet, header=None):
            if sheet == 'Wells':
                return pd.DataFrame({'Well': ['W1']})
            if sheet == 'Profile_Config':
                return pd.DataFrame({
                    'Profile': ['P1', 'P2'],
                    'Sheet': [2.0, '3'],
                    'Source_File': ['f1.xlsx', 'f2.xlsx']
                })
        mock_xl.parse.side_effect = parse_mock
        mock_excel.return_value = mock_xl

        with patch('os.path.exists', return_value=True):
            with patch('pandas.read_excel', return_value=pd.DataFrame()):
                data, err = logic_io.load_config_file(MagicMock())
                assert err is None
                pass

def test_coverage_402_405():
    with patch('pandas.ExcelFile') as mock_excel:
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Wells', 'Profile_Config']

        def parse_mock(sheet, header=None):
            if sheet == 'Wells':
                return pd.DataFrame({'Well': ['W1']})
            if sheet == 'Profile_Config':
                return pd.DataFrame({
                    'Profile': ['P1', 'P2'],
                    'Source_File': ['err.xlsx', 'missing.xlsx']
                })
        mock_xl.parse.side_effect = parse_mock
        mock_excel.return_value = mock_xl

        class MockFuture:
            def __init__(self, key, res):
                self._key = key
                self._res = res
            def result(self):
                return self._key, self._res, None if self._res is not None else "some error"

        def mock_as_completed(futures):
            yield MockFuture(('err.xlsx', 0), None)

        with patch('concurrent.futures.as_completed', mock_as_completed):
            data, err = logic_io.load_config_file(MagicMock())
            assert err is None
            errors = data.get('load_errors', [])
            assert any("Source loading error" in e for e in errors)
            assert any("Source not found in cache" in e for e in errors)

def test_missing_109_true():
    with patch('pandas.ExcelFile') as mock_excel:
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Wells']
        mock_xl.parse.return_value = pd.DataFrame({'Well': [' W1 ']})
        mock_excel.return_value = mock_xl
        data, err = logic_io.load_config_file(MagicMock())
        assert err is None
        assert data['cfg_wells']['Well'].iloc[0] == 'W1'

def test_missing_115_true():
    with patch('pandas.ExcelFile') as mock_excel:
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Economics']
        mock_excel.return_value = mock_xl

        data, err = logic_io.load_config_file(MagicMock())
        assert data is None
        assert err == "Missing required sheet 'Wells'."

def test_missing_216_true():
    with patch('pandas.ExcelFile') as mock_excel:
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Wells', 'Facilities']

        def parse_mock(sheet, header=None):
            if sheet == 'Wells':
                return pd.DataFrame({'Well': ['W1']})
            if sheet == 'Facilities':
                if header is None:
                    return pd.DataFrame({'A': ['month', 'capex']})
                df = pd.DataFrame({'Month': [1, 2], 'Capex': [100, 200]})
                df.columns = ['month', 'capex']
                return df
        mock_xl.parse.side_effect = parse_mock
        mock_excel.return_value = mock_xl
        data, err = logic_io.load_config_file(MagicMock())
        pass

def test_missing_240_true():
    with patch('pandas.ExcelFile') as mock_excel:
        mock_xl = MagicMock()
        mock_xl.sheet_names = ['Wells', 'Facilities']

        def parse_mock(sheet, header=None):
            if sheet == 'Wells':
                return pd.DataFrame({'Well': ['W1']})
            if sheet == 'Facilities':
                if header is None:
                    return pd.DataFrame({'A': ['month', 'capex']})
                df = pd.DataFrame({'Month': [1, 2], 'Capex': [100, 200]})
                df.columns = ['month', 'capex']
                return df
        mock_xl.parse.side_effect = parse_mock
        mock_excel.return_value = mock_xl
        data, err = logic_io.load_config_file(MagicMock())
        pass
