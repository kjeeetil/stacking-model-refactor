import pandas as pd
import logic_io
import os
import io

def verify_external_load():
    # 1. Create Dummy Data
    data_df = pd.DataFrame({
        'Date': pd.date_range('2024-01-01', periods=5, freq='ME'),
        'Oil': [100, 200, 300, 400, 500],
        'Water': [10, 20, 30, 40, 50]
    })
    data_file = "test_profile_data.xlsx"
    data_df.to_excel(data_file, index=False, sheet_name="DataSheet")
    print(f"Created {data_file}")
    
    # 2. Create Dummy Config
    # We need Wells, Network, etc. to be valid.
    # But we can just use the minimal required sheets.
    
    # Wells
    wells_df = pd.DataFrame({'Well': ['W1'], 'Profile': ['TestProf'], 'Active': [True], 'Start_Month': [1], 'Capex': [10]})
    
    # Profile Config referencing the file
    prof_cfg_df = pd.DataFrame({
        'Profile': ['TestProf'],
        'Date': ['Date'],
        'Oil': ['Oil'],
        'Water': ['Water'],
        'Source_File': [f"{os.path.abspath(data_file)}|DataSheet"]
    })
    
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        wells_df.to_excel(writer, sheet_name='Wells', index=False)
        # Minimal Network
        pd.DataFrame([{'id': 'FPSO', 'name': 'FPSO', 'parent': None, 'wells': 'W1'}]).to_excel(writer, sheet_name='Network', index=False)
        prof_cfg_df.to_excel(writer, sheet_name='Profile_Config', index=False)
        
    config_content = output.getvalue()
    
    # 3. Load Config
    print("Loading config...")
    # Wrap in BytesIO behaving like file
    config_file = io.BytesIO(config_content)
    data, err = logic_io.load_config_file(config_file)
    
    if err:
        print(f"FAILED: {err}")
        return

    # 4. Assertions
    print("Verifying loaded data...")
    if 'inspector_loaded_data' not in data:
        print("FAILED: inspector_loaded_data missing")
        return
        
    if 'TestProf' not in data['inspector_loaded_data']:
        print("FAILED: TestProf profile not loaded")
        return
        
    loaded_df = data['inspector_loaded_data']['TestProf']
    print(f"Loaded DataFrame Shape: {loaded_df.shape}")
    if len(loaded_df) == 5:
        print("SUCCESS: Data length matches.")
    else:
        print(f"FAILED: Expected 5 rows, got {len(loaded_df)}")
        
    # Check if Source_File is in map
    if 'inspector_column_map' in data and 'TestProf' in data['inspector_column_map']:
        src = data['inspector_column_map']['TestProf'].get('Source_File')
        print(f"Source File in Map: {src}")
        if data_file in src:
             print("SUCCESS: Source Mapping Preserved.")
        else:
             print("FAILED: Source Mapping missing or incorrect.")

    # Clean up
    try:
        os.remove(data_file)
    except: pass
    print("Test Completed.")

if __name__ == "__main__":
    verify_external_load()
