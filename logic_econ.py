import pandas as pd
import numpy as np

def calculate_irr_robust(cashflows):
    cf = np.array(cashflows)
    if len(cf) == 0: return np.nan
    cf = np.nan_to_num(cf)
    total = np.sum(cf)
    if total == 0: return 0.0
    
    def npv_at_rate(r):
        if r <= -1.0: return float('inf')
        n = len(cf)
        try:
            factors = 1.0 / np.power(1 + r, np.arange(n))
            return np.sum(cf * factors)
        except: return float('inf')

    if total > 0:
        low, high = 0.0, 100.0
        if npv_at_rate(high) > 0: high = 10000.0 
    else:
        low, high = -0.99, 0.0

    for _ in range(50):
        mid = (low + high) / 2
        val = npv_at_rate(mid)
        if abs(val) < 1e-4: return (1 + mid)**12 - 1
        if val > 0: low = mid
        else: high = mid
    return (1 + mid)**12 - 1

def calculate_cashflow(sim_results, schedule_df, facilities_capex_total, econ_params, facilities_profile=None):
    if sim_results.empty: return pd.DataFrame(), 0.0

    prod_data = sim_results.groupby('Step')[['Actual_Oil', 'Actual_Wat', 'Actual_Liq']].sum()
    avail = econ_params.get('availability', 1.0) # <--- Get Factor
    
    # 1. Timeline
    try: min_well_start = int(schedule_df['Start_Month'].min())
    except: min_well_start = 1
    
    min_fac_start = min_well_start
    has_schedule = (facilities_profile is not None and not facilities_profile.empty)
    
    if has_schedule:
        try: min_fac_start = int(facilities_profile['Month'].min())
        except: pass
    elif facilities_capex_total > 0:
        min_fac_start = min(1, min_well_start) - 24

    project_start = min(min(1, min_well_start), min_fac_start)
    project_end = int(prod_data.index.max())
    full_timeline = pd.Index(range(project_start, project_end + 1), name='Step')
    
    # 2. Map Production
    field_prod = prod_data.reindex(full_timeline, fill_value=0.0)
    
    days = 30.44
    # Actual Volume = Rate * Days (Rate is already Calendar Rate from Simulation)
    field_prod['Oil_Vol'] = field_prod['Actual_Oil'] * days 
    field_prod['Wat_Vol'] = field_prod['Actual_Wat'] * days
    
    field_prod['Revenue_MM'] = (field_prod['Oil_Vol'] * econ_params['oil_price']) / 1e6
    
    fixed = econ_params['fixed_opex_monthly'] / 1e6
    var_o = (field_prod['Oil_Vol'] * econ_params['var_oil_opex']) / 1e6
    var_w = (field_prod['Wat_Vol'] * econ_params['var_wat_opex']) / 1e6
    
    is_producing = field_prod.index >= 1
    field_prod['Opex_MM'] = var_o + var_w
    field_prod.loc[is_producing, 'Opex_MM'] += fixed
    
    # 3. CAPEX
    capex_wells = pd.Series(0.0, index=full_timeline)
    capex_facs = pd.Series(0.0, index=full_timeline)
    
    for _, row in schedule_df.iterrows():
        try:
            start = int(row['Start_Month'])
            raw = str(row['Capex']).replace('$','').replace(',','').strip()
            cost_mm = float(raw) if raw else 0.0
            if start in capex_wells.index: capex_wells.loc[start] += cost_mm
            elif start < project_start: capex_wells.loc[project_start] += cost_mm
        except: pass
            
    if has_schedule:
        for _, row in facilities_profile.iterrows():
            try:
                m = int(row['Month'])
                c = float(row['Capex'])
                if m in capex_facs.index: capex_facs.loc[m] += c
                elif m < project_start: capex_facs.loc[project_start] += c
            except: pass
    else:
        if facilities_capex_total > 0:
             capex_facs.loc[project_start] += float(facilities_capex_total)
    
    field_prod['Capex_Wells_MM'] = capex_wells
    field_prod['Capex_Facilities_MM'] = capex_facs
    field_prod['Capex_MM'] = capex_wells + capex_facs
    
    field_prod['NCF_MM'] = field_prod['Revenue_MM'] - field_prod['Opex_MM'] - field_prod['Capex_MM']
    
    time_years = (field_prod.index - project_start) / 12.0
    time_years = np.maximum(time_years, 0.0)
    dfac = 1 / ((1 + econ_params['discount']) ** time_years)
    field_prod['DCF_MM'] = field_prod['NCF_MM'] * dfac
    
    return field_prod, field_prod['DCF_MM'].sum()

def calculate_well_economics(sim_results, schedule_df, well_objects, econ_params):
    if sim_results.empty: return pd.DataFrame(), {}
    well_econ_list = []
    well_details = {}
    days = 30.44
    avail = econ_params.get('availability', 1.0) # <--- Get Factor
    m_rate = (1 + econ_params['discount'])**(1/12) - 1
    
    for w in schedule_df.index:
        w_str = str(w)
        w_res = sim_results[sim_results['Well'] == w_str].copy()
        if w_res.empty: continue
        try:
            raw = str(schedule_df.loc[w, 'Capex']).replace('$','').replace(',','').strip()
            capex = float(raw) if raw else 0.0
        except: capex = 0.0
        
        # Apply Availability (Already in Actual_Oil)
        oil_v = w_res['Actual_Oil'] * days
        wat_v = w_res['Actual_Wat'] * days
        
        rev = (oil_v * econ_params['oil_price']) / 1e6
        opex = (oil_v * econ_params['var_oil_opex'] + wat_v * econ_params['var_wat_opex']) / 1e6
        ncf = rev - opex
        start_m = int(schedule_df.loc[w, 'Start_Month'])
        
        rel_months = w_res['Step'] - start_m
        d_factors_local = 1 / (1 + m_rate) ** rel_months
        npv_ops_local = (ncf * d_factors_local).sum()
        npv_total = npv_ops_local - capex
        
        # Rec (Actual) is impacted by availability
        tot_oil = oil_v.sum() / 1e6
        
        # Potential EUR (Virgin) is NOT impacted by availability (Theoretical)
        pot_eur = 0.0
        if w_str in well_objects and 'Oil_Rate' in well_objects[w_str].columns:
            pot_eur = (well_objects[w_str]['Oil_Rate'].sum() * days) / 1e6
            
        op_profile = ncf.tolist()
        if capex > 0.001:
            roi = (ncf.sum() - capex) / capex
            full_stream = [-capex] + ncf.tolist()
            irr = calculate_irr_robust(np.array(full_stream))
        else:
            roi = None; irr = None
            
        pot_arr = w_res['Potential_Oil'].values
        def_arr = w_res['Deferred_Oil'].values
        choke_profile = np.zeros_like(pot_arr)
        mask = pot_arr > 1e-6
        choke_profile[mask] = (def_arr[mask] / pot_arr[mask]) * 100.0
        
        well_econ_list.append({
            'Well': w_str, 'NPV ($MM)': npv_total, 'IRR': irr, 'ROI': roi,
            'Rec (Act / Pot)': f"{tot_oil:.1f} / {pot_eur:.1f}",
            'Op. CF Profile': op_profile, 'Choke %': choke_profile.tolist()
        })
        well_details[w_str] = {
            'Revenue': rev.values, 'Opex': opex.values,
            'Capex': np.array([capex if s == start_m else 0 for s in w_res['Step']])
        }
    return pd.DataFrame(well_econ_list), well_details

def calculate_project_economics(cf_df):
    if cf_df.empty: return {'irr': 0, 'payback_years': 0, 'pi': 0}
    clean_ncf = cf_df['NCF_MM'].fillna(0).values
    irr = calculate_irr_robust(clean_ncf)
    cum = cf_df['NCF_MM'].cumsum()
    pos_idx = cum[cum >= 0].index
    pb = (pos_idx.min() - cf_df.index.min()) / 12.0 if not pos_idx.empty else None
    d_capex = (cf_df['Capex_MM'] * (cf_df['DCF_MM'] / cf_df['NCF_MM'].replace(0,1))).sum()
    pi = (cf_df['DCF_MM'].sum() / d_capex) if d_capex > 0 else 0.0
    return {'irr': irr, 'payback_years': pb, 'pi': pi}