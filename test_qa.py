import pandas as pd
import numpy as np
import pytest
from logic_qa import check_profile_quality, get_sanitization_plan, sanitize_profile

def test_check_profile_quality_clean():
    df = pd.DataFrame({
        'Unified_Date': pd.date_range('2023-01-01', periods=3),
        'Unified_Oil': [100.0, 110.0, 120.0],
        'Unified_Water': [0.0, 0.0, 0.0],
        'Unified_Gas': [50.0, 50.0, 50.0]
    })
    report = check_profile_quality(df)
    assert report['status'] == 'OK'
    assert not report['issues']

def test_check_profile_quality_issues():
    df = pd.DataFrame({
        'Unified_Date': [pd.Timestamp('2023-01-02'), pd.Timestamp('2023-01-01'), pd.Timestamp('2023-01-01')], # Unsorted & Duplicates
        'Unified_Oil': [100.0, -50.0, np.nan], # Negative & NaN
        'Unified_Water': [0.0, 0.0, 0.0],
        'Unified_Gas': [0.0, 0.0, 0.0]
    })
    report = check_profile_quality(df)
    assert report['status'] == 'Issues Found'
    assert 'Negative Values' in report['issues']
    assert 'Duplicate Dates' in report['issues']
    assert 'Unsorted Dates' in report['issues']
    assert 'NaN Values' in report['issues']

    plan = get_sanitization_plan(report)
    assert any('Sort' in p for p in plan)
    assert any('Merge' in p for p in plan)
    assert any('negative' in p for p in plan)
    assert any('Fill NaN' in p for p in plan)

def test_sanitize_profile():
    df = pd.DataFrame({
        'Unified_Date': [pd.Timestamp('2023-01-02'), pd.Timestamp('2023-01-01'), pd.Timestamp('2023-01-01'), pd.NaT],
        'Unified_Oil': [100.0, -50.0, 150.0, 0.0],
        'Unified_Water': [0.0, 0.0, 0.0, 0.0],
        'Unified_Gas': [np.nan, 10.0, 20.0, 0.0]
    })

    # Logic QA Steps:
    # 1. Drop NaT -> Row 4 gone.
    # 2. Sort -> 01-01 (-50, 10), 01-01 (150, 20), 01-02 (100, NaN)
    # 3. Merge Duplicates (Mean)
    #    01-01: Oil=(-50+150)/2=50. Gas=(10+20)/2=15.
    #    01-02: Oil=100. Gas=NaN.
    # 4. Fill NaNs -> 01-02 Gas becomes 0.
    # 5. Clip Negatives -> 01-01 Oil 50 (no change).

    clean_df = sanitize_profile(df)

    assert len(clean_df) == 2
    assert clean_df['Unified_Date'].iloc[0] == pd.Timestamp('2023-01-01')
    assert clean_df['Unified_Date'].iloc[1] == pd.Timestamp('2023-01-02')

    row0 = clean_df.iloc[0]
    assert row0['Unified_Oil'] == 50.0
    assert row0['Unified_Gas'] == 15.0

    assert clean_df.iloc[1]['Unified_Gas'] == 0.0

def test_check_profile_quality_missing_lines():
    # Lines 17-18: df.empty
    report = check_profile_quality(pd.DataFrame())
    assert report['status'] == 'Empty'

    # Lines 48-50: Missing valid_dates / unsorted dates fallback
    df_unsorted_nat = pd.DataFrame({
        'Unified_Date': [pd.NaT, pd.NaT],
        'Unified_Oil': [100.0, 100.0]
    })
    r2 = check_profile_quality(df_unsorted_nat)
    assert 'Unsorted Dates' not in r2['issues']

    # Line 80-81 Invalid Dates
    df_invalid_dates = pd.DataFrame({'Unified_Date': [pd.NaT], 'Unified_Oil': [1.0]})
    r_inv = check_profile_quality(df_invalid_dates)
    plan_inv = get_sanitization_plan(r_inv)
    assert any('Drop' in p for p in plan_inv)

    # Line 75: get_sanitization_plan no issues path
    plan1 = get_sanitization_plan({'status': 'OK', 'issues': []})
    assert 'No critical issues found' in plan1[0]

def test_sanitize_profile_edge_case():
    # 132: sanitize_profile fallback when columns missing
    # logic_qa.py line 132 handles aggregation when present_cols is empty
    df_missing_cols = pd.DataFrame({
        'Unified_Date': [pd.Timestamp('2023-01-01'), pd.Timestamp('2023-01-01')],
        'Other': [1, 2]
    })
    df_clean = sanitize_profile(df_missing_cols)
    # The actual behavior is it skips the groupby because present_cols is empty:
    # if present_cols:
    #    agg_dict = {c: 'mean' for c in present_cols}
    #    ...
    # df_clean = df_clean.groupby(...)
    # Since present_cols is empty, it skips the block, and the df remains length 2.
    assert len(df_clean) == 2
    assert 'Unified_Oil' not in df_clean.columns

def test_sanitize_profile_extra_cols():
    # Target line 132: agg_dict[c] = 'first' for non-present_cols when present_cols exist.
    df = pd.DataFrame({
        'Unified_Date': [pd.Timestamp('2023-01-01'), pd.Timestamp('2023-01-01')],
        'Unified_Oil': [100.0, 150.0],
        'Other': ['A', 'B']
    })
    df_clean = sanitize_profile(df)
    assert len(df_clean) == 1
    assert df_clean.iloc[0]['Unified_Oil'] == 125.0
    assert df_clean.iloc[0]['Other'] == 'A'

if __name__ == "__main__":
    test_check_profile_quality_clean()
    test_check_profile_quality_issues()
    test_sanitize_profile()
    test_check_profile_quality_missing_lines()
    test_sanitize_profile_edge_case()
    print("All QA tests passed!")
