import unittest
import pandas as pd
import numpy as np
import logic_sim

class TestLogicSimExpanded(unittest.TestCase):
    def test_run_simulation_hierarchy_liquid_constraint(self):
        # 1. Setup
        # Network: Platform (Limit 1000) -> Manifold -> Well A (800), Well B (800)
        # Total Potential 1600 > 1000 -> Should be constrained

        network_config = [
            {'id': 'Platform', 'name': 'Platform', 'parent': None, 'lim_liq': 1000.0, 'type': 'node'},
            {'id': 'Manifold', 'name': 'Manifold', 'parent': 'Platform', 'type': 'node', 'wells': ['Well_A', 'Well_B']}
        ]

        schedule_df = pd.DataFrame({
            'Start_Month': [0, 0],
            'Profile': ['P_A', 'P_B']
        }, index=['Well_A', 'Well_B'])

        dates = pd.date_range('2025-01-01', periods=5, freq='MS')
        well_data = {
            'Well_A': pd.DataFrame({
                'Unified_Date': dates,
                'Oil_Rate': [800.0] * 5,
                'Water_Rate': [0.0] * 5,
                'Gas_Rate': [0.0] * 5
            }),
            'Well_B': pd.DataFrame({
                'Unified_Date': dates,
                'Oil_Rate': [800.0] * 5,
                'Water_Rate': [0.0] * 5,
                'Gas_Rate': [0.0] * 5
            })
        }

        # 2. Run
        res_df, def_df, snap = logic_sim.run_simulation_network(well_data, schedule_df, network_config, duration_years=5/12)

        # 3. Assertions
        # Total Actual Oil should be limited to 1000
        step_sums = res_df.groupby('Step')['Actual_Oil'].sum()
        self.assertTrue(np.allclose(step_sums, 1000.0))

        # Deferred Oil should be ~600 (1600 - 1000)
        def_sums = res_df.groupby('Step')['Deferred_Oil'].sum()
        self.assertTrue(np.allclose(def_sums, 600.0))

        # Verify Constraint History
        self.assertEqual(def_df['Constraint'].iloc[0], "Network Constraint")

    def test_run_simulation_gas_constraint(self):
        # 1. Setup - Gas Limit
        # Well A: Oil 100, Gas 1000. Limit Gas 500.
        # Should cut production by half -> Oil 50, Gas 500.

        network_config = [
            {'id': 'Platform', 'name': 'Platform', 'parent': None, 'lim_gas': 500.0, 'wells': ['Well_A']}
        ]

        schedule_df = pd.DataFrame({'Start_Month': [0]}, index=['Well_A'])
        dates = pd.date_range('2025-01-01', periods=3, freq='MS')
        well_data = {
            'Well_A': pd.DataFrame({
                'Unified_Date': dates,
                'Oil_Rate': [100.0] * 3,
                'Water_Rate': [0.0] * 3,
                'Gas_Rate': [1000.0] * 3
            })
        }

        # 2. Run
        res_df, def_df, snap = logic_sim.run_simulation_network(well_data, schedule_df, network_config, duration_years=3/12)

        # 3. Assertions
        # Actual Gas should be 500
        self.assertTrue(np.allclose(res_df['Actual_Gas'], 500.0))
        # Actual Oil should be 50 (proportional cut)
        self.assertTrue(np.allclose(res_df['Actual_Oil'], 50.0))

    def test_run_simulation_availability_raw_in_data(self):
        # 1. Setup
        schedule_df = pd.DataFrame({'Start_Month': [0]}, index=['Well_A'])
        dates = pd.date_range('2025-01-01', periods=3, freq='MS')

        # Well Data contains Availability_Raw column
        well_data = {
            'Well_A': pd.DataFrame({
                'Unified_Date': dates,
                'Oil_Rate': [100.0] * 3,
                'Water_Rate': [0.0] * 3, # Required col
                'Gas_Rate': [0.0] * 3,   # Optional but good to have
                'Availability_Raw': ['50%'] * 3 # Should be parsed
            })
        }
        network_config = [{'id': 'N', 'wells': ['Well_A']}]

        # 2. Run
        res_df, _, _ = logic_sim.run_simulation_network(well_data, schedule_df, network_config, duration_years=3/12)

        # 3. Assertions
        # Actual should be 50
        self.assertTrue(np.allclose(res_df['Actual_Oil'], 50.0))
        # StreamDay should remain 100 (capacity)
        self.assertTrue(np.allclose(res_df['StreamDay_Oil'], 100.0))

    def test_run_simulation_empty_data(self):
        # 1. Setup
        schedule_df = pd.DataFrame({'Start_Month': [0]}, index=['Well_A'])
        well_data = {} # Empty
        network_config = [{'id': 'N', 'wells': ['Well_A']}]

        # 2. Run
        res_df, _, _ = logic_sim.run_simulation_network(well_data, schedule_df, network_config, duration_years=1/12)

        # 3. Assertions
        # Since 'Well_A' is in schedule, it creates a result entry initialized to zeros
        self.assertFalse(res_df.empty)
        self.assertEqual(res_df['Actual_Oil'].sum(), 0.0)

    def test_calculate_potential_eur(self):
        # 1. Setup
        schedule_df = pd.DataFrame({'Start_Month': [0]}, index=['Well_A'])
        well_data = {
            'Well_A': pd.DataFrame({
                'Oil_Rate': [100.0, 100.0] # 2 months
            })
        }

        # 2. Run
        eur = logic_sim.calculate_potential_eur(well_data, schedule_df)

        # 3. Assertions
        # Total = 200 * 30.44 / 1e6
        expected = 200.0 * 30.44 / 1e6
        self.assertAlmostEqual(eur, expected)

if __name__ == '__main__':
    unittest.main()
