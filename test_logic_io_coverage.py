import pytest
import pandas as pd
import io
import os
import logic_io
import logic_units

def test_load_config_file_missing_wells():
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        pd.DataFrame({'id': ['FPSO'], 'name': ['FPSO'], 'parent': [None]}).to_excel(writer, sheet_name='network', index=False)
    output.seek(0)

    data, error = logic_io.load_config_file(output)
    assert data is None
    assert error == "Missing required sheet 'Wells'."

def test_load_config_file_openpyxl_fallback(monkeypatch):
    original_excel_file = pd.ExcelFile
    def custom_excel_file(path, engine=None, **kwargs):
        if engine == 'calamine':
            raise ValueError("Simulated calamine error")
        return original_excel_file(path, engine=engine, **kwargs)

    monkeypatch.setattr(pd, 'ExcelFile', custom_excel_file)

    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='wells', index=False)
    output.seek(0)
    data, error = logic_io.load_config_file(output)

    assert data is not None
    assert any("Optimized Excel loader" in warn for warn in data.get('warnings', []))

def test_get_data_from_inspector_exception():
    schedule_df = pd.DataFrame({'Well': ['W1'], 'Profile': ['P1']})
    inspector_data = {'P1': "Not a dataframe"}
    inspector_map = {'P1': {}}

    well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)
    assert report['W1']['status'] == 'Error'

def test_load_config_file_econ_parse_error():
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='wells', index=False)
        pd.DataFrame({'Param': ['Oil Price'], 'Value': ['Not a number']}).to_excel(writer, sheet_name='economics', index=False)
    output.seek(0)

    data, error = logic_io.load_config_file(output)
    assert data is not None
    assert 'cfg_econ' in data
    assert data['cfg_econ']['oil_price'] == 70

def test_load_config_file_network_parsing():
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='wells', index=False)
        pd.DataFrame({
            'id': ['N1'], 'name': ['Node 1'], 'parent': ['FPSO'],
            'lim_oil': [100], 'wells': ['W1, W2']
        }).to_excel(writer, sheet_name='network', index=False)
    output.seek(0)
    data, error = logic_io.load_config_file(output)
    assert error is None
    assert len(data['network']) == 1
    assert data['network'][0]['wells'] == ['W1', 'W2']

def test_load_config_file_facilities_parsing():
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='wells', index=False)
        pd.DataFrame({'Month': [1, 2], 'Facilities Capex ($MM)': [100, 200]}).to_excel(writer, sheet_name='facilities', index=False)
    output.seek(0)
    data, error = logic_io.load_config_file(output)
    assert error is None
    assert data['cfg_facs'] == 300

def test_get_data_from_inspector_cache_hit():
    schedule_df = pd.DataFrame({'Well': ['W1', 'W2'], 'Profile': ['P1', 'P1']})
    inspector_data = {'P1': pd.DataFrame({
        'Date': ['2025-01-01', '2025-02-01'],
        'Oil': [100, 200]
    })}
    inspector_map = {'P1': {'Date': 'Date', 'Oil': 'Oil'}}

    well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)
    assert report['W1']['status'] == 'OK'
    assert report['W2']['status'] == 'OK'

def test_get_data_from_inspector_missing_profile():
    schedule_df = pd.DataFrame({'Well': ['W1'], 'Profile': ['P2']})
    inspector_data = {'P1': pd.DataFrame()}
    inspector_map = {}

    well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)
    assert report['W1']['status'] == 'Missing Profile'

def test_get_data_from_inspector_no_data():
    schedule_df = pd.DataFrame({'Well': ['W1'], 'Profile': ['P1']})
    inspector_data = {'P1': pd.DataFrame()} # Empty dataframe
    inspector_map = {'P1': {}}

    well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)
    assert report['W1']['status'] == 'No Data'

def test_load_config_file_wells_parse_error(monkeypatch):
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='wells', index=False)
    output.seek(0)

    original_excel_file = pd.ExcelFile
    class MockExcelFile(original_excel_file):
        def parse(self, sheet_name, *args, **kwargs):
            if sheet_name == 'wells':
                raise ValueError("Simulated parse error")
            return super().parse(sheet_name, *args, **kwargs)

    monkeypatch.setattr(pd, 'ExcelFile', MockExcelFile)
    data, error = logic_io.load_config_file(output)
    assert error == "Error reading 'Wells': Simulated parse error"

def test_load_config_file_network_parse_error(monkeypatch):
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='wells', index=False)
        pd.DataFrame({'id': ['N1']}).to_excel(writer, sheet_name='network', index=False)
    output.seek(0)

    original_excel_file = pd.ExcelFile
    class MockExcelFile(original_excel_file):
        def parse(self, sheet_name, *args, **kwargs):
            if sheet_name == 'network':
                raise ValueError("Simulated parse error")
            return super().parse(sheet_name, *args, **kwargs)

    monkeypatch.setattr(pd, 'ExcelFile', MockExcelFile)
    data, error = logic_io.load_config_file(output)
    assert error == "Error parsing 'Network': Simulated parse error"

def test_load_config_file_facilities_fallback():
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='wells', index=False)
        pd.DataFrame([
            ['Facilities Capex ($MM)', 350.5]
        ]).to_excel(writer, sheet_name='facilities', index=False)
    output.seek(0)
    data, error = logic_io.load_config_file(output)
    assert data['cfg_facs'] == 350.5

def test_load_config_file_profile_config_pipe():
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='wells', index=False)
        pd.DataFrame({
            'Profile': ['P1', 'P2'],
            'Source_File': ['test.xlsx|Sheet1', 'test.xlsx'],
            'Sheet': ['', '2.0']
        }).to_excel(writer, sheet_name='profile_config', index=False)
    output.seek(0)

    data, error = logic_io.load_config_file(output)
    assert data is not None

def test_convert_df_to_excel_gas_pivot_error(monkeypatch):
    res_df = pd.DataFrame({
        'Step': [1, 2],
        'Well': ['W1', 'W2'],
        'Actual_Oil': [100, 200],
        'Actual_Gas': [50, 60]
    })

    original_pivot = pd.DataFrame.pivot
    def failing_pivot(self, *args, **kwargs):
        if kwargs.get('values') == 'Actual_Gas':
            raise ValueError("Gas pivot error")
        return original_pivot(self, *args, **kwargs)

    monkeypatch.setattr(pd.DataFrame, 'pivot', failing_pivot)

    excel_bytes = logic_io.convert_df_to_excel(res_df)
    assert isinstance(excel_bytes, bytes)

def test_get_data_from_inspector_qa_warnings():
    schedule_df = pd.DataFrame({'Well': ['W1'], 'Profile': ['P1']})
    inspector_data = {'P1': pd.DataFrame({
        'Date': ['2025-01-01', '2025-02-01'],
        'Oil': [-100, 200]
    })}
    inspector_map = {'P1': {'Date': 'Date', 'Oil': 'Oil'}}

    well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)
    assert report['W1']['status'] == 'OK'
    assert 'qa_warnings' in report['W1']

def test_load_config_file_facilities_parse_warning(monkeypatch):
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='wells', index=False)
        pd.DataFrame({'Month': [1, 2], 'Facilities Capex ($MM)': [100, 200]}).to_excel(writer, sheet_name='facilities', index=False)
    output.seek(0)

    original_excel_file = pd.ExcelFile
    class MockExcelFile(original_excel_file):
        def parse(self, sheet_name, *args, **kwargs):
            if sheet_name == 'facilities':
                raise ValueError("Simulated parse error")
            return super().parse(sheet_name, *args, **kwargs)

    monkeypatch.setattr(pd, 'ExcelFile', MockExcelFile)
    data, error = logic_io.load_config_file(output)
    assert data is not None

def test_load_config_file_profile_config_parse_error(monkeypatch):
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='wells', index=False)
        pd.DataFrame({'Profile': ['P1']}).to_excel(writer, sheet_name='profile_config', index=False)
    output.seek(0)

    original_excel_file = pd.ExcelFile
    class MockExcelFile(original_excel_file):
        def parse(self, sheet_name, *args, **kwargs):
            if sheet_name == 'profile_config':
                raise ValueError("Simulated parse error")
            return super().parse(sheet_name, *args, **kwargs)

    monkeypatch.setattr(pd, 'ExcelFile', MockExcelFile)
    data, error = logic_io.load_config_file(output)
    assert data is not None
    assert any("Profile config sheet parse error" in err for err in data.get('load_errors', []))

def test_load_config_file_profile_config_not_found_cache():
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='wells', index=False)
        pd.DataFrame({
            'Profile': ['P1'],
            'Source_File': ['does_not_exist.xlsx']
        }).to_excel(writer, sheet_name='profile_config', index=False)
    output.seek(0)

    data, error = logic_io.load_config_file(output)
    assert data is not None
    assert any("Source not found in cache for 'P1'" in err or "Source loading error" in err for err in data.get('load_errors', []))

def test_load_config_file_profile_config_normalization_error(monkeypatch):
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='wells', index=False)
        pd.DataFrame({
            'Profile': ['P1'],
            'Source_File': ['dummy_source.xlsx']
        }).to_excel(writer, sheet_name='profile_config', index=False)
    output.seek(0)

    def failing_normalize(*args, **kwargs):
        raise ValueError("Normalization failed")

    monkeypatch.setattr(logic_units, 'normalize_profile', failing_normalize)

    original_read_excel = pd.read_excel
    def custom_read_excel(fpath, *args, **kwargs):
        if 'dummy_source.xlsx' in fpath:
            return pd.DataFrame({'Col1': [1, 2]})
        return original_read_excel(fpath, *args, **kwargs)

    monkeypatch.setattr(pd, 'read_excel', custom_read_excel)

    original_exists = os.path.exists
    def custom_exists(path):
        if 'dummy_source.xlsx' in path:
            return True
        return original_exists(path)
    monkeypatch.setattr(os.path, 'exists', custom_exists)

    data, error = logic_io.load_config_file(output)

    assert data is not None
    assert any("Normalization failed" in err for err in data.get('load_errors', []))

def test_load_config_file_profile_config_not_found_in_cache(monkeypatch):
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='wells', index=False)
        pd.DataFrame({
            'Profile': ['P1'],
            'Source_File': ['does_not_exist.xlsx']
        }).to_excel(writer, sheet_name='profile_config', index=False)
    output.seek(0)

    import concurrent.futures
    original_executor = concurrent.futures.ThreadPoolExecutor

    def mock_submit(self, fn, *args, **kwargs):
        class MockFuture:
            def result(self):
                return args[0], None, None
        return MockFuture()

    def mock_as_completed(fs):
        return fs

    monkeypatch.setattr(concurrent.futures.ThreadPoolExecutor, 'submit', mock_submit)
    monkeypatch.setattr(concurrent.futures, 'as_completed', mock_as_completed)

    data, error = logic_io.load_config_file(output)

    assert data is not None
    assert any("Source not found in cache for 'P1'" in err for err in data.get('load_errors', []))

def test_load_config_file_econ_parse_percentage():
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='wells', index=False)
        pd.DataFrame({'Param': ['Availability (%)'], 'Value': ['95.5%']}).to_excel(writer, sheet_name='economics', index=False)
    output.seek(0)

    data, error = logic_io.load_config_file(output)
    assert data is not None
    assert 'cfg_econ' in data
    assert data['cfg_econ']['availability'] == 0.955

def test_load_config_file_econ_parse_percentage_invalid():
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='wells', index=False)
        pd.DataFrame({'Param': ['Availability (%)'], 'Value': ['invalid_percentage']}).to_excel(writer, sheet_name='economics', index=False)
    output.seek(0)

    data, error = logic_io.load_config_file(output)
    assert data is not None
    assert 'cfg_econ' in data
    assert data['cfg_econ']['availability'] == 1.0 # default

def test_load_config_file_facilities_capex_error():
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='wells', index=False)
        pd.DataFrame({
            'Item': ['Facilities Capex ($MM)'],
            'Value': ['invalid_capex']
        }).to_excel(writer, sheet_name='facilities', index=False)
    output.seek(0)

    data, error = logic_io.load_config_file(output)
    assert data is not None
    assert data['cfg_facs'] == 0.0

def test_load_config_file_unexpected_loader_error_3(monkeypatch):
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='wells', index=False)
    output.seek(0)

    original_excel_file = pd.ExcelFile
    class MockExcelFile(original_excel_file):
        @property
        def sheet_names(self):
            raise Exception("Unexpected sheet error")

    monkeypatch.setattr(pd, 'ExcelFile', MockExcelFile)
    data, error = logic_io.load_config_file(output)
    assert error == "Unexpected Loader Error: Unexpected sheet error"

def test_load_config_file_econ_parse_exception(monkeypatch):
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        pd.DataFrame({'Well': ['W1']}).to_excel(writer, sheet_name='wells', index=False)
        pd.DataFrame({'Param': ['Oil Price'], 'Value': ['Not a number']}).to_excel(writer, sheet_name='economics', index=False)
    output.seek(0)

    original_excel_file = pd.ExcelFile
    class MockExcelFile(original_excel_file):
        def parse(self, sheet_name, *args, **kwargs):
            if sheet_name == 'economics':
                raise ValueError("Simulated parse error")
            return super().parse(sheet_name, *args, **kwargs)

    monkeypatch.setattr(pd, 'ExcelFile', MockExcelFile)
    data, error = logic_io.load_config_file(output)
    assert data is not None
    assert data['cfg_econ']['oil_price'] == 70
