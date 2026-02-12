import streamlit as st
import plotly.graph_objects as go
import plotly.colors as pc
import pandas as pd
import numpy as np

def render(res_df, def_df, snap, network_config):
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
        df_oil = res_df.pivot(index='Step', columns='Well', values='Actual_Oil').fillna(0)
        df_wat = res_df.pivot(index='Step', columns='Well', values='Actual_Wat').fillna(0)
        df_liq = res_df.pivot(index='Step', columns='Well', values='Actual_Liq').fillna(0)
        
        if 'Actual_Gas' in res_df.columns:
            df_gas = res_df.pivot(index='Step', columns='Well', values='Actual_Gas').fillna(0)
        else:
            df_gas = pd.DataFrame(0.0, index=df_oil.index, columns=df_oil.columns)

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
                line=dict(width=0.5, color=well_colors[i]),
                fillcolor=well_colors[i]
            ))

        # Add Limit Line
        if limit_val < 9e8:
            fig.add_trace(go.Scatter(
                x=[steps[0], steps[-1]], 
                y=[limit_val, limit_val],
                mode='lines',
                name='Capacity',
                line=dict(color='red' if not is_gas else '#d35400', width=2, dash='dash')
            ))

        fig.update_layout(
            title=title,
            xaxis_title="Time (Months)",
            yaxis_title=y_label,
            height=280,
            margin=dict(l=20, r=20, t=30, b=20),
            hovermode='x unified',
            showlegend=True,
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1)
        )
        return fig

    # --- RENDER CHARTS ---
    st.subheader("Simulation Results")
    
    # 1. Oil & Liquid
    c1, c2 = st.columns(2)
    c1.plotly_chart(create_stack_plot(df_oil, lim_oil, "Oil Production", "Green", "stb/d"), use_container_width=True)
    c2.plotly_chart(create_stack_plot(df_liq, lim_liq, "Liquid Production", "Blue", "bbl/d"), use_container_width=True)
    
    # 2. Water & Gas
    c3, c4 = st.columns(2)
    c3.plotly_chart(create_stack_plot(df_wat, lim_wat, "Water Production", "Cyan", "bbl/d"), use_container_width=True)
    
    # Only show Gas if relevant
    total_gas = df_gas.sum().sum()
    if total_gas > 1.0 or lim_gas < 9e8:
        c4.plotly_chart(create_stack_plot(df_gas, lim_gas, "Gas Production", "Orange", "scf/d", is_gas=True), use_container_width=True)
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
                x=def_df.index, y=def_df['Total_Deferred_Gas'] / 1000, # Scale to mscf? Or just hide. 
                name='Deferred Gas (mscf/d)', marker_color='#f39c12', visible='legendonly'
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
    
    # helper for sparklines
    def get_sparklines(df):
        out_rows = []
        for w in df['Well'].unique():
            w_runs = df[df['Well'] == w].sort_values('Step')
            
            # Rate Profiles
            oil_prof = w_runs['Actual_Oil'].tolist()
            wat_prof = w_runs['Actual_Wat'].tolist()
            gas_prof = w_runs['Actual_Gas'].tolist() if 'Actual_Gas' in w_runs.columns else [0]*len(w_runs)
            
            # Choke Profile (Actual / Potential)
            # Avoid div/0
            pot = w_runs['Potential_Liq'].replace(0, 1e-9) 
            act = w_runs['Actual_Liq']
            choke_prof = (act / pot).clip(0, 1).tolist()
            
            # Summary Metrics
            cum_oil = w_runs['Actual_Oil'].sum() * 30.44 / 1e6 # MMbbl
            cum_gas = w_runs['Actual_Gas'].sum() * 30.44 / 1e6 # Bcf (approx, depends on unit)
            # Actually standard unit is mcf -> /1e6 = Bcf? No: mcf * 30 = month mcf. /1000 = mmcf. /1e6 = bcf.
            # Let's keep it simple: Total Volume
            
            out_rows.append({
                'Well': w,
                'Total Oil': cum_oil,
                'Total Gas': cum_gas,
                'Oil Profile': oil_prof,
                'Water Profile': wat_prof,
                'Gas Profile': gas_prof,
                'Choke': choke_prof
            })
        return pd.DataFrame(out_rows)

    if not res_df.empty:
        df_spark = get_sparklines(res_df)
        
        st.dataframe(
            df_spark,
            column_config={
                "Well": st.column_config.TextColumn("Well", width="small"),
                "Total Oil": st.column_config.NumberColumn("Cum Oil (MM)", format="%.2f"),
                "Total Gas": st.column_config.NumberColumn("Cum Gas (Bcf)", format="%.2f"),
                "Oil Profile": st.column_config.LineChartColumn(
                    "Oil Rate", y_min=0, width="medium"
                ),
                "Water Profile": st.column_config.LineChartColumn(
                    "Water Rate", y_min=0, width="medium"
                ),
                "Gas Profile": st.column_config.LineChartColumn(
                    "Gas Rate", y_min=0, width="medium"
                ),
                "Choke": st.column_config.LineChartColumn(
                    "Choke %", y_min=0, y_max=1, width="medium"
                )
            },
            hide_index=True,
            use_container_width=True
        )

    # 5. Raw Data Expander (Restored functionality)
    with st.expander("📄 View Raw Simulation Data"):
        st.dataframe(res_df)