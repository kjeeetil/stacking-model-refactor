import unittest
import pandas as pd
import io
import os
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

class TestLogicIO(unittest.TestCase):
    def setUp(self):
        self.test_file = "test_config_unified.xlsx"
        self.source_file = "test_source_unified.xlsx"

    def tearDown(self):
        if os.path.exists(self.test_file): os.remove(self.test_file)
        if os.path.exists(self.source_file): os.remove(self.source_file)

    def test_get_data_from_inspector_success(self):
        schedule_df = pd.DataFrame({'Well': ['W1', 'W2'], 'Profile': ['P1', 'P2']})
        df1 = pd.DataFrame({'Date': pd.date_range('2022-01-01', periods=3, freq='MS'), 'Oil': [100, 100, 100], 'Water': [0, 0, 0], 'Gas': [10, 10, 10]})
        df2 = pd.DataFrame({'Date': pd.date_range('2022-01-01', periods=3, freq='MS'), 'Oil': [200, 200, 200]})
        inspector_data = {'P1': df1, 'P2': df2}
        inspector_map = {'P1': {'Date': 'Date', 'Oil': 'Oil', 'Water': 'Water', 'Gas': 'Gas'}, 'P2': {'Date': 'Date', 'Oil': 'Oil', 'Availability': '0.9'}}

        well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)

        self.assertIn('W1', well_data)
        self.assertEqual(well_data['W1']['Oil_Rate'].iloc[0], 100.0)
        self.assertIn('Availability_Raw', well_data['W2'].columns)
        self.assertEqual(well_data['W2']['Availability_Raw'].iloc[0], '0.9')

    def test_get_data_from_inspector_missing_well_col(self):
        schedule_df = pd.DataFrame({'Profile': ['P1']}, index=[42])
        inspector_data = {'P1': pd.DataFrame({'Date': [1], 'Oil': [2]})}
        inspector_map = {'P1': {'Date': 'Date', 'Oil': 'Oil'}}
        well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)
        self.assertIn('42', well_data)

    def test_get_data_from_inspector_cache_hit(self):
        schedule_df = pd.DataFrame({'Well': ['W1', 'W2'], 'Profile': ['P1', 'P1']})
        inspector_data = {'P1': pd.DataFrame({'Date': pd.date_range('2022-01-01', periods=2, freq='MS'), 'Oil': [1, 2]})}
        inspector_map = {'P1': {'Date': 'Date', 'Oil': 'Oil'}}
        well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)
        self.assertIn('W1', well_data)
        self.assertIn('W2', well_data)

    def test_get_data_from_inspector_qa_warnings(self):
        schedule_df = pd.DataFrame({'Well': ['W1'], 'Profile': ['P1']})
        inspector_data = {'P1': pd.DataFrame({'Date': pd.date_range('2022-01-01', periods=2, freq='MS'), 'Oil': [-1, -2]})}
        inspector_map = {'P1': {'Date': 'Date', 'Oil': 'Oil'}}
        well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)
        self.assertIn('qa_warnings', report['W1'])

    def test_get_data_from_inspector_missing_profile(self):
        schedule_df = pd.DataFrame({'Well': ['W1'], 'Profile': ['P99']})
        inspector_data = {'P1': pd.DataFrame({'Date': [1], 'Oil': [1]})}
        inspector_map = {'P1': {'Date': 'Date', 'Oil': 'Oil'}}
        well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)
        self.assertEqual(report['W1']['status'], 'Missing Profile')

    def test_get_data_from_inspector_no_data(self):
        schedule_df = pd.DataFrame({'Well': ['A'], 'Profile': ['P1']})
        inspector_data = {'P1': pd.DataFrame()}
        inspector_map = {'P1': {'Date': 'Date', 'Oil': 'Oil'}}
        well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)
        self.assertEqual(report['A']['status'], 'No Data')

    def test_get_data_from_inspector_exception_fallback(self):
        class BadRow:
            def __contains__(self, item): raise Exception("bad")
        schedule_df = pd.DataFrame({'a': [1]})
        with unittest.mock.patch.object(schedule_df, 'iterrows', return_value=[(0, BadRow())]):
            well_data, report = logic_io.get_data_from_inspector(schedule_df, {}, {})
            self.assertEqual(report['Unknown']['status'], 'Error')

    def test_get_data_from_inspector_availability_raw(self):
        schedule_df = pd.DataFrame({'Well': ['A'], 'Profile': ['P1']})
        df1 = pd.DataFrame({'Unified_Date': pd.date_range('2022-01-01', periods=3, freq='MS'), 'Unified_Oil': [100, 100, 100], 'Availability_Raw': ['0.9', '0.9', '0.9']})
        inspector_data = {'P1': df1}
        inspector_map = {'P1': {'Date': 'Unified_Date', 'Oil': 'Unified_Oil', 'Availability': 'Availability_Raw'}}
        well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)
        self.assertIn('Availability_Raw', well_data['A'].columns)

    @unittest.mock.patch('pandas.ExcelFile')
    def test_load_config_file_calamine_and_openpyxl_succeeds(self, mock_excel_file):
        def side_effect(arg, engine=None):
            if engine == 'calamine': raise Exception("calamine fallback")
            mock_xl = unittest.mock.MagicMock()
            mock_xl.sheet_names = ['wells']
            mock_xl.parse.return_value = pd.DataFrame({'Well': ['A']})
            return mock_xl
        mock_excel_file.side_effect = side_effect
        file = io.BytesIO(b"fake data")
        data, err = logic_io.load_config_file(file)
        self.assertTrue(any("Optimized Excel loader" in w for w in data['warnings']))

    def test_load_config_file_missing_openpyxl(self):
        class FakeExcelFile:
            def __init__(self, *args, engine=None, **kwargs):
                if engine == 'calamine': raise Exception("calamine fail")
                elif engine == 'openpyxl': raise ImportError("No module named 'openpyxl'")
        with unittest.mock.patch('pandas.ExcelFile', new=FakeExcelFile):
            file = io.BytesIO(b"fake")
            data, err = logic_io.load_config_file(file)
            self.assertEqual(err, "Missing dependency: openpyxl.")

    @unittest.mock.patch('pandas.ExcelFile')
    def test_load_config_file_openpyxl_fallback_err(self, mock_excel_file):
        mock_excel_file.side_effect = Exception("error fallback")
        file = io.BytesIO(b"fake data")
        data, err = logic_io.load_config_file(file)
        self.assertTrue("File format error" in err)

    @unittest.mock.patch('pandas.ExcelFile')
    def test_load_config_file_wells_parse_error(self, mock_excel_file):
        mock_xl = unittest.mock.MagicMock()
        mock_xl.sheet_names = ['wells']
        mock_xl.parse.side_effect = Exception("parse error")
        mock_excel_file.return_value = mock_xl
        file = io.BytesIO(b"fake")
        data, err = logic_io.load_config_file(file)
        self.assertTrue(err.startswith("Error reading 'Wells'"))

    @unittest.mock.patch('pandas.ExcelFile')
    def test_load_config_file_missing_wells(self, mock_excel_file):
        mock_xl = unittest.mock.MagicMock()
        mock_xl.sheet_names = ['not_wells']
        mock_excel_file.return_value = mock_xl
        file = io.BytesIO(b"fake")
        data, err = logic_io.load_config_file(file)
        self.assertEqual(err, "Missing required sheet 'Wells'.")

    @unittest.mock.patch('pandas.ExcelFile')
    def test_load_config_file_network_parse_error(self, mock_excel_file):
        mock_xl = unittest.mock.MagicMock()
        mock_xl.sheet_names = ['wells', 'network']
        def parse_side_effect(sheet_name, **kwargs):
            if sheet_name == 'wells': return pd.DataFrame({'Well': ['A']})
            elif sheet_name == 'network': raise Exception("net err")
        mock_xl.parse.side_effect = parse_side_effect
        mock_excel_file.return_value = mock_xl
        file = io.BytesIO(b"fake")
        data, err = logic_io.load_config_file(file)
        self.assertTrue(err.startswith("Error parsing 'Network'"))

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

    @unittest.mock.patch('pandas.ExcelFile')
    def test_load_config_file_economics_avail_pass(self, mock_excel_file):
        mock_xl = unittest.mock.MagicMock()
        mock_xl.sheet_names = ['wells', 'economics']
        def parse_side_effect(sheet_name, **kwargs):
            if sheet_name == 'wells': return pd.DataFrame({'Well': ['A']})
            elif sheet_name == 'economics': return pd.DataFrame({'Param': ['Availability (%)'], 'Value': [object()]})
        mock_xl.parse.side_effect = parse_side_effect
        mock_excel_file.return_value = mock_xl
        file = io.BytesIO(b"fake")
        data, err = logic_io.load_config_file(file)
        self.assertEqual(data['cfg_econ']['availability'], 1.0)

    @unittest.mock.patch('pandas.ExcelFile')
    def test_load_config_file_economics_general_except(self, mock_excel_file):
        mock_xl = unittest.mock.MagicMock()
        mock_xl.sheet_names = ['wells', 'economics']
        def parse_side_effect(sheet_name, **kwargs):
            if sheet_name == 'wells': return pd.DataFrame({'Well': ['A']})
            elif sheet_name == 'economics': raise Exception("econ parsing totally failed")
        mock_xl.parse.side_effect = parse_side_effect
        mock_excel_file.return_value = mock_xl
        file = io.BytesIO(b"fake")
        data, err = logic_io.load_config_file(file)
        self.assertEqual(data['cfg_econ']['oil_price'], 70)

    @unittest.mock.patch('pandas.ExcelFile')
    def test_load_config_file_economics_avail_percent(self, mock_excel_file):
        mock_xl = unittest.mock.MagicMock()
        mock_xl.sheet_names = ['wells', 'economics']
        def parse_side_effect(sheet_name, **kwargs):
            if sheet_name == 'wells': return pd.DataFrame({'Well': ['A']})
            elif sheet_name == 'economics': return pd.DataFrame({'Param': ['Availability (%)'], 'Value': ['99.9%']})
        mock_xl.parse.side_effect = parse_side_effect
        mock_excel_file.return_value = mock_xl
        file = io.BytesIO(b"fake")
        data, err = logic_io.load_config_file(file)
        self.assertAlmostEqual(data['cfg_econ']['availability'], 0.999)

    @unittest.mock.patch('pandas.ExcelFile')
    def test_load_config_file_facilities_missing_item_col(self, mock_excel_file):
        mock_xl = unittest.mock.MagicMock()
        mock_xl.sheet_names = ['wells', 'facilities']
        def parse_side_effect(sheet_name, header=None, **kwargs):
            if sheet_name == 'wells': return pd.DataFrame({'Well': ['A']})
            elif sheet_name == 'facilities':
                if header is None:
                    return pd.DataFrame({0: ['Month'], 1: ['Capex ($MM)']})
                else:
                    return pd.DataFrame({'Month': [1, 2], 'Capex ($MM)': [100, 200]})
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
                if header is None: return pd.DataFrame({0: ['Facilities Capex ($MM)']})
                else: return pd.DataFrame({'Item': ['Facilities Capex ($MM)'], 'Value': [500]})
        mock_xl.parse.side_effect = [
            pd.DataFrame({'Well': ['A']}),
            pd.DataFrame({0: ['Facilities Capex ($MM)']}),
            pd.DataFrame({'Item': ['Facilities Capex ($MM)'], 'Value': [500]})
        ]
        mock_excel_file.return_value = mock_xl

        file = io.BytesIO(b"fake")
        data, err = logic_io.load_config_file(file)
        self.assertEqual(data['cfg_facs'], 500.0)

    @unittest.mock.patch('pandas.ExcelFile')
    def test_load_config_file_facilities_legacy_val_error(self, mock_excel_file):
        mock_xl = unittest.mock.MagicMock()
        mock_xl.sheet_names = ['wells', 'facilities']
        mock_xl.parse.side_effect = [
            pd.DataFrame({'Well': ['A']}),
            pd.DataFrame({0: ['Facilities Capex ($MM)']}),
            pd.DataFrame({'Item': ['Facilities Capex ($MM)'], 'Value': ['invalid_float']})
        ]
        mock_excel_file.return_value = mock_xl
        file = io.BytesIO(b"fake")
        data, err = logic_io.load_config_file(file)
        self.assertEqual(data['cfg_facs'], 0.0)

    @unittest.mock.patch('pandas.ExcelFile')
    def test_load_config_file_facilities_capex_missing(self, mock_excel_file):
        mock_xl = unittest.mock.MagicMock()
        mock_xl.sheet_names = ['wells', 'facilities']
        mock_xl.parse.side_effect = [pd.DataFrame({'Well': ['A']}), Exception("facilities generic exception")]
        mock_excel_file.return_value = mock_xl
        file = io.BytesIO(b"fake")
        data, err = logic_io.load_config_file(file)
        self.assertEqual(data['cfg_facs'], 0.0)

    @unittest.mock.patch('pandas.ExcelFile')
    def test_load_config_file_profile_config_parse_error(self, mock_excel_file):
        mock_xl = unittest.mock.MagicMock()
        mock_xl.sheet_names = ['wells', 'profile_config']
        def parse_side_effect(sheet_name, **kwargs):
            if sheet_name == 'wells': return pd.DataFrame({'Well': ['A']})
            elif sheet_name == 'profile_config': raise Exception("profile config error")
        mock_xl.parse.side_effect = parse_side_effect
        mock_excel_file.return_value = mock_xl
        file = io.BytesIO(b"fake")
        data, err = logic_io.load_config_file(file)
        self.assertTrue(any("Profile config sheet parse error" in e for e in data['load_errors']))

    @unittest.mock.patch('pandas.ExcelFile')
    def test_load_config_file_source_load_error(self, mock_excel_file):
        mock_xl = unittest.mock.MagicMock()
        mock_xl.sheet_names = ['wells', 'profile_config']
        def parse_side_effect(sheet_name, **kwargs):
            if sheet_name == 'wells': return pd.DataFrame({'Well': ['A']})
            elif sheet_name == 'profile_config': return pd.DataFrame({'Profile': ['P1'], 'Source_File': ['dummy.xlsx'], 'Sheet': ['S1']})
        mock_xl.parse.side_effect = parse_side_effect
        mock_excel_file.return_value = mock_xl

        with unittest.mock.patch('concurrent.futures.ThreadPoolExecutor', return_value=FakeExecutor()):
            with unittest.mock.patch('os.path.exists', return_value=True):
                with unittest.mock.patch('pandas.read_excel', side_effect=Exception("mocked disk error")):
                    def mock_as_completed(fs):
                        for f in fs: yield f
                    with unittest.mock.patch('concurrent.futures.as_completed', side_effect=mock_as_completed):
                        file = io.BytesIO(b"fake")
                        data, err = logic_io.load_config_file(file)
                        self.assertTrue(any("mocked disk error" in e for e in data['load_errors']))

    @unittest.mock.patch('pandas.ExcelFile')
    def test_load_config_file_source_not_found_cache(self, mock_excel_file):
        mock_xl = unittest.mock.MagicMock()
        mock_xl.sheet_names = ['wells', 'profile_config']
        def parse_side_effect(sheet_name, **kwargs):
            if sheet_name == 'wells': return pd.DataFrame({'Well': ['A']})
            elif sheet_name == 'profile_config': return pd.DataFrame({'Profile': ['P1'], 'Source_File': ['dummy.xlsx'], 'Sheet': ['S1']})
        mock_xl.parse.side_effect = parse_side_effect
        mock_excel_file.return_value = mock_xl

        with unittest.mock.patch('concurrent.futures.ThreadPoolExecutor', return_value=FakeExecutor()):
            def mock_as_completed(fs): return []
            with unittest.mock.patch('concurrent.futures.as_completed', side_effect=mock_as_completed):
                file = io.BytesIO(b"fake")
                data, err = logic_io.load_config_file(file)
                self.assertTrue(any("Source not found in cache" in e for e in data['load_errors']))

    @unittest.mock.patch('logic_io.pd.ExcelFile')
    def test_load_config_file_outer_exception(self, mock_excel_file):
        mock_xl = unittest.mock.MagicMock()
        type(mock_xl).sheet_names = unittest.mock.PropertyMock(side_effect=Exception("Unexpected Mock Excel Error"))
        mock_excel_file.return_value = mock_xl
        file = io.BytesIO(b"fake")
        data, err = logic_io.load_config_file(file)
        self.assertTrue("Unexpected Loader Error: Unexpected Mock Excel Error" in err)

    @unittest.mock.patch('pandas.ExcelFile')
    def test_load_config_file_source_pipe_legacy(self, mock_excel_file):
        mock_xl = unittest.mock.MagicMock()
        mock_xl.sheet_names = ['wells', 'profile_config']
        def parse_side_effect(sheet_name, **kwargs):
            if sheet_name == 'wells': return pd.DataFrame({'Well': ['A']})
            elif sheet_name == 'profile_config': return pd.DataFrame({'Profile': ['P1'], 'Source_File': ['dummy.xlsx|Sheet2'], 'Sheet': [None]})
        mock_xl.parse.side_effect = parse_side_effect
        mock_excel_file.return_value = mock_xl

        with unittest.mock.patch('concurrent.futures.ThreadPoolExecutor', return_value=FakeExecutor()):
            with unittest.mock.patch('os.path.exists', return_value=True):
                def mock_read_excel(fpath, sheet_name=None):
                    if fpath == 'dummy.xlsx' and sheet_name == 'Sheet2': return pd.DataFrame({'Date': [1], 'Oil': [2]})
                    raise Exception("Unexpected call to read_excel")
                with unittest.mock.patch('pandas.read_excel', side_effect=mock_read_excel):
                    file = io.BytesIO(b"fake")
                    data, err = logic_io.load_config_file(file)
                    self.assertIn('P1', data.get('inspector_loaded_data', {}))

    @unittest.mock.patch('pandas.ExcelFile')
    def test_load_config_file_profile_norm_err(self, mock_excel_file):
        mock_xl = unittest.mock.MagicMock()
        mock_xl.sheet_names = ['wells', 'profile_config']
        def parse_side_effect(sheet_name, **kwargs):
            if sheet_name == 'wells': return pd.DataFrame({'Well': ['A']})
            elif sheet_name == 'profile_config': return pd.DataFrame({'Profile': ['P1'], 'Source_File': ['dummy.xlsx'], 'Sheet': [1.0], 'Date': ['Date']})
        mock_xl.parse.side_effect = parse_side_effect
        mock_excel_file.return_value = mock_xl

        with unittest.mock.patch('concurrent.futures.ThreadPoolExecutor', return_value=FakeExecutor()):
            with unittest.mock.patch('os.path.exists', return_value=True):
                with unittest.mock.patch('pandas.read_excel', return_value=pd.DataFrame({'Date': [1]})):
                    with unittest.mock.patch('logic_units.normalize_profile', side_effect=Exception('norm err')):
                        file = io.BytesIO(b"fake")
                        data, err = logic_io.load_config_file(file)
                        self.assertTrue(any("config warning" in e for e in data['load_errors']))

    def test_convert_df_to_excel_wat_error(self):
        res_df = pd.DataFrame({'Step': [1, 1], 'Well': ['W1', 'W1'], 'Actual_Oil': [100, 100], 'Actual_Wat': [0, 0], 'Actual_Gas': [10, 10]})
        excel_bytes = logic_io.convert_df_to_excel(res_df)
        self.assertIsInstance(excel_bytes, bytes)

    def test_convert_df_to_excel_no_gas(self):
        df = pd.DataFrame({'Step': [1], 'Well': ['A'], 'Actual_Oil': [100], 'Actual_Wat': [50]})
        res = logic_io.convert_df_to_excel(df)
        self.assertIsInstance(res, bytes)

    def test_generate_config_file_no_profile_col(self):
        session_state = {
            'cfg_wells': pd.DataFrame({'Well': ['A'], 'File': ['P1'], 'Capex': [50]}),
            'network': [],
            'cfg_econ': {'oil_price': 70, 'discount': 0.1, 'fixed': 0, 'var_oil': 0, 'var_wat': 0, 'cutoff_years': 20, 'availability': 1.0},
            'cfg_facs': 0.0,
            'inspector_column_map': {}
        }
        res = logic_io.generate_config_file(session_state)
        self.assertIsInstance(res, bytes)

    def test_generate_config_file(self):
        session_state = {
            'cfg_wells': pd.DataFrame({'Well': ['W1'], 'Profile': ['P1']}),
            'network': [{'id': 'FPSO', 'name': 'FPSO', 'wells': ['W1']}],
            'cfg_econ': {'oil_price': 70, 'discount': 0.1, 'fixed': 0, 'var_oil': 0, 'var_wat': 0, 'cutoff_years': 20, 'availability': 1.0},
            'cfg_facs': 100.0,
            'cfg_facs_profile': pd.DataFrame({'Item': ['Plat'], 'Month': [-12], 'Capex': [100]}),
            'inspector_column_map': {'P1': {'Date': 'Date', 'Oil': 'Oil'}}
        }
        excel_bytes = logic_io.generate_config_file(session_state)
        self.assertIsInstance(excel_bytes, bytes)

    def test_get_template_config(self):
        excel_bytes = logic_io.get_template_config()
        self.assertIsInstance(excel_bytes, bytes)

    def test_get_well_template(self):
        excel_bytes = logic_io.get_well_template()
        self.assertIsInstance(excel_bytes, bytes)

    def test_convert_df_to_excel_wat_error_missing_gas(self):
        df = pd.DataFrame({'Step': [1, 1], 'Well': ['W1', 'W1'], 'Actual_Oil': [100, 100], 'Actual_Wat': [0, 0]})
        res = logic_io.convert_df_to_excel(df)
        self.assertIsInstance(res, bytes)

    @unittest.mock.patch('pandas.ExcelFile')
    def test_load_config_file_economics_avail_percent_fail(self, mock_excel_file):
        mock_xl = unittest.mock.MagicMock()
        mock_xl.sheet_names = ['wells', 'economics']
        def parse_side_effect(sheet_name, **kwargs):
            if sheet_name == 'wells': return pd.DataFrame({'Well': ['A']})
            elif sheet_name == 'economics': return pd.DataFrame({'Param': ['Availability (%)'], 'Value': ['bad_string%']})
        mock_xl.parse.side_effect = parse_side_effect
        mock_excel_file.return_value = mock_xl
        file = io.BytesIO(b"fake")
        data, err = logic_io.load_config_file(file)
        self.assertEqual(data['cfg_econ']['availability'], 1.0)

    @unittest.mock.patch('pandas.ExcelFile')
    def test_load_config_file_economics_avail_percent_str(self, mock_excel_file):
        mock_xl = unittest.mock.MagicMock()
        mock_xl.sheet_names = ['wells', 'economics']
        def parse_side_effect(sheet_name, **kwargs):
            if sheet_name == 'wells': return pd.DataFrame({'Well': ['A']})
            elif sheet_name == 'economics': return pd.DataFrame({'Param': ['Missing Param'], 'Value': [1]})
        mock_xl.parse.side_effect = parse_side_effect
        mock_excel_file.return_value = mock_xl
        file = io.BytesIO(b"fake")
        data, err = logic_io.load_config_file(file)
        self.assertEqual(data['cfg_econ']['oil_price'], 70)


    @unittest.mock.patch('pandas.ExcelFile')
    def test_load_config_file_economics_get_val_str(self, mock_excel_file):
        mock_xl = unittest.mock.MagicMock()
        mock_xl.sheet_names = ['wells', 'economics']
        def parse_side_effect(sheet_name, **kwargs):
            if sheet_name == 'wells': return pd.DataFrame({'Well': ['A']})
            elif sheet_name == 'economics': return pd.DataFrame({'Param': ['Oil Price', 'Discount Rate', 'Availability (%)'], 'Value': ['seventy', 'zero point one', '100%']})
        mock_xl.parse.side_effect = parse_side_effect
        mock_excel_file.return_value = mock_xl
        file = io.BytesIO(b"fake")
        data, err = logic_io.load_config_file(file)
        self.assertEqual(data['cfg_econ']['oil_price'], 70)
        self.assertEqual(data['cfg_econ']['discount'], 0.1)

    def test_convert_df_to_excel_gas_success(self):
        df = pd.DataFrame({'Step': [1], 'Well': ['A'], 'Actual_Oil': [100], 'Actual_Wat': [50], 'Actual_Gas': [10]})
        res = logic_io.convert_df_to_excel(df)
        self.assertIsInstance(res, bytes)

    def test_convert_df_to_excel_deferment_df(self):
        res_df = pd.DataFrame({'Step': [1], 'Well': ['A'], 'Actual_Oil': [100], 'Actual_Wat': [50], 'Actual_Gas': [10]})
        deferment_df = pd.DataFrame({'Step': [1], 'Constraint': ['FPSO_Liquid']})
        res = logic_io.convert_df_to_excel(res_df, deferment_df=deferment_df)
        self.assertIsInstance(res, bytes)

    @unittest.mock.patch('pandas.ExcelFile')
    def test_load_config_file_economics_get_raw_missing(self, mock_excel_file):
        mock_xl = unittest.mock.MagicMock()
        mock_xl.sheet_names = ['wells', 'economics']
        def parse_side_effect(sheet_name, **kwargs):
            if sheet_name == 'wells': return pd.DataFrame({'Well': ['A']})
            elif sheet_name == 'economics': return pd.DataFrame({'Param': ['Oil Price'], 'Value': [70]})
        mock_xl.parse.side_effect = parse_side_effect
        mock_excel_file.return_value = mock_xl
        file = io.BytesIO(b"fake")
        data, err = logic_io.load_config_file(file)
        self.assertEqual(data['cfg_econ']['availability_raw'], 100.0)

    def test_convert_df_to_excel_gas_pivot_error(self):
        df = pd.DataFrame({'Step': [1, 1], 'Well': ['W1', 'W1'], 'Actual_Oil': [100, 100], 'Actual_Wat': [0, 0], 'Actual_Gas': [10, 10]})
        res = logic_io.convert_df_to_excel(df)
        self.assertIsInstance(res, bytes)

if __name__ == '__main__':
    unittest.main()
