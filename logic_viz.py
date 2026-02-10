# pyre-ignore-all-errors
import plotly.graph_objects as go # type: ignore
import networkx as nx # type: ignore
import pandas as pd # type: ignore
import numpy as np # type: ignore
from typing import Any, Dict, List

def plot_network_sankey(network_config: Any, active_wells: Any, well_data: Any):
    """
    Generates a Sankey diagram that VISUALIZES CAPACITY LOSS.
    - If a node is over-capacity, the excess width is diverted to a "Constraint Loss" node.
    - Downstream links are scaled down to the constrained rate.
    """
    # 1. Build Graph Structure
    G = nx.DiGraph()
    node_props = {n['id']: n for n in network_config}
    
    # Add Nodes (Facilities)
    for n in network_config:
        G.add_node(n['id'], label=n['name'], type='node')
        if n['parent']:
            G.add_edge(n['id'], n['parent'])
            
    # Add Wells
    for n in network_config:
        for w in n['wells']:
            if w in active_wells:
                G.add_node(w, label=str(w), type='well')
                G.add_edge(w, n['id'])

    # 2. Calculate Flows, Constraints, and Losses
    node_flow: Dict[str, float] = {n: 0.0 for n in G.nodes}      # The flow PASSING THROUGH the node (constrained)
    node_loss: Dict[str, float] = {n: 0.0 for n in G.nodes}      # The flow LOST at the node due to constraints
    node_wc: Dict[str, float] = {n: 0.0 for n in G.nodes}        # Water cut
    
    # Pass 1: Wells (Source Potential)
    for n in G.nodes:
        if G.nodes[n].get('type') == 'well':
            if n in well_data:
                df = well_data[n]
                if 'Oil_Rate' in df.columns and 'Water_Rate' in df.columns:
                    # Use potential rate (mean of profile) for sizing check
                    q_oil = df['Oil_Rate'].mean()
                    q_wat = df['Water_Rate'].mean()
                    
                    if np.isnan(q_oil): q_oil = 0.0
                    if np.isnan(q_wat): q_wat = 0.0
                    
                    total_liq = q_oil + q_wat
                    wc = q_wat / total_liq if total_liq > 0 else 0.0
                    
                    node_flow[n] = total_liq
                    node_wc[n] = wc
                else:
                    node_flow[n] = 1000.0
                    node_wc[n] = 0.0
            else:
                node_flow[n] = 100.0 
                node_wc[n] = 0.0

    # Pass 2: Propagate & Apply Constraints
    try:
        topo_order = list(nx.topological_sort(G))
    except:
        topo_order = list(G.nodes)
        
    for n in topo_order:
        preds = list(G.predecessors(n))
        if preds:
            # 1. Sum Incoming Flow (from Predecessors' OUTPUTS)
            total_in = sum(node_flow[p] for p in preds)
            
            # 2. Calculate Weighted Mix
            if total_in > 0:
                weighted_wc = sum(node_wc[p] * node_flow[p] for p in preds) / total_in
            else:
                weighted_wc = 0.0
            node_wc[n] = weighted_wc
            
            # 3. Check Capacity
            if G.nodes[n].get('type') == 'node':
                limit = float(node_props.get(n, {}).get('lim_liq', 1e9))
                
                # Flow Passing = Min(Incoming, Limit)
                passed = min(total_in, limit)
                # Flow Lost = Incoming - Passing
                loss = max(0.0, total_in - passed)
                
                node_flow[n] = passed
                node_loss[n] = loss
            else:
                # Wells usually don't have node limits in this graph logic
                node_flow[n] = total_in
                node_loss[n] = 0.0

    # 3. Build Sankey Indices
    labels = []
    ids = []
    colors = []
    custom_data = [] 
    
    # Map Node ID -> Index
    node_list = list(G.nodes)
    
    # Add a special "Constraint Loss" node at the end
    has_any_loss = sum(node_loss.values()) > 1.0
    loss_node_idx = -1
    
    if has_any_loss:
        node_list.append("CONSTRAINT_LOSS")
        
    node_map = {n: i for i, n in enumerate(node_list)}
    if has_any_loss:
        loss_node_idx = node_map["CONSTRAINT_LOSS"]

    def get_wc_color(wc, alpha="0.6"):
        # Green (0% WC) -> Blue (100% WC)
        r = int(39 + (41-39)*wc)
        g = int(174 + (128-174)*wc)
        b = int(96 + (185-96)*wc)
        return f"rgba({r},{g},{b}, {alpha})"

    # Generate Node Lists
    for n in node_list:
        if n == "CONSTRAINT_LOSS":
            labels.append("Constraint Loss")
            colors.append("rgba(231, 76, 60, 1.0)") # Bright Red
            custom_data.append(["Total Lost Capacity", "Due to bottlenecks"])
            ids.append(n)
            continue
            
        labels.append(G.nodes[n].get('label', n))
        ids.append(n)
        
        flow_val = node_flow.get(n, 0)
        loss_val = node_loss.get(n, 0)
        total_demand = flow_val + loss_val
        
        # Color Logic
        if G.nodes[n].get('type') == 'node':
            limit = float(node_props.get(n, {}).get('lim_liq', 1e9))
            
            if loss_val > 1.0: # Constrained
                colors.append("rgba(231, 76, 60, 0.9)") # Red
                status_txt = f"<b>Bottleneck!</b><br>Lost: {loss_val:,.0f} bbl/d"
            elif limit < 9e8 and total_demand / limit > 0.9:
                colors.append("rgba(243, 156, 18, 0.9)") # Orange
                status_txt = f"Warning: {(total_demand/limit)*100:.0f}% Util"
            else:
                colors.append("rgba(52, 73, 94, 0.7)") # Dark Blue
                status_txt = "Capacity OK"
                
            custom_data.append([f"{flow_val:,.0f} / {limit:,.0f} bbl/d", status_txt])
        else:
            # Well
            wc_val = node_wc.get(n, 0)
            colors.append(get_wc_color(wc_val, "0.8"))
            custom_data.append([f"{flow_val:,.0f} bbl/d", f"WC: {wc_val*100:.1f}%"])

    # Generate Links
    sources = []
    targets = []
    values = []
    link_colors = []
    link_labels = []
    
    # 1. Standard Network Links
    for u, v in G.edges:
        sources.append(node_map[u])
        targets.append(node_map[v])
        
        # The link carries the FLOW (which is the clamped output of U)
        val = node_flow.get(u, 1.0)
        vis_val = max(val, 1.0)
        values.append(vis_val)
        
        wc_src = node_wc.get(u, 0)
        link_colors.append(get_wc_color(wc_src, "0.3"))
        link_labels.append(f"Rate: {val:,.0f} bbl/d<br>WC: {wc_src*100:.1f}%")
        
    # 2. Loss Links (Node -> Constraint Loss)
    if has_any_loss:
        for n, loss in node_loss.items():
            if loss > 1.0:
                sources.append(node_map[n])
                targets.append(loss_node_idx)
                values.append(loss)
                # Red link for loss
                link_colors.append("rgba(231, 76, 60, 0.4)") 
                link_labels.append(f"Capacity Cut: {loss:,.0f} bbl/d")

    # 4. Create Figure
    fig = go.Figure(data=[go.Sankey(
        arrangement="snap",
        node=dict(
            pad=30,
            thickness=20,
            line=dict(color="black", width=0.5),
            label=labels,
            color=colors,
            customdata=custom_data,
            hovertemplate='<b>%{label}</b><br>Flow: %{customdata[0]}<br>%{customdata[1]}<extra></extra>'
        ),
        link=dict(
            source=sources,
            target=targets,
            value=values,
            color=link_colors,
            customdata=link_labels,
            hovertemplate='%{source.label} → %{target.label}<br>%{customdata}<extra></extra>'
        ),
        textfont=dict(color="black", size=12, family="Arial") 
    )])
    
    fig.update_layout(
        title_text="<b>Network Flows & Capacity Loss</b>",
        title_x=0.0,
        font=dict(size=14, color="black"),
        margin=dict(l=10, r=10, t=40, b=10), 
        height=800,
        paper_bgcolor="white",
        plot_bgcolor="white"
    )
    
    node_meta = [{'id': n, 'type': 'loss' if n=="CONSTRAINT_LOSS" else G.nodes[n].get('type')} for n in node_list]
    return fig, node_meta