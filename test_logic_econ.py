import unittest
import pandas as pd
import numpy as np
import logic_econ


class TestLogicEcon(unittest.TestCase):

    def test_calculate_irr_robust(self):
        # 1. Positive cashflows
        cf = [100, 100, 100]
        # For all positive, it returns (1+high)**12 - 1 where high is large
        res = logic_econ.calculate_irr_robust(cf)
        self.assertGreater(res, 100)

        # 2. Negative cashflows
        cf = [-100, -100, -100]
        res = logic_econ.calculate_irr_robust(cf)
        self.assertTrue(-1.0 <= res <= 0.0)

        # 3. Standard Project: -100, 50, 60 (Positive NPV at 0)
        # NPV(0) = 10. IRR should be > 0.
        cf = [-100, 50, 60]
        res = logic_econ.calculate_irr_robust(cf)
        self.assertGreater(res, 0.0)

        # 4. Standard Project: -100, 10, 10 (Negative NPV at 0)
        # NPV(0) = -80. IRR should be < 0.
        cf = [-100, 10, 10]
        res = logic_econ.calculate_irr_robust(cf)
        self.assertLess(res, 0.0)

        # 5. Empty
        self.assertTrue(np.isnan(logic_econ.calculate_irr_robust([])))

        # 6. Zero total
        self.assertEqual(logic_econ.calculate_irr_robust([0, 0]), 0.0)

    def test_calculate_cashflow(self):
        # Mock Sim Results
        sim_results = pd.DataFrame({
            'Step': [1, 2, 3],
            'Actual_Oil': [1000, 1000, 1000],
            'Actual_Wat': [0, 0, 0],
            'Actual_Liq': [1000, 1000, 1000]
        })

        # Mock Schedule
        schedule_df = pd.DataFrame({
            'Start_Month': [1],
            'Capex': [10]  # $10MM
        })

        econ_params = {
            'oil_price': 50,  # $50/bbl
            'fixed_opex_monthly': 100000,  # $0.1MM
            'var_oil_opex': 5,  # $5/bbl
            'var_wat_opex': 0,
            'discount': 0.1,
            'availability': 1.0
        }

        # Fac Capex
        fac_capex = 5  # $5MM

        df, dcf_sum = logic_econ.calculate_cashflow(
            sim_results, schedule_df, fac_capex, econ_params)

        self.assertFalse(df.empty)
        self.assertIn('Revenue_MM', df.columns)
        self.assertIn('Opex_MM', df.columns)
        self.assertIn('Capex_MM', df.columns)
        self.assertIn('NCF_MM', df.columns)
        self.assertIn('DCF_MM', df.columns)

        # Check Revenue
        # 1000 bbl/d * 30.44 days * $50 = $1,522,000 = $1.522 MM
        expected_rev = 1000 * 30.44 * 50 / 1e6
        # df starts at -23. We want to check step 1.
        self.assertAlmostEqual(df.loc[1, 'Revenue_MM'], expected_rev, places=3)

        # Check Capex
        # Month 1 (Step 1): Wells ($10MM) + Fac ($5MM) = $15MM
        self.assertEqual(df.index.min(), -23)
        self.assertEqual(df['Capex_Facilities_MM'].loc[-23], 5.0)
        self.assertEqual(df['Capex_Wells_MM'].loc[1], 10.0)

    def test_calculate_well_economics(self):
        # Mock Sim Results
        sim_results = pd.DataFrame({
            'Step': [1, 2],
            'Well': ['W1', 'W1'],
            'Actual_Oil': [1000, 1000],
            'Actual_Wat': [0, 0],
            'Potential_Oil': [1000, 1000],
            'Deferred_Oil': [0, 0]
        })

        schedule_df = pd.DataFrame({
            'Start_Month': [1],
            'Capex': [10]
        }, index=['W1'])

        econ_params = {
            'oil_price': 50,
            'var_oil_opex': 5,
            'var_wat_opex': 0,
            'discount': 0.1,
            'availability': 1.0
        }

        well_objects = {'W1': pd.DataFrame({'Oil_Rate': [1000, 1000]})}

        res_df, details = logic_econ.calculate_well_economics(
            sim_results, schedule_df, well_objects, econ_params)

        self.assertFalse(res_df.empty)
        self.assertEqual(len(res_df), 1)
        self.assertEqual(res_df.iloc[0]['Well'], 'W1')
        self.assertIn('NPV ($MM)', res_df.columns)
        self.assertIn('IRR', res_df.columns)
        self.assertIn('W1', details)

    def test_calculate_project_economics(self):
        cf_df = pd.DataFrame({
            'NCF_MM': [-100, 60, 60],
            'DCF_MM': [-100, 55, 55],  # Mock discounted (Sum = 10)
            'Capex_MM': [100, 0, 0]
        })

        metrics = logic_econ.calculate_project_economics(cf_df)

        self.assertIn('irr', metrics)
        self.assertIn('payback_years', metrics)
        self.assertIn('pi', metrics)
        self.assertGreater(metrics['irr'], 0)
        self.assertGreater(metrics['pi'], 0)


if __name__ == '__main__':
    unittest.main()
