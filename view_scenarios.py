import streamlit as st # type: ignore
import pandas as pd # type: ignore
import numpy as np # type: ignore
from logic_units import parse_availability # type: ignore
import copy
import time
import plotly.express as px # type: ignore
import plotly.graph_objects as go # type: ignore
import logic_sim # type: ignore
import logic_econ # type: ignore
import logic_io # type: ignore
from typing import List

def render(well_data, active_schedule):
    col_scen, col_run = st.columns([1, 1])
    
    # --- LEFT COLUMN: BUILDER ---
    with col_scen:
        st.subheader("🛠️ Create Scenario")
        c1, c2 = st.columns(2)
        category = c1.selectbox("Category", ["Global Economics", "Network Nodes", "Well Parameters"])
        
        attr_name = ""
        
        if category == "Global Economics": 
            param = c2.selectbox("Param", ["Oil Price", "Discount Rate", "Fixed OPEX", "Var. Oil OPEX", "Availability", "Facilities Scaler"])
            val = st.number_input(f"Value", value=0.0)
            
        elif category == "Network Nodes":
            net_names = [n['name'] for n in st.session_state.get('network', [])]
            if not net_names: net_names = ["(No Nodes)"]
            
            param = c2.selectbox("Node", net_names)
            # Added Gas Limit here
            attr_name = st.selectbox("Attribute", ["Oil Limit", "Liquid Limit", "Water Limit", "Gas Limit", "Sink Capacity"])
            val = st.number_input("Limit Value", value=100000.0)
        else:
            param = c2.selectbox("Well", active_schedule.index)
            attr_name = st.selectbox("Attribute", ["Start_Month", "Capex"])
            val = st.number_input("Value", value=0.0)

        if st.button("➕ Add to Draft"):
            new_row = {'Category': category, 'Entity': param, 'Attribute': attr_name, 'Value': val}
            st.session_state['draft_df'] = pd.concat([st.session_state['draft_df'], pd.DataFrame([new_row])], ignore_index=True)

        st.dataframe(st.session_state['draft_df'], hide_index=True, use_container_width=True)
        
        col_nm, col_sv = st.columns([2, 1])
        s_name = col_nm.text_input("Scenario Name")
        if col_sv.button("Save Scenario") and s_name:
            rules = []
            for r in st.session_state['draft_df'].to_dict('records'):
                if r['Category'] == 'Global Economics': rules.append(f"{r['Entity']}: {r['Value']}") # type: ignore
                else: rules.append(f"{r['Entity']} {r['Attribute']}: {r['Value']}") # type: ignore
            def_str = " | ".join(rules)
            
            new_row = pd.DataFrame([{'Name': s_name, 'Definition': def_str, 'Status': 'Pending', 'NPV ($MM)': None, 'Rec %': None}])
            st.session_state['scenarios_df'] = pd.concat([st.session_state['scenarios_df'], new_row], ignore_index=True)
            
            st.session_state['draft_df'] = pd.DataFrame(columns=['Category', 'Entity', 'Attribute', 'Value'])
            st.rerun()

    # --- RIGHT COLUMN: QUEUE & RUN ---
    with col_run:
        st.subheader("📋 Scenario Queue")
        
        if st.session_state['scenarios_df'].empty:
             st.session_state['scenarios_df'] = pd.DataFrame(columns=['Name', 'Definition', 'Status', 'NPV ($MM)', 'Rec %'])
        
        with st.form("scen_queue_form"):
            edited_df = st.data_editor(
                st.session_state['scenarios_df'],
                num_rows="dynamic",
                key="scen_editor_form",
                use_container_width=True,
                disabled=["Status", "NPV ($MM)", "Rec %"]
            )
            update_clicked = st.form_submit_button("Update Table")

        if update_clicked:
            clean_df = edited_df.copy()
            for idx in clean_df.index:
                raw_def = str(clean_df.at[idx, 'Definition'])
                semi_clean = raw_def.replace('\n', ' ').replace('\r', ' ').replace('\t', ' ')
                parts = semi_clean.split('|')
                clean_parts = [" ".join(p.split()) for p in parts if p.strip()]
                final_clean_def = " | ".join(clean_parts)
                clean_df.at[idx, 'Definition'] = final_clean_def
                
                is_new = idx not in st.session_state['scenarios_df'].index
                if is_new or st.session_state['scenarios_df'].at[idx, 'Definition'] != final_clean_def:
                    clean_df.at[idx, 'Status'] = 'Pending'
                    clean_df.at[idx, 'NPV ($MM)'] = None
                    clean_df.at[idx, 'Rec %'] = None
            
            st.session_state['scenarios_df'] = clean_df
            st.rerun()

        st.markdown("---")
        if st.button("▶️ Run Pending Scenarios", type="primary"):
            pending_indices = st.session_state['scenarios_df'][st.session_state['scenarios_df']['Status'] == 'Pending'].index
            
            if len(pending_indices) > 0:
                progress_bar = st.progress(0, text="Initializing...")
                total_scenarios = len(pending_indices)
                total_eur = logic_sim.calculate_potential_eur(well_data, active_schedule)
                
                base_econ = st.session_state['cfg_econ'].copy()
                base_net = copy.deepcopy(st.session_state['network'])
                base_fac_scalar = st.session_state.get('cfg_facs', 0.0)
                base_fac_prof = st.session_state.get('cfg_facs_profile', pd.DataFrame()).copy()
                
                if 'scenario_cache' not in st.session_state: st.session_state['scenario_cache'] = {}

                for i, idx in enumerate(pending_indices):
                    row = st.session_state['scenarios_df'].loc[idx]
                    scen_name = row['Name']
                    progress_bar.progress((i) / total_scenarios, text=f"Simulating: {scen_name} ({i+1}/{total_scenarios})")

                    def_str = str(row['Definition'])
                    parts = [p.strip() for p in def_str.split('|') if p.strip()]
                    
                    temp_wells = active_schedule.copy()
                    temp_net = copy.deepcopy(base_net)
                    temp_econ = base_econ.copy()
                    temp_fac_scaler = 1.0 
                    
                    for part in parts:
                        if ':' not in part: continue
                        lhs, rhs = part.split(':', 1)
                        target = lhs.strip()
                        try: val = float(rhs.strip())
                        except: continue 
                        
                        if target == "Oil Price": temp_econ['oil_price'] = val
                        elif target == "Discount Rate": temp_econ['discount'] = val
                        elif target == "Fixed OPEX": temp_econ['fixed'] = val
                        elif target == "Var. Oil OPEX": temp_econ['var_oil'] = val
                        elif target == "Availability": temp_econ['availability'] = val / 100.0 
                        elif target == "Facilities Scaler": temp_fac_scaler = val / 100.0     
                        else:
                            node_found = False
                            for n in temp_net:
                                if target.startswith(n['name']):
                                    attr: str = target[len(n['name']):].strip() # type: ignore
                                    if attr == "Oil Limit": n['lim_oil'] = val; node_found = True
                                    elif attr == "Water Limit": n['lim_wat'] = val; node_found = True
                                    elif attr == "Liquid Limit": n['lim_liq'] = val; node_found = True
                                    elif attr == "Gas Limit": n['lim_gas'] = val; node_found = True # Added Parsing
                                    elif attr == "Sink Capacity": n['lim_sink'] = val; node_found = True
                            if node_found: continue

                            w_parts: List[str] = target.split() # type: ignore
                            if len(w_parts) >= 2:
                                w_attr: str = w_parts[-1]; w_name = " ".join(w_parts[:-1]) # type: ignore
                                if w_name in temp_wells.index and w_attr in ['Start_Month', 'Capex']:
                                    temp_wells.at[w_name, w_attr] = val

                    run_fac_scalar = base_fac_scalar * temp_fac_scaler
                    run_fac_prof = base_fac_prof.copy()
                    if not run_fac_prof.empty:
                        run_fac_prof['Capex'] *= temp_fac_scaler

                    avail_frac = temp_econ.get('availability', 1.0)
                    cutoff_yrs = temp_econ.get('cutoff_years', 20)
                    
                    res, def_df, _ = logic_sim.run_simulation_network(well_data, temp_wells, temp_net, cutoff_yrs, avail_frac)
                    
                    ep = {
                        'oil_price': temp_econ['oil_price'], 
                        'fixed_opex_monthly': (temp_econ['fixed'] * 1e6) / 12, 
                        'var_oil_opex': temp_econ['var_oil'], 
                        'var_wat_opex': temp_econ['var_wat'], 
                        'discount': temp_econ['discount'],
                        'availability': avail_frac
                    }
                    
                    cf_df, npv = logic_econ.calculate_cashflow(res, temp_wells, run_fac_scalar, ep, run_fac_prof)
                    
                    total_oil_vol = (res.groupby('Well')['Actual_Oil'].sum().sum() * 30.44 * avail_frac) / 1e6
                    rf = (total_oil_vol / total_eur * 100) if total_eur > 0 else 0
                    
                    st.session_state['scenarios_df'].at[idx, 'Status'] = 'Done'
                    st.session_state['scenarios_df'].at[idx, 'NPV ($MM)'] = f"{npv:.1f}"
                    st.session_state['scenarios_df'].at[idx, 'Rec %'] = f"{rf:.1f}%"
                    
                    if 'scenario_results' not in st.session_state: st.session_state['scenario_results'] = {}
                    st.session_state['scenario_results'][scen_name] = logic_io.convert_df_to_excel(res, deferment_df=def_df)
                    
                    st.session_state['scenario_cache'][scen_name] = {
                        'res': res, 'cf': cf_df, 'npv': npv, 'rf': rf, 'ep': ep
                    }
                
                progress_bar.progress(1.0, text="Batch Complete!")
                time.sleep(1)
                st.rerun()

    # --- DASHBOARD SECTION ---
    st.markdown("---")
    st.header("📊 Scenario Dashboard")
    
    completed_scens = st.session_state['scenarios_df'][st.session_state['scenarios_df']['Status'] == 'Done']['Name'].unique()
    
    if len(completed_scens) > 0:
        sel_dash = st.selectbox("Select Scenario to Visualize", options=completed_scens, key="dash_select")
        cache = st.session_state.get('scenario_cache', {})
        if sel_dash in cache:
            data = cache[sel_dash]
            res_df = data['res']
            
            m1, m2, m3 = st.columns(3)
            m1.metric("NPV ($MM)", f"{data['npv']:.1f}")
            m2.metric("Recovery Factor", f"{data['rf']:.1f}%")
            m3.metric("Oil Price Used", f"${data['ep']['oil_price']}/bbl")
            
            # Download Button
            if 'scenario_results' in st.session_state and sel_dash in st.session_state['scenario_results']:
                st.download_button(
                    label=f"📥 Download {sel_dash} (Excel)",
                    data=st.session_state['scenario_results'][sel_dash],
                    file_name=f"sensitivity_{sel_dash}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    key=f"dl_{sel_dash}"
                )
            
            tab_prod, tab_well = st.tabs(["Production Profiles", "Well Performance"])
            
            with tab_prod:
                field_prod = res_df.groupby('Step')[['Actual_Oil', 'Actual_Wat', 'Actual_Gas']].sum().reset_index()
                fig_area = px.area(
                    field_prod, x='Step', y=['Actual_Oil', 'Actual_Wat', 'Actual_Gas'],
                    labels={'value': 'Rate', 'Step': 'Time (Months)'},
                    title=f"Production Profile: {sel_dash}"
                )
                st.plotly_chart(fig_area, use_container_width=True)
                
            with tab_well:
                well_cum = res_df.groupby('Well')[['Actual_Oil']].sum().reset_index()
                fig_bar = px.bar(well_cum, x='Well', y='Actual_Oil', title="Cumulative Oil Recovery")
                st.plotly_chart(fig_bar, use_container_width=True)