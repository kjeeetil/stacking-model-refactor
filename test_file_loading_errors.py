import pandas as pd # type: ignore
import os
import io
import logic_io # type: ignore

def test_missing_external_file():
    print("Testing missing external file...")
    # Create a dummy config with a missing external file
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        # Wells sheet
        pd.DataFrame({'Well': ['TestWell'], 'Profile': ['TestProfile'], 'Active': [True], 'Start_Month': [1], 'Capex ($MM)': [10]}).to_excel(writer, sheet_name='Wells', index=False)
        # Profile_Config sheet
        pd.DataFrame({
            'Profile': ['TestProfile'],
            'Source_File': ['non_existent_file.xlsx'],
            'Date': ['Month'],
            'Oil': ['Oil Rate']
        }).to_excel(writer, sheet_name='Profile_Config', index=False)
    
    output.seek(0)
    data, err = logic_io.load_config_file(output)
    
    if data and 'load_errors' in data:
        print("Success: Captured load errors.")
        for e in data['load_errors']:
            print(f"  Captured Error: {e}")
        assert any("File not found" in e for e in data['load_errors'])
    else:
        print("Failure: Did not capture load errors.")
        assert False

def test_corrupted_external_file():
    print("\nTesting corrupted external file...")
    # Create a dummy "corrupted" file (just a text file with .xlsx extension)
    with open("corrupted.xlsx", "w") as f:
        f.write("This is not an excel file")
    
    try:
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            # Wells sheet
            pd.DataFrame({'Well': ['TestWell'], 'Profile': ['TestProfile'], 'Active': [True], 'Start_Month': [1], 'Capex ($MM)': [10]}).to_excel(writer, sheet_name='Wells', index=False)
            # Profile_Config sheet
            pd.DataFrame({
                'Profile': ['TestProfile'],
                'Source_File': [os.path.abspath('corrupted.xlsx')],
                'Date': ['Month'],
                'Oil': ['Oil Rate']
            }).to_excel(writer, sheet_name='Profile_Config', index=False)
        
        output.seek(0)
        data, err = logic_io.load_config_file(output)
        
        if data and 'load_errors' in data:
            print("Success: Captured load errors.")
            for e in data['load_errors']:
                print(f"  Captured Error: {e}")
            assert any("error" in e or "Bad Zip file" in e for e in data['load_errors'])
        else:
            print("Failure: Did not capture load errors.")
            assert False
    finally:
        if os.path.exists("corrupted.xlsx"):
            os.remove("corrupted.xlsx")

if __name__ == "__main__":
    test_missing_external_file()
    test_corrupted_external_file()
    print("\nAll automated tests passed!")
