import streamlit as st # type: ignore
import pandas as pd # type: ignore
import numpy as np # type: ignore
import plotly.express as px # type: ignore
import plotly.graph_objects as go # type: ignore
from plotly.subplots import make_subplots # type: ignore
import io
import logic_qa

# ==============================================================================
# CONFIG & CONSTANTS
# ==============================================================================
import logic_units as units

# Factors moved to logic_units
LIQUID_FACTORS = units.LIQUID_FACTORS
GAS_FACTORS = units.GAS_FACTORS

# ==============================================================================
# HELPER FUNCTIONS
# ==============================================================================
@st.cache_data
def load_excel_files_cached(uploaded_files):
    staging = {}
    errors = []
    for f in uploaded_files:
        try:
            # Attempt optimized load
            try:
                if hasattr(f, 'seek'): f.seek(0)
                xl = pd.ExcelFile(f, engine='calamine')
            except Exception:
                # Fallback
                if hasattr(f, 'seek'): f.seek(0)
                xl = pd.ExcelFile(f)

            for sheet in xl.sheet_names:
                df = xl.parse(sheet)
                df.columns = df.columns.astype(str).str.strip()
                staging[f"{f.name} | {sheet}"] = df
        except Exception as e:
            errors.append(f"Error loading {f.name}: {e}")
    return staging, errors

def normalize_profile(df, map_cfg):
    """Refers to centralized logic in logic_units."""
    return units.normalize_profile(df, map_cfg)

def get_export_buffer(df, freq, unit_system):
    """
    Exports data to Excel.
    unit_system: 'Imperial' (stb/d, mcf/d) or 'Metric' (sm3/d, sm3/d)
    """
    # Prepare DataFrame
    export_df = df.copy()

    # Ensure Unified_Date is present
    if 'Unified_Date' in export_df.columns:
        export_df = export_df.rename(columns={'Unified_Date': 'Date', 'Unified_Oil': 'Oil_Rate',
                                       'Unified_Water': 'Water_Rate', 'Unified_Gas': 'Gas_Rate'})

        # Ensure Numeric for rates
        for c in ['Oil_Rate', 'Water_Rate', 'Gas_Rate']:
             if c in export_df.columns:
                 export_df[c] = pd.to_numeric(export_df[c], errors='coerce').fillna(0)

        # Set Index before resample
        if 'Date' in export_df.columns:
             export_df['Date'] = pd.to_datetime(export_df['Date'])
             export_df = export_df.set_index('Date')
    else:
        # Fallback empty df
        return io.BytesIO()

    # Resample
    if freq == 'Daily': r_key = 'D'
    elif freq == 'Monthly': r_key = 'MS' # Month Start
    else: r_key = 'YS' # Year Start


    # Resample only numeric columns
    numeric_cols = export_df.select_dtypes(include=[np.number]).columns
    # First resample to daily '1D' to average out sub-daily entries evenly.
    # Using ffill() because missing days mean the last rate is still valid.
    # Then resample to target freq
    export_df = export_df[numeric_cols].resample('1D').mean().ffill().fillna(0.0).resample(r_key).mean().fillna(0)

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
    if 'sandbox_loaded_data' not in st.session_state: st.session_state['sandbox_loaded_data'] = {}
    if 'sandbox_column_map' not in st.session_state: st.session_state['sandbox_column_map'] = {}
    if 'sandbox_groups' not in st.session_state: st.session_state['sandbox_groups'] = {'Group 1': []}

    st.header("🧪 Profile Sandbox")

    # --- TOP CONTROL BAR (One Row) ---
    with st.expander("⚙️ Settings & Imports", expanded=False):
        c_set1, c_set2, c_set3 = st.columns(3)
        display_unit_liq = c_set1.selectbox("Display Unit (Liquid)", list(LIQUID_FACTORS.keys()), key="sand_disp_unit_l")
        display_unit_gas = c_set2.selectbox("Display Unit (Gas)", list(GAS_FACTORS.keys()), key="sand_disp_unit_g")
        time_basis = "Month"

        # File Uploader
        files = st.file_uploader("Upload Excel", type=['xlsx'], accept_multiple_files=True, key="sand_uploader")

        if files:
            staging, load_errors = load_excel_files_cached(files)
            for e in load_errors:
                st.error(e)

            # --- UNIFIED CONFIGURATION & IMPORT ---
            st.divider()

            # Source Selection
            src_options = list(staging.keys())
            if not src_options:
                st.warning("No valid sheets found in uploaded files.")
            else:
                sel_src = st.selectbox(
                    "Template Sheet (for configuration & preview)",
                    src_options,
                    key="sand_src_sheet"
                )

                if sel_src:
                    df_prev = staging[sel_src]
                    cols = list(df_prev.columns)

                    # --- CONFIGURATION FORM ---
                    with st.form("import_config_form"):
                        st.caption("Step 1: Map Columns (based on Template)")

                        c1, c2, c3, c4 = st.columns(4)
                        d_col = c1.selectbox("Date Col", ["(Index)"] + cols, key="sand_d_col")
                        o_col = c2.selectbox("Oil Col", cols, index=0, key="sand_o_col")
                        w_col = c3.selectbox("Water Col", ["None"] + cols, key="sand_w_col")
                        g_col = c4.selectbox("Gas Col", ["None"] + cols, key="sand_g_col")

                        st.caption("Step 2: Units & Format")
                        c_u1, c_u2, c_skip, c_loc = st.columns(4)
                        l_unit = c_u1.selectbox("Liquid Unit", list(LIQUID_FACTORS.keys()), key="sand_l_unit")
                        g_unit = c_u2.selectbox("Gas Unit", list(GAS_FACTORS.keys()), key="sand_g_unit")

                        # Interactive Skip Rows
                        skip_v = c_skip.number_input("Skip Rows", min_value=0, value=0, key="sand_skip_v")
                        locale = c_loc.selectbox("Number Format", ["US", "EU"], help="US: 1,000.00 | EU: 1.000,00", key="sand_locale")

                        c_d1, c_d2 = st.columns(2)
                        d_fmt_opts = ["", "%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y"]
                        d_fmt = c_d1.selectbox("Date Format (Optional)", d_fmt_opts, index=0, key="sand_d_fmt")
                        if d_fmt == "":
                            custom_fmt = c_d2.text_input("Custom Format (e.g. %d.%m.%Y)", key="sand_custom_fmt")
                            if custom_fmt: d_fmt = custom_fmt
                        else:
                            c_d2.text_input("Custom Format", disabled=True, placeholder="Select 'Custom' to edit", key="sand_custom_fmt_dis")

                        st.divider()
                        st.markdown("### Apply Configuration to:")

                        # Dynamic Key for Targets ensures reset when template changes
                        target_sheets = st.multiselect(
                            "Select Target Sheets",
                            options=src_options,
                            default=[sel_src],
                            key=f"sand_targets_{sel_src}"
                        )

                        # Optional Name (Dynamic Key)
                        custom_name = st.text_input(
                            "Custom Name (Optional - Single Import Only)",
                            value="",
                            help="Leave blank to use sheet name. Only applies if exactly one sheet is selected.",
                            key=f"sand_name_{sel_src}"
                        )

                        c_btn1, c_btn2 = st.columns([1, 1])
                        submitted_preview = c_btn1.form_submit_button("Update Preview")
                        submitted_import = c_btn2.form_submit_button("Import Selected Profiles", type="primary")

                    # --- PREVIEW ---
                    # Always show preview based on current form values (which update on submit)
                    st.caption(f"Preview: {sel_src} (Top 10 Rows after Skip)")
                    try:
                        # Apply Skip
                        if skip_v > 0:
                            df_show = df_prev.iloc[skip_v:].head(10)
                        else:
                            df_show = df_prev.head(10)
                        st.dataframe(df_show, use_container_width=True)
                    except Exception as e:
                        st.error(f"Preview Error: {e}")

                    # --- IMPORT LOGIC ---
                    if submitted_import:
                        if not target_sheets:
                            st.error("Please select at least one target sheet to import.")
                        else:
                            count = 0
                            for sheet_key in target_sheets:
                                try:
                                    # Data
                                    df_target = staging[sheet_key]

                                    # Name Resolution
                                    # If single target and custom name provided, use it.
                                    # Otherwise use sheet key.
                                    if len(target_sheets) == 1 and custom_name.strip():
                                        final_name = custom_name.strip()
                                    else:
                                        final_name = sheet_key

                                    # Extract Sheet Name from key for metadata
                                    final_sheet_meta = sheet_key.split('|')[1].strip() if '|' in sheet_key else None

                                    st.session_state['sandbox_loaded_data'][final_name] = df_target
                                    st.session_state['sandbox_column_map'][final_name] = {
                                        'Date': d_col, 'Oil': o_col,
                                        'Water': None if w_col == "None" else w_col,
                                        'Gas': None if g_col == "None" else g_col,
                                        'Liquid_Unit': l_unit, 'Gas_Unit': g_unit, 'Skip': skip_v,
                                        'Date_Format': d_fmt if d_fmt else None,
                                        'Number_Format': locale,
                                        'Sheet': final_sheet_meta
                                    }
                                    count += 1
                                except Exception as e:
                                    st.error(f"Failed to import {sheet_key}: {e}")

                            if count > 0:
                                st.success(f"Successfully imported {count} profile(s)!")
                                st.rerun()

    if not st.session_state['sandbox_loaded_data']:
        st.info("👈 Open Settings to upload and import data.")
        return

    tab_viz, tab_edit = st.tabs(["📈 Dashboard", "🛠️ Edit & Export"])

    # --- TAB 1: VISUALIZATION ---
    with tab_viz:
        # Groups
        with st.expander("📁 Group Management", expanded=False):
            c_g1, c_g2 = st.columns([1, 3])
            new_g = c_g1.text_input("New Group", key="sand_new_group")
            if c_g1.button("Create", key="sand_create_group") and new_g:
                st.session_state['sandbox_groups'][new_g] = []

            for g in st.session_state['sandbox_groups']:
                st.session_state['sandbox_groups'][g] = st.multiselect(
                    f"{g}",
                    list(st.session_state['sandbox_loaded_data'].keys()),
                    default=st.session_state['sandbox_groups'][g],
                    key=f"sand_group_multi_{g}"
                )

        # Plotting
        plot_data = []

        for g_name, wells in st.session_state['sandbox_groups'].items():
            if not wells: continue

            # Normalize all wells in group
            dfs = []
            for w in wells:
                try:
                    raw = st.session_state['sandbox_loaded_data'][w]
                    cfg = st.session_state['sandbox_column_map'][w]
                    norm = normalize_profile(raw, cfg) # Returns Base Units
                    if not norm.empty:
                        dfs.append(norm.set_index('Unified_Date'))
                    else:
                        st.warning(f"Profile '{w}' has no valid data after normalization.")
                except Exception as e:
                    st.error(f"Error normalizing profile '{w}': {str(e)}")

            if dfs:
                # Aggregate Group
                combined = pd.concat(dfs).groupby(level=0).sum()

                # Convert for Display
                disp_factor_l = 1.0 / LIQUID_FACTORS[display_unit_liq]
                disp_factor_g = 1.0 / GAS_FACTORS[display_unit_gas]

                combined['Display_Oil'] = combined['Unified_Oil'] * disp_factor_l
                combined['Display_Gas'] = combined['Unified_Gas'] * disp_factor_g

                combined = combined.reset_index()
                combined['Group'] = g_name
                plot_data.append(combined)

        if plot_data:
            full_df = pd.concat(plot_data)

            fig = px.line(full_df, x='Unified_Date', y='Display_Oil', color='Group',
                          title=f"Oil Production ({display_unit_liq})", labels={'Display_Oil': f'Oil Rate'})
            st.plotly_chart(fig, use_container_width=True)

            # Check if we should show gas
            if full_df['Display_Gas'].sum() > 1.0:
                 fig_g = px.line(full_df, x='Unified_Date', y='Display_Gas', color='Group',
                          title=f"Gas Production ({display_unit_gas})", labels={'Display_Gas': f'Gas Rate'})
                 st.plotly_chart(fig_g, use_container_width=True)

        # --- TAB 2: EDIT & EXPORT ---
        with tab_edit:
            col_L, col_R = st.columns([1, 2])

            with col_L:
                st.subheader("Profile Settings")
                sel_prof = st.selectbox("Select Profile", list(st.session_state['sandbox_loaded_data'].keys()), key="sand_sel_prof")

                if sel_prof:
                    curr_map = st.session_state['sandbox_column_map'][sel_prof]
                    df_raw = st.session_state['sandbox_loaded_data'][sel_prof]
                    cols = list(df_raw.columns)

                    # -- EDIT FORM --
                    with st.form("sand_edit_form"):
                        st.markdown("**1. Map Columns**")
                        curr_sheet = curr_map.get('Sheet', '')
                        new_sheet = st.text_input("Sheet Name (Optional)", value=str(curr_sheet) if curr_sheet else "", key=f"sand_edit_sheet_{sel_prof}")

                        new_d = st.selectbox("Date", ["(Index)"] + cols, index=0 if curr_map['Date'] == "(Index)" else (cols.index(curr_map['Date']) + 1 if curr_map['Date'] in cols else 0), key=f"sand_edit_d_{sel_prof}")
                        new_o = st.selectbox("Oil", cols, index=cols.index(curr_map['Oil']) if curr_map['Oil'] in cols else 0, key=f"sand_edit_o_{sel_prof}")
                        new_w = st.selectbox("Water", ["None"] + cols, index=(cols.index(curr_map['Water']) + 1) if curr_map['Water'] in cols else 0, key=f"sand_edit_w_{sel_prof}")
                        new_g = st.selectbox("Gas", ["None"] + cols, index=(cols.index(curr_map['Gas']) + 1) if curr_map['Gas'] in cols else 0, key=f"sand_edit_g_{sel_prof}")

                        st.markdown("**2. Input Units**")
                        new_lu = st.selectbox("Liquid", list(LIQUID_FACTORS.keys()), index=list(LIQUID_FACTORS.keys()).index(curr_map.get('Liquid_Unit', 'stb/d')), key=f"sand_edit_lu_{sel_prof}")
                        new_gu = st.selectbox("Gas", list(GAS_FACTORS.keys()), index=list(GAS_FACTORS.keys()).index(curr_map.get('Gas_Unit', 'mcf/d')), key=f"sand_edit_gu_{sel_prof}")

                        st.markdown("**3. Date Parsing**")
                        c_df1, c_df2 = st.columns(2)
                        curr_fmt = curr_map.get('Date_Format', '')
                        d_fmt_opts = ["", "%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y"]

                        # Determine index for selectbox
                        fmt_idx = 0
                        if curr_fmt in d_fmt_opts: fmt_idx = d_fmt_opts.index(curr_fmt)

                        new_d_fmt = c_df1.selectbox("Format", d_fmt_opts, index=fmt_idx, key=f"sand_edit_d_fmt_{sel_prof}")
                        if new_d_fmt == "":
                             custom_d_fmt = c_df2.text_input("Custom", value=curr_fmt if curr_fmt not in d_fmt_opts else "", key=f"sand_edit_custom_fmt_{sel_prof}")
                             if custom_d_fmt: new_d_fmt = custom_d_fmt

                        c_skip, c_loc, c_avail = st.columns([1, 1, 2])
                        skip_v = c_skip.number_input("Skip Rows", min_value=0, value=curr_map.get('Skip', 0), key=f"sand_edit_skip_{sel_prof}")
                        new_loc = c_loc.selectbox("Number Format", ["US", "EU"], index=0 if curr_map.get('Number_Format', 'US') == 'US' else 1, key=f"sand_edit_loc_{sel_prof}")
                        new_avail = c_avail.text_input("Availability (%) or Schedule", value=str(curr_map.get('Availability', '100%')), key=f"sand_edit_avail_{sel_prof}")

                        if st.form_submit_button("💾 Update Configuration"):
                            # Preserve existing keys (like Source_File)
                            updated_map = st.session_state['sandbox_column_map'][sel_prof].copy()
                            updated_map.update({
                                'Date': new_d, 'Oil': new_o,
                                'Water': None if new_w == "None" else new_w,
                                'Gas': None if new_g == "None" else new_g,
                                'Liquid_Unit': new_lu, 'Gas_Unit': new_gu, 'Skip': skip_v,
                                'Date_Format': new_d_fmt if new_d_fmt else None,
                                'Number_Format': new_loc,
                                'Sheet': new_sheet if new_sheet else None,
                                'Availability': new_avail # Store availability string
                            })
                            st.session_state['sandbox_column_map'][sel_prof] = updated_map
                            st.success("Updated!")
                            st.rerun()

                    st.divider()

                    # -- EXPORT SECTION --
                    st.markdown("#### 📥 Download")
                    e_freq = st.selectbox("Frequency", ["Monthly", "Daily", "Yearly"], key="sand_export_freq")
                    e_unit = st.radio("Export Units", ["Imperial (stb/d)", "Metric (Sm3/d)"], key="sand_export_unit")

                    # Generate Preview/Buffer
                    norm_df = normalize_profile(df_raw, st.session_state['sandbox_column_map'][sel_prof])
                    if not norm_df.empty:
                        xl_data = get_export_buffer(norm_df, e_freq, e_unit)
                        st.download_button(
                            label=f"💾 Download Excel ({e_freq})",
                            data=xl_data,
                            file_name=f"{sel_prof}_{e_freq}.xlsx",
                            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                        )

                    # -- COPY TO INSPECTOR SECTION --
                    st.divider()
                    st.markdown("#### 📋 Copy to Inspector")
                    st.caption("Promote this profile to the main Data Inspector (Simulation).")

                    c_copy1, c_copy2 = st.columns([2, 1])
                    copy_name = c_copy1.text_input("New Name (for Inspector)", value=sel_prof, key="sand_copy_name")

                    if c_copy2.button("Promote to Inspector", key="sand_promote_btn"):
                        if copy_name:
                            # 1. Copy Dataframe
                            st.session_state['inspector_loaded_data'][copy_name] = df_raw.copy()
                            # 2. Copy Config
                            st.session_state['inspector_column_map'][copy_name] = st.session_state['sandbox_column_map'][sel_prof].copy()
                            st.success(f"Successfully copied '{sel_prof}' to Inspector as '{copy_name}'!")
                        else:
                            st.error("Please provide a name for the profile.")

                    st.divider()
                    if st.button("🗑️ Delete Profile", type="primary", key="sand_delete_prof"):
                        del st.session_state['sandbox_loaded_data'][sel_prof]
                        del st.session_state['sandbox_column_map'][sel_prof]
                        st.rerun()

            with col_R:
                if sel_prof:
                    st.subheader(f"Preview: {sel_prof}")

                    # --- RAW DATA PLOTTER ---
                    st.caption("Raw Data Plot")
                    try:
                        # Extract raw columns based on mapping
                        raw_plot_cols = []
                        if curr_map.get('Oil') and curr_map['Oil'] in df_raw.columns: raw_plot_cols.append(curr_map['Oil'])
                        if curr_map.get('Water') and curr_map['Water'] in df_raw.columns: raw_plot_cols.append(curr_map['Water'])
                        if curr_map.get('Gas') and curr_map['Gas'] in df_raw.columns: raw_plot_cols.append(curr_map['Gas'])

                        if raw_plot_cols:
                            # Use Date column for X-axis
                            x_col = curr_map.get('Date')
                            if x_col == "(Index)":
                                x_axis = df_raw.index
                            elif x_col in df_raw.columns:
                                x_axis = df_raw[x_col]
                            else:
                                x_axis = df_raw.index

                            # Use make_subplots for Dual Axis (Gas separate)
                            fig_raw = make_subplots(specs=[[{"secondary_y": True}]])

                            # Identify Gas Column
                            gas_col = curr_map.get('Gas')

                            for c in raw_plot_cols:
                                is_gas = (c == gas_col)
                                # Plot Gas on Secondary, everything else on Primary
                                fig_raw.add_trace(
                                    go.Scatter(x=x_axis, y=df_raw[c], name=c),
                                    secondary_y=is_gas
                                )

                            fig_raw.update_yaxes(title_text="Liquid Rate", secondary_y=False)
                            fig_raw.update_yaxes(title_text="Gas Rate", secondary_y=True)
                            fig_raw.update_layout(title=f"Raw Data: {sel_prof}")

                            st.plotly_chart(fig_raw, use_container_width=True)
                        else:
                            st.info("No columns mapped for plotting.")
                    except Exception as e:
                        st.error(f"Error plotting raw data: {e}")

                    # Show Standardized Data (Base Units)
                    norm_preview = normalize_profile(df_raw, curr_map)

                    if not norm_preview.empty:
                        # 1. Parse Availability
                        avail_str = curr_map.get('Availability', '100%')
                        start_date = norm_preview['Unified_Date'].min()
                        steps = len(norm_preview)
                        dates_series = norm_preview['Unified_Date']

                        avail_arr = units.parse_availability(avail_str, steps, start_date, dates=dates_series)
                        norm_preview['Availability'] = avail_arr

                        # 2. Calculate Calendar Rates
                        norm_preview['Oil_Cal'] = norm_preview['Unified_Oil'] * avail_arr
                        norm_preview['Gas_Cal'] = norm_preview['Unified_Gas'] * avail_arr
                        norm_preview['Water_Cal'] = norm_preview['Unified_Water'] * avail_arr

                        # 3. Visualization
                        st.subheader("Standardized Profile Inspection")

                        fig = make_subplots(specs=[[{"secondary_y": True}]])

                        # Stream Day (Dashed)
                        fig.add_trace(go.Scatter(x=norm_preview['Unified_Date'], y=norm_preview['Unified_Oil'],
                                                 name='Oil (Stream Day)', line=dict(dash='dot', color='blue')), secondary_y=False)

                        # Calendar Day (Solid)
                        fig.add_trace(go.Scatter(x=norm_preview['Unified_Date'], y=norm_preview['Oil_Cal'],
                                                 name='Oil (Calendar)', line=dict(color='blue')), secondary_y=False)

                        # Gas if present
                        if norm_preview['Unified_Gas'].sum() > 0:
                             fig.add_trace(go.Scatter(x=norm_preview['Unified_Date'], y=norm_preview['Unified_Gas'],
                                                      name='Gas (Stream Day)', line=dict(dash='dot', color='red')), secondary_y=False)
                             fig.add_trace(go.Scatter(x=norm_preview['Unified_Date'], y=norm_preview['Gas_Cal'],
                                                      name='Gas (Calendar)', line=dict(color='red')), secondary_y=False)

                        # Water if present
                        if norm_preview['Unified_Water'].sum() > 0:
                             fig.add_trace(go.Scatter(x=norm_preview['Unified_Date'], y=norm_preview['Unified_Water'],
                                                      name='Water (Stream Day)', line=dict(dash='dot', color='cyan')), secondary_y=False)
                             fig.add_trace(go.Scatter(x=norm_preview['Unified_Date'], y=norm_preview['Water_Cal'],
                                                      name='Water (Calendar)', line=dict(color='cyan')), secondary_y=False)

                        # Availability (Secondary Axis)
                        fig.add_trace(go.Scatter(x=norm_preview['Unified_Date'], y=norm_preview['Availability'] * 100,
                                                 name='Availability (%)', line=dict(color='green', width=1), opacity=0.5), secondary_y=True)

                        fig.update_yaxes(title_text="Rate", secondary_y=False)
                        fig.update_yaxes(title_text="Availability (%)", secondary_y=True, range=[0, 105])

                        st.plotly_chart(fig, use_container_width=True)

                        st.caption("Standardized Data (Base Units: Oil/Water=stb/d, Gas=mcf/d)")
                        st.dataframe(norm_preview.head(50), use_container_width=True)

                        # --- DATA QUALITY SECTION ---
                        st.divider()
                        st.subheader("🏥 Data Health Check")

                        report = logic_qa.check_profile_quality(norm_preview)

                        if report['status'] == 'OK':
                            st.success("✅ Profile is healthy! No critical issues found.")
                        else:
                            st.warning("⚠️ Data Quality Issues Found")

                            with st.expander("View Details", expanded=True):
                                for issue in report['issues']:
                                    st.write(f"- **{issue}**")
                                    # Format details nicely
                                    det = report['details'].get(issue.lower().replace(' ', '_'), '')
                                    if isinstance(det, list):
                                        st.caption(", ".join(det))
                                    elif det:
                                        st.caption(str(det))

                            st.markdown("#### Suggested Fixes")
                            plan = logic_qa.get_sanitization_plan(report)
                            for p in plan:
                                st.write(f"• {p}")

                            if st.button("🔧 Apply Fixes (Sanitize)", key=f"btn_sanitize_{sel_prof}"):
                                try:
                                    # Apply Sanitization
                                    clean_df = logic_qa.sanitize_profile(norm_preview)

                                    # Update Session State (Overwrite with clean data)
                                    st.session_state['sandbox_loaded_data'][sel_prof] = clean_df

                                    # Update Map to point to new standardized columns
                                    new_map = st.session_state['sandbox_column_map'][sel_prof].copy()
                                    new_map.update({
                                        'Date': 'Unified_Date',
                                        'Oil': 'Unified_Oil',
                                        'Water': 'Unified_Water',
                                        'Gas': 'Unified_Gas',
                                        'Liquid_Unit': 'stb/d',
                                        'Gas_Unit': 'mcf/d',
                                        'Date_Format': None,
                                        'Number_Format': 'US',
                                        'Skip': 0
                                    })

                                    st.session_state['sandbox_column_map'][sel_prof] = new_map

                                    st.success("✅ Fixes applied! Profile updated to Standardized Format.")
                                    st.rerun()
                                except Exception as e:
                                    st.error(f"Error applying fixes: {e}")

                    st.caption("Raw Data (First 20 rows)")
                    # Reorder columns to show mapped columns first
                    mapped_cols_raw = []
                    for k in ['Date', 'Oil', 'Water', 'Gas']:
                        val = curr_map.get(k)
                        if val and val != "(Index)" and val != "None" and val in df_raw.columns and val not in mapped_cols_raw:
                            mapped_cols_raw.append(val)

                    other_cols = [c for c in df_raw.columns if c not in mapped_cols_raw]
                    df_preview = df_raw[mapped_cols_raw + other_cols]

                    # Highlight 'Skip' rows
                    skip_n = curr_map.get('Skip', 0)

                    def highlight_skip(row):
                         # If row index is integer and < skip_n, highlight
                         # Check if index is supported
                         try:
                             # Ensure we are checking against the original dataframe index
                             idx = row.name
                             if isinstance(idx, (int, np.integer)) and idx < skip_n:
                                 return ['background-color: #ffcccc'] * len(row)
                         except:
                             return [''] * len(row)
                         return [''] * len(row)

                    # Show slightly more rows to verify skip behavior
                    head_n = max(20, skip_n + 5)
                    st.dataframe(df_preview.head(head_n).style.apply(highlight_skip, axis=1), use_container_width=True)
