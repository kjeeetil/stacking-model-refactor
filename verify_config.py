import logic_io # type: ignore
import pandas as pd # type: ignore
import io

def test_template_roundtrip():
    print("Generating template...")
    template_bytes = logic_io.get_template_config()
    
    # Simulate file upload
    f = io.BytesIO(template_bytes)
    f.name = "template.xlsx"
    
    print("Loading template...")
    data, err = logic_io.load_config_file(f)
    
    if err:
        print(f"ERROR: {err}")
        return
    
    print("Loaded data keys:", data.keys())
    
    if 'inspector_column_map' in data:
        print("Inspector Column Map found:")
        for k, v in data['inspector_column_map'].items():
            print(f"  {k}: {v}")
    else:
        print("ERROR: inspector_column_map NOT found!")

    if 'cfg_wells' in data:
        print("Wells Config found:")
        print(data['cfg_wells'].head())
    else:
        print("ERROR: cfg_wells NOT found!")

    print("Verification Complete.")

if __name__ == "__main__":
    test_template_roundtrip()
