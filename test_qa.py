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

    # Check values for 2023-01-01
    row0 = clean_df.iloc[0]
    assert row0['Unified_Oil'] == 50.0
    assert row0['Unified_Gas'] == 15.0

    # Check row 1 (2023-01-02)
    assert clean_df.iloc[1]['Unified_Gas'] == 0.0



def test_check_profile_quality_empty():
    report = check_profile_quality(pd.DataFrame())
    assert report['status'] == 'Empty'

def test_check_profile_quality_invalid_dates():
    df = pd.DataFrame({
        'Unified_Date': [pd.NaT],
        'Unified_Oil': [100.0],
        'Unified_Water': [0.0],
        'Unified_Gas': [50.0]
    })
    report = check_profile_quality(df)
    assert 'Invalid Dates' in report['issues']

    plan = get_sanitization_plan(report)
    assert any('Drop' in p for p in plan)

def test_sanitize_profile_other_cols():
    df = pd.DataFrame({
        'Unified_Date': [pd.Timestamp('2023-01-01'), pd.Timestamp('2023-01-01')],
        'Unified_Oil': [100.0, 150.0],
        'Other_Col': ['A', 'B']
    })
    clean_df = sanitize_profile(df)
    assert len(clean_df) == 1
    assert clean_df['Other_Col'].iloc[0] == 'A'


if __name__ == '__main__':
    test_check_profile_quality_clean()
    test_check_profile_quality_issues()
    test_sanitize_profile()
    print('All QA tests passed!')
