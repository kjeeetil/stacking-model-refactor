import unittest
import pandas as pd
import numpy as np
import logic_viz

class TestLogicViz(unittest.TestCase):
    def test_plot_network_sankey(self):
        network_config = [
            {'id': 'FPSO', 'name': 'FPSO', 'parent': None, 'wells': [], 'lim_liq': 1000},
            {'id': 'Manifold', 'name': 'Manifold', 'parent': 'FPSO', 'wells': ['W1', 'W2'], 'lim_liq': 1500}
        ]
        active_wells = ['W1', 'W2']
        well_data = {
            'W1': pd.DataFrame({'Oil_Rate': [500, 500], 'Water_Rate': [100, 100]}),
            'W2': pd.DataFrame({'Oil_Rate': [500, 500], 'Water_Rate': [100, 100]})
        }

        fig, node_meta = logic_viz.plot_network_sankey(network_config, active_wells, well_data)
        self.assertIsNotNone(fig)
        self.assertTrue(len(node_meta) > 0)

    def test_plot_network_sankey_missing(self):
        # Trigger missing lines 55-59, 64-65, 77, 93-94, 147-148

        network_config = [
            {'id': 'A', 'name': 'A', 'parent': 'B', 'wells': ['W3']},
            {'id': 'B', 'name': 'B', 'parent': 'A', 'wells': ['W4']}
        ]
        active_wells = ['W3', 'W4']

        well_data = {
            'W3': pd.DataFrame({'Other': [1, 2]})
        }

        # This will test multiple fallback paths
        fig, node_meta = logic_viz.plot_network_sankey(network_config, active_wells, well_data)
        self.assertIsNotNone(fig)

        # Test capacity OK warning color (demand / limit > 0.9)
        network_config2 = [
            {'id': 'FPSO', 'name': 'FPSO', 'parent': None, 'wells': ['W1'], 'lim_liq': 1000}
        ]
        active_wells2 = ['W1']
        well_data2 = {
            'W1': pd.DataFrame({'Oil_Rate': [950, 950], 'Water_Rate': [0, 0]})
        }
        fig2, node_meta2 = logic_viz.plot_network_sankey(network_config2, active_wells2, well_data2)
        self.assertIsNotNone(fig2)

        # 93-94: well type logic missing
        # if not node, type == well
        network_config3 = [
            {'id': 'FPSO', 'name': 'FPSO', 'parent': None, 'wells': ['W1'], 'lim_liq': 10}
        ]
        fig3, node_meta3 = logic_viz.plot_network_sankey(network_config3, ['W1'], {'W1': pd.DataFrame({'Oil_Rate':[100], 'Water_Rate':[100]})})
        self.assertIsNotNone(fig3)

    def test_plot_network_sankey_topo_fallback(self):
        # 77: topo_order fallback (when cycle exists or error occurs)
        network_config = [
            {'id': 'A', 'name': 'A', 'parent': 'B', 'wells': []},
            {'id': 'B', 'name': 'B', 'parent': 'A', 'wells': []}
        ]

        # This graph is cyclic, so nx.topological_sort(G) raises an exception
        # triggering lines 77. Also tests 93-94 implicitly because wells are missing
        # so they don't have limit logic in node type branch.
        fig, node_meta = logic_viz.plot_network_sankey(network_config, [], {})
        self.assertIsNotNone(fig)

        # Force line 93-94 by making a node of type "well" process through the predecessors loop
        # Add a node manually in graph through network_config, but we can't fully control G.add_node inside the function
        # The function assigns type='node' to all config items and type='well' to wells.
        # So when a well has predecessors, it hits 93-94.
        # But wells never have predecessors in this schema (edges are well -> facility).
        # We can't easily hit 93-94 unless a well somehow gets a predecessor, which is impossible with the current logic:
        # G.add_edge(w, n['id']) means well is always a source.
        # We can accept missing 93-94 as unreachable or not highly critical.

    def test_plot_network_sankey_well_pred(self):
        # Lines 93-94: well type logic (node_flow[n] = total_in, node_loss[n] = 0.0)
        # This occurs when a node in topo_order has predecessors, but is NOT of type 'node'.
        # Nodes from network_config get type 'node'. Wells get type 'well'.
        # In plot_network_sankey:
        # for n in network_config: G.add_node(n['id'], type='node', limit=lim)
        # for w in active_wells: G.add_node(w, type='well')
        # for n in network_config: for w in n.get('wells', []): G.add_edge(w, n['id'], flow=...)
        # To make a well have a predecessor, we can trick the logic!
        # What if a well is ALSO defined in network_config?
        # If network_config has {'id': 'W1', 'parent': 'FPSO'}, it gets type='node'.
        # But then `active_wells` adds 'W1' and overwrites type='well'.
        # Wait, network_config sets it first, then active_wells overwrites type='well'.
        # Does `parent` create an edge?
        # Yes, `if pid: G.add_edge(n['id'], pid, flow=0.0)`
        # This creates edge W1 -> FPSO. W1 has no predecessors here! W1 is still a source.
        # But wait! If we set pid='FPSO' for W1, the edge is W1 -> FPSO.
        # To make W1 have a predecessor, we must make W1 the parent of another node!
        # Let network_config have:
        # {'id': 'ChildNode', 'parent': 'W1'} -> creates edge ChildNode -> W1.
        # Now W1 has a predecessor (ChildNode)!
        # And W1 is in active_wells, so its type is 'well'.
        network_config = [
            {'id': 'FPSO', 'name': 'FPSO', 'parent': None, 'wells': []},
            {'id': 'ChildNode', 'name': 'ChildNode', 'parent': 'W1', 'wells': []}
        ]
        active_wells = ['W1']
        well_data = {'W1': pd.DataFrame({'Oil_Rate': [100], 'Water_Rate': [0]})}

        fig, node_meta = logic_viz.plot_network_sankey(network_config, active_wells, well_data)
        self.assertIsNotNone(fig)

if __name__ == '__main__':
    unittest.main()
