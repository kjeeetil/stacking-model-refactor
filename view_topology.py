import streamlit as st
import copy
import pandas as pd
import numpy as np
import logic_viz

@st.cache_data(show_spinner=False)
def get_sankey_cached(network_config, active_wells_list, _well_data, _refresh_id):
    fig, meta = logic_viz.plot_network_sankey(network_config, active_wells_list, _well_data)
    fig.update_layout(font=dict(color="black", size=14, family="Arial"))
    fig.update_traces(textfont=dict(color="black", size=14, family="Arial Black"), selector=dict(type='sankey'))
    return fig, meta

def render(well_data, active_schedule):
    col_viz, col_edit = st.columns([3, 1])
    
    if 'selected_node_id' not in st.session_state: st.session_state['selected_node_id'] = None

    with col_viz:
        if well_data:
            w_list = [str(w).strip() for w in active_schedule.index]
            viz_data = {}
            for w in w_list:
                df = well_data.get(w)
                # Check for valid dataframe and flow
                if isinstance(df, pd.DataFrame) and not df.empty and 'Liquid_Rate' in df.columns and df['Liquid_Rate'].sum() > 0.1:
                    viz_data[w] = df
                else:
                    viz_data[w] = pd.DataFrame({'Oil_Rate': [1e3], 'Water_Rate': [0.0], 'Gas_Rate': [0.0], 'Liquid_Rate': [1e3]})
            
            fig, _ = get_sankey_cached(
                copy.deepcopy(st.session_state['network']), 
                w_list, 
                viz_data, 
                int(st.session_state['data_refresh_id'])
            )
            st.plotly_chart(fig, use_container_width=True, height=800)
        else: 
            st.warning("No data.")

    with col_edit:
        st.subheader("Config")
        n_ids = [n['id'] for n in st.session_state['network']]
        sel = st.selectbox("Select", ["(Select)"] + n_ids + sorted(active_schedule.index.tolist()))
        
        with st.expander("Add Node"):
            with st.form("new_n"):
                nn = st.text_input("ID"); par = st.selectbox("Parent", ["FPSO"] + [n for n in n_ids if n!="FPSO"])
                if st.form_submit_button("Add") and nn:
                    st.session_state['network'].append({'id': nn, 'name': nn, 'parent': par, 'lim_oil': 5e4, 'lim_wat': 5e4, 'lim_liq': 1e5, 'lim_gas': 1e9, 'lim_sink':0, 'wells':[]})
                    st.rerun()
        
        if sel != "(Select)":
            node = next((n for n in st.session_state['network'] if n['id'] == sel), None)
            if node:
                st.info(f"Editing Node: {sel}")
                with st.form("ed_n"):
                    lo = st.number_input("Oil Limit (stb/d)", value=float(node.get('lim_oil', 1e9)))
                    lw = st.number_input("Water Limit (bbl/d)", value=float(node.get('lim_wat', 1e9)))
                    ll = st.number_input("Liquid Limit (bbl/d)", value=float(node.get('lim_liq', 1e9)))
                    lg = st.number_input("Gas Limit (mcf/d)", value=float(node.get('lim_gas', 1e9)))
                    
                    st.markdown("---")
                    ls = st.number_input("Sink Cap (bbl/d)", value=float(node.get('lim_sink', 0.0)), help="Water removed at this node before export.")
                    
                    if st.form_submit_button("Save Changes"):
                        node['lim_oil'] = lo; node['lim_wat'] = lw; node['lim_liq'] = ll; node['lim_gas'] = lg; node['lim_sink'] = ls
                        st.session_state['data_refresh_id'] += 1
                        st.rerun()
            elif sel in active_schedule.index:
                curr_p = next((n['id'] for n in st.session_state['network'] if sel in n['wells']), "FPSO")
                with st.form("ed_w"):
                    np = st.selectbox("Connect To", n_ids, index=n_ids.index(curr_p) if curr_p in n_ids else 0)
                    if st.form_submit_button("Move"):
                        for n in st.session_state['network']: 
                            if sel in n['wells']: n['wells'].remove(sel)
                        next(n for n in st.session_state['network'] if n['id']==np)['wells'].append(sel)
                        st.session_state['data_refresh_id'] += 1
                        st.rerun()