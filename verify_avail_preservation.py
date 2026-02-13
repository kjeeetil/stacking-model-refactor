
import pandas as pd
import logic_units

def verify_avail_raw():
    df = pd.DataFrame({'Date': ['2025-01-01'], 'Oil': [1000]})
    cfg = {'Date': 'Date', 'Oil': 'Oil', 'Availability': '95%'}
    
    norm = logic_units.normalize_profile(df, cfg)
    
    if 'Availability_Raw' in norm.columns:
        val = norm['Availability_Raw'].iloc[0]
        print(f"Success: Availability_Raw preserved. Value: {val}")
        if val == '95%':
            print("Value matches input.")
        else:
            print(f"Value mismatch. Expected '95%', got {val}")
    else:
        print("Failure: Availability_Raw NOT found in normalized dataframe.")
        print(f"Columns: {norm.columns}")

if __name__ == "__main__":
    verify_avail_raw()
