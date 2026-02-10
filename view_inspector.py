import streamlit as st
import pandas as pd
import numpy as np
import plotly.express as px
import io

# ==============================================================================
# CONFIG & CONSTANTS
# ==============================================================================
# Liquid Factors (Base: stb/d)
LIQUID_FACTORS = {
    'stb/d': 1.0,
    'k bbl/d': 1000.0,
    'sm3/d': 6.2898,   # 1 sm3 = 6.2898 bbl
    'M sm3/d': 6289.8
}

# Gas Factors (Base: mcf/d)
GAS_FACTORS = {
    'mcf/d': 1.0,
    'mmscf/d': 1000.0,
    'sm3/d': 0.035315, # 1 sm3 = 0.0353 mcf
    'M sm3/d': 35.315
}

# ==============================================================================
# HELPER FUNCTIONS
# ==============================================================================
def load_excel_files(uploaded_files):
    staging = {}
    for f in uploaded_files:
        try:
            xl = pd.ExcelFile(f)
            for sheet in xl.sheet_names:
                df = xl.parse(sheet)
                df.columns = df.columns.astype(str).str.strip()
                staging[f"{f.name} | {sheet}"] = df
        except Exception as e:
            st.error(f"Error loading {f.name}: {e}")
    return staging

def normalize_profile(df, map_cfg):
    """
    Standardizes dataframe to [Date, Oil, Water, Gas].
    Converts everything to BASE units (Oil/Water -> stb/d, Gas -> mcf/d).
    """
    date_col = map_cfg.get('Date')
    skip_n = map_cfg.get('Skip', 0)
    
    # Unit Factors
    l_unit = map_cfg.get('Liquid_Unit', 'stb/d')
    g_unit = map_cfg.get('Gas_Unit', 'mcf/d')
    l_factor = LIQUID_FACTORS.get(l_unit, 1.0) # To stb/d
    g_factor = GAS_FACTORS.get(g_unit, 1.0)    # To mcf/d

    temp = df.copy()
    if skip_n > 0: temp = temp.iloc[skip_n:]
    
    # 1. Date Handling
    if date_col == "(Index)":
        temp['Unified_Date'] = temp.index
    elif date_col in temp.columns:
        temp['Unified_Date'] = pd.to_datetime(temp[date_col], errors='coerce')
        # Fallback to numeric if datetime fails
        if temp['Unified_Date'].isna().all():
            temp['Unified_Date'] = pd.to_numeric(temp[date_col], errors='coerce').fillna(0)
    else:
        return pd.DataFrame()

    # 2. Phase Handling
    # Oil (Liquid)
    col_o = map_cfg.get('Oil')
    if col_o and col_o in temp.columns:
        temp['Unified_Oil'] = pd.to_numeric(temp[col_o], errors='coerce').fillna(0.0) * l_factor
    else:
        temp['Unified_Oil'] = 0.0

    # Water (Liquid)
    col_w = map_cfg.get('Water')
    if col_w and col_w in temp.columns:
        temp['Unified_Water'] = pd.to_numeric(temp[col_w], errors='coerce').fillna(0.0) * l_factor
    else:
        temp['Unified_Water'] = 0.0

    # Gas (Gas)
    col_g = map_cfg.get('Gas')
    if col_g and col_g in temp.columns:
        temp['Unified_Gas'] = pd.to_numeric(temp[col_g], errors='coerce').fillna(0.0) * g_factor
    else:
        temp['Unified_Gas'] = 0.0

    # Clean & Deduplicate
    clean_df = temp[['Unified_Date', 'Unified_Oil', 'Unified_Water', 'Unified_Gas']].dropna(subset=['Unified_Date'])
    clean_df = clean_df.groupby('Unified_Date', as_index=False).mean()
    
    return clean_df.sort_values('Unified_Date')

def calculate_economics(df, price, discount_rate, time_basis='Month'):
    """Calculates Economics using Mid-Period Discounting."""
    if df.empty: return 0.0, 0.0
    
    # Robust Delta Calculation
    if pd.api.types.is_datetime64_any_dtype(df['Date']):
        df = df.sort_values('Date')
        diffs = df['Date'].diff().dt.days
        deltas = diffs.shift(-1).fillna(diffs.median()).replace(0, 1.0)
        t0 = df['Date'].min()
        years = (df['Date'] - t0).dt.days / 365.25
    else:
        d_step = 30.44 if time_basis == 'Month' else (365.25 if time_basis == 'Year' else 1.0)
        deltas = d_step
        years = (df['Date'] * d_step) / 365.25

    # Mid-period discounting
    mid_years = years + (deltas / (2 * 365.25))
    
    # Revenue (Oil Only for simplicity, based on 'Rate' column passed)
    vol_step = df['Rate'] * deltas
    revenue = vol_step * price
    dfac = 1.0 / ((1 + discount_rate) ** mid_years)
    pv = (revenue * dfac).sum()
    
    return vol_step.sum(), pv

def get_export_buffer(df, freq, unit_system):
    """
    Exports data to Excel.
    unit_system: 'Imperial' (stb/d, mcf/d) or 'Metric' (sm3/d, sm3/d)
    """
    # Prepare DataFrame
    export_df = df.rename(columns={'Unified_Date': 'Date', 'Unified_Oil': 'Oil_Rate', 
                                   'Unified_Water': 'Water_Rate', 'Unified_Gas': 'Gas_Rate'})
    export_df = export_df.set_index('Date')
    
    # Resample
    if freq == 'Daily': r_key = 'D'
    elif freq == 'Monthly': r_key = 'MS' # Month Start
    else: r_key = 'YS' # Year Start
    
    export_df = export_df.resample(r_key).mean().fillna(0)
    
    # Unit Conversion for Export
    # Internal is BASE: Oil=stb/d, Gas=mcf/d
    if unit_system == 'Metric (Sm3/d)':
        # Liquids: stb -> sm3 (divide by 6.2898)
        export_df['Oil_Rate'] = export_df['Oil_Rate'] / 6.2898
        export_df['Water_Rate'] = export_df['Water_Rate'] / 6.2898
        # Gas: mcf -> sm3 (divide by 0.035315)
        export_df['Gas_Rate'] = export_df['Gas_Rate'] / 0.035315
    
    # If Imperial, we stay in Base units (stb, mcf)
    
    # Formatting
    export_df = export_df.reset_index()
    # Ensure columns match user picture: Month | Oil_Rate | Water_Rate | Gas_Rate
    export_df.rename(columns={'Date': 'Month'}, inplace=True)
    export_df = export_df[['Month', 'Oil_Rate', 'Water_Rate', 'Gas_Rate']]
    
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine='xlsxwriter') as writer:
        export_df.to_excel(writer, index=False, sheet_name='Production_Profile')
    return buf.getvalue()

# ==============================================================================
# RENDER FUNCTION
# ==============================================================================
def render():
    if 'inspector_loaded_data' not in st.session_state: st.session_state['inspector_loaded_data'] = {}
    if 'inspector_column_map' not in st.session_state: st.session_state['inspector_column_map'] = {}
    if 'inspector_groups' not in st.session_state: st.session_state['inspector_groups'] = {'Group 1': []}

    st.header("📊 Profile Inspector & Economics")
    
    col_settings, col_main = st.columns([1, 3])
    
    # --- LEFT COLUMN: SETTINGS (Formerly Sidebar) ---
    with col_settings:
        st.subheader("Global Settings")
        display_unit = st.selectbox("Display Unit", list(LIQUID_FACTORS.keys()), key="insp_disp_unit")
        
        st.subheader("Economics (Oil)")
        oil_price = st.number_input("Oil Price ($/bbl)", value=70.0, key="insp_oil_price")
        disc_rate = st.number_input("Discount (%)", value=10.0, key="insp_disc_rate") / 100.0
        time_basis = st.selectbox("Numeric Time Basis", ["Month", "Year", "Day"], key="insp_time_basis")
        
        st.divider()
        st.subheader("Import Profiles")
        files = st.file_uploader("Upload Excel", type=['xlsx'], accept_multiple_files=True, key="insp_uploader")
        
        if files:
            staging = load_excel_files(files)
            sel_src = st.selectbox("Source Sheet", list(staging.keys()), key="insp_src_sheet")
            
            if sel_src:
                st.caption("Map Columns:")
                with st.form("insp_import_form"):
                    df_prev = staging[sel_src]
                    cols = list(df_prev.columns)
                    
                    name = st.text_input("Profile Name", value=sel_src.split('|')[-1].strip())
                    d_col = st.selectbox("Date Col", ["(Index)"] + cols)
                    o_col = st.selectbox("Oil Col", cols, index=0)
                    w_col = st.selectbox("Water Col", ["None"] + cols)
                    g_col = st.selectbox("Gas Col", ["None"] + cols)
                    
                    c_u1, c_u2 = st.columns(2)
                    l_unit = c_u1.selectbox("Liquid Unit", list(LIQUID_FACTORS.keys()))
                    g_unit = c_u2.selectbox("Gas Unit", list(GAS_FACTORS.keys()))
                    
                    if st.form_submit_button("📥 Add Profile"):
                        st.session_state['inspector_loaded_data'][name] = df_prev
                        st.session_state['inspector_column_map'][name] = {
                            'Date': d_col, 'Oil': o_col, 
                            'Water': None if w_col == "None" else w_col,
                            'Gas': None if g_col == "None" else g_col,
                            'Liquid_Unit': l_unit, 'Gas_Unit': g_unit, 'Skip': 0
                        }
                        st.success(f"Added {name}")
                        st.rerun()

    # --- RIGHT COLUMN: MAIN CONTENT ---
    with col_main:
        if not st.session_state['inspector_loaded_data']:
            st.info("👈 Please upload and import data from the settings panel to begin.")
            return

        tab_viz, tab_edit = st.tabs(["📈 Dashboard", "🛠️ Edit & Export"])

        # --- TAB 1: VISUALIZATION ---
        with tab_viz:
            # Groups
            with st.expander("📁 Group Management", expanded=False):
                c_g1, c_g2 = st.columns([1, 3])
                new_g = c_g1.text_input("New Group", key="insp_new_group")
                if c_g1.button("Create", key="insp_create_group") and new_g: 
                    st.session_state['inspector_groups'][new_g] = []
                
                for g in st.session_state['inspector_groups']:
                    st.session_state['inspector_groups'][g] = st.multiselect(
                        f"{g}", 
                        list(st.session_state['inspector_loaded_data'].keys()), 
                        default=st.session_state['inspector_groups'][g],
                        key=f"insp_group_multi_{g}"
                    )

            # Plotting
            plot_data = []
            
            for g_name, wells in st.session_state['inspector_groups'].items():
                if not wells: continue
                
                # Normalize all wells in group
                dfs = []
                for w in wells:
                    raw = st.session_state['inspector_loaded_data'][w]
                    cfg = st.session_state['inspector_column_map'][w]
                    norm = normalize_profile(raw, cfg) # Returns Base Units
                    if not norm.empty: dfs.append(norm.set_index('Unified_Date'))
                    
                if dfs:
                    # Aggregate Group
                    combined = pd.concat(dfs).groupby(level=0).sum()
                    
                    # Convert for Display
                    disp_factor = 1.0 / LIQUID_FACTORS[display_unit]
                    combined['Display_Rate'] = combined['Unified_Oil'] * disp_factor
                    
                    # Calculate Econ (Oil only)
                    econ_df = pd.DataFrame({'Date': combined.index, 'Rate': combined['Unified_Oil']}) # Use Base Unit (stb) for Econ
                    cum, pv = calculate_economics(econ_df, oil_price, disc_rate, time_basis)
                    
                    combined = combined.reset_index()
                    combined['Group'] = f"{g_name} (PV: ${pv/1e6:.1f}MM)"
                    plot_data.append(combined)
                    
            if plot_data:
                full_df = pd.concat(plot_data)
                fig = px.line(full_df, x='Unified_Date', y='Display_Rate', color='Group', 
                              title=f"Group Oil Production", labels={'Display_Rate': f'Oil Rate ({display_unit})'})
                st.plotly_chart(fig, use_container_width=True)
        
        # --- TAB 2: EDIT & EXPORT ---
        with tab_edit:
            col_L, col_R = st.columns([1, 2])
            
            with col_L:
                st.subheader("Profile Settings")
                sel_prof = st.selectbox("Select Profile", list(st.session_state['inspector_loaded_data'].keys()), key="insp_sel_prof")
                
                if sel_prof:
                    curr_map = st.session_state['inspector_column_map'][sel_prof]
                    df_raw = st.session_state['inspector_loaded_data'][sel_prof]
                    cols = list(df_raw.columns)
                    
                    # -- EDIT FORM --
                    with st.form("insp_edit_form"):
                        st.markdown("**1. Map Columns**")
                        new_d = st.selectbox("Date", ["(Index)"] + cols, index=0 if curr_map['Date'] == "(Index)" else (cols.index(curr_map['Date']) + 1 if curr_map['Date'] in cols else 0))
                        new_o = st.selectbox("Oil", cols, index=cols.index(curr_map['Oil']) if curr_map['Oil'] in cols else 0)
                        new_w = st.selectbox("Water", ["None"] + cols, index=(cols.index(curr_map['Water']) + 1) if curr_map['Water'] in cols else 0)
                        new_g = st.selectbox("Gas", ["None"] + cols, index=(cols.index(curr_map['Gas']) + 1) if curr_map['Gas'] in cols else 0)
                        
                        st.markdown("**2. Input Units**")
                        new_lu = st.selectbox("Liquid", list(LIQUID_FACTORS.keys()), index=list(LIQUID_FACTORS.keys()).index(curr_map.get('Liquid_Unit', 'stb/d')))
                        new_gu = st.selectbox("Gas", list(GAS_FACTORS.keys()), index=list(GAS_FACTORS.keys()).index(curr_map.get('Gas_Unit', 'mcf/d')))
                        
                        skip_v = st.number_input("Skip Rows", min_value=0, value=curr_map.get('Skip', 0))
                        
                        if st.form_submit_button("💾 Update Configuration"):
                            st.session_state['inspector_column_map'][sel_prof] = {
                                'Date': new_d, 'Oil': new_o, 
                                'Water': None if new_w == "None" else new_w,
                                'Gas': None if new_g == "None" else new_g,
                                'Liquid_Unit': new_lu, 'Gas_Unit': new_gu, 'Skip': skip_v
                            }
                            st.success("Updated!")
                            st.rerun()

                    st.divider()
                    
                    # -- EXPORT SECTION --
                    st.markdown("#### 📥 Download")
                    e_freq = st.selectbox("Frequency", ["Monthly", "Daily", "Yearly"], key="insp_export_freq")
                    e_unit = st.radio("Export Units", ["Imperial (stb/d)", "Metric (Sm3/d)"], key="insp_export_unit")
                    
                    # Generate Preview/Buffer
                    norm_df = normalize_profile(df_raw, st.session_state['inspector_column_map'][sel_prof])
                    if not norm_df.empty:
                        xl_data = get_export_buffer(norm_df, e_freq, e_unit)
                        st.download_button(
                            label=f"💾 Download Excel ({e_freq})",
                            data=xl_data,
                            file_name=f"{sel_prof}_{e_freq}.xlsx",
                            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                        )
                    
                    st.divider()
                    if st.button("🗑️ Delete Profile", type="primary", key="insp_delete_prof"):
                        del st.session_state['inspector_loaded_data'][sel_prof]
                        del st.session_state['inspector_column_map'][sel_prof]
                        st.rerun()

            with col_R:
                if sel_prof:
                    st.subheader(f"Preview: {sel_prof}")
                    # Show Standardized Data (Base Units)
                    norm_preview = normalize_profile(st.session_state['inspector_loaded_data'][sel_prof], st.session_state['inspector_column_map'][sel_prof])
                    st.caption("Standardized Data (Base Units: Oil=stb/d, Gas=mcf/d)")
                    st.dataframe(norm_preview.head(50), use_container_width=True)
                    
                    st.caption("Raw Data (First 10 rows)")
                    st.dataframe(st.session_state['inspector_loaded_data'][sel_prof].head(10), use_container_width=True)
