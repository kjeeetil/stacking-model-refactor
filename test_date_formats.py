import pandas as pd
import os
import io
import logic_io
import view_inspector

def test_custom_date_formats():
    print("Testing custom date formats...")
    
    # Setup test file with ambiguous date: 01-02-2023 
    # (Could be Jan 2nd or Feb 1st depending on format)
    # Let's say we want DD-MM-YYYY -> Feb 1st.
    
    # In Excel, dates are often stored as numbers, but let's assume text storage for format testing
    # Write a CSV then load it as Excel to simulate text-based dates? Or just write strings.
    
    df_src = pd.DataFrame({
        'DateStr': ['01-02-2023', '01-03-2023'], # Feb 1st, Mar 1st if DD-MM
        'Oil': [100, 200]
    })
    
    with pd.ExcelWriter('date_test_source.xlsx') as w:
        df_src.to_excel(w, index=False)
        
    try:
        # Create Config
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            pd.DataFrame({'Well': ['W1'], 'Profile': ['P1'], 'Active': [True], 'Start_Month': [1], 'Capex ($MM)': [10]}).to_excel(writer, sheet_name='Wells', index=False)
            
            pd.DataFrame({
                'Profile': ['P1'],
                'Source_File': [os.path.abspath('date_test_source.xlsx')],
                'Date': ['DateStr'],
                'Date_Format': ['%d-%m-%Y'], # Expecting DD-MM-YYYY
                'Oil': ['Oil']
            }).to_excel(writer, sheet_name='Profile_Config', index=False)
            
        output.seek(0)
        data, err = logic_io.load_config_file(output)
        
        if data and 'inspector_loaded_data' in data:
            raw_df = data['inspector_loaded_data']['P1']
            cfg = data['inspector_column_map']['P1']
            
            # Use view_inspector logic to normalize
            # We need to mock st.session_state or just call normalize_profile directly?
            # normalize_profile is a pure function if we disregard st.error calls?
            # Wait, normalize_profile uses LIQUID_FACTORS global. That's fine.
            
            norm_df = view_inspector.normalize_profile(raw_df, cfg)
            
            if not norm_df.empty:
                # Check first date
                d1 = norm_df.iloc[0]['Unified_Date']
                print(f"Parsed Date 1: {d1}")
                
                # We expect 2023-02-01 (Feb 1st) NOT Jan 2nd
                if d1.month == 2 and d1.day == 1:
                    print("Success: Date parsed correctly as DD-MM-YYYY")
                elif d1.month == 1 and d1.day == 2:
                    print("Failure: Parsed as MM-DD-YYYY")
                    assert False
                else:
                    print(f"Failure: Unexpected date {d1}")
                    assert False
            else:
                print("Failure: Normalization returned empty dataframe")
                assert False
        else:
            print(f"Failure: Config load failed: {err}")
            for e in data.get('load_errors', []): print(e)
            assert False
            
    finally:
        if os.path.exists('date_test_source.xlsx'): os.remove('date_test_source.xlsx')

if __name__ == "__main__":
    test_custom_date_formats()
    print("\nTest Passed!")
