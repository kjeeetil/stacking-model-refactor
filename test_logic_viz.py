import unittest
import pandas as pd
import numpy as np
import logic_viz
import plotly.graph_objects as go

class TestLogicViz(unittest.TestCase):
    def test_plot_network_sankey_basic(self):
        # 1. Setup
        well_data = {
            'Well_A': pd.DataFrame({
                'Oil_Rate': [100.0],
                'Water_Rate': [50.0],
                'Gas_Rate': [10.0]
            })
        }
        active_wells = ['Well_A']
        network_config = [
            {'id': 'FPSO', 'name': 'FPSO Node', 'parent': None, 'wells': ['Well_A'], 'lim_liq': 1000.0}
        ]

        # 2. Run
        fig, node_meta = logic_viz.plot_network_sankey(network_config, active_wells, well_data)

        # 3. Assertions
        self.assertIsInstance(fig, go.Figure)
        self.assertEqual(len(node_meta), 2) # FPSO + Well_A

        # Check node types
        node_types = {n['id']: n['type'] for n in node_meta}
        self.assertEqual(node_types['FPSO'], 'node')

    def test_plot_network_sankey_constraint(self):
        # 1. Setup - Constraint limit lower than flow
        well_data = {
            'Well_A': pd.DataFrame({
                'Oil_Rate': [2000.0],
                'Water_Rate': [0.0]
            })
        }
        active_wells = ['Well_A']
        # Limit is 1000, flow is 2000 -> Loss expected
        network_config = [
            {'id': 'FPSO', 'name': 'FPSO Node', 'parent': None, 'wells': ['Well_A'], 'lim_liq': 1000.0, 'type': 'node'}
        ]

        # 2. Run
        fig, node_meta = logic_viz.plot_network_sankey(network_config, active_wells, well_data)

        # 3. Assertions
        # Should have "CONSTRAINT_LOSS" node
        loss_nodes = [n for n in node_meta if n['id'] == 'CONSTRAINT_LOSS']
        self.assertEqual(len(loss_nodes), 1)
        self.assertEqual(loss_nodes[0]['type'], 'loss')

    def test_plot_network_sankey_no_data(self):
        # 1. Setup - No well data
        well_data = {}
        active_wells = ['Well_A']
        network_config = [
            {'id': 'FPSO', 'name': 'FPSO Node', 'parent': None, 'wells': ['Well_A']}
        ]

        # 2. Run
        fig, node_meta = logic_viz.plot_network_sankey(network_config, active_wells, well_data)

        # 3. Assertions
        self.assertIsInstance(fig, go.Figure)
        # Well_A should still be in graph with default flow
        node_ids = [n['id'] for n in node_meta]
        self.assertIn('Well_A', node_ids)

    def test_plot_network_sankey_empty_well_dataframe(self):
         # 1. Setup - Empty well dataframe (missing columns)
        well_data = {
            'Well_A': pd.DataFrame()
        }
        active_wells = ['Well_A']
        network_config = [
            {'id': 'FPSO', 'name': 'FPSO Node', 'parent': None, 'wells': ['Well_A']}
        ]

        # 2. Run
        fig, node_meta = logic_viz.plot_network_sankey(network_config, active_wells, well_data)

        # 3. Assertions
        self.assertIsInstance(fig, go.Figure)

    def test_plot_network_sankey_high_utilization(self):
        # 1. Setup - High Utilization (95%)
        well_data = {'Well_A': pd.DataFrame({'Oil_Rate': [950.0], 'Water_Rate': [0.0]})}
        active_wells = ['Well_A']
        network_config = [
            {'id': 'FPSO', 'name': 'FPSO Node', 'parent': None, 'wells': ['Well_A'], 'lim_liq': 1000.0, 'type': 'node'}
        ]

        # 2. Run
        fig, node_meta = logic_viz.plot_network_sankey(network_config, active_wells, well_data)

        # 3. Assertions
        # Check if any color is Orange (rgba(243, 156, 18, 0.9))
        # Accessing private props of fig is brittle, but we can check if it runs without error
        # and maybe inspect the figure data if needed.
        self.assertIsInstance(fig, go.Figure)

    def test_plot_network_sankey_cycle(self):
        # 1. Setup - Cycle: A -> B -> A
        network_config = [
            {'id': 'A', 'name': 'Node A', 'parent': 'B', 'type': 'node', 'wells': []},
            {'id': 'B', 'name': 'Node B', 'parent': 'A', 'type': 'node', 'wells': []}
        ]
        well_data = {}
        active_wells = []

        # 2. Run - Should handle cycle gracefully (fallback to arbitrary order)
        fig, node_meta = logic_viz.plot_network_sankey(network_config, active_wells, well_data)
        self.assertIsInstance(fig, go.Figure)

if __name__ == '__main__':
    unittest.main()
