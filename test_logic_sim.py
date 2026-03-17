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

    def test_network_child_nodes(self):
        well_data = {
            'W1': pd.DataFrame({'Oil_Rate': [1000], 'Water_Rate': [0], 'Gas_Rate': [0]})
        }
        schedule_df = pd.DataFrame({'Start_Month': [0]}, index=['W1'])
        network_config = [
            {'id': 'Manifold', 'name': 'Manifold', 'parent': 'FPSO', 'wells': ['W1']},
            {'id': 'FPSO', 'name': 'FPSO', 'parent': None, 'wells': []}
        ]
        res_df, _, _ = logic_sim.run_simulation_network(well_data, schedule_df, network_config, duration_years=1/12)
        self.assertFalse(res_df.empty)

    def test_parse_availability_exceptions(self):
        well_data = {
            'W1': pd.DataFrame({'Oil_Rate': [1000, 1000], 'Water_Rate': [0, 0], 'Gas_Rate': [0, 0], 'Availability_Raw': ['[invalid]', '[invalid]']})
        }
        schedule_df = pd.DataFrame({'Start_Month': [0]}, index=['W1'])
        network_config = [
            {'id': 'FPSO', 'name': 'FPSO', 'parent': None, 'wells': ['W1']}
        ]

        # `logic_sim.run_simulation_network` calls `parse_availability(raw, input_steps, sd)` where raw='[invalid]'.
        # This falls through `logic_units.parse_availability` and might return an empty array or raise.
        # But wait, `logic_units.parse_availability` doesn't raise if it falls through to schedule parsing, it just returns default_arr.
        # To force `parse_availability` to raise inside `logic_sim.py` and hit lines 101-102 and 173-174,
        # we can mock `logic_sim.parse_availability` to raise an Exception.
        from unittest.mock import patch
        with patch('logic_sim.parse_availability', side_effect=Exception('Mock Error')):
            res_df, _, _ = logic_sim.run_simulation_network(well_data, schedule_df, network_config, duration_years=1/12)
        self.assertFalse(res_df.empty)

    def test_availability_padding(self):
        well_data = {
            'W1': pd.DataFrame({'Oil_Rate': [1000, 1000], 'Water_Rate': [0, 0], 'Gas_Rate': [0, 0]})
        }
        schedule_df = pd.DataFrame({'Start_Month': [0]}, index=['W1'])
        network_config = [
            {'id': 'FPSO', 'name': 'FPSO', 'parent': None, 'wells': ['W1']}
        ]
        # duration is 1/12 year (1 month), total steps = 1. If availability is single element list, should pad?
        # Let's make duration 3 months, total steps 3, but availability list is 1 item.
        res_df, _, _ = logic_sim.run_simulation_network(well_data, schedule_df, network_config, duration_years=3/12, availability=[0.9])
        self.assertEqual(len(res_df), 3)

    def test_type_curve_max_cum(self):
        well_data = {
            'W1': pd.DataFrame({'Oil_Rate': [1000, 1000], 'Water_Rate': [0, 0], 'Gas_Rate': [0, 0]})
        }
        schedule_df = pd.DataFrame({'Start_Month': [0]}, index=['W1'])
        network_config = [
            {'id': 'FPSO', 'name': 'FPSO', 'parent': None, 'wells': ['W1']}
        ]

        # We need to mock the type curve built in run_simulation_network or provide data that creates a small max_cum_oil.
        # The function logic_sim.run_simulation_network builds curves from well_data.
        # days = 30.44. rate = 1.0 -> month 1 cum = 30.44. month 2 cum = 60.88.
        # max_cum_oil will be 60.88.
        # But we need current_cum_oil to exceed it.
        # If we run simulation for 3 months with input data only 2 months long,
        # it will use the type curve and current_cum_oil will exceed max_cum_oil on month 3.
        well_data_short = {
            'W1': pd.DataFrame({'Oil_Rate': [1.0, 1.0], 'Water_Rate': [0, 0], 'Gas_Rate': [0, 0]})
        }
        res_df, _, _ = logic_sim.run_simulation_network(well_data_short, schedule_df, network_config, duration_years=3/12)
        # Month 3 Actual_Oil should be 0 because it exceeded max_cum_oil.
        self.assertEqual(res_df.iloc[2]['Actual_Oil'], 0.0)

    def test_solver_child_constraint_and_history_padding(self):
        well_data = {
            'W1': pd.DataFrame({'Oil_Rate': [1000, 1000], 'Water_Rate': [0, 0], 'Gas_Rate': [0, 0]})
        }
        schedule_df = pd.DataFrame({'Start_Month': [0]}, index=['W1'])
        # A parent limit that causes LP failure -> solver fallback
        # And a child node with NO limits, which triggers lines 301-302 row_cons[c_idx] = 1.0
        network_config = [
            {'id': 'Manifold', 'name': 'Manifold', 'parent': 'FPSO', 'wells': ['W1']}, # missing lim_liq
            {'id': 'FPSO', 'name': 'FPSO', 'parent': None, 'wells': [], 'lim_oil': -100} # unsolvable
        ]

        res_df, def_df, _ = logic_sim.run_simulation_network(well_data, schedule_df, network_config, duration_years=2/12)
        self.assertEqual(res_df.iloc[0]['Actual_Oil'], 0.0)

    def test_constraint_history_padding(self):
        well_data = {
            'W1': pd.DataFrame({'Oil_Rate': [1000, 1000], 'Water_Rate': [0, 0], 'Gas_Rate': [0, 0]})
        }
        schedule_df = pd.DataFrame({'Start_Month': [0]}, index=['W1'])
        network_config = [
            {'id': 'FPSO', 'name': 'FPSO', 'parent': None, 'wells': ['W1']}
        ]

        from unittest.mock import patch

        # We want to force `constraint_history` to be shorter.
        # Line 442: `if len(constraint_history) < len(def_df):`
        # `constraint_history` gets appended in the loop.
        # If we patch `list.append` safely using a mock wrapper only for the constraint string, we can make it drop one.
        # Since `def_df` comes from `res_df` grouped by `Step`, it will have length total_steps.
        # Another way: `constraint_history` is a built-in list. We can't patch methods of list easily.
        # However, there is no `continue` in the loop that skips `constraint_history.append`.
        # Is it possible to patch `len()` built-in? No.
        # What if we patch `pd.DataFrame.groupby` to return a larger def_df?
        original_groupby = pd.DataFrame.groupby

        def mock_groupby(self, *args, **kwargs):
            # Check if grouping by 'Step'
            is_step = False
            if args and args[0] == 'Step':
                is_step = True
            elif kwargs.get('by') == 'Step':
                is_step = True

            if is_step:
                return type('MockGroupby', (), {
                    '__getitem__': lambda s, cols: type('MockGroupbyCols', (), {
                        'sum': lambda *a, **kw: pd.DataFrame({'Deferred_Oil': [0, 0, 0], 'Deferred_Gas': [0, 0, 0]}, index=[0, 1, 2])
                    })()
                })()
            return original_groupby(self, *args, **kwargs)

        with patch.object(pd.DataFrame, 'groupby', side_effect=mock_groupby, autospec=True):
            res_df, def_df, _ = logic_sim.run_simulation_network(well_data, schedule_df, network_config, duration_years=2/12)

        # Since def_df has length 3, and constraint_history has length 2, it padded.
        self.assertEqual(len(def_df['Constraint']), 3)

if __name__ == '__main__':
    unittest.main()
