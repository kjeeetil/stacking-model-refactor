
import pandas as pd
import numpy as np

def verify_resample():
    # Mimic the inspector dataframe structure
    data = {
        'Date': pd.date_range('2025-01-01', periods=5, freq='D'),
        'Oil_Rate': [100, 200, 300, 400, 500],
        'Availability_Raw': ['95%', '95%', '95%', '95%', '95%']
    }
    df = pd.DataFrame(data)
    df.set_index('Date', inplace=True)
    
    print("Original Types:")
    print(df.dtypes)
    
    try:
        # Proposed Fix Logic
        numeric_cols = df.select_dtypes(include=[np.number]).columns
        resampled = df[numeric_cols].resample('MS').mean().fillna(0)
        
        print("\nResampled Value:")
        print(resampled)
        print("Success: Resampling worked with mixed types.")
    except Exception as e:
        print(f"\nFailed: {e}")

if __name__ == "__main__":
    verify_resample()
