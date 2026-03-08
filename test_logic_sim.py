import unittest
import pandas as pd
import numpy as np
import logic_sim

class TestLogicSim(unittest.TestCase):
    def test_run_simulation_network(self):
        well_data = {
            'W1': pd.DataFrame({'Oil_Rate': [1000, 1000], 'Water_Rate': [0, 0], 'Gas_Rate': [10, 10]})
        }
        schedule_df = pd.DataFrame({'Start_Month': [0]}, index=['W1'])
        network_config = [
            {'id': 'FPSO', 'name': 'FPSO', 'parent': None, 'wells': ['W1'], 'lim_liq': 500}
        ]

        res_df, def_df, snap = logic_sim.run_simulation_network(well_data, schedule_df, network_config, duration_years=1/12)

        self.assertFalse(res_df.empty)
        self.assertFalse(def_df.empty)
        self.assertFalse(snap.empty)

        self.assertAlmostEqual(res_df['Actual_Oil'].iloc[0], 500.0)

    def test_calculate_potential_eur(self):
        well_data = {
            'W1': pd.DataFrame({'Oil_Rate': [1000, 1000]})
        }
        schedule_df = pd.DataFrame({'Start_Month': [0]}, index=['W1'])
        eur = logic_sim.calculate_potential_eur(well_data, schedule_df)
        self.assertAlmostEqual(eur, (2000 * 30.44) / 1e6)

    def test_run_simulation_network_gas_limits(self):
        well_data = {
            'W1': pd.DataFrame({'Oil_Rate': [500, 500], 'Water_Rate': [0, 0], 'Gas_Rate': [1000, 1000], 'Availability_Raw': ['0.9', '0.9']})
        }
        schedule_df = pd.DataFrame({'Start_Month': [0]}, index=['W1'])
        network_config = [
            {'id': 'FPSO', 'name': 'FPSO', 'parent': None, 'wells': ['W1'], 'lim_gas': 500, 'lim_wat': 100, 'lim_oil': 200, 'lim_sink': 0.0}
        ]

        res_df, def_df, snap = logic_sim.run_simulation_network(well_data, schedule_df, network_config, duration_years=1/12)

        self.assertFalse(res_df.empty)
        self.assertAlmostEqual(res_df['Actual_Oil'].iloc[0], 200 * 0.9)

    def test_run_simulation_network_empty_df(self):
        # Empty final results by passing empty wells in schedule
        schedule_df = pd.DataFrame({'Start_Month': []})
        res2, def2, snap2 = logic_sim.run_simulation_network({}, schedule_df, [])
        self.assertTrue(res2.empty)

    def test_run_simulation_network_solver_fallback(self):
        # Provoke an unsolvable LP to hit x_sol = np.zeros
        well_data = {
            'W1': pd.DataFrame({'Oil_Rate': [1000], 'Water_Rate': [1000], 'Gas_Rate': [1000]})
        }
        schedule_df = pd.DataFrame({'Start_Month': [0]}, index=['W1'])
        network_config = [
            {'id': 'FPSO', 'name': 'FPSO', 'parent': None, 'wells': ['W1'], 'lim_oil': -100} # Impossible constraint
        ]

        res_df, def_df, snap = logic_sim.run_simulation_network(well_data, schedule_df, network_config, duration_years=1/12)
        self.assertEqual(res_df['Actual_Oil'].iloc[0], 0.0) # Fallback shut-in

    def test_calculate_potential_eur_missing(self):
        self.assertEqual(logic_sim.calculate_potential_eur({}, pd.DataFrame()), 0)

if __name__ == '__main__':
    unittest.main()
