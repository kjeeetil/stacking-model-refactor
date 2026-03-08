import unittest
import pandas as pd
import numpy as np
import logic_econ

class TestLogicEconMissing(unittest.TestCase):
    def test_calculate_cashflow_exceptions(self):
        # 41: min_well_start exception
        sim_results = pd.DataFrame({
            'Step': [1], 'Actual_Oil': [1000], 'Actual_Wat': [0], 'Actual_Liq': [1000]
        })
        schedule_df = pd.DataFrame({'Start_Month': ['invalid']}) # triggers exception on int conversion
        fac_capex = 5
        econ_params = {'oil_price': 50, 'fixed_opex_monthly': 100000, 'var_oil_opex': 5, 'var_wat_opex': 0, 'discount': 0.1}

        df, dcf = logic_econ.calculate_cashflow(sim_results, schedule_df, fac_capex, econ_params)
        self.assertFalse(df.empty)

        # 47-48: fac profile min month exception
        fac_profile = pd.DataFrame({'Month': ['invalid'], 'Capex': [10]})
        df2, dcf2 = logic_econ.calculate_cashflow(sim_results, schedule_df, fac_capex, econ_params, fac_profile)
        self.assertFalse(df2.empty)

        # 84-85: well capex exception
        schedule_df3 = pd.DataFrame({'Start_Month': [1], 'Capex': ['invalid']})
        df3, dcf3 = logic_econ.calculate_cashflow(sim_results, schedule_df3, fac_capex, econ_params)
        self.assertFalse(df3.empty)

        # 88-94: fac capex exception
        fac_profile3 = pd.DataFrame({'Month': [1], 'Capex': ['invalid']})
        df4, dcf4 = logic_econ.calculate_cashflow(sim_results, schedule_df3, fac_capex, econ_params, fac_profile3)
        self.assertFalse(df4.empty)

    def test_calculate_well_economics_exceptions(self):
        # 127: well capex exception
        sim_results = pd.DataFrame({
            'Step': [1], 'Well': ['W1'], 'Actual_Oil': [1000], 'Actual_Wat': [0], 'Potential_Oil': [1000], 'Deferred_Oil': [0]
        })
        schedule_df = pd.DataFrame({'Start_Month': [1], 'Capex': ['invalid']}, index=['W1'])
        econ_params = {'oil_price': 50, 'var_oil_opex': 5, 'var_wat_opex': 0, 'discount': 0.1}
        well_objects = {}
        df, details = logic_econ.calculate_well_economics(sim_results, schedule_df, well_objects, econ_params)
        self.assertFalse(df.empty)

    def test_calculate_project_economics_exceptions(self):
        # 157: Empty cf_df handled implicitly but explicitly called here
        metrics = logic_econ.calculate_project_economics(pd.DataFrame())
        self.assertEqual(metrics['irr'], 0)

if __name__ == '__main__':
    unittest.main()
