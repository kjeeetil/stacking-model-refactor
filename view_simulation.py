import streamlit as st
import plotly.graph_objects as go
import plotly.colors as pc
import pandas as pd
import numpy as np
from typing import Dict, Any, List
import logic_io

def render(res_df, def_df, snap, network_config, well_data=None):
    """
    Renders the main simulation dashboard:
    - 4 Stacked Area Plots (Oil, Liquid, Water, Gas) with Limit Lines.
    - Constraint/Deferment Bar Chart.
    - Raw Data Expander.
    """
    # 1. SETUP & LIMITS
    # Find the Root Node (usually FPSO) to get global limits
    root_node = next((n for n in network_config if not n.get('parent')), None)
    if not root_node and len(network_config) > 0: root_node = network_config[0]
    
    lim_oil = float(root_node.get('lim_oil', 1e9)) if root_node else 1e9
    lim_liq = float(root_node.get('lim_liq', 1e9)) if root_node else 1e9
    lim_wat = float(root_node.get('lim_wat', 1e9)) if root_node else 1e9
    lim_gas = float(root_node.get('lim_gas', 1e9)) if root_node else 1e9 

    # Prepare Data
    try:
        # CALENDAR RATES (For Totals & Economics)
        df_oil = res_df.pivot(index='Step', columns='Well', values='Actual_Oil').fillna(0)
        df_wat = res_df.pivot(index='Step', columns='Well', values='Actual_Wat').fillna(0)
        df_liq = res_df.pivot(index='Step', columns='Well', values='Actual_Liq').fillna(0)
        
        if 'Actual_Gas' in res_df.columns:
            df_gas = res_df.pivot(index='Step', columns='Well', values='Actual_Gas').fillna(0)
        else:
            df_gas = pd.DataFrame(0.0, index=df_oil.index, columns=df_oil.columns)

        # STREAM DAY RATES (For Capacity Checks)
        # These reflect the daily rate if the well was up 100% of the time (after network choking).
        if 'StreamDay_Oil' in res_df.columns:
            df_oil_sd = res_df.pivot(index='Step', columns='Well', values='StreamDay_Oil').fillna(0)
            df_liq_sd = res_df.pivot(index='Step', columns='Well', values='StreamDay_Liq').fillna(0)
            df_wat_sd = res_df.pivot(index='Step', columns='Well', values='StreamDay_Wat').fillna(0)
            df_gas_sd = res_df.pivot(index='Step', columns='Well', values='StreamDay_Gas').fillna(0)
        else:
            # Fallback for old results
            df_oil_sd, df_liq_sd, df_wat_sd, df_gas_sd = df_oil, df_liq, df_wat, df_gas
        
    except Exception as e:
        st.error(f"Error processing simulation data: {e}")
        return

    wells = df_oil.columns.tolist()
    steps = df_oil.index.tolist()
    
    # --- HELPER: GENERIC PLOTTER (The reason for the code reduction) ---
    def create_stack_plot(df_data, limit_val, title, color_theme, y_label="Rate", is_gas=False):
        fig = go.Figure()
        
        # Select Color Palette
        if color_theme == "Green": palette = pc.sequential.Greens
        elif color_theme == "Blue": palette = pc.sequential.Blues
        elif color_theme == "Cyan": palette = pc.sequential.Teal
        elif color_theme == "Orange": palette = pc.sequential.Oranges
        else: palette = pc.sequential.Viridis
            
        # Generate colors for wells
        # We sample the palette to get distinct colors for each well
        c_len = len(palette)
        if len(wells) > 1:
            well_colors = [palette[int(i * (c_len-2) / (len(wells) - 1)) + 1] for i in range(len(wells))]
        else:
            well_colors = [palette[-3]] # Pick a nice middle color

        # Add Traces
        for i, w in enumerate(wells):
            fig.add_trace(go.Scatter(
                x=steps, y=df_data[w],
                mode='lines',
                name=w,
                stackgroup='one', 
                line={'width': 0.5, 'color': well_colors[i]},
                fillcolor=well_colors[i]
            ))

        # Add Limit Line
        if limit_val < 9e8:
            fig.add_trace(go.Scatter(
                x=[steps[0], steps[-1]], 
                y=[limit_val, limit_val],
                mode='lines',
                name='Capacity',
                line={'color': 'red' if not is_gas else '#d35400', 'width': 2, 'dash': 'dash'}
            ))

        fig.update_layout(
            title=title,
            xaxis_title="Time (Months)",
            yaxis_title=y_label,
            height=280,
            margin={'l': 20, 'r': 20, 't': 30, 'b': 20},
            hovermode='x unified',
            showlegend=True,
            legend={'orientation': "h", 'yanchor': "bottom", 'y': 1.02, 'xanchor': "right", 'x': 1}
        )
        return fig

    # --- RENDER CHARTS ---
    st.subheader("Simulation Results")
    
    # Download Button
    excel_data = logic_io.convert_df_to_excel(res_df, deferment_df=def_df)
    st.download_button(
        label="📥 Download Results (Excel)",
        data=excel_data,
        file_name="simulation_results.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    
    # 1. Oil & Liquid
    c1, c2 = st.columns(2)
    c1.plotly_chart(create_stack_plot(df_oil_sd, lim_oil, "Oil Production (SD)", "Green", "stb/d"), use_container_width=True)
    c2.plotly_chart(create_stack_plot(df_liq_sd, lim_liq, "Liquid Production (SD)", "Blue", "bbl/d"), use_container_width=True)
    
    # 2. Water & Gas
    c3, c4 = st.columns(2)
    c3.plotly_chart(create_stack_plot(df_wat_sd, lim_wat, "Water Production (SD)", "Cyan", "bbl/d"), use_container_width=True)
    
    # Only show Gas if relevant
    total_gas = df_gas_sd.sum().sum()
    if total_gas > 1.0 or lim_gas < 9e8:
        c4.plotly_chart(create_stack_plot(df_gas_sd, lim_gas, "Gas Production (SD)", "Orange", "mcf/d", is_gas=True), use_container_width=True)
    else:
        c4.info("No significant Gas production or limits defined.")

    # 3. Deferment / Constraints
    st.markdown("---")
    st.subheader("Constraints & Deferment")
    
    if def_df is not None and not def_df.empty:
        fig_def = go.Figure()
        
        # Deferred Oil
        fig_def.add_trace(go.Bar(
            x=def_df.index, y=def_df['Total_Deferred_Oil'],
            name='Deferred Oil', marker_color='#e74c3c'
        ))
        
        # Deferred Gas (Optional, on secondary axis if needed, but stacked/grouped is safer)
        if 'Total_Deferred_Gas' in def_df.columns and def_df['Total_Deferred_Gas'].sum() > 1:
             fig_def.add_trace(go.Bar(
                x=def_df.index, y=def_df['Total_Deferred_Gas'], 
                name='Deferred Gas (mcf/d)', marker_color='#f39c12', visible='legendonly'
            ))

        # Constraint Labels
        if 'Constraint' in def_df.columns:
            # Filter to only show labels when the constraint Type changes (to avoid clutter)
            df_txt = def_df.copy()
            df_txt['prev'] = df_txt['Constraint'].shift(1)
            df_txt = df_txt[(df_txt['Constraint'] != df_txt['prev']) & (df_txt['Constraint'] != 'None')]
            
            for idx, row in df_txt.iterrows():
                fig_def.add_annotation(
                    x=idx, y=row['Total_Deferred_Oil'],
                    text=row['Constraint'],
                    showarrow=True, arrowhead=1, ax=0, ay=-20
                )

        fig_def.update_layout(
            title="Production Deferment (Bottlenecks)",
            yaxis_title="Deferred Volume",
            height=300,
            margin=dict(l=20, r=20, t=30, b=20),
            hovermode='x unified'
        )
        st.plotly_chart(fig_def, use_container_width=True)
    else:
        st.success("System is Unconstrained (No Deferment).")

    # 4. Per Breakdown (Table with Sparklines)
    st.markdown("---")
    st.subheader("Per Well Performance")

    if not res_df.empty:
        # Prepare Data
        wells = res_df['Well'].unique()
        
        # Header
        h1, h2, h3, h4, h5 = st.columns([1, 1, 2, 2, 2])
        h1.markdown("**Well**")
        h2.markdown("**Totals**")
        h3.markdown("**Oil Rate**")
        h4.markdown("**Water Rate**")
        h5.markdown("**Open %**")
        st.divider()
        
        for w in wells:
            w_runs = res_df[res_df['Well'] == w].sort_values('Step')
            
            # Data
            steps = w_runs['Step'] # Or construct Date if available?
            # We don't have accurate dates in res_df unless we pass them or infer them.
            # logic_sim returns 'Step'. 
            # We can infer Month if we know start date, but Step is safer for now.
            
            oil = w_runs['Actual_Oil']
            wat = w_runs['Actual_Wat']
            pot = w_runs['Potential_Liq'].replace(0, 1e-9)
            act = w_runs['Actual_Liq']
            choke = (act / pot).clip(0, 1) * 100
            
            cum_oil = oil.sum() * 30.44 / 1e6
            cum_gas = w_runs['Actual_Gas'].sum() * 30.44 / 1e6 if 'Actual_Gas' in w_runs.columns else 0.0
            
            # Input Cumulative (Reference)
            inp_oil, inp_gas = 0.0, 0.0
            if well_data and str(w) in well_data:
                wd = well_data[str(w)]
                # wd is normalized rates (daily), resampled to monthly during load? 
                # logic_sim receives daily rates. 
                # Let's check logic_io again. load_config_file resamples to MS (Monthly).
                # Calculate Realized Cumulative (Rate * Availability)
                avail_arr = np.ones(len(wd))
                if 'Availability_Raw' in wd.columns:
                    try:
                        raw = wd['Availability_Raw'].iloc[0]
                        num_steps = len(wd)
                        start_date = wd['Unified_Date'].min() if 'Unified_Date' in wd.columns else None
                        dates = wd['Unified_Date'] if 'Unified_Date' in wd.columns else None
                        # Use logic_io.units.parse_availability if accessible, or we need to import it
                        # view_simulation imports logic_io, which imports logic_units as units
                        avail_arr = logic_io.units.parse_availability(raw, num_steps, start_date, dates=dates)
                    except: pass
                
                if 'Oil_Rate' in wd.columns:
                    inp_oil = (wd['Oil_Rate'] * avail_arr).sum() * 30.44 / 1e6
                if 'Gas_Rate' in wd.columns:
                    inp_gas = (wd['Gas_Rate'] * avail_arr).sum() * 30.44 / 1e6

            # Layout
            c1, c2, c3, c4, c5 = st.columns([1, 1, 2, 2, 2])
            
            c1.markdown(f"**{w}**")
            # c2.markdown(f"🛢️ {cum_oil:.2f} MM\n\n💨 {cum_gas:.2f} Bcf") 
            c2.markdown(f"""
            🛢️ **{cum_oil:.2f}** / {inp_oil:.2f} MM
            
            💨 **{cum_gas:.2f}** / {inp_gas:.2f} Bcf
            """)
            
            # Helper for mini-plot
            def make_spark(x_data, y_data, color, title, y_min=None, y_max=None):
                fig = go.Figure()
                fig.add_trace(go.Scatter(x=x_data, y=y_data, mode='lines', line=dict(color=color, width=1.5), fill='tozeroy', name=title))
                
                y_axis_cfg: Dict[str, Any] = {'visible': False, 'fixedrange': True}
                if y_min is not None and y_max is not None:
                    y_axis_cfg['range'] = [y_min, y_max]

                fig.update_layout(
                    margin={'l': 0, 'r': 0, 't': 0, 'b': 0},
                    height=50,
                    xaxis={'visible': False, 'fixedrange': True},
                    yaxis=y_axis_cfg,
                    paper_bgcolor='rgba(0,0,0,0)',
                    plot_bgcolor='rgba(0,0,0,0)',
                    hovermode='x unified'
                )
                return fig

            c3.plotly_chart(make_spark(steps, oil, '#27ae60', 'Oil'), use_container_width=True, config={'displayModeBar': False}, key=f"{w}_oil")
            c4.plotly_chart(make_spark(steps, wat, '#2980b9', 'Water'), use_container_width=True, config={'displayModeBar': False}, key=f"{w}_wat")
            c5.plotly_chart(make_spark(steps, choke, '#e67e22', 'Open %', y_min=0, y_max=100), use_container_width=True, config={'displayModeBar': False}, key=f"{w}_choke")
            
            st.divider() # Separator

    # 5. Raw Data Expander (Restored functionality)
    with st.expander("📄 View Raw Simulation Data"):
        st.dataframe(res_df)