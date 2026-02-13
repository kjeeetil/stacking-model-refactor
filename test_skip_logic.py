import pandas as pd # type: ignore
import os
import io
import logic_io # type: ignore

def test_skip_broken_profile():
    print("Testing skip logic for broken profile...")
    # Create a dummy config with one good and one bad profile
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        # Wells sheet
        pd.DataFrame({'Well': ['GoodWell', 'BadWell'], 'Profile': ['GoodProfile', 'BadProfile'], 'Active': [True, True], 'Start_Month': [1, 1], 'Capex ($MM)': [10, 10]}).to_excel(writer, sheet_name='Wells', index=False)
        
        # Create a valid external file
        with pd.ExcelWriter('good_source.xlsx') as w_src:
             pd.DataFrame({'Date': [1, 2], 'Oil': [100, 200]}).to_excel(w_src, index=False)
        
        # Profile_Config sheet
        pd.DataFrame({
            'Profile': ['GoodProfile', 'BadProfile'],
            'Source_File': [os.path.abspath('good_source.xlsx'), 'non_existent_file.xlsx'],
            'Date': ['Date', 'Date'],
            'Oil': ['Oil', 'Oil']
        }).to_excel(writer, sheet_name='Profile_Config', index=False)
    
    output.seek(0)
    data, err = logic_io.load_config_file(output)
    
    # Cleanup
    if os.path.exists('good_source.xlsx'): os.remove('good_source.xlsx')

    if data:
        # Check Errors
        if 'load_errors' in data:
            print(f"Captured {len(data['load_errors'])} errors.")
            for e in data['load_errors']: print(f"  - {e}")
            assert any("File not found" in e for e in data['load_errors'])
        else:
            print("Failure: No errors captured.")
            assert False
            
        # Check Map
        pmap = data.get('inspector_column_map', {})
        print(f"Loaded Profiles: {list(pmap.keys())}")
        
        if 'GoodProfile' in pmap:
            print("Success: GoodProfile loaded.")
        else:
             print("Failure: GoodProfile NOT loaded.")
             assert False
             
        if 'BadProfile' not in pmap:
            print("Success: BadProfile skipped.")
        else:
            print("Failure: BadProfile WAS loaded (should have been skipped).")
            assert False

    else:
        print(f"Failure: Config load failed completely: {err}")
        assert False

if __name__ == "__main__":
    test_skip_broken_profile()
    print("\nTest Passed!")
