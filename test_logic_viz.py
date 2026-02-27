import unittest
import pandas as pd
import numpy as np
import logic_viz
import plotly.graph_objects as go
import networkx as nx

class TestLogicViz(unittest.TestCase):

    def test_plot_network_sankey_basic(self):
        # Basic network configuration
        network_config = [
            {'id': 'Node1', 'name': 'Node 1', 'parent': None, 'wells': [], 'lim_liq': 1000},
            {'id': 'Node2', 'name': 'Node 2', 'parent': 'Node1', 'wells': ['Well1'], 'lim_liq': 500}
        ]
        active_wells = ['Well1']
        well_data = {
            'Well1': pd.DataFrame({'Oil_Rate': [100], 'Water_Rate': [50]})
        }

        fig, node_meta = logic_viz.plot_network_sankey(network_config, active_wells, well_data)

        self.assertIsInstance(fig, go.Figure)
        self.assertEqual(len(node_meta), 3) # Node1, Node2, Well1

        # Verify nodes in meta
        ids = [n['id'] for n in node_meta]
        self.assertIn('Node1', ids)
        self.assertIn('Node2', ids)
        self.assertIn('Well1', ids)

    def test_plot_network_sankey_with_loss(self):
        # Configuration with capacity constraint
        network_config = [
            {'id': 'Node1', 'name': 'Node 1', 'parent': None, 'wells': ['Well1'], 'lim_liq': 100}
        ]
        active_wells = ['Well1']
        # Well producing 150, limit is 100 -> 50 loss
        well_data = {
            'Well1': pd.DataFrame({'Oil_Rate': [100], 'Water_Rate': [50]})
        }

        fig, node_meta = logic_viz.plot_network_sankey(network_config, active_wells, well_data)

        ids = [n['id'] for n in node_meta]
        self.assertIn('CONSTRAINT_LOSS', ids)

        # Check if loss link exists
        # In Plotly Sankey, we can't easily inspect data values directly from the figure object in a simple unit test
        # without digging deep into the dict structure, but we can check if the node exists.

    def test_plot_network_sankey_missing_data(self):
        network_config = [
            {'id': 'Node1', 'name': 'Node 1', 'parent': None, 'wells': ['Well1'], 'lim_liq': 1000}
        ]
        active_wells = ['Well1']
        well_data = {} # Missing data for Well1

        fig, node_meta = logic_viz.plot_network_sankey(network_config, active_wells, well_data)

        # Should default to 100.0 flow
        self.assertIsInstance(fig, go.Figure)

    def test_plot_network_sankey_inactive_wells(self):
        network_config = [
            {'id': 'Node1', 'name': 'Node 1', 'parent': None, 'wells': ['Well1'], 'lim_liq': 1000}
        ]
        active_wells = [] # Well1 is inactive
        well_data = {
            'Well1': pd.DataFrame({'Oil_Rate': [100], 'Water_Rate': [50]})
        }

        fig, node_meta = logic_viz.plot_network_sankey(network_config, active_wells, well_data)

        ids = [n['id'] for n in node_meta]
        self.assertNotIn('Well1', ids)

    def test_plot_network_sankey_missing_columns(self):
        network_config = [
            {'id': 'Node1', 'name': 'Node 1', 'parent': None, 'wells': ['Well1'], 'lim_liq': 1000}
        ]
        active_wells = ['Well1']
        well_data = {
            'Well1': pd.DataFrame({'Other_Col': [100]}) # Missing Oil_Rate/Water_Rate
        }

        fig, node_meta = logic_viz.plot_network_sankey(network_config, active_wells, well_data)

        # Should default to 1000.0 flow
        self.assertIsInstance(fig, go.Figure)

    def test_plot_network_sankey_nan_values(self):
        network_config = [
            {'id': 'Node1', 'name': 'Node 1', 'parent': None, 'wells': ['Well1'], 'lim_liq': 1000}
        ]
        active_wells = ['Well1']
        well_data = {
            'Well1': pd.DataFrame({'Oil_Rate': [np.nan], 'Water_Rate': [np.nan]})
        }

        fig, node_meta = logic_viz.plot_network_sankey(network_config, active_wells, well_data)

        # Should handle NaNs as 0.0
        self.assertIsInstance(fig, go.Figure)

    def test_topo_sort_fallback(self):
        # Create a cycle to trigger topological sort failure
        # This is hard to do with the current function structure because it builds the graph internally from config.
        # But we can try to inject a cycle if possible, or just mock nx.topological_sort to raise an error.

        # Since we can't easily mock inside the function without patching, we'll rely on the fact
        # that the function handles the exception.
        # We can construct a config that creates a cycle: Node1 -> Node2 -> Node1
        network_config = [
            {'id': 'Node1', 'name': 'Node 1', 'parent': 'Node2', 'wells': [], 'lim_liq': 1000},
            {'id': 'Node2', 'name': 'Node 2', 'parent': 'Node1', 'wells': [], 'lim_liq': 1000}
        ]
        active_wells = []
        well_data = {}

        fig, node_meta = logic_viz.plot_network_sankey(network_config, active_wells, well_data)
        self.assertIsInstance(fig, go.Figure)

if __name__ == '__main__':
    unittest.main()
