import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import plotly.express as px
import copy
import logic_sim
import logic_econ
import logic_io
import gc
from contextlib import contextmanager
import time

@contextmanager
def profile(name):
    start = time.time(); yield; end = time.time()
    st.sidebar.caption(f"⏱️ {name}: {end - start:.3f}s")

def optimize_df_memory(df):
    if df is None or df.empty: return df
    fcols = df.select_dtypes('float').columns
    df[fcols] = df[fcols].astype('float32')
    return df

@st.cache_data(show_spinner="Running Physics...")
def run_simulation_cached(_well_data, schedule_df, network_config, duration, availability):
    res, def_df, snap = logic_sim.run_simulation_network(_well_data, schedule_df, network_config, duration, availability)
    return optimize_df_memory(res), def_df, snap

def render(well_data, active_schedule):
    # --- RUN BUTTON ---
    if st.button("▶️ RUN SIMULATION", type="primary", use_container_width=True):
        if not well_data: st.error("No well data found.")
        else:
            with profile("Full Run"):
                cutoff = st.session_state['cfg_econ'].get('cutoff_years', 20.0)
                avail = st.session_state['cfg_econ'].get('availability', 1.0) 
                
                # Physics
                res, def_df, _ = run_simulation_cached(well_data, active_schedule, copy.deepcopy(st.session_state['network']), cutoff, avail)
                
                # Economics
                with profile("Econ"):
                    ep = {
                        'oil_price': st.session_state['cfg_econ']['oil_price'], 
                        'fixed_opex_monthly': (st.session_state['cfg_econ']['fixed'] * 1e6) / 12, 
                        'var_oil_opex': st.session_state['cfg_econ']['var_oil'], 
                        'var_wat_opex': st.session_state['cfg_econ']['var_wat'], 
                        'discount': st.session_state['cfg_econ']['discount'],
                        'availability': avail
                    }
                    fac_scalar = st.session_state.get('cfg_facs', 0.0)
                    fac_prof = st.session_state.get('cfg_facs_profile', None)
                    
                    cf_df, npv = logic_econ.calculate_cashflow(res, active_schedule, fac_scalar, ep, fac_prof)
                    w_econ, w_det = logic_econ.calculate_well_economics(res, active_schedule, well_data, ep)
                    p_met = logic_econ.calculate_project_economics(cf_df)
                
                # Store Results
                st.session_state['sim_results'] = res
                st.session_state['deferment'] = def_df
                st.session_state['cf_df'] = cf_df
                st.session_state['sim_npv'] = npv
                st.session_state['well_econ'] = w_econ
                st.session_state['well_details'] = w_det
                st.session_state['proj_metrics'] = p_met
                gc.collect()

    # --- RESULTS DISPLAY ---
    if 'sim_results' in st.session_state:
        res = st.session_state['sim_results']
        def_df = st.session_state['deferment']
        cf_df = st.session_state['cf_df']
        npv = st.session_state['sim_npv']
        p_met = st.session_state.get('proj_metrics', {'irr': 0, 'payback_years': 0, 'pi': 0})
        
        # 1. METRICS
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("NPV", f"${npv:.1f} M")
        c2.metric("IRR", f"{p_met['irr']*100:.1f}%")
        pb_str = f"{p_met['payback_years']:.1f} Yrs" if pd.notna(p_met['payback_years']) else "> Life"
        c3.metric("Payback", pb_str)
        c4.download_button("💾 Download Excel", logic_io.convert_df_to_excel(res, deferment_df=def_df), "results.xlsx", use_container_width=True)

        # 2. WELL ECONOMICS TABLE
        if not st.session_state['well_econ'].empty:
            with st.expander("Well Economics", expanded=False):
                st.dataframe(st.session_state['well_econ'], column_config={
                    "Op. CF Profile": st.column_config.LineChartColumn("Op. Cashflow", width="medium"),
                    "Choke %": st.column_config.LineChartColumn("Choke %", y_min=0, y_max=100, width="medium")
                }, hide_index=True, use_container_width=True)

        # 3. PLOTLY CHARTS
        with profile("Plot Rendering"):
            # Data Prep: Group by Year for smoother but aggregated plotting, 
            # or use monthly 'Step' for full resolution. 
            # Let's use Yearly averages for the profiles to match previous logic, 
            # but plot them against time.
            res['Year_Rel'] = (res['Step'] - 1) / 12.0
            
            # Pivot Data
            piv_o = res.pivot(index='Year_Rel', columns='Well', values='Actual_Oil').fillna(0)
            piv_w = res.pivot(index='Year_Rel', columns='Well', values='Actual_Wat').fillna(0)
            piv_l = res.pivot(index='Year_Rel', columns='Well', values='Actual_Liq').fillna(0)
            
            # Sort wells by production for consistent stacking
            sorted_wells = piv_o.sum().sort_values(ascending=True).index.tolist()
            
            # Assign colors
            colors = px.colors.qualitative.Prism  # Robust color palette
            well_color_map = {w: colors[i % len(colors)] for i, w in enumerate(sorted_wells)}

            # Create Subplots
            fig = make_subplots(
                rows=5, cols=1, 
                shared_xaxes=True,
                vertical_spacing=0.03,
                row_heights=[0.2, 0.2, 0.2, 0.15, 0.25],
                specs=[[{}], [{}], [{}], [{}], [{"secondary_y": True}]],
                subplot_titles=("Oil Production", "Liquid Production", "Water Production", "Constraints", "Cash Flow")
            )

            # --- A. PRODUCTION PROFILES (Stacked) ---
            # Helper to add stack traces
            def add_stack_traces(piv_df, row_idx, group_name, unit):
                for w in sorted_wells:
                    if w in piv_df.columns:
                        fig.add_trace(go.Scatter(
                            x=piv_df.index, y=piv_df[w],
                            mode='lines',
                            name=w,
                            stackgroup='one', # This enables stacking
                            line=dict(width=0.5, color=well_color_map.get(w, 'grey')),
                            legendgroup=w, # Links legends across plots if we wanted, but keeping separate for clarity usually better
                            showlegend=(row_idx==1), # Only show legend once
                            hovertemplate=f"<b>{w}</b><br>%{{y:.0f}} {unit}<extra></extra>"
                        ), row=row_idx, col=1)

            add_stack_traces(piv_o, 1, 'Oil', 'stb/d')
            add_stack_traces(piv_l, 2, 'Liq', 'bbl/d')
            add_stack_traces(piv_w, 3, 'Wat', 'bbl/d')

            # Add Limits
            fpso = next((n for n in st.session_state['network'] if n['id']=='FPSO'), st.session_state['network'][0])
            fig.add_hline(y=fpso['lim_oil'], line_dash="dash", line_color="red", annotation_text="Limit", row=1, col=1)
            fig.add_hline(y=fpso['lim_liq'], line_dash="dash", line_color="blue", annotation_text="Limit", row=2, col=1)
            fig.add_hline(y=fpso['lim_wat'], line_dash="dash", line_color="cyan", annotation_text="Limit", row=3, col=1)

            # --- B. CONSTRAINTS ---
            if 'Constraint' in def_df.columns:
                # Map strings to integers for plotting
                c_map = {'None':0, 'Oil Processing':1, 'Liquid Handling':2, 'Water Handling':3, 'Network Constraint': 4}
                def_plot = def_df.copy()
                def_plot['Year_Rel'] = (def_plot.index - 1) / 12.0
                def_plot['C_Val'] = def_plot['Constraint'].map(c_map).fillna(0)
                
                fig.add_trace(go.Scatter(
                    x=def_plot['Year_Rel'], y=def_plot['C_Val'],
                    mode='lines',
                    line_shape='hv', # Stepped line
                    name='Bottleneck',
                    line=dict(color='black', width=1.5),
                    showlegend=False,
                    hovertext=def_plot['Constraint']
                ), row=4, col=1)
                
                fig.update_yaxes(
                    tickvals=[0,1,2,3,4], 
                    ticktext=['None', 'Oil', 'Liq', 'Wat', 'Net'], 
                    row=4, col=1
                )

            # --- C. CASHFLOW ---
            # Aggregate to Annual for bars (cleaner)
            cf_yearly = cf_df.groupby((cf_df.index - 1) // 12)[['Revenue_MM', 'Capex_Wells_MM', 'Capex_Facilities_MM', 'NCF_MM']].sum()
            cf_yearly['Cum'] = cf_yearly['NCF_MM'].cumsum()
            cf_yearly['Year'] = cf_yearly.index + 0.5 # Center bars

            # Revenue
            fig.add_trace(go.Bar(
                x=cf_yearly['Year'], y=cf_yearly['Revenue_MM'],
                name='Revenue', marker_color='green', opacity=0.4,
                showlegend=True
            ), row=5, col=1)

            # Capex (Negative)
            fig.add_trace(go.Bar(
                x=cf_yearly['Year'], y=-cf_yearly['Capex_Wells_MM'],
                name='Well Capex', marker_color='#e74c3c', opacity=0.7,
                showlegend=True
            ), row=5, col=1)
            
            fig.add_trace(go.Bar(
                x=cf_yearly['Year'], y=-cf_yearly['Capex_Facilities_MM'],
                name='Fac Capex', marker_color='#f39c12', opacity=0.7,
                # Stack on top of Well Capex? Plotly bars overlay by default unless barmode='relative'
                base=-cf_yearly['Capex_Wells_MM'], # Manual stacking offset
                showlegend=True
            ), row=5, col=1)

            # Cum NCF (Secondary Y)
            fig.add_trace(go.Scatter(
                x=cf_yearly['Year'], y=cf_yearly['Cum'],
                mode='lines+markers',
                name='Cum NCF',
                line=dict(color='black', width=2),
                showlegend=True
            ), row=5, col=1, secondary_y=True)

            # --- LAYOUT TWEAKS ---
            fig.update_layout(
                height=1000,
                hovermode="x unified",
                barmode='overlay', # Allows manual stacking math for Capex
                margin=dict(l=20, r=20, t=40, b=20),
                legend=dict(orientation="v", x=1.01, y=1, xanchor="left", title="Legend")
            )
            
            # Y-Axis Labels
            fig.update_yaxes(title_text="Oil (stb/d)", row=1, col=1)
            fig.update_yaxes(title_text="Liq (bbl/d)", row=2, col=1)
            fig.update_yaxes(title_text="Wat (bbl/d)", row=3, col=1)
            fig.update_yaxes(title_text="Constraint", row=4, col=1)
            fig.update_yaxes(title_text="Ann. CF ($MM)", row=5, col=1, secondary_y=False)
            fig.update_yaxes(title_text="Cum ($MM)", row=5, col=1, secondary_y=True)

            st.plotly_chart(fig, use_container_width=True)