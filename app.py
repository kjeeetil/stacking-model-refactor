import streamlit as st # type: ignore
import pandas as pd # type: ignore
import os
import time
import warnings

import logic_sim # type: ignore
import logic_io # type: ignore
import view_topology # type: ignore
import view_simulation # type: ignore
import view_scenarios # type: ignore
import view_inspector # type: ignore
import view_sandbox # type: ignore

warnings.simplefilter(action='ignore', category=FutureWarning)

@st.cache_data(ttl=300, show_spinner=False) 
def get_simulation_data(schedule_df, inspector_data, inspector_map, _force_refresh_id):
    # Wrapper to cache the conversion
    return logic_io.get_data_from_inspector(schedule_df, inspector_data, inspector_map)

@st.cache_data(ttl=300, show_spinner=False)
def load_config_data(uploaded_file):
    # Wrapper to cache file loading
    return logic_io.load_config_file(uploaded_file)

# --- APP SETUP ---
st.set_page_config(layout="wide", page_title="Development Planner")

if 'cfg_wells' not in st.session_state: st.session_state['is_initialized'] = False
if 'data_refresh_id' not in st.session_state: st.session_state['data_refresh_id'] = 0
if 'col_overrides' not in st.session_state: st.session_state['col_overrides'] = {} 
if 'cfg_facs' not in st.session_state: st.session_state['cfg_facs'] = 0.0
if 'cfg_facs_profile' not in st.session_state: st.session_state['cfg_facs_profile'] = pd.DataFrame(columns=['Item', 'Month', 'Capex'])
if 'cfg_econ' not in st.session_state: 
    # Default Availability = 1.0
    st.session_state['cfg_econ'] = {'oil_price': 70, 'discount': 0.1, 'fixed': 0, 'var_oil': 0, 'var_wat': 0, 'cutoff_years': 20, 'availability': 1.0}

# Initialize Inspector State (so it's available for Schedule)
if 'inspector_loaded_data' not in st.session_state: st.session_state['inspector_loaded_data'] = {}
if 'inspector_column_map' not in st.session_state: st.session_state['inspector_column_map'] = {}

# Initialize Sandbox State
if 'sandbox_loaded_data' not in st.session_state: st.session_state['sandbox_loaded_data'] = {}
if 'sandbox_column_map' not in st.session_state: st.session_state['sandbox_column_map'] = {}
if 'sandbox_groups' not in st.session_state: st.session_state['sandbox_groups'] = {'Group 1': []}

if not st.session_state['is_initialized']:
    st.title("Development Planner")
    c1, c2 = st.columns(2)
    
    uploaded_file = c1.file_uploader("Upload sim_config.xlsx", type=['xlsx'])
    if uploaded_file:
        data, err = load_config_data(uploaded_file)
        if data:
            st.session_state.update(data)
            st.session_state['is_initialized'] = True
            st.session_state.setdefault('node_edit_idx', -1)
            st.session_state.setdefault('scenarios_df', pd.DataFrame(columns=['Name', 'Definition', 'Status', 'NPV ($MM)', 'Rec %']))
            st.session_state.setdefault('draft_df', pd.DataFrame(columns=['Category', 'Entity', 'Attribute', 'Value']))
            st.session_state.setdefault('scenario_results', {})
            
            if 'Capex ($MM)' in st.session_state['cfg_wells'].columns:
                st.session_state['cfg_wells'].rename(columns={'Capex ($MM)': 'Capex'}, inplace=True)
            
            # Display fallback warning
            if 'warnings' in data:
                for w in data['warnings']: st.warning(w)

            # Display any issues with external files
            if st.session_state.get('load_errors'):
                for e in st.session_state['load_errors']:
                    st.error(f"⚠️ {e}")
                if st.button("Proceed to Dashboard"):
                    st.rerun()
            else:
                st.rerun()
        else:
            st.error(f"⚠️ Load Error: {err}")

    if c2.button("⬇️ Config Template"):
        st.download_button("Download", logic_io.get_template_config(), "template.xlsx")
    st.stop()

st.session_state['cfg_wells']['Well'] = st.session_state['cfg_wells']['Well'].astype(str)
active_schedule = st.session_state['cfg_wells'][st.session_state['cfg_wells']['Active'] == True].set_index('Well')

# Determine available profiles from Inspector
available_profiles = sorted(list(st.session_state['inspector_loaded_data'].keys()))

# DATA LOADING (From Inspector)
well_data, inspection_report = get_simulation_data(
    active_schedule, 
    st.session_state['inspector_loaded_data'], 
    st.session_state['inspector_column_map'], 
    st.session_state['data_refresh_id']
)

for n in st.session_state['network']: n['wells'] = [str(w).strip() for w in n['wells']]
conn = set(); 
for n in st.session_state['network']: conn.update(n['wells'])
orphans = [str(w).strip() for w in active_schedule.index if str(w).strip() not in conn]
if orphans:
    st.warning(f"⚠️ The following wells are present in the schedule but not in the network, and have been excluded from the simulation: {', '.join(orphans)}")
    active_schedule = active_schedule[~active_schedule.index.astype(str).str.strip().isin(orphans)]
    well_data = {k: v for k, v in well_data.items() if str(k).strip() not in orphans}

with st.sidebar:
    st.title("Settings")
    if st.button("🔄 Reload Files"):
        st.session_state['data_refresh_id'] += 1; st.cache_data.clear(); st.rerun()
    


    with st.expander("📁 Files & Config"):
        st.download_button("Save Config", logic_io.generate_config_file(st.session_state), "sim_config.xlsx")
        re_up = st.file_uploader("Load Config", type=['xlsx'], key="rup")
        if re_up and st.button("Apply"):
            d, err = load_config_data(re_up)
            if d: 
                st.session_state.update(d)
                if 'Capex ($MM)' in st.session_state['cfg_wells'].columns:
                    st.session_state['cfg_wells'].rename(columns={'Capex ($MM)': 'Capex'}, inplace=True)
                
                # Display fallback warning
                if 'warnings' in d:
                    for w in d['warnings']: st.warning(w)

                # Report any external file issues
                if d.get('load_errors'):
                    for e in d['load_errors']:
                        st.error(e)
                
                st.session_state['data_refresh_id']+=1; st.rerun()
            else: st.error(err)

    if inspection_report:
        err_count = sum(1 for v in inspection_report.values() if v['status'] != 'OK')
        if err_count > 0:
            st.warning(f"⚠️ {err_count} issues with Well Profiles. Check 'Data Inspector'.")
            with st.expander("Details", expanded=False):
                st.write(inspection_report)

    # --- UPDATED SCHEDULE BLOCK ---
    with st.expander("📅 Schedule", expanded=True):
        col_cfg = {
            "Active": st.column_config.CheckboxColumn("On", width="small"), 
            "Start_Month": st.column_config.NumberColumn("Start", width="small"), 
            "Capex": st.column_config.NumberColumn("Capex ($MM)", format="$%.1f"), 
            "Capex": st.column_config.NumberColumn("Capex ($MM)", format="$%.1f"), 
            "Well": st.column_config.TextColumn("Well", required=True)
        }
        
        # Ensure 'Profile' column exists in dataframe (migration from File)
        if 'Profile' not in st.session_state['cfg_wells'].columns:
             if 'File' in st.session_state['cfg_wells'].columns:
                 st.session_state['cfg_wells'].rename(columns={'File': 'Profile'}, inplace=True)
             else:
                 st.session_state['cfg_wells']['Profile'] = ""

        if available_profiles: 
            col_cfg["Profile"] = st.column_config.SelectboxColumn("Profile", options=available_profiles, required=True)
        else: 
            col_cfg["Profile"] = st.column_config.TextColumn("Profile", required=True)
        
        # Wrapped in form to prevent constant re-runs/fighting
        with st.form("schedule_form"):
            edited_schedule = st.data_editor(
                st.session_state['cfg_wells'], 
                num_rows="dynamic", 
                column_config=col_cfg, 
                hide_index=True, 
                use_container_width=True,
                key="well_schedule_editor"
            )
            
            if st.form_submit_button("Update Schedule"):
                st.session_state['cfg_wells'] = edited_schedule
                st.session_state['data_refresh_id'] += 1
                st.rerun()

    with st.expander("💰 Economics", expanded=False):
        if st.session_state['cfg_facs_profile'].empty and st.session_state.get('cfg_facs', 0) > 0.001:
            st.session_state['cfg_facs_profile'] = pd.DataFrame([
                {'Item': 'Legacy Facilities', 'Month': -24, 'Capex': st.session_state['cfg_facs']}
            ])
            st.session_state['cfg_facs'] = 0.0 
        
        st.caption("Facilities Capex Breakdown")
        edited_prof = st.data_editor(
            st.session_state['cfg_facs_profile'],
            column_config={
                "Item": st.column_config.TextColumn("Item", width="medium", required=True),
                "Month": st.column_config.NumberColumn("Month (Rel. to 1st Oil)", format="%d", required=True),
                "Capex": st.column_config.NumberColumn("Capex ($MM)", format="$%.1f", required=True)
            },
            num_rows="dynamic",
            use_container_width=True,
            key="facs_editor"
        )
        st.session_state['cfg_facs_profile'] = edited_prof
        total_fac = edited_prof['Capex'].sum() if not edited_prof.empty else 0.0
        st.caption(f"**Total Fac. Capex:** ${total_fac:,.1f} MM")
        
        st.markdown("---")
        with st.form("ec"):
            c1, c2 = st.columns(2)
            op = c1.number_input("Oil Price ($/bbl)", value=st.session_state['cfg_econ']['oil_price'])
            
            current_dr = st.session_state['cfg_econ']['discount'] * 100.0
            dr_pct = c2.number_input("Discount Rate (%)", value=current_dr)
            
            c3, c4 = st.columns(2)
            fixed = c3.number_input("Fixed OPEX ($MM/yr)", value=st.session_state['cfg_econ']['fixed'])
            cutoff = c4.number_input("Duration (Years)", value=st.session_state['cfg_econ'].get('cutoff_years', 20.0))
            
            c_av, c_xx = st.columns(2)
            # Use text_input to support schedules (e.g. "95" or "2025-01-01; 90")
            # Fallback to st.session_state['cfg_econ']['availability'] if raw not present
            avail_val = st.session_state['cfg_econ'].get('availability_raw', st.session_state['cfg_econ'].get('availability', 1.0) * 100.0)
            avail_str = c_av.text_input("Availability (%) or Schedule", value=str(avail_val))
            
            st.caption("Variable OPEX ($/bbl)")
            c5, c6 = st.columns(2)
            vo = c5.number_input("Oil", value=st.session_state['cfg_econ']['var_oil'])
            vw = c6.number_input("Water", value=st.session_state['cfg_econ']['var_wat'])
            
            if st.form_submit_button("Update Params"): 
                st.session_state['cfg_econ']['oil_price'] = op
                st.session_state['cfg_econ']['discount'] = dr_pct / 100.0
                st.session_state['cfg_econ']['fixed'] = fixed
                st.session_state['cfg_econ']['cutoff_years'] = cutoff
                st.session_state['cfg_econ']['var_oil'] = vo
                st.session_state['cfg_econ']['var_wat'] = vw
                # Store as availability_raw so we can re-parse it
                st.session_state['cfg_econ']['availability_raw'] = avail_str
                # Keep a numeric fallback for legacy/economics if simple
                try: 
                    st.session_state['cfg_econ']['availability'] = float(avail_str.replace('%','')) / 100.0
                except: 
                    st.session_state['cfg_econ']['availability'] = 1.0
                st.rerun()

# --- TABS ---
# --- TABS ---
tab_net, tab_sim, tab_sens, tab_insp, tab_sand = st.tabs(["🌐 Topology", "▶️ Simulation", "🛠️ Scenarios", "🔬 Data Inspector", "🧪 Profile Sandbox"])

with tab_net:
    view_topology.render(well_data, active_schedule)

with tab_sim:
    if not well_data:
        st.warning("No well data loaded. Please check Schedule Profiles and Data Inspector.")
    else:
        # Initialize results container
        if 'sim_results' not in st.session_state:
            st.session_state['sim_results'] = None

        # Run Button
        if st.button("▶️ Run Simulation"):
            with st.spinner("Running simulation..."):
                # 1. Determine Project Start Date (min of all well starts)
                start_date = None
                if well_data:
                    all_dates = []
                    for wd in well_data.values():
                        if 'Unified_Date' in wd.columns: all_dates.append(wd['Unified_Date'].min())
                    if all_dates: start_date = min(all_dates)
                
                # 2. Parse Availability into Array
                raw_avail = st.session_state['cfg_econ'].get('availability_raw', st.session_state['cfg_econ'].get('availability', 1.0))
                total_steps = int(st.session_state['cfg_econ'].get('cutoff_years', 20) * 12) + 1
                
                # Import here to avoid circularity if needed, or rely on logic_io
                parsed_avail = logic_io.parse_availability(raw_avail, total_steps, start_date)
                
                # 3. RUN
                res_df, def_df, snap = logic_sim.run_simulation_network(
                    well_data, 
                    active_schedule,
                    st.session_state['network'],
                    duration_years=st.session_state['cfg_econ'].get('cutoff_years', 20),
                    availability=parsed_avail
                )
                st.session_state['sim_results'] = (res_df, def_df, snap)
        
        # Render if results exist
        if st.session_state['sim_results']:
            res_df, def_df, snap = st.session_state['sim_results']
            view_simulation.render(res_df, def_df, snap, st.session_state['network'], well_data)

with tab_sens:
    view_scenarios.render(well_data, active_schedule)

with tab_insp:
    view_inspector.render()

with tab_sand:
    view_sandbox.render()
