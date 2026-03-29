import unittest
import pandas as pd
import numpy as np
import io
import os
import tempfile
from unittest.mock import patch, MagicMock

import logic_io

class TestLogicIOEdgeCases(unittest.TestCase):

    def setUp(self):
        self.dummy_excel_bytes = io.BytesIO()
        with pd.ExcelWriter(self.dummy_excel_bytes, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['A']}).to_excel(writer, sheet_name='Wells', index=False)
        self.dummy_excel_bytes.seek(0)

    def test_load_config_calamine_failure_openpyxl_fallback(self):
        with patch('pandas.ExcelFile') as mock_excel:
            fallback_mock = MagicMock()
            mock_excel.side_effect = [Exception("Calamine failed"), fallback_mock]
            fallback_mock.sheet_names = ['wells']

            def side_effect_parse(sheet_name, **kwargs):
                if sheet_name == 'wells':
                    return pd.DataFrame({'Well': ['A']})
                return pd.DataFrame()

            fallback_mock.parse.side_effect = side_effect_parse

            data, err = logic_io.load_config_file(io.BytesIO(self.dummy_excel_bytes.getvalue()))
            self.assertIsNone(err)
            self.assertIn("⚠️ Optimized Excel loader", data['warnings'][0])

    def test_load_config_facilities_no_header_idx_value_found(self):
        dummy = io.BytesIO()
        with pd.ExcelWriter(dummy, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['A']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({'Item': ['Facilities CAPEX ($MM)'], 'Value': [500.0]}).to_excel(writer, sheet_name='facilities', index=False)
        dummy.seek(0)

        data, err = logic_io.load_config_file(dummy)
        self.assertIsNone(err)
        self.assertEqual(data['cfg_facs'], 500.0)

    def test_load_config_unexpected_top_level_error(self):
        with patch('pandas.ExcelFile') as mock_excel:
            mock_instance = MagicMock()
            mock_instance.sheet_names = [123, 456]
            mock_excel.return_value = mock_instance

            data, err = logic_io.load_config_file(io.BytesIO(b"dummy"))
            self.assertIsNone(data)
            self.assertIn("Unexpected Loader Error", err)

    def test_load_config_profile_config_cache_error(self):
        dummy = io.BytesIO()
        with pd.ExcelWriter(dummy, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['A']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({
                'Profile': ['P1', 'P2'],
                'Source_File': ['err_file.xlsx', 'miss_file.xlsx'],
                'Date': ['Date', 'Date']
            }).to_excel(writer, sheet_name='profile_config', index=False)
        dummy.seek(0)

        with patch('logic_io.concurrent.futures.ThreadPoolExecutor') as mock_executor:
            f1 = MagicMock()
            f1.result.return_value = (('err_file.xlsx', 0), None, "Injected Load Error")
            f2 = MagicMock()
            f2.result.return_value = (('miss_file.xlsx', 0), None, None)

            with patch('logic_io.concurrent.futures.as_completed', return_value=[f1, f2]):
                data, err = logic_io.load_config_file(dummy)

        self.assertIsNone(err)
        self.assertTrue(any("Source loading error for 'P1': Injected Load Error" in e for e in data['load_errors']))
        self.assertTrue(any("Source not found in cache for 'P2'" in e for e in data['load_errors']))

    def test_get_data_from_inspector_availability(self):
        schedule_df = pd.DataFrame({'Well': ['W1'], 'Profile': ['P1']})

        dates = pd.date_range('2023-01-01', periods=5)
        raw_df = pd.DataFrame({
            'Unified_Date': dates,
            'Unified_Oil': [100]*5,
            'Unified_Water': [10]*5,
            'Unified_Gas': [5]*5,
            'Availability_Raw': ['90%']*5
        })

        inspector_data = {'P1': raw_df}
        inspector_map = {'P1': {'Date': 'Unified_Date', 'Oil': 'Unified_Oil', 'Availability': 'Availability_Raw'}}

        def mock_normalize(df, cfg):
            return df.copy()

        with patch('logic_units.normalize_profile', side_effect=mock_normalize):
            with patch('logic_qa.check_profile_quality', return_value={'status': 'OK', 'issues': []}):
                well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)

        self.assertIn('W1', well_data)
        self.assertIn('Availability_Raw', well_data['W1'].columns)
        self.assertEqual(well_data['W1']['Availability_Raw'].iloc[0], '90%')

    def test_get_data_from_inspector_cache(self):
        schedule_df = pd.DataFrame({'Well': ['W1', 'W2'], 'Profile': ['P1', 'P1']})

        dates = pd.date_range('2023-01-01', periods=5)
        raw_df = pd.DataFrame({
            'Unified_Date': dates,
            'Unified_Oil': [100]*5,
            'Unified_Water': [10]*5,
            'Unified_Gas': [5]*5
        })

        inspector_data = {'P1': raw_df}
        inspector_map = {'P1': {}}

        def mock_normalize(df, cfg):
            return df.copy()

        with patch('logic_units.normalize_profile', side_effect=mock_normalize):
            with patch('logic_qa.check_profile_quality', return_value={'status': 'OK', 'issues': []}):
                well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)

        self.assertIn('W1', well_data)
        self.assertIn('W2', well_data)

    def test_get_data_from_inspector_exception(self):
        schedule_df = pd.DataFrame({'Well': ['W1'], 'Profile': ['P1']})

        inspector_data = {'P1': pd.DataFrame()}
        inspector_map = {'P1': {}}

        def mock_normalize(df, cfg):
            raise Exception("Force error")

        with patch('logic_units.normalize_profile', side_effect=mock_normalize):
            well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)

        self.assertEqual(report['W1']['status'], 'Error')
        self.assertIn('Force error', report['W1']['details'])

    def test_load_config_openpyxl_fallback_fails(self):
        with patch('pandas.ExcelFile') as mock_excel:
            mock_excel.side_effect = [Exception("Calamine failed"), ImportError("Missing dependency")]

            data, err = logic_io.load_config_file(io.BytesIO(b"dummy"))
            self.assertIsNone(data)
            self.assertIn("Missing dependency", err)

        with patch('pandas.ExcelFile') as mock_excel:
            mock_excel.side_effect = [Exception("Calamine failed"), Exception("Openpyxl format error")]

            data, err = logic_io.load_config_file(io.BytesIO(b"dummy"))
            self.assertIsNone(data)
            self.assertIn("File format error", err)

    def test_load_config_wells_error(self):
        dummy = io.BytesIO()
        with pd.ExcelWriter(dummy, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['A']}).to_excel(writer, sheet_name='wells', index=False)
        dummy.seek(0)

        with patch('pandas.ExcelFile') as mock_excel:
            mock_instance = MagicMock()
            mock_excel.return_value = mock_instance
            # Return 'wells' directly instead of trying to mock string lowercase logic
            # The logic is: sheet_map = {s.lower().strip(): s for s in xl.sheet_names}
            # then sheet_map['wells'] is used
            mock_instance.sheet_names = ['wells']

            def side_effect_parse(sheet_name, **kwargs):
                if sheet_name == 'wells':
                    raise Exception("Error in wells")
                return pd.DataFrame()

            mock_instance.parse.side_effect = side_effect_parse
            data, err = logic_io.load_config_file(dummy)
            self.assertIsNone(data)
            self.assertIn("Error reading 'Wells'", err)

    def test_load_config_network_error(self):
        dummy = io.BytesIO()
        with pd.ExcelWriter(dummy, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['A']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({'id': ['1']}).to_excel(writer, sheet_name='network', index=False)
        dummy.seek(0)

        with patch('pandas.ExcelFile') as mock_excel:
            mock_instance = MagicMock()
            mock_excel.return_value = mock_instance
            mock_instance.sheet_names = ['wells', 'network']

            def side_effect_parse(sheet_name, **kwargs):
                if sheet_name == 'wells':
                    return pd.DataFrame({'Well': ['A']})
                if sheet_name == 'network':
                    raise Exception("Error in network")
                return pd.DataFrame()

            mock_instance.parse.side_effect = side_effect_parse
            data, err = logic_io.load_config_file(dummy)
            self.assertIsNone(data)
            self.assertIn("Error parsing 'Network'", err)

    def test_load_config_econ_error(self):
        dummy = io.BytesIO()
        with pd.ExcelWriter(dummy, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['A']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({'Param': ['A']}).to_excel(writer, sheet_name='economics', index=False)
        dummy.seek(0)

        with patch('pandas.ExcelFile') as mock_excel:
            mock_instance = MagicMock()
            mock_excel.return_value = mock_instance
            mock_instance.sheet_names = ['wells', 'economics']

            def side_effect_parse(sheet_name, **kwargs):
                if sheet_name == 'wells':
                    return pd.DataFrame({'Well': ['A']})
                if sheet_name == 'economics':
                    raise Exception("Error in econ")
                return pd.DataFrame()

            mock_instance.parse.side_effect = side_effect_parse
            data, err = logic_io.load_config_file(dummy)
            self.assertIsNone(err)
            self.assertIn("cfg_econ", data)

    def test_load_config_facilities_error(self):
        dummy = io.BytesIO()
        with pd.ExcelWriter(dummy, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['A']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({'Param': ['A']}).to_excel(writer, sheet_name='facilities', index=False)
        dummy.seek(0)

        with patch('pandas.ExcelFile') as mock_excel:
            mock_instance = MagicMock()
            mock_excel.return_value = mock_instance
            mock_instance.sheet_names = ['wells', 'facilities']

            def side_effect_parse(sheet_name, **kwargs):
                if sheet_name == 'wells':
                    return pd.DataFrame({'Well': ['A']})
                if sheet_name == 'facilities':
                    raise Exception("Error in facilities")
                return pd.DataFrame()

            mock_instance.parse.side_effect = side_effect_parse
            with patch('builtins.print') as mock_print:
                data, err = logic_io.load_config_file(dummy)
            self.assertIsNone(err)
            self.assertIn("cfg_facs", data)
            mock_print.assert_called_with("Facilities parse warning: Error in facilities")

    def test_load_config_facilities_header(self):
        dummy = io.BytesIO()
        with pd.ExcelWriter(dummy, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['A']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({'month': [1, 2], 'capex': [100.0, 200.0], 'item': ['A', 'B']}).to_excel(writer, sheet_name='facilities', index=False)
        dummy.seek(0)
        data, err = logic_io.load_config_file(dummy)
        self.assertIsNone(err)
        self.assertEqual(data['cfg_facs'], 300.0)
        self.assertTrue('Item' in data['cfg_facs_profile'].columns)

        dummy = io.BytesIO()
        with pd.ExcelWriter(dummy, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['A']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({'month': [1, 2], 'capex': [100.0, 200.0]}).to_excel(writer, sheet_name='facilities', index=False)
        dummy.seek(0)
        data, err = logic_io.load_config_file(dummy)
        self.assertIsNone(err)
        self.assertEqual(data['cfg_facs'], 300.0)

    def test_load_config_network_gas_limit(self):
        dummy = io.BytesIO()
        with pd.ExcelWriter(dummy, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['A']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({'id': ['1'], 'name': ['N1'], 'parent': [np.nan], 'wells': ['A']}).to_excel(writer, sheet_name='network', index=False)
        dummy.seek(0)
        data, err = logic_io.load_config_file(dummy)
        self.assertIsNone(err)
        self.assertEqual(data['network'][0]['lim_gas'], 1e9)

    def test_load_config_econ_avail(self):
        dummy = io.BytesIO()
        with pd.ExcelWriter(dummy, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['A']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({'Param': ['Availability (%)'], 'Value': ['Invalid%']}).to_excel(writer, sheet_name='economics', index=False)
        dummy.seek(0)
        data, err = logic_io.load_config_file(dummy)
        self.assertIsNone(err)
        self.assertEqual(data['cfg_econ']['availability'], 1.0)

    def test_profile_config_edge_cases(self):
        dummy = io.BytesIO()
        with pd.ExcelWriter(dummy, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['A']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({
                'Profile': ['P1', 'P2', 'P3', 'P4'],
                'Source_File': ['file.xlsx | Sheet1', 'file.xlsx', 'file2.xlsx', 'err_file.xlsx'],
                'Sheet': [np.nan, '1.0', np.nan, np.nan],
                'Date': ['Date', 'Date', 'Date', 'Date']
            }).to_excel(writer, sheet_name='profile_config', index=False)
        dummy.seek(0)

        with patch('logic_io.concurrent.futures.ThreadPoolExecutor') as mock_executor:
            f1 = MagicMock()
            f1.result.return_value = (('file.xlsx', 'Sheet1'), pd.DataFrame({'Date': [1]}), None)
            f2 = MagicMock()
            f2.result.return_value = (('file.xlsx', 1), pd.DataFrame({'Date': [1]}), None)
            f3 = MagicMock()
            f3.result.return_value = (('file2.xlsx', 0), pd.DataFrame({'Date': [1]}), None)
            f4 = MagicMock()
            f4.result.return_value = (('err_file.xlsx', 0), None, "Error")

            with patch('logic_io.concurrent.futures.as_completed', return_value=[f1, f2, f3, f4]):
                with patch('logic_units.normalize_profile', side_effect=Exception("Normalize Error")):
                    data, err = logic_io.load_config_file(dummy)

        self.assertIsNone(err)
        self.assertTrue(any("config warning" in e for e in data['load_errors']))

        with patch('pandas.ExcelFile') as mock_excel:
            mock_instance = MagicMock()
            mock_excel.return_value = mock_instance
            mock_instance.sheet_names = ['wells', 'profile_config']

            def side_effect_parse(sheet_name, **kwargs):
                if sheet_name == 'wells':
                    return pd.DataFrame({'Well': ['A']})
                if sheet_name == 'profile_config':
                    raise Exception("Profile parse explosion")
                return pd.DataFrame()

            mock_instance.parse.side_effect = side_effect_parse
            data, err = logic_io.load_config_file(dummy)
            self.assertIsNone(err)
            self.assertTrue(any("Profile config sheet parse error: Profile parse explosion" in e for e in data['load_errors']))

    def test_convert_df_to_excel_gas_pivot_error(self):
        res_df = pd.DataFrame({
            'Step': [1, 1],
            'Well': ['A', 'A'],
            'Actual_Oil': [100, 100],
            'Actual_Gas': [100, 100],
            'Actual_Wat': [10, 10]
        })

        with patch('builtins.print') as mock_print:
            out = logic_io.convert_df_to_excel(res_df)
            self.assertIsInstance(out, bytes)
            mock_print.assert_any_call("Pivot Error (Gas): Index contains duplicate entries, cannot reshape")

    def test_convert_df_to_excel_all_branches(self):
        res_df = pd.DataFrame({
            'Step': [1, 2],
            'Well': ['A', 'B'],
            'Actual_Oil': [100, 200]
        })
        deferment_df = pd.DataFrame({'Issue': ['X']})

        with patch('builtins.print') as mock_print:
            out = logic_io.convert_df_to_excel(res_df, deferment_df)
            self.assertIsInstance(out, bytes)

    def test_convert_df_to_excel_water_pivot_error(self):
        res_df = pd.DataFrame({
            'Step': [1, 1],
            'Well': ['A', 'A'],
            'Actual_Oil': [100, 200],
            'Actual_Gas': [10, 20],
            'Actual_Wat': [100, 100]
        })

        out = logic_io.convert_df_to_excel(res_df)
        self.assertIsInstance(out, bytes)

    def test_generate_config_file_all(self):
        session_state = {
            'cfg_wells': pd.DataFrame({'Well': ['A'], 'File': ['P1'], 'Capex': [50]}),
            'network': [{'id': '1', 'name': 'N1', 'parent': None, 'wells': ['A'], 'children': ['2'], 'lim_oil': 1e9, 'lim_wat': 1e9, 'lim_liq': 1e9, 'lim_gas': 1e9, 'lim_sink': 0}],
            'cfg_econ': {'oil_price': 70, 'discount': 0.1, 'fixed': 0, 'var_oil': 0, 'var_wat': 0, 'cutoff_years': 20, 'availability': 1.0},
            'cfg_facs_profile': pd.DataFrame({'Item': ['Platform'], 'Month': [-24], 'Capex': [300]}),
            'inspector_column_map': {'P1': {'Date': 'D', 'Oil': 'O'}}
        }

        out = logic_io.generate_config_file(session_state)
        self.assertIsInstance(out, bytes)

        session_state['cfg_facs_profile'] = pd.DataFrame()
        session_state['cfg_facs'] = 500.0
        out = logic_io.generate_config_file(session_state)
        self.assertIsInstance(out, bytes)

    def test_get_template_config(self):
        out = logic_io.get_template_config()
        self.assertIsInstance(out, bytes)

    def test_get_well_template(self):
        out = logic_io.get_well_template()
        self.assertIsInstance(out, bytes)

    def test_load_source(self):
        dummy = io.BytesIO()
        with pd.ExcelWriter(dummy, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['A']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({
                'Profile': ['P1'],
                'Source_File': ['test.xlsx'],
                'Date': ['Date']
            }).to_excel(writer, sheet_name='profile_config', index=False)
        dummy.seek(0)

        captured_func = None
        with patch('logic_io.concurrent.futures.ThreadPoolExecutor') as mock_executor:
            mock_instance = mock_executor.return_value.__enter__.return_value
            def mock_submit(fn, *args, **kwargs):
                nonlocal captured_func
                captured_func = fn
                f = MagicMock()
                f.result.return_value = (('test.xlsx', 0), pd.DataFrame(), None)
                return f
            mock_instance.submit = mock_submit

            with patch('logic_io.concurrent.futures.as_completed', lambda x: x):
                data, err = logic_io.load_config_file(dummy)

        self.assertIsNotNone(captured_func)

        with patch('os.path.exists', return_value=True):
            with patch('pandas.read_excel', return_value=pd.DataFrame({'A': [1], 'B': [2]})):
                key, df, error = captured_func(('test.xlsx', 0))
                self.assertIsNone(error)
                self.assertTrue(hasattr(df, 'columns'))

        with patch('os.path.exists', return_value=False):
            key, df, error = captured_func(('test.xlsx', 0))
            self.assertIsNone(df)
            self.assertIn("File not found", error)

        with patch('os.path.exists', return_value=True):
            with patch('pandas.read_excel', side_effect=Exception("Read error")):
                key, df, error = captured_func(('test.xlsx', 0))
                self.assertIsNone(df)
                self.assertIn("Read error", error)

    def test_get_data_from_inspector_no_data(self):
        schedule_df = pd.DataFrame({'Well': ['W1'], 'Profile': ['P1']})
        inspector_data = {'P1': pd.DataFrame()}
        inspector_map = {'P1': {}}

        def mock_normalize(df, cfg):
            return pd.DataFrame()

        with patch('logic_units.normalize_profile', side_effect=mock_normalize):
            with patch('logic_qa.check_profile_quality', return_value={'status': 'OK', 'issues': []}):
                well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)

        self.assertEqual(report['W1']['status'], 'No Data')

    def test_get_data_from_inspector_missing_profile(self):
        schedule_df = pd.DataFrame({'Well': ['W1'], 'Profile': ['MissingP']})
        inspector_data = {'P1': pd.DataFrame()}
        inspector_map = {'P1': {}}

        well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)

        self.assertEqual(report['W1']['status'], 'Missing Profile')

    def test_get_data_from_inspector_missing_well_column(self):
        schedule_df = pd.DataFrame({'Profile': ['P1']}, index=['Idx1'])

        dates = pd.date_range('2023-01-01', periods=5)
        raw_df = pd.DataFrame({
            'Unified_Date': dates,
            'Unified_Oil': [100]*5,
            'Unified_Water': [10]*5,
            'Unified_Gas': [10]*5
        })

        inspector_data = {'P1': raw_df}
        inspector_map = {'P1': {}}

        def mock_normalize(df, cfg):
            return df.copy()

        with patch('logic_units.normalize_profile', side_effect=mock_normalize):
            with patch('logic_qa.check_profile_quality', return_value={'status': 'OK'}):
                well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)

        self.assertIn('Idx1', well_data)

    def test_get_data_from_inspector_qa_warnings(self):
        schedule_df = pd.DataFrame({'Well': ['W1'], 'Profile': ['P1']})

        dates = pd.date_range('2023-01-01', periods=5)
        raw_df = pd.DataFrame({
            'Unified_Date': dates,
            'Unified_Oil': [100]*5,
            'Unified_Water': [10]*5,
            'Unified_Gas': [10]*5
        })

        inspector_data = {'P1': raw_df}
        inspector_map = {'P1': {}}

        def mock_normalize(df, cfg):
            return df.copy()

        with patch('logic_units.normalize_profile', side_effect=mock_normalize):
            with patch('logic_qa.check_profile_quality', return_value={'status': 'Warning', 'issues': ['Issue1']}):
                well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)

        self.assertIn('Issue1', report['W1']['qa_warnings'])

    def test_load_config_econ_errors(self):
        dummy = io.BytesIO()
        with pd.ExcelWriter(dummy, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['A']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({'Param': ['Availability (%)', 'Oil Price', 'Discount Rate'], 'Value': ['200%', 'NotNum', 'NotNum']}).to_excel(writer, sheet_name='economics', index=False)
        dummy.seek(0)

        data, err = logic_io.load_config_file(dummy)
        self.assertIsNone(err)
        self.assertEqual(data['cfg_econ']['oil_price'], 70)
        self.assertEqual(data['cfg_econ']['discount'], 0.1)
        self.assertEqual(data['cfg_econ']['availability'], 2.0)

    def test_load_config_facs_errors(self):
        dummy = io.BytesIO()
        with pd.ExcelWriter(dummy, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['A']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({'Item': ['Facilities CAPEX'], 'Value': ['NotNum']}).to_excel(writer, sheet_name='facilities', index=False)
        dummy.seek(0)

        data, err = logic_io.load_config_file(dummy)
        self.assertIsNone(err)
        self.assertEqual(data['cfg_facs'], 0.0)

    def test_convert_df_to_excel_success(self):
        res_df = pd.DataFrame({
            'Step': [1, 2],
            'Well': ['A', 'A'],
            'Actual_Oil': [100, 100],
            'Actual_Wat': [10, 10],
            'Actual_Gas': [5, 5]
        })

        out = logic_io.convert_df_to_excel(res_df)
        self.assertIsInstance(out, bytes)

    def test_get_raw_exception(self):
        dummy = io.BytesIO()
        with pd.ExcelWriter(dummy, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['A']}).to_excel(writer, sheet_name='Wells', index=False)
            pd.DataFrame({'Param': ['Other Param'], 'Value': ['Value']}).to_excel(writer, sheet_name='economics', index=False)
        dummy.seek(0)

        data, err = logic_io.load_config_file(dummy)
        self.assertIsNone(err)
        self.assertEqual(data['cfg_econ']['availability_raw'], 100.0)

class TestLogicIOMissingWellsSheet(unittest.TestCase):
    def test_load_config_missing_wells_sheet(self):
        # 150
        dummy = io.BytesIO()
        with pd.ExcelWriter(dummy, engine='xlsxwriter') as writer:
            pd.DataFrame({'Param': ['A']}).to_excel(writer, sheet_name='economics', index=False)
        dummy.seek(0)

        data, err = logic_io.load_config_file(dummy)
        self.assertIsNone(data)
        self.assertIn("Missing required sheet 'Wells'", err)

if __name__ == '__main__':
    unittest.main()
