import pytest
import pandas as pd
import numpy as np
import logic_sim

def test_run_simulation_basic():
    network_config = [
        {'id': 'FPSO', 'name': 'Main FPSO', 'parent': None, 'wells': ['W1', 'W2'], 'lim_liq': 1000.0}
    ]
    well_data = {
        'W1': pd.DataFrame({'Oil_Rate': [600, 600], 'Water_Rate': [0, 0], 'Gas_Rate': [0, 0]}),
        'W2': pd.DataFrame({'Oil_Rate': [600, 600], 'Water_Rate': [0, 0], 'Gas_Rate': [0, 0]})
    }
    schedule_df = pd.DataFrame({'Start_Month': [1, 1], 'Active': [True, True]}, index=['W1', 'W2'])

    res_df, deferment_df, final_step = logic_sim.run_simulation_network(well_data, schedule_df, network_config, duration_years=1, availability=1.0)

    assert not res_df.empty

def test_run_simulation_exceptions():
    # Empty inputs
    res_df, deferment_df, final_step = logic_sim.run_simulation_network({}, pd.DataFrame({'Start_Month': []}), [])
    assert res_df.empty

    # Missing columns
    network_config = [{'id': 'FPSO', 'parent': None, 'wells': ['W1'], 'lim_liq': 1000.0}]
    well_data = {'W1': pd.DataFrame({'Oil_Rate': [600]})} # missing Water_Rate, Gas_Rate
    schedule_df = pd.DataFrame({'Start_Month': [1], 'Active': [True]}, index=['W1'])

    # Should handle gracefully by returning empty or raising a controlled error that the caller handles
    with pytest.raises(Exception):
        logic_sim.run_simulation_network(well_data, schedule_df, network_config, duration_years=1, availability=1.0)

def test_run_simulation_misc():
    # test coverage for other areas
    network_config = [
        {'id': 'FPSO', 'parent': None, 'wells': [], 'lim_liq': 1000.0, 'lim_oil': 800.0, 'lim_wat': 800.0, 'lim_gas': 1000.0},
        {'id': 'Manifold', 'parent': 'FPSO', 'wells': ['W1'], 'lim_liq': 1000.0, 'lim_oil': 800.0, 'lim_wat': 800.0, 'lim_gas': 1000.0}
    ]
    well_data = {
        'W1': pd.DataFrame({'Oil_Rate': [500], 'Water_Rate': [500], 'Gas_Rate': [1500]}),
        'W2': pd.DataFrame({'Oil_Rate': [0], 'Water_Rate': [0], 'Gas_Rate': [0]})
    }
    schedule_df = pd.DataFrame({'Start_Month': [1, 1], 'Active': [True, False]}, index=['W1', 'W2'])

    res_df, deferment_df, final_step = logic_sim.run_simulation_network(well_data, schedule_df, network_config, duration_years=1, availability=1.0)

    assert not res_df.empty

def test_run_simulation_gas_lim():
    network_config = [
        {'id': 'FPSO', 'name': 'Main FPSO', 'parent': None, 'wells': ['W1'], 'lim_gas': 10.0}
    ]
    well_data = {
        'W1': pd.DataFrame({'Oil_Rate': [10], 'Water_Rate': [0], 'Gas_Rate': [1000]})
    }
    schedule_df = pd.DataFrame({'Start_Month': [1], 'Active': [True]}, index=['W1'])

    res_df, deferment_df, final_step = logic_sim.run_simulation_network(well_data, schedule_df, network_config, duration_years=1, availability=1.0)
    assert not res_df.empty

def test_run_simulation_no_active_wells():
    network_config = [
        {'id': 'FPSO', 'name': 'Main FPSO', 'parent': None, 'wells': ['W1'], 'lim_gas': 10.0}
    ]
    well_data = {
        'W1': pd.DataFrame({'Oil_Rate': [10], 'Water_Rate': [0], 'Gas_Rate': [1000]})
    }
    schedule_df = pd.DataFrame({'Start_Month': [1], 'Active': [False]}, index=['W1'])

    res_df, deferment_df, final_step = logic_sim.run_simulation_network(well_data, schedule_df, network_config, duration_years=1, availability=1.0)
    assert not res_df.empty
