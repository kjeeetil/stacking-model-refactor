import pandas as pd # type: ignore
import io
import os
import numpy as np # type: ignore
import concurrent.futures
from threading import Lock
import re
from typing import Any, Dict

# Constants
# Constants
import logic_units as units # type: ignore
import logic_qa # type: ignore

# Factors moved to logic_units
LIQUID_FACTORS = units.LIQUID_FACTORS
GAS_FACTORS = units.GAS_FACTORS
# Import parse_availability
from logic_units import parse_availability # type: ignore
def get_data_from_inspector(schedule_df, inspector_data, inspector_map):
    """
    Constructs well_data dictionary from Inspector Data based on Schedule Profiles.
    Optimized: Processes each unique profile only once.
    """
    well_data: Dict[str, Any] = {}
    report: Dict[str, Any] = {}
    valid_profiles = set(inspector_data.keys())
    
    # NEW: Cache for processed profiles
    processed_cache: Dict[str, Any] = {}

    for idx_val, row in schedule_df.iterrows():
        w_name = "Unknown" 
        try:
            if 'Well' in row: w_name = str(row['Well'])
            else: w_name = str(idx_val)
                
            profile_name = str(row['Profile'])
            
            if profile_name in valid_profiles:
                # NEW: Check cache first
                if profile_name in processed_cache:
                    # Use cached result (copy needed? No, dataframe is read-only effectively here)
                    # Actually, we rename columns later, but that's done on a copy if we're careful.
                    # Wait, the code below modifies the dataframe (rename, calculation).
                    # So we should cache the NORMALIZED/RESAMPLED dataframe, then copy it for the well specific modifications?
                    # Let's see. The modifications are:
                    # 1. Rename Unified_ to _Rate
                    # 2. Calc Liquid_Rate
                    # These are generic to the profile, NOT the well (unless we add well-specific factors later).
                    # Currently, they are generic. So we can cache the FINAL dataframe too.

                    # However, if we modify it in place, all references will point to the same object.
                    # If downstream code modifies it (e.g. adds a 'Well' column or scales it), that would be bad.
                    # Best practice: Cache the result, but return a copy.
                    norm_df = processed_cache[profile_name].copy()

                    well_data[w_name] = norm_df
                    report[w_name] = {'status': 'OK', 'source': profile_name, 'points': len(norm_df)}
                    continue

                raw_df = inspector_data[profile_name]
                cfg = inspector_map.get(profile_name, {})
                
                # NORMALIZE via centralized logic
                norm_df = units.normalize_profile(raw_df, cfg)
                
                # QA Check
                qa_report = logic_qa.check_profile_quality(norm_df)

                if not norm_df.empty:
                    # Extract availability before resample
                    availability_raw = None
                    if 'Availability_Raw' in norm_df.columns and len(norm_df) > 0:
                        availability_raw = norm_df['Availability_Raw'].iloc[0]
                        
                    # RESAMPLE to Monthly (required for simulation)
                    if 'Unified_Date' in norm_df.columns:
                        norm_df.set_index('Unified_Date', inplace=True)
                        cols_to_resample = ['Unified_Oil', 'Unified_Water', 'Unified_Gas']
                        # Use existing columns
                        present_cols = [c for c in cols_to_resample if c in norm_df.columns]
                        # First resample to daily '1D' to average out sub-daily entries evenly.
                        # Using ffill() because missing days mean the last rate is still valid.
                        # Then resample to monthly 'MS'.
                        norm_df = norm_df[present_cols].resample('1D').mean().ffill().fillna(0.0).resample('MS').mean().fillna(0.0).reset_index()

                    # Put availability back
                    if availability_raw is not None:
                        norm_df['Availability_Raw'] = availability_raw

                
                if not norm_df.empty:
                    # Rename to internal names used by simulation engine
                    norm_df = norm_df.rename(columns={
                        'Unified_Oil': 'Oil_Rate',
                        'Unified_Water': 'Water_Rate',
                        'Unified_Gas': 'Gas_Rate'
                    })
                    norm_df['Liquid_Rate'] = norm_df['Oil_Rate'] + norm_df['Water_Rate']
                    
                    # NEW: Store in cache
                    processed_cache[profile_name] = norm_df.copy() # Store a copy just in case

                    well_data[w_name] = norm_df

                    r_dict = {'status': 'OK', 'source': profile_name, 'points': len(norm_df)}
                    if qa_report['status'] != 'OK':
                        r_dict['qa_warnings'] = qa_report['issues']

                    report[w_name] = r_dict
                else:
                    report[w_name] = {'status': 'No Data', 'source': profile_name}
            else:
                report[w_name] = {'status': 'Missing Profile', 'source': profile_name}
        except Exception as e:
            report[w_name] = {'status': 'Error', 'details': str(e)}
            
    return well_data, report

def load_config_file(uploaded_file):
    try:
        data: Dict[str, Any] = {}
        data['warnings'] = []
        xl = None

        # Attempt 1: Calamine (Faster)
        try:
            if hasattr(uploaded_file, 'seek'): uploaded_file.seek(0)
            xl = pd.ExcelFile(uploaded_file, engine='calamine')
        except Exception:
            # Attempt 2: Openpyxl (Fallback)
            try:
                if hasattr(uploaded_file, 'seek'): uploaded_file.seek(0)
                xl = pd.ExcelFile(uploaded_file, engine='openpyxl')
                data['warnings'].append("⚠️ Optimized Excel loader (calamine) failed. Falling back to standard loader (openpyxl). Performance may be slower.")
            except ImportError: return None, "Missing dependency: openpyxl."
            except Exception as e2: return None, f"File format error: {str(e2)}"

        sheet_map = {s.lower().strip(): s for s in xl.sheet_names}
        
        # 1. Wells
        if 'wells' in sheet_map:
            try: 
                df_w = xl.parse(sheet_map['wells'])
                if 'Well' in df_w.columns:
                    df_w['Well'] = df_w['Well'].astype(str).str.strip()
                data['cfg_wells'] = df_w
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
                        'id': str(row['id']).strip(),
                        'name': str(row['name']).strip(),
                        'parent': str(row['parent']).strip() if pd.notna(row['parent']) else None,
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
                        try:
                            val = econ_df.loc[key, 'Value']
                            return float(val) if not isinstance(val, str) else default
                        except: return default
                    
                    def get_raw(key, default):
                        try: return econ_df.loc[key, 'Value']
                        except: return default
                    
                    raw_avail = get_raw('Availability (%)', 100.0)
                    
                    # Numeric fallback for consistency with app.py
                    numeric_avail = 1.0
                    try:
                        clean_avail = str(raw_avail).replace('%', '').strip()
                        f_avail = float(clean_avail)
                        numeric_avail = f_avail / 100.0 if f_avail > 1.0 else f_avail
                    except:
                        pass

                    data['cfg_econ'] = {
                        'oil_price': get_val('Oil Price', 70), 'discount': get_val('Discount Rate', 0.1),
                        'fixed': get_val('Fixed OPEX ($MM/yr)', 0), 'var_oil': get_val('Var Oil OPEX ($/bbl)', 0),
                        'var_wat': get_val('Var Water OPEX ($/bbl)', 0),
                        'cutoff_years': get_val('Simulation Duration (Years)', 20),
                        'availability_raw': raw_avail,
                        'availability': numeric_avail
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

        # 5. Profile Mappings (Inspector Config)
        data['load_errors'] = []
        if 'profile_config' in sheet_map:
            try:
                prof_df = xl.parse(sheet_map['profile_config'])
                # Expected columns: Profile, Date, Oil, Water, Gas, Liquid_Unit, Gas_Unit, Skip, Source_File
                pmap = {}
                loaded_data = {} # New: Store loaded dataframes
                
                # First Pass: Collect Unique Sources
                unique_sources = {} # (fpath, sheet_name) -> source_key
                profile_configs = {} # pname -> config_dict
                
                for _, row in prof_df.iterrows():
                    pname = str(row.get('Profile', '')).strip()
                    if pname and pname.lower() != 'nan':
                        # Config dict
                        this_config = {
                            'Date': row.get('Date') if pd.notna(row.get('Date')) else None,
                            'Date_Format': str(row.get('Date_Format', '')).strip() if pd.notna(row.get('Date_Format')) else None,
                            'Sheet': str(row.get('Sheet', '')).strip() if pd.notna(row.get('Sheet')) else None,
                            'Oil': row.get('Oil') if pd.notna(row.get('Oil')) else None,
                            'Water': row.get('Water') if pd.notna(row.get('Water')) else None,
                            'Gas': row.get('Gas') if pd.notna(row.get('Gas')) else None,
                            'Liquid_Unit': row.get('Liquid_Unit', 'stb/d') if pd.notna(row.get('Liquid_Unit')) else 'stb/d',
                            'Gas_Unit': row.get('Gas_Unit', 'mcf/d') if pd.notna(row.get('Gas_Unit')) else 'mcf/d',
                            'Availability': row.get('Availability', None) if pd.notna(row.get('Availability')) else None,
                            'Skip': int(row.get('Skip', 0)) if pd.notna(row.get('Skip')) else 0,
                            'Source_File': str(row.get('Source_File', '')).strip() if pd.notna(row.get('Source_File')) else None
                        }
                        
                        profile_configs[pname] = this_config
                        
                        # Identify source
                        src_file = this_config['Source_File']
                        if src_file and isinstance(src_file, str) and src_file.strip():
                            fpath = src_file
                            sheet_name = 0
                            
                            # Priority 1: Explicit Sheet Column
                            if this_config.get('Sheet'):
                                sheet_name = this_config['Sheet']
                                if str(sheet_name).replace('.0', '').isdigit():
                                     sheet_name = int(float(str(sheet_name)))
                                     
                            # Priority 2: Pipe separator (Legacy)
                            elif '|' in fpath:
                                parts = fpath.split('|')
                                fpath = parts[0].strip()
                                if len(parts) > 1:
                                    sheet_name = parts[1].strip()
                            
                            # Add to unique sources if not already there
                            source_key = (fpath, sheet_name)
                            unique_sources[source_key] = True

                # Parallel Load of Unique Sources
                source_cache: Dict[Any, Any] = {}
                load_lock = Lock()
                
                def load_source(key):
                    fpath, sheet_name = key
                    try:
                        if os.path.exists(fpath):
                            df = pd.read_excel(fpath, sheet_name=sheet_name)
                            # Normalize columns immediately to avoid issues later
                            df.columns = df.columns.astype(str).str.strip()
                            return key, df, None
                        else:
                            return key, None, f"File not found: {fpath}"
                    except Exception as e:
                        return key, None, str(e)

                with concurrent.futures.ThreadPoolExecutor() as executor:
                    futures = [executor.submit(load_source, k) for k in unique_sources.keys()] # type: ignore
                    for future in concurrent.futures.as_completed(futures):
                        key, df, err = future.result()
                        if df is not None:
                            with load_lock:
                                source_cache[key] = df
                        elif err:
                            # We'll log this error when processing the specific profile that requested it
                            with load_lock:
                                source_cache[key] = {'error': err} # type: ignore

                # Second Pass: Process Profiles
                for pname, cfg in profile_configs.items():
                    load_success = True
                    src_file = cfg['Source_File']
                    
                    # Resolve source key again (duplicated logic, but safe)
                    if src_file and isinstance(src_file, str) and src_file.strip():
                        fpath = src_file
                        sheet_name = 0
                        if cfg.get('Sheet'):
                            sheet_name = cfg['Sheet']
                            if str(sheet_name).replace('.0', '').isdigit(): sheet_name = int(float(str(sheet_name)))
                        elif '|' in fpath:
                            parts = fpath.split('|')
                            fpath = parts[0].strip()
                            if len(parts) > 1: sheet_name = parts[1].strip()
                            
                        source_key = (fpath, sheet_name)
                        
                        # Retrieve from cache
                        cached_item = source_cache.get(source_key)
                        
                        if isinstance(cached_item, pd.DataFrame):
                            try:
                                # Store RAW data to allow Inspector to see original columns
                                # We make a copy to ensure safety
                                loaded_data[pname] = cached_item.copy()
                                
                                # Validate potential issues without modifying stored data
                                # This ensures load_errors are populated if something is wrong
                                # The actual resampling to monthly will happen in get_data_from_inspector
                                # which will call units.normalize_profile
                                
                                # For now, just check if the profile can be normalized
                                # Create a temporary copy for validation to avoid modifying cached_item
                                temp_df_for_validation = cached_item.copy()
                                units.normalize_profile(temp_df_for_validation, cfg)
                                
                            except Exception as e:
                                data['load_errors'].append(f"Profile '{pname}' config warning: {str(e)}")
                                # Still store it so user can fix it in Inspector
                                loaded_data[pname] = cached_item.copy()
                        
                        elif isinstance(cached_item, dict) and 'error' in cached_item:
                             data['load_errors'].append(f"Source loading error for '{pname}': {cached_item['error']}")
                             load_success = False
                        else:
                             data['load_errors'].append(f"Source not found in cache for '{pname}'")
                             load_success = False
                    
                    # If valid (or no external file needed), add to map
                    if load_success:
                        pmap[pname] = cfg

                if pmap: data['inspector_column_map'] = pmap
                if loaded_data: data['inspector_loaded_data'] = loaded_data
                
            except Exception as e: data['load_errors'].append(f"Profile config sheet parse error: {str(e)}")
            
        return data, None
    except Exception as e: return None, f"Unexpected Loader Error: {str(e)}"

def generate_config_file(session_state):
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        df_wells = session_state['cfg_wells'].copy()
        if 'Capex' in df_wells.columns: df_wells.rename(columns={'Capex': 'Capex ($MM)'}, inplace=True)
        # Ensure Profile column exists before save, fallback to File if needed for retro-compatibility
        if 'Profile' not in df_wells.columns and 'File' in df_wells.columns:
            df_wells.rename(columns={'File': 'Profile'}, inplace=True)
            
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
            
        # Profile Configuration
        if 'inspector_column_map' in session_state and session_state['inspector_column_map']:
            p_rows = []
            for pname, cfg in session_state['inspector_column_map'].items():
                r = cfg.copy()
                r['Profile'] = pname
                # Ensure Source_File is serialized if present
                if 'Source_File' not in r: r['Source_File'] = None
                if 'Sheet' not in r: r['Sheet'] = None
                p_rows.append(r)
            pd.DataFrame(p_rows).to_excel(writer, sheet_name='Profile_Config', index=False)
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
        pd.DataFrame({'Well': ['Well_A', 'Well_B'], 'Profile': ['Profile_A', 'Profile_B'], 
                      'Active': [True, True], 'Start_Month': [1, 6], 'Capex ($MM)': [50, 50]}).to_excel(writer, sheet_name='Wells', index=False)
        
        # Added lim_gas to template
        # Added lim_gas to template
        pd.DataFrame({
            'id': ['FPSO'], 'name': ['FPSO'], 'parent': [None], 
            'lim_oil': [50000], 'lim_wat': [50000], 'lim_liq': [100000], 'lim_gas': [200], 
            'wells': ['Well_A, Well_B']
        }).to_excel(writer, sheet_name='Network', index=False)
        
        pd.DataFrame({'Parameter': ['Oil Price', 'Discount Rate', 'Fixed OPEX ($MM/yr)', 'Var Oil OPEX ($/bbl)', 'Var Water OPEX ($/bbl)', 'Simulation Duration (Years)', 'Availability (%)'], 
                      'Value': [70, 0.1, 50, 2.5, 0.5, 20, 95]}).to_excel(writer, sheet_name='Economics', index=False)
        
        pd.DataFrame({'Item': ['Platform', 'Pipeline'], 'Month': [-24, -12], 'Facilities Capex ($MM)': [300, 200]}).to_excel(writer, sheet_name='Facilities', index=False)

        # Profile Config Template
        pd.DataFrame({
            'Profile': ['Profile_A', 'Profile_B'],
            'Source_File': ['', ''],
            'Sheet': ['', ''],
            'Date': ['', ''],
            'Date_Format': ['', ''],
            'Number_Format': ['US', 'US'],
            'Oil': ['Oil Rate (stb/d)', 'Oil Rate (stb/d)'],
            'Water': ['Water Rate (bbl/d)', 'Water Rate (bbl/d)'],
            'Gas': ['Gas Rate (scf/d)', 'Gas Rate (scf/d)'],
            'Liquid_Unit': ['stb/d', 'stb/d'],
            'Gas_Unit': ['mcf/d', 'mcf/d'],
            'Availability': ['100%', '2025-01-01, 2026-01-01; 95%, 92%'], # Example with multiple dates and factors
            'Skip': [0, 0]
        }).to_excel(writer, sheet_name='Profile_Config', index=False)

    return output.getvalue()

def get_well_template():
    # Added Gas Rate to template
    df = pd.DataFrame({
        'Month': [1, 2, 3], 
        'Oil Rate (stb/d)': [15000, 14000, 13000], 
        'Water Rate (bbl/d)': [0, 50, 100],
        'Gas Rate (mcf/d)': [50, 48, 45]
    })
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer: df.to_excel(writer, index=False)
    return output.getvalue()