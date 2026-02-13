import unittest
import pandas as pd # type: ignore
import numpy as np # type: ignore
from logic_units import parse_availability # type: ignore
import logic_sim # type: ignore

class TestAvailabilityValues(unittest.TestCase):
    def test_availability_simulation(self):
        # Setup specific scenario: 
        # Well A with constant rate 100 stb/d
        # Availability 50%
        # Result should be 50 stb/d Actual, 100 stb/d Stream Day
        
        # 1. Mock Schedule and Curves
        schedule_df = pd.DataFrame({'Start_Month': [0], 'Profile': ['Prof_A']}, index=['Well_A'])
        
        # Mocking well_data dict as passed to logic_sim
        # Well data needs 'Oil_Rate', 'Water_Rate', 'Gas_Rate'
        well_data = {
            'Well_A': pd.DataFrame({
                'Unified_Date': pd.date_range('2025-01-01', periods=5, freq='MS'),
                'Oil_Rate': [100.0] * 5,
                'Water_Rate': [0.0] * 5,
                'Gas_Rate': [0.0] * 5
            })
        }
        
        # 2. Mock Network
        network_config = [{'id': 'FPSO', 'lim_oil': 1000, 'wells': ['Well_A']}]
        
        # 3. Availability Schedule: 50% constant
        availability = "2025-01-01; 50%"
        avail_arr = parse_availability(0.5, 5, pd.Timestamp('2025-01-01'))
        
        # 4. Run Calc
        # Note: logic_sim now accepts array for availability
        res_df, def_df, snap = logic_sim.run_simulation_network(well_data, schedule_df, network_config, duration_years=5/12, availability=avail_arr)
        
        # 5. Assertions
        # Actual Oil should be 50
        print("Result Head:")
        print(res_df[['Step', 'Actual_Oil', 'Potential_Oil', 'StreamDay_Oil']].head())
        
        self.assertTrue(np.allclose(res_df['Actual_Oil'], 50.0))
        self.assertTrue(np.allclose(res_df['StreamDay_Oil'], 100.0))
        self.assertTrue(np.allclose(res_df['Potential_Oil'], 100.0))
        
        # Cumulative should be 50 * 30.44 * 5
        total_oil = snap.loc['Well_A', 'Actual_Oil']
        expected_total = 50.0 * 5
        self.assertAlmostEqual(total_oil, expected_total, delta=0.5)

if __name__ == '__main__':
    unittest.main()
