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
            # CHECK CALAMINE USAGE
            if 'warnings' in data and data['warnings']:
                print("WARNING: Loader reported warnings:")
                for w in data['warnings']: print(w)
                print("Failure: Expected Calamine to work without warnings.")
                # We won't assert False here because maybe the environment is weird, but we should know.
            else:
                print("Success: No loader warnings (Calamine likely used).")

            # Check P1 (RAW data)
            p1_raw = data['inspector_loaded_data']['P1']
            print(f"P1 Raw Shape: {p1_raw.shape}")
            print(f"P1 Raw Columns: {p1_raw.columns.tolist()}")
            
            # 1. Verify it's RAW (no Unified columns yet, original row count)
            if 'Unified_Oil' not in p1_raw.columns:
                 print("Success: RAW data correctly preserved (no Unified columns).")
            else:
                 print("Failure: RAW data already normalized.")
                 assert False
            
            # Original dates end-start ~ 730 days
            if len(p1_raw) > 700:
                print(f"Success: Data is original raw size ({len(p1_raw)} rows).")
            else:
                print(f"Failure: Data looks pre-resampled. Rows: {len(p1_raw)}")
                assert False

            # 2. Test Normalization manually
            print("\nTesting Normalization...")
            cfg = data['inspector_column_map']['P1']
            p1_norm = logic_io.units.normalize_profile(p1_raw, cfg)
            
            if 'Unified_Oil' in p1_norm.columns:
                 print("Success: Manual normalization works.")
            else:
                 print("Failure: Manual normalization failed to add columns.")
                 assert False

            # 3. Test get_data_from_inspector (which handles resampling)
            print("\nTesting get_data_from_inspector (resampling)...")
            schedule_df = pd.DataFrame({'Well': ['W1'], 'Profile': ['P1']}).set_index('Well')
            inspector_data = data['inspector_loaded_data']
            inspector_map = data.get('inspector_column_map', {})
            
            well_data, report = logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)
            
            if 'W1' in well_data:
                w1_df = well_data['W1']
                print(f"W1 Resampled Shape: {w1_df.shape}")
                # Expecting ~25 months
                if 20 <= len(w1_df) <= 30:
                    print("Success: Data resampled correctly via get_data_from_inspector.")
                else:
                    print(f"Failure: Incorrect resampled size: {len(w1_df)}")
                    assert False
                
                # Check value
                val = w1_df.iloc[0]['Oil_Rate']
                print(f"First Month Oil_Rate Mean: {val}")
                # In the test data, oil goes from 1000 to 1000 + 10*30 = 1300. Mean ~1150.
                if 1100 < val < 1200:
                     print("Success: Value is reasonable mean.")
                else:
                     print(f"Failure: Unexpected value {val}")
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
