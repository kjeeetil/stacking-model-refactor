import pandas as pd # type: ignore
import os
import io
import logic_io # type: ignore

def test_sheet_loading():
    print("Testing specific sheet loading...")
    
    # Create multi-sheet Excel file
    with pd.ExcelWriter('sheets_source.xlsx') as w:
        pd.DataFrame({'Date': [1], 'Val': [10]}).to_excel(w, sheet_name='Sheet1', index=False)
        pd.DataFrame({'Date': [2], 'Val': [20]}).to_excel(w, sheet_name='TargetSheet', index=False)
        pd.DataFrame({'Date': [3], 'Val': [30]}).to_excel(w, sheet_name='Sheet3', index=False)
        
    try:
        # Create Config
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1'], 'Profile': ['P1'], 'Active': [True], 'Start_Month': [1], 'Capex ($MM)': [10]}).to_excel(writer, sheet_name='Wells', index=False)
            
            pd.DataFrame({
                'Profile': ['P1'],
                'Source_File': [os.path.abspath('sheets_source.xlsx')],
                'Sheet': ['TargetSheet'], # Explicitly request TargetSheet
                'Date': ['Date'],
                'Oil': ['Val']
            }).to_excel(writer, sheet_name='Profile_Config', index=False)
            
        output.seek(0)
        data, err = logic_io.load_config_file(output)
        
        if data and 'inspector_loaded_data' in data:
            raw_df = data['inspector_loaded_data']['P1']
            
            # inspector_loaded_data now contains RAW data.
            # We must normalize to check Unified_Oil
            cfg = data['inspector_column_map']['P1']
            norm_df = logic_io.units.normalize_profile(raw_df, cfg)
            
            # Check if we loaded the correct sheet (Val should be 20)
            if not norm_df.empty:
                val = norm_df.iloc[0]['Unified_Oil']
                print(f"Normalized Value: {val}")
                
                if val == 20:
                    print("Success: Loaded and normalized data from 'TargetSheet'.")
                else:
                    print(f"Failure: Loaded data from wrong sheet (Expected 20, got {val}).")
                    assert False
            else:
                print("Failure: Normalization returned empty dataframe.")
                assert False
                
            # Verify Save Logic - Check if Sheet column is preserved
            # We need to mock session state a bit
            mock_state = {
                'cfg_wells': data.get('cfg_wells', pd.DataFrame()),
                'network': data.get('network', []),
                'cfg_econ': data.get('cfg_econ', {}),
                'cfg_facs': data.get('cfg_facs', 0),
                'inspector_column_map': data.get('inspector_column_map', {})
            }
            
            saved_bytes = logic_io.generate_config_file(mock_state)
            # Read it back to check Profile_Config sheet
            saved_xl = pd.ExcelFile(io.BytesIO(saved_bytes))
            if 'Profile_Config' in saved_xl.sheet_names:
                p_cfg = saved_xl.parse('Profile_Config')
                if 'Sheet' in p_cfg.columns:
                    s_val = p_cfg.iloc[0]['Sheet']
                    print(f"Saved Sheet Value: {s_val}")
                    if s_val == 'TargetSheet':
                         print("Success: 'Sheet' column preserved in save.")
                    else:
                         print(f"Failure: Saved sheet value incorrect: {s_val}")
                         assert False
                else:
                    print("Failure: 'Sheet' column missing in saved file.")
                    assert False
            else:
                 print("Failure: Profile_Config sheet missing in saved file.")
                 assert False

        else:
            print(f"Failure: Config load failed: {err}")
            for e in data.get('load_errors', []): print(e)
            assert False
            
    finally:
        if os.path.exists('sheets_source.xlsx'): os.remove('sheets_source.xlsx')

if __name__ == "__main__":
    test_sheet_loading()
    print("\nTest Passed!")
