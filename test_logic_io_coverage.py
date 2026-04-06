import unittest
import pandas as pd
import logic_io
import os
import io
import unittest.mock


class TestLogicIOCoverage(unittest.TestCase):
    def test_get_data_from_inspector_branches(self):
        # Schedule with various cases
        schedule_df = pd.DataFrame({
            'Well': ['W1', 'W2', 'W3', 'W4', 'W5'],
            'Profile': ['P1', 'P1', 'P_Empty', 'P_Missing', 'P_Error']
        })

        df1 = pd.DataFrame({
            'Date': pd.date_range('2022-01-01', periods=3, freq='MS'),
            'Oil': [100, -50, 100]  # Negative value triggers QA warning
        })

        df_empty = pd.DataFrame()

        inspector_data = {
            'P1': df1,
            'P_Empty': df_empty,
            'P_Error': None  # Triggers exception when normalize_profile is called
        }

        inspector_map = {
            'P1': {'Date': 'Date', 'Oil': 'Oil'}
        }

        well_data, report = logic_io.get_data_from_inspector(
            schedule_df, inspector_data, inspector_map)

        # W1: OK, QA warnings
        self.assertEqual(report['W1']['status'], 'OK')
        self.assertIn('qa_warnings', report['W1'])

        # W2: OK, hits cache
        self.assertEqual(report['W2']['status'], 'OK')

        # W3: No Data (empty dataframe)
        self.assertEqual(report['W3']['status'], 'No Data')

        # W4: Missing Profile
        self.assertEqual(report['W4']['status'], 'Missing Profile')

        # W5: Error
        self.assertEqual(report['W5']['status'], 'Error')


if __name__ == '__main__':
    unittest.main()
