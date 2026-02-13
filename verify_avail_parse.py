import pandas as pd
import numpy as np
import logic_units

def verify_parsing():
    # 1. Test "96%"
    val1 = "96%"
    arr1 = logic_units.parse_availability(val1, 10, None)
    print(f"Input: {val1} -> First step: {arr1[0]}")
    if abs(arr1[0] - 0.96) < 1e-4:
        print("Success for 96%")
    else:
        print(f"Failed for 96%. Got {arr1[0]}")
        
    # 2. Test "96" (float/int)
    val2 = "96"
    arr2 = logic_units.parse_availability(val2, 10, None)
    print(f"Input: {val2} -> First step: {arr2[0]}")
    if abs(arr2[0] - 0.96) < 1e-4:
        print("Success for 96")
    
    # 3. Test Schedule with 96%
    val3 = "2025-01-05; 96%"
    # Need start_date
    start = pd.Timestamp("2024-01-01")
    arr3 = logic_units.parse_availability(val3, 20, start)
    # Check later steps
    print(f"Input: {val3} -> Step 15 (Jan 2025+): {arr3[15]}")
    if abs(arr3[15] - 0.96) < 1e-4:
        print("Success for schedule 96%")
    
    # 4. Test "0.96"
    val4 = "0.96"
    arr4 = logic_units.parse_availability(val4, 10, None)
    print(f"Input: {val4} -> First step: {arr4[0]}")
    if abs(arr4[0] - 0.96) < 1e-4:
        print("Success for 0.96")

if __name__ == "__main__":
    verify_parsing()
