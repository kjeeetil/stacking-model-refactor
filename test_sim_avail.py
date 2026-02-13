
import pandas as pd
import numpy as np
import logic_sim

def test_sim():
    # 1. Create Data
    # Well with 2000 bbl/d potential
    dates = pd.date_range(start='2025-01-01', periods=12, freq='MS')
    w_df = pd.DataFrame({
        'Unified_Date': dates,
        'Oil_Rate': [2000.0] * 12,
        'Water_Rate': [0.0] * 12,
        'Gas_Rate': [1000.0] * 12 # 1000 mcf/d GOR 0.5
    })
    
    # Add Availability column if logic_sim supports per-well (it does)
    # 50% Availability
    # w_df['Availability_Raw'] = "50%" 
    # logic_sim expects 'Availability_Raw' in the DF passed in well_data
    w_df['Availability_Raw'] = "50%"

    well_data = {'Well_1': w_df}
    
    # 2. Schedule
    schedule = pd.DataFrame({'Start_Month': [0]}, index=['Well_1'])
    
    # 3. Network Config (Limit 1000 Oil)
    network = [
        {'id': 'Platform', 'wells': ['Well_1'], 'lim_oil': 1000.0}
    ]
    
    # 4. Run Sim
    print("Running Simulation with Potential=2000, Limit=1000, Avail=50%...")
    res, d, s = logic_sim.run_simulation_network(well_data, schedule, network, duration_years=1.0)
    
    # 5. Inspect Results
    # Expected: 
    # SD Rate = 1000 (Constrained)
    # Cal Rate = 500 (1000 * 0.5)
    
    row = res.iloc[0]
    print(f"Step 1 Results:")
    print(f"Potential (SD): {row['Potential_Oil']}")
    print(f"Stream Day Actual: {row['Actual_Oil'] / 0.5 if row['Actual_Oil'] > 0 else 0}") # Reverse calc
    # Wait, logic_sim output has 'StreamDay_Oil' but it's POTENTIAL.
    # What about ACTUAL Stream Day?
    # Logic Sim calculates `act_o_sd` internally but doesn't output it in `results`.
    # It outputs `Actual_Oil` which is Calendar.
    # It outputs `Deferred_Oil` which is (Pot_SD - Act_SD) * Avail (maybe?)
    
    # Let's verify deferred.
    # Pot_SD = 2000.
    # Limit = 1000.
    # Act_SD = 1000.
    # Deferred_SD_Rate = 1000.
    # Deferred_Cal = 1000 * 0.5 = 500.
    
    print(f"Actual (Cal): {row['Actual_Oil']}")
    print(f"Deferred (Cal?): {row['Deferred_Oil']}")
    
    # Assertions
    # If optimization is respecting SD limit:
    assert abs(row['Actual_Oil'] - 500.0) < 1.0, f"Expected 500.0, got {row['Actual_Oil']}"
    
    print("\nTest 2: Gas Constraint")
    # Limit Gas to 500.
    # Potential Gas = 1000.
    # Expected: SD Gas = 500. SD Oil = 1000 (since GOR=0.5).
    # Cal Oil = 500.
    
    network_g = [
        {'id': 'Platform', 'wells': ['Well_1'], 'lim_gas': 500.0}
    ]
    print("Running Simulation with Gas Limit=500...")
    res_g, _, _ = logic_sim.run_simulation_network(well_data, schedule, network_g, duration_years=1.0)
    row_g = res_g.iloc[0]
    print(f"Actual Oil (Cal): {row_g['Actual_Oil']}")
    
    # Gas Pot 1000. Limit 500. Choke 0.5.
    # Oil Pot 2000. Choke 0.5 -> SD 1000.
    # Cal Oil = 1000 * 0.5 = 500.
    
    assert abs(row_g['Actual_Oil'] - 500.0) < 1.0, f"Expected 500.0, got {row_g['Actual_Oil']}"
    print("Sim Success")

if __name__ == "__main__":
    test_sim()
