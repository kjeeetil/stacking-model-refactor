import pandas as pd

def test_reorder_logic():
    # Mock df_raw
    df_raw = pd.DataFrame({
        'Extra1': [1, 2],
        'ActualDate': ['2025-01-01', '2025-02-01'],
        'Extra2': [3, 4],
        'ActualOil': [100, 200],
        'ActualGas': [10, 20],
        'Extra3': [5, 6]
    })
    
    # Mock curr_map
    curr_map = {
        'Date': 'ActualDate',
        'Oil': 'ActualOil',
        'Water': 'None',
        'Gas': 'ActualGas'
    }
    
    # Implementation logic (copied from view_inspector.py)
    mapped_cols_raw = []
    for k in ['Date', 'Oil', 'Water', 'Gas']:
        val = curr_map.get(k)
        if val and val != "(Index)" and val != "None" and val in df_raw.columns and val not in mapped_cols_raw:
            mapped_cols_raw.append(val)
    
    other_cols = [c for c in df_raw.columns if c not in mapped_cols_raw]
    df_preview = df_raw[mapped_cols_raw + other_cols]
    
    print("Columns in order:")
    print(df_preview.columns.tolist())
    
    expected = ['ActualDate', 'ActualOil', 'ActualGas', 'Extra1', 'Extra2', 'Extra3']
    assert df_preview.columns.tolist() == expected
    print("Success: Columns reordered correctly!")

if __name__ == "__main__":
    test_reorder_logic()
