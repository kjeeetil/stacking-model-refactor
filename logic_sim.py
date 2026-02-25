# pyre-ignore-all-errors
import pandas as pd # type: ignore
import numpy as np # type: ignore
import scipy.optimize as opt # type: ignore
from logic_units import parse_availability # type: ignore
from typing import Any, Dict, List, Set

def run_simulation_network(well_data: Dict[str, Any], schedule_df: Any, network_config: List[Any], duration_years: float=20, availability: float=1.0):
    """
    Runs simulation using LINEAR PROGRAMMING (LP) with GAS CONSTRAINTS.
    """
    # 1. SETUP
    total_steps = int(duration_years * 12)
    # Added Gas keys
    res_keys = ['Potential_Oil', 'Potential_Wat', 'Potential_Liq', 'Potential_Gas',
                'Actual_Oil', 'Actual_Wat', 'Actual_Liq', 'Actual_Gas',
                'Deferred_Oil', 'Deferred_Gas',
                'StreamDay_Oil', 'StreamDay_Wat', 'StreamDay_Liq', 'StreamDay_Gas']
    
    results: Dict[str, Dict[str, Any]] = {} 
    all_wells = [str(w) for w in schedule_df.index]
    
    for w in all_wells:
        results[w] = {k: np.zeros(total_steps) for k in res_keys}
    
    constraint_history = [] 
    start_map = schedule_df['Start_Month'].to_dict()
    
    # 2. BUILD NETWORK & INDICES
    node_list = [n['id'] for n in network_config]
    node_idx_map = {nid: i for i, nid in enumerate(node_list)}
    n_nodes = len(node_list)
    
    child_nodes: Dict[str, List[str]] = {nid: [] for nid in node_list}
    direct_wells: Dict[str, List[str]] = {nid: [] for nid in node_list}
    node_def: Dict[str, Any] = {n['id']: n for n in network_config}
    
    for n in network_config:
        pid = n.get('parent')
        if pid and pid in child_nodes:
            child_nodes[pid].append(n['id'])
            
        if 'wells' in n:
             for well_id in n['wells']:
                 if well_id in all_wells:
                     direct_wells[n['id']].append(str(well_id)) # type: ignore

    subtree_wells = {nid: set() for nid in node_list}
    
    def get_subtree(nid: str) -> Set[str]:
        wells = set(direct_wells[nid])
        for c in child_nodes[nid]:
            wells.update(get_subtree(c))
        subtree_wells[nid] = wells
        return wells

    # Identify roots: Parent is None OR Parent not in node_idx_map (orphans)
    roots = []
    for n in network_config:
        pid = n.get('parent')
        if not pid or pid not in node_idx_map:
            roots.append(n['id'])
            
    if not roots and network_config: roots = [network_config[0]['id']]
    for r in roots: get_subtree(r)

    # 3. BUILD WELL CURVES (Now includes Gas)
    curves = {}
    for w, df in well_data.items():
        if 'Oil_Rate' in df.columns:
            days = 30.44
            
            # Safe read for Gas
            raw_o = df['Oil_Rate'].values
            raw_w = df['Water_Rate'].values
            raw_g = df['Gas_Rate'].values if 'Gas_Rate' in df.columns else np.zeros_like(raw_o)
            
            valid_mask = (raw_o > 1e-3) | (raw_w > 1e-3) | (raw_g > 1e-3)
            if not np.any(valid_mask): continue
            first_idx = np.argmax(valid_mask)
            
            active_o = raw_o[first_idx:]
            active_w = raw_w[first_idx:]
            active_g = raw_g[first_idx:]
            
            # --- PARSE AVAILABILITY FOR INPUT DATA ---
            # Ideally, we should use the same logic as simulation availability.
            # But here we need it for the length of the INPUT data (active_o).
            input_steps = len(active_o)
            
            # Default
            avail_input = np.ones(input_steps)
            
            if 'Availability_Raw' in df.columns:
                raw = df['Availability_Raw'].iloc[0]
                sd = df['Unified_Date'].iloc[first_idx:].min() if 'Unified_Date' in df.columns else None
                dates = df['Unified_Date'].iloc[first_idx:] if 'Unified_Date' in df.columns else None
                try:
                    # Parse for input duration. Do NOT pass dates=dates to ensure array matches input_steps.
                    avail_input = parse_availability(raw, input_steps, sd)
                except:
                    pass

            # --- CALCULATE REALIZED CUMULATIVE ---
            # The 'x-axis' of the curve represents ACTUAL CUMULATIVE PRODUCTION.
            # If availability < 1.0, the realized rate is lower, so cumulative builds slower.
            # This "stretches" the time relative to cumulative.
            
            realized_rate_o = active_o * avail_input
            cum_o_profile = np.cumsum(realized_rate_o * days)
            cum_o_profile = np.insert(cum_o_profile, 0, 0.0)
            
            curves[w] = {
                'cum_o_axis': cum_o_profile,
                # The POTENTIAL (Y-axis) typically refers to STREAM DAY RATE (Capacity).
                # So we keep rate_o_vals as active_o (Stream Day).
                'rate_o_vals': np.insert(active_o, 0, active_o[0]),
                'rate_w_vals': np.insert(active_w, 0, active_w[0]),
                'rate_g_vals': np.insert(active_g, 0, active_g[0]),
                'max_cum_oil': cum_o_profile[-1]
            }

    # 4. INIT STATE
    current_cum_oil: Dict[str, float] = {w: 0.0 for w in all_wells}
    last_choke: Dict[str, float] = {w: 0.0 for w in all_wells} 
    
    # --- TIME LOOP ---
    days_per_step = 30.44
    # eff_days was removed (availability is no longer time dilation)
    
    # helper for availability
    # Pre-process availability for each well
    # well_data[w] might have 'Availability_Raw' column or we use global
    
    # Needs to import parse_availability if not already imported or pass it in?
    # It is imported at module level in previous steps? Let's check imports.
    # If not, we added `from logic_units import parse_availability` in logic_io.
    # But this is logic_sim. We need to import it here.
    
    well_avail_arrays = {}
    
    # Global fallback array
    global_avail_arr = np.ones(total_steps)
    if isinstance(availability, (np.ndarray, list)):
        t_arr = np.array(availability)
        if len(t_arr) < total_steps:
             pad = np.full(total_steps - len(t_arr), t_arr[-1])
             t_arr = np.concatenate([t_arr, pad])
        global_avail_arr = t_arr
    else:
        global_avail_arr = np.full(total_steps, float(availability))
        
    # Process per-well
    for w in all_wells:
        # Check if well_data has availability info
        w_df = well_data.get(w) # type: ignore
        if w_df is not None and 'Availability_Raw' in w_df.columns:
            # Parse it
            # Get the raw string (it's repeated in the column, take first)
            raw = w_df['Availability_Raw'].iloc[0]
            # We need start date? w_df has 'Unified_Date'
            sd = w_df['Unified_Date'].min() if 'Unified_Date' in w_df.columns else None
            dates = w_df['Unified_Date'] if 'Unified_Date' in w_df.columns else None
            try:
                # We need parse_availability. Assuming it's imported or we import it.
                # Since we can't easily add import at top without another edit, 
                # we'll do a local import if needed or hope it's there.
                # Actually, check imports: user added `from logic_units import parse_availability` 
                # in a previous turn (Step 104). So it is available.
                # CRITICAL: For the simulation loop, we need an array of length `total_steps`.
                # Do NOT pass `dates=dates` here as it would limit the length to the input profile length.
                well_avail_arrays[w] = parse_availability(raw, total_steps, sd)
            except:
                well_avail_arrays[w] = global_avail_arr
        else:
            well_avail_arrays[w] = global_avail_arr

    for t in range(total_steps):
        # Local availability logic inside loop? No, pre-calculated arrays are better.
        pass # loop continues below
        
        # A. CALCULATE POTENTIALS (Stream Day & Calendar)
        active_wells_ids: List[str] = []
        active_pots: List[Dict[str, float]] = []      
        step_pot_o = 0.0
        
        for w in all_wells:
            start_t = int(start_map.get(w, 0))
            if t >= start_t:
                curve = curves.get(w)
                if curve:
                    cur_c = current_cum_oil[w] # type: ignore
                    if cur_c >= curve['max_cum_oil']: 
                        o_sd, w_sd, g_sd = 0.0, 0.0, 0.0
                    else:
                        o_sd = np.interp(cur_c, curve['cum_o_axis'], curve['rate_o_vals'])
                        w_sd = np.interp(cur_c, curve['cum_o_axis'], curve['rate_w_vals'])
                        g_sd = np.interp(cur_c, curve['cum_o_axis'], curve['rate_g_vals'])
                    
                    # STREAM DAY POTENTIAL (For network constraints)
                    # We pass SD rates to Solver
                    
                    l_sd = o_sd + w_sd
                    
                    # Store SD Potentials for visualization? 
                    # User wants to know "Deferred"
                    # Deferred is usually Capacity - Actual
                    # If Capacity is reduced by availability, it's not "Deferred" in standard sense, 
                    # but user asked to maintain stream day rates as capacity.
                    # So Potential = SD Rate.
                    
                    results[w]['Potential_Oil'][t] = o_sd # type: ignore
                    results[w]['Potential_Wat'][t] = w_sd # type: ignore
                    results[w]['Potential_Liq'][t] = l_sd # type: ignore
                    results[w]['Potential_Gas'][t] = g_sd # type: ignore
                    
                    # NOTE: StreamDay_* will be set AFTER the solver commits choke values
                    # They represent post-choke SD rates (what the network actually flows)
                    
                    if l_sd > 1e-6 or g_sd > 1e-6:
                        active_wells_ids.append(w)
                        # Solver sees STREAM DAY rates
                        active_pots.append({'o': o_sd, 'w': w_sd, 'g': g_sd})
                        step_pot_o += float(o_sd) # type: ignore

        n_active_wells = len(active_wells_ids)
        
        # B. BUILD & SOLVE LP
        if n_active_wells > 0:
            n_x = n_active_wells
            n_y = n_nodes
            n_u = n_active_wells
            n_vars = n_x + n_y + n_u
            
            well_idx_local = {wid: i for i, wid in enumerate(active_wells_ids)}
            
            c = np.zeros(n_vars)
            A_ub = []
            b_ub = []
            
            # 1. OBJECTIVE
            # Maximize Oil + eps*Water + eps*Gas - lambda*Inertia
            # User Request: "small value to production of water and gas"
            # We want to encourage production of gas/water if oil is not affected,
            # but Oil must DOMINATE.
            
            w_oil = 1.0
            w_gas = 1e-4  # Small positive value
            w_wat = 1e-5  # Very small positive value (or negative if we wanted to minimize)
            
            inertia_factor = 0.05 # Reduced inertia to allow more responsiveness
            
            for i in range(n_x):
                pot = active_pots[i]
                wid = active_wells_ids[i]
                wa = well_avail_arrays[wid][t]
                
                # Maximize weighted sum of CALENDAR rates: c.T * x
                # Coefficient = -(Weight * Pot_SD * Availability)
                coeff = -(w_oil * pot['o'] * wa + w_gas * pot['g'] * wa + w_wat * pot['w'] * wa)
                c[i] = coeff
                
                # Penalty for changing choke (Inertia)
                # We want to minimize |x - x_old|
                # Modeled as u >= x - x_old and u >= x_old - x
                # Minimize sum(u)
                
                # We scale penalty by potential oil to avoid penalizing small wells too much?
                # Or just constant penalty?
                # Let's keep it simple: penalty proportional to potential oil
                penalty_weight = inertia_factor * (pot['o'] + 0.1) 
                c[n_x + n_y + i] = penalty_weight
            
            # 2. INERTIA CONSTRAINTS
            for i, wid in enumerate(active_wells_ids):
                x_old = last_choke.get(wid, 0.0)
                u_idx = n_x + n_y + i
                
                row_pos = np.zeros(n_vars); row_pos[i] = 1.0; row_pos[u_idx] = -1.0
                A_ub.append(row_pos); b_ub.append(x_old)
                
                row_neg = np.zeros(n_vars); row_neg[i] = -1.0; row_neg[u_idx] = -1.0
                A_ub.append(row_neg); b_ub.append(-x_old)

            # 3. NETWORK CONSTRAINTS
            for nid in node_list:
                n_idx_global = node_idx_map[nid] # type: ignore
                y_idx = n_x + n_idx_global
                
                nd = node_def[nid] # type: ignore
                lim_o = float(nd.get('lim_oil', 1e9))
                lim_w = float(nd.get('lim_wat', 1e9))
                lim_l = float(nd.get('lim_liq', 1e9))
                lim_g = float(nd.get('lim_gas', 1e9)) # New Gas Limit
                sink  = float(nd.get('lim_sink', 0.0))
                
                # C1. Sink Conservation
                row_cons = np.zeros(n_vars)
                row_cons[y_idx] = -1.0
                for child_id in child_nodes[nid]: # type: ignore
                    c_idx = node_idx_map[child_id] # type: ignore
                    row_cons[n_x + c_idx] = 1.0
                for wid in direct_wells[nid]: # type: ignore
                    if wid in well_idx_local:
                        w_local = well_idx_local[wid] # type: ignore
                        row_cons[w_local] = active_pots[w_local]['w'] # type: ignore
                A_ub.append(row_cons)
                b_ub.append(sink)
                
                # C2. Water Limit
                if lim_w < 9e8:
                    row_w = np.zeros(n_vars); row_w[y_idx] = 1.0
                    A_ub.append(row_w); b_ub.append(lim_w)
                    
                # C3. Oil Limit
                if lim_o < 9e8:
                    row_o = np.zeros(n_vars)
                    for wid in subtree_wells[nid]: # type: ignore
                        if wid in well_idx_local:
                            row_o[well_idx_local[wid]] = active_pots[well_idx_local[wid]]['o'] # type: ignore
                    A_ub.append(row_o); b_ub.append(lim_o)
                    
                # C4. Liquid Limit
                if lim_l < 9e8:
                    row_l = np.zeros(n_vars); row_l[y_idx] = 1.0
                    for wid in subtree_wells[nid]: 
                        if wid in well_idx_local:
                            w_local = well_idx_local[wid]
                            # Coeff is Pot_Oil * Choke (y_idx handles water)
                            row_l[w_local] = active_pots[w_local]['o'] 
                    A_ub.append(row_l); b_ub.append(lim_l)

                # C5. Gas Limit (New)
                # Gas is conserved like oil (no sinks defined for gas usually)
                if lim_g < 9e8:
                    row_g = np.zeros(n_vars)
                    for wid in subtree_wells[nid]: # type: ignore
                        if wid in well_idx_local:
                            row_g[well_idx_local[wid]] = active_pots[well_idx_local[wid]]['g'] # type: ignore
                    A_ub.append(row_g); b_ub.append(lim_g)

            # 4. SOLVE
            bounds_list: List[tuple[float, Any]] = []
            for _ in range(n_x): bounds_list.append((0.0, 1.0))    
            for _ in range(n_y): bounds_list.append((0.0, None)) 
            for _ in range(n_u): bounds_list.append((0.0, None)) 
            
            # Using 'highs' method which is robust
            res = opt.linprog(c, A_ub=A_ub, b_ub=b_ub, bounds=bounds_list, method='highs')
            
            x_sol = np.zeros(n_x)
            if res.success: 
                x_sol = res.x[:n_x]
            else: 
                # FALLBACK: 
                # Old behavior: x_sol = np.ones(n_x) (OPEN ALL -> VIOLATES LIMITS)
                # New behavior: x_sol = np.zeros(n_x) (SHUT IN -> SAFE)
                # Ideally we would keep last_choke if safe, but we don't know if it's safe.
                # 0.0 is the only guaranteed safe fallback.
                x_sol = np.zeros(n_x)
                
                # We could try to set a flag or log this
                constraint_history.append("Solver Failed")
                
            # 5. COMMIT
            step_act_o = 0.0
            
            for i, w in enumerate(active_wells_ids):
                choke = x_sol[i]
                pot = active_pots[i]
                last_choke[w] = choke
                
                # Stream Day Actuals (What the network flows if it were running)
                act_o_sd = pot['o'] * choke
                act_w_sd = pot['w'] * choke
                act_g_sd = pot['g'] * choke
                act_l_sd = act_o_sd + act_w_sd
                
                # Store Stream Day Actuals (post-choke, pre-availability)
                results[w]['StreamDay_Oil'][t] = act_o_sd # type: ignore
                results[w]['StreamDay_Wat'][t] = act_w_sd # type: ignore
                results[w]['StreamDay_Liq'][t] = act_l_sd # type: ignore
                results[w]['StreamDay_Gas'][t] = act_g_sd # type: ignore
                
                # --- COMMITMENT ---
                # Apply Availability to actuals (Calendar Rates)
                # Use per-well availability
                w_avail = well_avail_arrays[w][t] # type: ignore
                
                act_o_cal = act_o_sd * w_avail
                act_w_cal = act_w_sd * w_avail
                act_l_cal = act_l_sd * w_avail
                act_g_cal = act_g_sd * w_avail
                
                # Store CALENDAR Rates in Actual (Standard for Economics)
                results[w]['Actual_Oil'][t] = act_o_cal # type: ignore
                results[w]['Actual_Wat'][t] = act_w_cal # type: ignore
                results[w]['Actual_Liq'][t] = act_l_cal # type: ignore
                results[w]['Actual_Gas'][t] = act_g_cal # type: ignore
                
                # For now, just ensuring 'Actual' is Calendar is the critical part for cumulative.
                
                # Deferment (Calendar Volume lost due to Network Constraints)
                # = (Potential_SD - Actual_SD) * t_avail
                # = (pot['o'] - act_o_sd) * t_avail
                # OR (Potential_Cal - Actual_Cal)?
                # If we use SD for capacity, then "Deferred" usually means network bottleneck.
                # (pot - act_sd) is the rate restriction.
                # The volume lost is that rate * avail * days.
                
                def_o_sd = max(0.0, pot['o'] - act_o_sd)
                def_g_sd = max(0.0, pot['g'] - act_g_sd)
                
                results[w]['Deferred_Oil'][t] = def_o_sd * w_avail # type: ignore
                results[w]['Deferred_Gas'][t] = def_g_sd * w_avail # type: ignore
                
                # Cumulative Update (Uses Calendar Volume)
                current_cum_oil[w] += float(act_o_cal) * days_per_step # type: ignore
                step_act_o += act_o_sd # Check constraint on SD basis

            if step_pot_o > 1e-3 and (step_act_o / step_pot_o) < 0.999: # type: ignore
                constraint_history.append("Network Constraint")
            else:
                constraint_history.append("None")
        else:
            constraint_history.append("None")

    # 5. OUTPUT
    final_rows = []
    for w, metrics in results.items():
        w_df = pd.DataFrame(metrics)
        w_df['Well'] = w
        w_df['Step'] = w_df.index + 1
        final_rows.append(w_df)
        
    if not final_rows: return pd.DataFrame(), pd.DataFrame(), pd.DataFrame()
        
    res_df = pd.concat(final_rows, ignore_index=True)
    def_df = res_df.groupby('Step')[['Deferred_Oil', 'Deferred_Gas']].sum()
    def_df.columns = ['Total_Deferred_Oil', 'Total_Deferred_Gas']
    if len(constraint_history) < len(def_df):
        constraint_history += ["None"] * (int(len(def_df)) - len(constraint_history))
    def_df['Constraint'] = constraint_history[:len(def_df)] # type: ignore
    snap = res_df.groupby('Well')[['Actual_Oil', 'Actual_Wat', 'Actual_Gas', 'Deferred_Oil']].sum()
    
    return res_df, def_df, snap

def calculate_potential_eur(well_data, schedule):
    total = 0
    if not well_data: return 0
    for w in schedule.index:
        w_str = str(w)
        if w_str in well_data:
            df = well_data[w_str] # type: ignore
            if 'Oil_Rate' in df.columns:
                total += df['Oil_Rate'].sum()
    return total * 30.44 / 1e6