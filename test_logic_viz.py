import pytest
import pandas as pd
import numpy as np
import logic_viz

def test_plot_network_sankey_basic():
    network_config = [
        {'id': 'FPSO', 'name': 'Main FPSO', 'parent': None, 'wells': [], 'lim_liq': 10000.0},
        {'id': 'Manifold', 'name': 'Subsea Manifold', 'parent': 'FPSO', 'wells': ['Well_1', 'Well_2'], 'lim_liq': 5000.0}
    ]
    active_wells = ['Well_1', 'Well_2']
    well_data = {
        'Well_1': pd.DataFrame({'Oil_Rate': [1000, 1000], 'Water_Rate': [500, 500]}),
        'Well_2': pd.DataFrame({'Oil_Rate': [2000, 2000], 'Water_Rate': [0, 0]})
    }

    fig, meta = logic_viz.plot_network_sankey(network_config, active_wells, well_data)

    assert fig is not None
    assert meta is not None
    assert len(meta) > 0
    # Expected nodes: FPSO, Manifold, Well_1, Well_2
    node_ids = [m['id'] for m in meta]
    assert 'FPSO' in node_ids
    assert 'Manifold' in node_ids
    assert 'Well_1' in node_ids
    assert 'Well_2' in node_ids

def test_plot_network_sankey_with_loss():
    network_config = [
        {'id': 'FPSO', 'name': 'Main FPSO', 'parent': None, 'wells': [], 'lim_liq': 1000.0},
        {'id': 'Manifold', 'name': 'Subsea Manifold', 'parent': 'FPSO', 'wells': ['Well_1'], 'lim_liq': 500.0}
    ]
    active_wells = ['Well_1']
    well_data = {
        'Well_1': pd.DataFrame({'Oil_Rate': [1000, 1000], 'Water_Rate': [0, 0]})
    }

    fig, meta = logic_viz.plot_network_sankey(network_config, active_wells, well_data)

    assert fig is not None
    assert meta is not None
    node_ids = [m['id'] for m in meta]
    assert 'CONSTRAINT_LOSS' in node_ids

def test_plot_network_sankey_missing_well_data():
    network_config = [
        {'id': 'FPSO', 'name': 'Main FPSO', 'parent': None, 'wells': ['Well_1'], 'lim_liq': 10000.0}
    ]
    active_wells = ['Well_1']
    # Empty well_data
    well_data = {}

    fig, meta = logic_viz.plot_network_sankey(network_config, active_wells, well_data)
    assert fig is not None

def test_plot_network_sankey_empty():
    fig, meta = logic_viz.plot_network_sankey([], [], {})
    assert fig is not None
    assert len(meta) == 0

def test_plot_network_sankey_nan_rates():
    network_config = [
        {'id': 'FPSO', 'name': 'Main FPSO', 'parent': None, 'wells': ['Well_1'], 'lim_liq': 10000.0}
    ]
    active_wells = ['Well_1']
    well_data = {
        'Well_1': pd.DataFrame({'Oil_Rate': [np.nan], 'Water_Rate': [np.nan]})
    }

    fig, meta = logic_viz.plot_network_sankey(network_config, active_wells, well_data)
    assert fig is not None
