import streamlit as st
import pandas as pd
import os
import time
import warnings

import logic_sim
import logic_io
import view_topology
import view_simulation
import view_scenarios

warnings.simplefilter(action='ignore', category=FutureWarning)

@st.cache_data(ttl=300, show_spinner=False) 
def load_and_inspect_data(file_map, overrides, _force_refresh_id):
    data, report = logic_io.load_well_data(file_map, overrides)
    return data, report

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

if not st.session_state['is_initialized']:
    st.title("Development Planner")
    c1, c2 = st.columns(2)
    
    uploaded_file = c1.file_uploader("Upload sim_config.xlsx", type=['xlsx'])
    if uploaded_file:
        data, err = logic_io.load_config_file(uploaded_file)
        if data:
            st.session_state.update(data)
            st.session_state['is_initialized'] = True
            st.session_state.setdefault('node_edit_idx', -1)
            st.session_state.setdefault('scenarios_df', pd.DataFrame(columns=['Name', 'Definition', 'Status', 'NPV ($MM)', 'Rec %']))
            st.session_state.setdefault('draft_df', pd.DataFrame(columns=['Category', 'Entity', 'Attribute', 'Value']))
            st.session_state.setdefault('scenario_results', {})
            
            if 'Capex ($MM)' in st.session_state['cfg_wells'].columns:
                st.session_state['cfg_wells'].rename(columns={'Capex ($MM)': 'Capex'}, inplace=True)
            st.rerun()
        else:
            st.error(f"⚠️ Load Error: {err}")

    if c2.button("⬇️ Config Template"):
        st.download_button("Download", logic_io.get_template_config(), "template.xlsx")
    st.stop()

st.session_state['cfg_wells']['Well'] = st.session_state['cfg_wells']['Well'].astype(str)
active_schedule = st.session_state['cfg_wells'][st.session_state['cfg_wells']['Active'] == True].set_index('Well')

try: available_files = sorted([f for f in os.listdir('.') if f.endswith('.xlsx')])
except: available_files = []

if available_files:
    file_map_lower = {f.lower(): f for f in available_files}
    def heal_case(val):
        s = str(val); return file_map_lower.get(s.lower(), s)
    st.session_state['cfg_wells']['File'] = st.session_state['cfg_wells']['File'].apply(heal_case)

file_map_temp = dict(zip(st.session_state['cfg_wells']['Well'], st.session_state['cfg_wells']['File']))
well_data, inspection_report = load_and_inspect_data(file_map_temp, st.session_state['col_overrides'], st.session_state['data_refresh_id'])

for n in st.session_state['network']: n['wells'] = [str(w).strip() for w in n['wells']]
conn = set(); 
for n in st.session_state['network']: conn.update(n['wells'])
orphans = [str(w).strip() for w in active_schedule.index if str(w).strip() not in conn]
if orphans:
    root = next((n for n in st.session_state['network'] if n['id'] == 'FPSO'), st.session_state['network'][0])
    if root:
        root['wells'].extend(orphans)
        st.session_state['data_refresh_id'] += 1
        st.cache_data.clear()
        st.rerun()

with st.sidebar:
    st.title("Settings")
    if st.button("🔄 Reload Files"):
        st.session_state['data_refresh_id'] += 1; st.cache_data.clear(); st.rerun()
    
    with st.expander("🔍 Data Inspector", expanded=False):
        for w_name in sorted(inspection_report.keys()):
            info = inspection_report[w_name]
            icon = "📝" if info['status'] == 'OK' else "⚠️"
            with st.popover(f"{icon} {w_name}"):
                st.write(f"File: `{info.get('file','?')}`")
                cols = ["(None)"] + info.get('columns_found', [])
                cur = info.get('mappings', {})
                if w_name not in st.session_state['col_overrides']: st.session_state['col_overrides'][w_name] = {}
                def get_idx(k):
                    v = st.session_state['col_overrides'][w_name].get(k, cur.get(k))
                    if v and str(v).startswith("User: "): v = v.replace("User: ", "")
                    return cols.index(v) if v in cols else 0
                n_o = st.selectbox("Oil", cols, index=get_idx('Oil_Rate'), key=f"o_{w_name}")
                n_w = st.selectbox("Water", cols, index=get_idx('Water_Rate'), key=f"w_{w_name}")
                n_g = st.selectbox("Gas", cols, index=get_idx('Gas_Rate'), key=f"g_{w_name}")
                if st.button(f"Apply {w_name}"):
                    st.session_state['col_overrides'][w_name]['Oil_Rate'] = n_o if n_o != "(None)" else None
                    st.session_state['col_overrides'][w_name]['Water_Rate'] = n_w if n_w != "(None)" else None
                    st.session_state['col_overrides'][w_name]['Gas_Rate'] = n_g if n_g != "(None)" else None
                    st.session_state['data_refresh_id']+=1; st.cache_data.clear(); st.rerun()

    with st.expander("📁 Files & Config"):
        st.download_button("Save Config", logic_io.generate_config_file(st.session_state), "sim_config.xlsx")
        re_up = st.file_uploader("Load Config", type=['xlsx'], key="rup")
        if re_up and st.button("Apply"):
            d, err = logic_io.load_config_file(re_up)
            if d: 
                st.session_state.update(d)
                if 'Capex ($MM)' in st.session_state['cfg_wells'].columns:
                    st.session_state['cfg_wells'].rename(columns={'Capex ($MM)': 'Capex'}, inplace=True)
                st.session_state['data_refresh_id']+=1; st.rerun()
            else: st.error(err)

    # --- UPDATED SCHEDULE BLOCK ---
    with st.expander("📅 Schedule", expanded=True):
        col_cfg = {
            "Active": st.column_config.CheckboxColumn("On", width="small"), 
            "Start_Month": st.column_config.NumberColumn("Start", width="small"), 
            "Capex": st.column_config.NumberColumn("Capex ($MM)", format="$%.1f"), 
            "Well": st.column_config.TextColumn("Well", required=True)
        }
        if available_files: col_cfg["File"] = st.column_config.SelectboxColumn("File", options=available_files, required=True)
        else: col_cfg["File"] = st.column_config.TextColumn("File", required=True)
        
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
            current_avail = st.session_state['cfg_econ'].get('availability', 1.0) * 100.0
            avail_pct = c_av.number_input("Availability (%)", value=current_avail, min_value=0.0, max_value=100.0)
            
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
                st.session_state['cfg_econ']['availability'] = avail_pct / 100.0
                st.rerun()

# --- TABS ---
tab_net, tab_sim, tab_sens = st.tabs(["🌐 Topology", "▶️ Simulation", "🛠️ Scenarios"])

with tab_net:
    view_topology.render(well_data, active_schedule)

with tab_sim:
    if not well_data:
        st.warning("No well data loaded. Please check file mappings and reload.")
    else:
        # Initialize results container
        if 'sim_results' not in st.session_state:
            st.session_state['sim_results'] = None

        # Run Button
        if st.button("▶️ Run Simulation"):
            with st.spinner("Running simulation..."):
                res_df, def_df, snap = logic_sim.run_simulation_network(
                    well_data, 
                    active_schedule,
                    st.session_state['network'],
                    duration_years=st.session_state['cfg_econ'].get('cutoff_years', 20),
                    availability=st.session_state['cfg_econ'].get('availability', 1.0)
                )
                st.session_state['sim_results'] = (res_df, def_df, snap)
        
        # Render if results exist
        if st.session_state['sim_results']:
            res_df, def_df, snap = st.session_state['sim_results']
            view_simulation.render(res_df, def_df, snap, st.session_state['network'])

with tab_sens:
    view_scenarios.render(well_data, active_schedule)
