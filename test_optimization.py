import pandas as pd # type: ignore
import os
import io
import time
import logic_io # type: ignore

def test_optimization():
    print("Testing file loading optimization...")
    
    # Create a large-ish dummy file with daily data (~2 years)
    dates = pd.date_range(start='2020-01-01', end='2022-01-01', freq='D')
    display_oil = [f"{1000 + i*10:,.2f}" for i in range(len(dates))] # "1,000.00" format
    df_src = pd.DataFrame({
        'Date': dates,
        'Oil': display_oil, # Strings with commas
        'Water': [50 + i for i in range(len(dates))]
    })
    
    with pd.ExcelWriter('opt_source.xlsx') as w:
        df_src.to_excel(w, index=False)
        
    try:
        # Create Config with multiple profiles pointing to SAME file
        # This tests deduplication and resampling
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1'], 'Profile': ['P1'], 'Active': [True], 'Start_Month': [1], 'Capex ($MM)': [10]}).to_excel(writer, sheet_name='Wells', index=False)
            
            # 5 Profiles using same file
            p_rows = []
            for i in range(1, 6):
                p_rows.append({
                    'Profile': f'P{i}',
                    'Source_File': os.path.abspath('opt_source.xlsx'),
                    'Date': 'Date',
                    'Oil': 'Oil',
                    'Water': 'Water'
                })
            
            pd.DataFrame(p_rows).to_excel(writer, sheet_name='Profile_Config', index=False)
            
        output.seek(0)
        
        t0 = time.time()
        data, err = logic_io.load_config_file(output)
        t1 = time.time()
        
        print(f"Load Time: {t1-t0:.4f} seconds")
        
        if data and 'inspector_loaded_data' in data:
            # Check P1
            p1_df = data['inspector_loaded_data']['P1']
            print(f"P1 Shape: {p1_df.shape}")
            print(f"P1 Columns: {p1_df.columns.tolist()}")
            
            # Expecting Unified columns
            if 'Unified_Oil' in p1_df.columns and 'Unified_Date' in p1_df.columns:
                 print("Success: Unified columns present.")
            else:
                 print("Failure: Missing Unified columns.")
                 assert False
            
            # Expecting ~24-25 months
            if 20 <= len(p1_df) <= 30:
                print("Success: Data resampled to monthly.")
            else:
                print(f"Failure: Data not resampled correctly. Rows: {len(p1_df)}")
                assert False
                
            # Check values (Mean of first month Jan 2020)
            # Jan 2020: 31 days. Oil 100 to 130. Mean ~115.
            val = p1_df.iloc[0]['Unified_Oil']
            print(f"First Month Unified_Oil Mean: {val}")
            if 110 < val < 120:
                 print("Success: Value is reasonable mean.")
            else:
                 print(f"Failure: Unexpected value {val}")

            # Verify get_data_from_inspector compatibility
            print("\nTesting get_data_from_inspector compatibility...")
            schedule_df = pd.DataFrame({'Well': ['W1'], 'Profile': ['P1']})
            inspector_data = data['inspector_loaded_data']
            inspector_map = data.get('inspector_column_map', {})
            
            well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)
            
            if 'W1' in well_data:
                w1_df = well_data['W1']
                print(f"W1 Shape: {w1_df.shape}")
                print(f"W1 Columns: {w1_df.columns.tolist()}")
                if 'Oil_Rate' in w1_df.columns and w1_df['Oil_Rate'].sum() > 0:
                    print("Success: get_data_from_inspector handled Unified data correctly.")
                else:
                    print(f"Failure: Oil_Rate missing or empty. Sum: {w1_df.get('Oil_Rate', pd.Series()).sum()}")
                    assert False
            else:
                print("Failure: W1 not found in well_data.")
                assert False
                 
        else:
            print(f"Failure: Config load failed: {err}")
            for e in data.get('load_errors', []): print(e)
            assert False
            
    finally:
        if os.path.exists('opt_source.xlsx'): os.remove('opt_source.xlsx')

if __name__ == "__main__":
    test_optimization()
    print("\nTest Passed!")
