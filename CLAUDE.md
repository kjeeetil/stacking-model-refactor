# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What This App Does

A Streamlit web app for oil & gas field development planning. Users upload an Excel config file (`sim_config.xlsx`), define a well schedule and a production network topology, then run a network-constrained production simulation with economics (NPV, IRR). The app is named "Development Planner".

## Commands

```bash
# Run the app
streamlit run app.py

# Run all tests
pytest

# Run a single test file
pytest test_logic_sim.py -v

# Run a single test
pytest test_logic_sim.py::TestLogicSim::test_run_simulation_network -v

# Lint (same thresholds as CI)
flake8 . --count --select=E9,F63,F7,F82 --show-source --statistics
flake8 . --count --exit-zero --max-complexity=10 --max-line-length=127 --statistics

# Install dependencies (conda)
conda env update --file environment.yml --name base
```

CI runs on every push via `.github/workflows/python-package-conda.yml`. It enforces flake8 for syntax/undefined-name errors (E9, F63, F7, F82) and runs the full pytest suite.

## Architecture

### Module Responsibilities

| Module | Role |
|--------|------|
| `app.py` | Streamlit entrypoint — owns session state, sidebar, and tab routing |
| `logic_io.py` | All file I/O: loads/saves `sim_config.xlsx`, parallel-loads external profile Excel files, exports results |
| `logic_sim.py` | Core simulation engine — LP-based network-constrained production model |
| `logic_econ.py` | Economics: cashflow, NPV, IRR (robust bisection), well-level economics |
| `logic_units.py` | Unit conversion constants, `normalize_profile()`, `parse_availability()` |
| `logic_qa.py` | Profile quality checks and sanitization (negative values, duplicate/unsorted dates) |
| `logic_viz.py` | Sankey diagram generation (capacity loss visualization) |
| `view_topology.py` | Tab: network topology editor + Sankey display |
| `view_simulation.py` | Tab: stacked area charts (oil/liquid/water/gas), constraint/deferment bar chart |
| `view_scenarios.py` | Tab: scenario builder and batch NPV runner |
| `view_inspector.py` | Tab: upload/configure/QA external production profiles |
| `view_sandbox.py` | Tab: profile sandbox for ad-hoc testing |

### Data Flow

1. **Config load**: `logic_io.load_config_file()` parses `sim_config.xlsx` into session state keys: `cfg_wells` (DataFrame), `network` (list of node dicts), `cfg_econ` (dict), `cfg_facs_profile` (DataFrame), `inspector_column_map` (profile configs), `inspector_loaded_data` (raw DataFrames keyed by profile name). External profile files referenced in `Profile_Config` sheet are loaded in parallel via `ThreadPoolExecutor`.

2. **Profile normalization**: `logic_units.normalize_profile(df, cfg)` converts raw profile DataFrames to the canonical schema `[Unified_Date, Unified_Oil, Unified_Water, Unified_Gas]` with units normalized to stb/d (liquids) and mcf/d (gas). Called from `logic_io.get_data_from_inspector()`, which also resamples to monthly (`MS`) frequency and renames columns to `Oil_Rate / Water_Rate / Gas_Rate`.

3. **Simulation**: `logic_sim.run_simulation_network()` runs a monthly time loop. Each timestep builds and solves a linear program (scipy `linprog` with `highs` method) that maximizes oil production subject to per-node capacity constraints (oil, water, liquid, gas, sink). Well production curves are indexed by cumulative oil (not time) to handle deferred production correctly. Returns `res_df` (per-well, per-step rates), `def_df` (deferment summary), and `snap` (well totals).

4. **Economics**: `logic_econ.calculate_cashflow()` and `calculate_well_economics()` operate on `res_df`. `Actual_Oil/Wat` columns contain calendar-day rates (already availability-adjusted); the econ module multiplies by 30.44 days to get volumes.

### Network Model

The network is a tree of nodes. Each node has:
- `id`, `name`, `parent` (None for root, typically `FPSO`)
- `lim_oil`, `lim_wat`, `lim_liq`, `lim_gas` (capacity limits in stb/d or mcf/d)
- `lim_sink` (water removal capacity at the node, bbl/d)
- `wells` (list of well IDs directly connected)

The LP solver maximizes weighted production (oil >> gas >> water) using choke fractions (0–1) per well. An inertia penalty discourages rapid choke changes between steps.

### Availability

Availability can be a scalar (`0.95`, `"95%"`) or a date-stepped schedule (`"2025-01-01, 2026-01-01; 90%, 92%"`). Parsed by `logic_units.parse_availability()`. Can be set globally in economics params or per-profile in the `Profile_Config` sheet. Availability is applied **after** the LP solve — stream-day rates are solved first, then calendar rates = stream-day × availability. Cumulative oil used for curve indexing is based on calendar volume.

### Excel Config Schema (`sim_config.xlsx`)

- **Wells**: `Well`, `Profile`, `Active` (bool), `Start_Month` (int, 1-indexed), `Capex` ($MM)
- **Network**: `id`, `name`, `parent`, `lim_oil`, `lim_wat`, `lim_liq`, `lim_gas`, `lim_sink`, `wells` (comma-separated)
- **Economics**: two-column key-value (`Param`, `Value`)
- **Facilities**: `Item`, `Month` (relative to first oil), `Capex` ($MM)
- **Profile_Config**: `Profile`, `Source_File`, `Sheet`, `Date`, `Date_Format`, `Oil`, `Water`, `Gas`, `Liquid_Unit`, `Gas_Unit`, `Availability`, `Skip` (rows to skip)

### Key Conventions

- Internal oil/water rates are always **stb/d**; gas is always **mcf/d**. Unit conversion happens once in `logic_units.normalize_profile()`.
- `Start_Month` in the schedule is a 1-based integer offset, not a calendar date. The simulation loop runs from step 0 to `duration_years * 12`.
- `@st.cache_data` is used on `get_simulation_data()` and `load_config_data()` in `app.py`. The cache is keyed on `data_refresh_id` (an integer incremented whenever data changes). Increment `data_refresh_id` and call `st.cache_data.clear()` when forcing re-computation.
- The `Profile` column in `cfg_wells` was renamed from `File` in an earlier migration. Both names appear in compatibility shims in `app.py` and `logic_io.py`.
- Excel loading tries `calamine` engine first, falls back to `openpyxl` with a session warning.
- The LP solver falls back to `x_sol = np.zeros(n_active_wells)` (shut-in all wells) on solver failure rather than opening all wells, to avoid constraint violations.
