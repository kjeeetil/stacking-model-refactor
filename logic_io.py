import pandas as pd
import io
import numpy as np
import re

def load_well_data(file_mapping, overrides=None):
    well_data = {}
    inspection_report = {} 
    if overrides is None: overrides = {}
    for well_name, file_path in file_mapping.items():
        w_str = str(well_name).strip()
        report = {'status': 'OK', 'sheet': '?', 'mappings': {}, 'columns_found': [], 'alerts': []}
        try:
            xl = pd.ExcelFile(file_path)
            sheet_name = 'Sheet1' if 'Sheet1' in xl.sheet_names else xl.sheet_names[0]
            df = xl.parse(sheet_name)
            report['sheet'] = sheet_name
            report['file'] = str(file_path)
            df.columns = df.columns.astype(str).str.strip()
            report['columns_found'] = list(df.columns)
            
            # Target Oil, Water, and Gas
            targets = ['Oil_Rate', 'Water_Rate', 'Gas_Rate']
            final_df = pd.DataFrame()
            user_map = overrides.get(w_str, {})
            
            for target in targets:
                source_col = None
                if target in user_map:
                    col_choice = user_map[target]
                    if col_choice in df.columns:
                        source_col = col_choice
                        report['mappings'][target] = f"User: {col_choice}"
                    elif col_choice is not None:
                        report['alerts'].append(f"Override '{col_choice}' not found.")
                
                if not source_col:
                    keywords = []
                    if target == 'Oil_Rate': keywords = ['oil', 'qo', 'condensate']
                    elif target == 'Water_Rate': keywords = ['wat', 'qw']
                    elif target == 'Gas_Rate': keywords = ['gas', 'qg']
                    
                    candidates = [c for c in df.columns if any(k in c.lower() for k in keywords) 
                                  and 'cut' not in c.lower() and 'gor' not in c.lower() and 'cum' not in c.lower()]
                    if candidates:
                        source_col = candidates[0]
                        report['mappings'][target] = source_col
                
                if source_col:
                    final_df[target] = df[source_col]
                else:
                    final_df[target] = 0.0
                    report['mappings'][target] = "(None)" 
            
            final_df['Liquid_Rate'] = final_df['Oil_Rate'] + final_df['Water_Rate']
            final_df['WC'] = np.where(final_df['Liquid_Rate'] > 0, final_df['Water_Rate'] / final_df['Liquid_Rate'], 0.0)
            
            if not final_df.empty: well_data[w_str] = final_df.fillna(0)
            else: report['status'] = 'Empty'
        except Exception as e:
            report['status'] = 'Error'
            report['alerts'].append(str(e))
        inspection_report[w_str] = report
    return well_data, inspection_report

def load_config_file(uploaded_file):
    try:
        if hasattr(uploaded_file, 'seek'): uploaded_file.seek(0)
        try: xl = pd.ExcelFile(uploaded_file, engine='openpyxl')
        except ImportError: return None, "Missing dependency: openpyxl."
        except Exception as e: return None, f"File format error: {str(e)}"

        data = {}
        sheet_map = {s.lower().strip(): s for s in xl.sheet_names}
        
        # 1. Wells
        if 'wells' in sheet_map:
            try: data['cfg_wells'] = xl.parse(sheet_map['wells'])
            except Exception as e: return None, f"Error reading 'Wells': {str(e)}"
        else: return None, "Missing required sheet 'Wells'."

        # 2. Network (Now parses lim_gas)
        if 'network' in sheet_map:
            try:
                net_df = xl.parse(sheet_map['network'])
                network_list = []
                for _, row in net_df.iterrows():
                    wells_val = row.get('wells', '')
                    w_list = [x.strip() for x in str(wells_val).split(',') if x.strip()] if pd.notna(wells_val) else []
                    network_list.append({
                        'id': str(row['id']), 'name': str(row['name']),
                        'parent': str(row['parent']) if pd.notna(row['parent']) else None,
                        'lim_oil': float(row.get('lim_oil', 1e9)), 
                        'lim_wat': float(row.get('lim_wat', 1e9)),
                        'lim_liq': float(row.get('lim_liq', 1e9)), 
                        'lim_gas': float(row.get('lim_gas', 1e9)), # NEW: Gas Limit
                        'lim_sink': float(row.get('lim_sink', 0)),
                        'wells': w_list
                    })
                data['network'] = network_list
            except Exception as e: return None, f"Error parsing 'Network': {str(e)}"
        else:
            data['network'] = [{'id': 'FPSO', 'name': 'FPSO', 'parent': None, 
                                'lim_oil': 1e9, 'lim_wat': 1e9, 'lim_liq': 1e9, 'lim_gas': 1e9, 
                                'lim_sink': 0, 'wells': []}]
            
        # 3. Economics
        data['cfg_econ'] = {'oil_price': 70, 'discount': 0.1, 'fixed': 0, 'var_oil': 0, 'var_wat': 0, 'cutoff_years': 20, 'availability': 1.0}
        
        if 'economics' in sheet_map:
            try:
                econ_df = xl.parse(sheet_map['economics'])
                if len(econ_df.columns) >= 2:
                    econ_df.columns = ['Param', 'Value'] + list(econ_df.columns[2:])
                    econ_df.set_index('Param', inplace=True)
                    def get_val(key, default):
                        try: return float(econ_df.loc[key, 'Value'])
                        except: return default
                    data['cfg_econ'] = {
                        'oil_price': get_val('Oil Price', 70), 'discount': get_val('Discount Rate', 0.1),
                        'fixed': get_val('Fixed OPEX ($MM/yr)', 0), 'var_oil': get_val('Var Oil OPEX ($/bbl)', 0),
                        'var_wat': get_val('Var Water OPEX ($/bbl)', 0),
                        'cutoff_years': get_val('Simulation Duration (Years)', 20),
                        'availability': get_val('Availability (%)', 100.0) / 100.0
                    }
            except: pass
                
        # 4. Facilities
        data['cfg_facs'] = 0.0
        data['cfg_facs_profile'] = pd.DataFrame()
        if 'facilities' in sheet_map:
            try:
                raw_df = xl.parse(sheet_map['facilities'], header=None)
                header_idx = -1
                for i, row in raw_df.head(10).iterrows():
                    row_str = row.astype(str).str.lower().values
                    if any('month' in s for s in row_str) and any('capex' in s for s in row_str):
                        header_idx = i; break
                
                if header_idx != -1:
                    fac_df = xl.parse(sheet_map['facilities'], header=header_idx)
                    fac_df.columns = fac_df.columns.astype(str).str.strip().str.lower()
                    m_col = next((c for c in fac_df.columns if 'month' in c), None)
                    c_col = next((c for c in fac_df.columns if 'capex' in c), None)
                    i_col = next((c for c in fac_df.columns if 'item' in c), None)
                    
                    if m_col and c_col:
                        sched = pd.DataFrame()
                        if i_col: sched['Item'] = fac_df[i_col].astype(str)
                        else: sched['Item'] = ["Item " + str(x) for x in range(len(fac_df))]
                        sched['Month'] = pd.to_numeric(fac_df[m_col], errors='coerce').fillna(0).astype(int)
                        clean_vals = fac_df[c_col].astype(str).str.replace(r'[^0-9.-]', '', regex=True)
                        sched['Capex'] = pd.to_numeric(clean_vals, errors='coerce').fillna(0.0)
                        sched = sched[sched['Capex'].abs() > 0.001]
                        data['cfg_facs_profile'] = sched
                        data['cfg_facs'] = sched['Capex'].sum()
                else:
                    fac_df = xl.parse(sheet_map['facilities'])
                    if len(fac_df.columns) >= 2:
                        fac_df.columns = ['Item', 'Value'] + list(fac_df.columns[2:])
                        fac_df.set_index('Item', inplace=True)
                        val = 0.0
                        for idx in fac_df.index:
                            if "facilities capex" in str(idx).lower():
                                try: val = float(fac_df.loc[idx, 'Value']); break
                                except: pass
                        data['cfg_facs'] = val
            except Exception as e: print(f"Facilities parse warning: {e}")
            
        return data, None
    except Exception as e: return None, f"Unexpected Loader Error: {str(e)}"

def generate_config_file(session_state):
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        df_wells = session_state['cfg_wells'].copy()
        if 'Capex' in df_wells.columns: df_wells.rename(columns={'Capex': 'Capex ($MM)'}, inplace=True)
        df_wells.to_excel(writer, sheet_name='Wells', index=False)
        
        net_rows = []
        for n in session_state['network']:
            row = n.copy(); row['wells'] = ", ".join(n['wells']); 
            if 'children' in row: del row['children']
            net_rows.append(row)
        pd.DataFrame(net_rows).to_excel(writer, sheet_name='Network', index=False)
        
        econ_data = {
            'Parameter': ['Oil Price', 'Discount Rate', 'Fixed OPEX ($MM/yr)', 'Var Oil OPEX ($/bbl)', 'Var Water OPEX ($/bbl)', 'Simulation Duration (Years)', 'Availability (%)'],
            'Value': [session_state['cfg_econ']['oil_price'], session_state['cfg_econ']['discount'], session_state['cfg_econ']['fixed'],
                      session_state['cfg_econ']['var_oil'], session_state['cfg_econ']['var_wat'], session_state['cfg_econ']['cutoff_years'], 
                      session_state['cfg_econ']['availability'] * 100.0]
        }
        pd.DataFrame(econ_data).to_excel(writer, sheet_name='Economics', index=False)
        
        fac_prof = session_state.get('cfg_facs_profile', pd.DataFrame())
        if not fac_prof.empty:
            fac_prof.rename(columns={'Capex': 'Facilities Capex ($MM)'}).to_excel(writer, sheet_name='Facilities', index=False)
        else:
            pd.DataFrame({'Item': ['Facilities Capex ($MM)'], 'Value': [session_state['cfg_facs']]}).to_excel(writer, sheet_name='Facilities', index=False)
    return output.getvalue()

def convert_df_to_excel(res_df, deferment_df=None):
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        if not res_df.empty:
            # 1. Field Totals (Now includes Gas)
            cols = ['Actual_Oil', 'Actual_Wat', 'Actual_Liq', 'Actual_Gas', 'Deferred_Oil', 'Deferred_Gas', 'Potential_Oil', 'Potential_Gas']
            present_cols = [c for c in cols if c in res_df.columns]
            field_total = res_df.groupby('Step')[present_cols].sum().reset_index()
            field_total.to_excel(writer, sheet_name='Field Totals', index=False)
            
            # 2. Pivot: Oil Rates
            try:
                piv_oil = res_df.pivot(index='Step', columns='Well', values='Actual_Oil')
                piv_oil.to_excel(writer, sheet_name='Oil Rates (stbd)')
            except Exception as e: print(f"Pivot Error (Oil): {e}")

            # 3. Pivot: Gas Rates (NEW)
            try:
                if 'Actual_Gas' in res_df.columns:
                    piv_gas = res_df.pivot(index='Step', columns='Well', values='Actual_Gas')
                    piv_gas.to_excel(writer, sheet_name='Gas Rates (scfd)')
            except Exception as e: print(f"Pivot Error (Gas): {e}")
            
            # 4. Pivot: Water Rates
            try:
                piv_wat = res_df.pivot(index='Step', columns='Well', values='Actual_Wat')
                piv_wat.to_excel(writer, sheet_name='Water Rates (bbld)')
            except: pass
            
            res_df.to_excel(writer, sheet_name='Raw Data (All Wells)', index=False)
        
        if deferment_df is not None:
            deferment_df.to_excel(writer, sheet_name='Constraints Log', index=True)
    return output.getvalue()

def get_template_config():
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        pd.DataFrame({'Well': ['Well_A', 'Well_B'], 'File': ['data_A.xlsx', 'data_B.xlsx'], 
                      'Active': [True, True], 'Start_Month': [1, 6], 'Capex ($MM)': [50, 50]}).to_excel(writer, sheet_name='Wells', index=False)
        
        # Added lim_gas to template
        pd.DataFrame({
            'id': ['FPSO'], 'name': ['FPSO'], 'parent': [None], 
            'lim_oil': [50000], 'lim_wat': [50000], 'lim_liq': [100000], 'lim_gas': [200000], 
            'wells': ['Well_A, Well_B']
        }).to_excel(writer, sheet_name='Network', index=False)
        
        pd.DataFrame({'Parameter': ['Oil Price', 'Discount Rate', 'Fixed OPEX ($MM/yr)', 'Var Oil OPEX ($/bbl)', 'Var Water OPEX ($/bbl)', 'Simulation Duration (Years)', 'Availability (%)'], 
                      'Value': [70, 0.1, 50, 2.5, 0.5, 20, 95]}).to_excel(writer, sheet_name='Economics', index=False)
        
        pd.DataFrame({'Item': ['Platform', 'Pipeline'], 'Month': [-24, -12], 'Facilities Capex ($MM)': [300, 200]}).to_excel(writer, sheet_name='Facilities', index=False)
    return output.getvalue()

def get_well_template():
    # Added Gas Rate to template
    df = pd.DataFrame({
        'Month': [1, 2, 3], 
        'Oil Rate (stb/d)': [15000, 14000, 13000], 
        'Water Rate (bbl/d)': [0, 50, 100],
        'Gas Rate (scf/d)': [50000, 48000, 45000]
    })
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer: df.to_excel(writer, index=False)
    return output.getvalue()