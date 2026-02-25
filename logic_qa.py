import pandas as pd
import numpy as np
from typing import Dict, Any, List

def check_profile_quality(df: pd.DataFrame) -> Dict[str, Any]:
    """
    Analyzes a normalized profile dataframe for quality issues.
    Expected columns: Unified_Date, Unified_Oil, Unified_Water, Unified_Gas
    """
    report = {
        'status': 'OK',
        'issues': [],
        'details': {}
    }

    if df.empty:
        report['status'] = 'Empty'
        return report

    # 1. Check for Negative Values
    neg_cols = []
    for col in ['Unified_Oil', 'Unified_Water', 'Unified_Gas']:
        if col in df.columns:
            if (df[col] < -1e-6).any(): # Use small epsilon for float comparison
                count = (df[col] < -1e-6).sum()
                neg_cols.append(f"{col} ({count})")
    
    if neg_cols:
        report['issues'].append('Negative Values')
        report['details']['negative_values'] = neg_cols

    # 2. Check for Duplicate Dates
    if 'Unified_Date' in df.columns:
        if df['Unified_Date'].duplicated().any():
            count = df['Unified_Date'].duplicated().sum()
            report['issues'].append('Duplicate Dates')
            report['details']['duplicate_dates'] = count

        # 3. Check for Non-Monotonic Dates
        # Drop NaT before checking monotonic to avoid issues
        valid_dates = df['Unified_Date'].dropna()
        if not valid_dates.is_monotonic_increasing:
            report['issues'].append('Unsorted Dates')
            report['details']['unsorted_dates'] = True

        # 4. Check for NaT/NaN Dates
        if df['Unified_Date'].isna().any():
             count = df['Unified_Date'].isna().sum()
             report['issues'].append('Invalid Dates')
             report['details']['invalid_dates'] = count
    
    # 5. Check for NaN Rates
    nan_cols = []
    for col in ['Unified_Oil', 'Unified_Water', 'Unified_Gas']:
        if col in df.columns:
            if df[col].isna().any():
                count = df[col].isna().sum()
                nan_cols.append(f"{col} ({count})")
    
    if nan_cols:
        report['issues'].append('NaN Values')
        report['details']['nan_values'] = nan_cols

    if report['issues']:
        report['status'] = 'Issues Found'

    return report

def get_sanitization_plan(report: Dict[str, Any]) -> List[str]:
    """
    Generates a human-readable plan for sanitization based on the report.
    """
    plan = []
    if not report.get('issues'):
        return ["No critical issues found. Sanitization will ensure standard formatting (Sorting, Fill NaNs)."]

    details = report.get('details', {})

    if 'Invalid Dates' in report['issues']:
         count = details.get('invalid_dates', 0)
         plan.append(f"Drop {count} rows with invalid dates")

    if 'Unsorted Dates' in report['issues']:
        plan.append("Sort profile by Date")

    if 'Duplicate Dates' in report['issues']:
        count = details.get('duplicate_dates', 0)
        plan.append(f"Merge {count} duplicate dates by averaging values")

    if 'NaN Values' in report['issues']:
        cols = ", ".join(details.get('nan_values', []))
        plan.append(f"Fill NaN values with 0 in: {cols}")

    if 'Negative Values' in report['issues']:
        cols = ", ".join(details.get('negative_values', []))
        plan.append(f"Set negative values to 0 in: {cols}")

    return plan

def sanitize_profile(df: pd.DataFrame) -> pd.DataFrame:
    """
    Applies sanitization steps to the dataframe.
    """
    df_clean = df.copy()

    # 1. Drop Invalid Dates
    if 'Unified_Date' in df_clean.columns:
        df_clean = df_clean.dropna(subset=['Unified_Date'])

    # 2. Sort by Date
    if 'Unified_Date' in df_clean.columns:
        df_clean = df_clean.sort_values('Unified_Date')

    # 3. Handle Duplicates (Average)
    if 'Unified_Date' in df_clean.columns:
         # Group by date and mean
         # We need to include all numeric columns that we want to preserve
         numeric_cols = ['Unified_Oil', 'Unified_Water', 'Unified_Gas']
         present_cols = [c for c in numeric_cols if c in df_clean.columns]
         
         # Also keep 'Availability_Raw' if present?
         # If duplicates exist, availability might be ambiguous. 
         # logic_units.parse_availability handles aligning by date, so if we merge dates, we might lose availability info if it's row-based.
         # But usually availability is separate. 
         # Let's keep first for non-numeric columns?
         
         if present_cols:
             agg_dict = {c: 'mean' for c in present_cols}
             # For other columns, keep 'first'
             other_cols = [c for c in df_clean.columns if c not in present_cols and c != 'Unified_Date']
             for c in other_cols:
                 agg_dict[c] = 'first'
                 
             df_clean = df_clean.groupby('Unified_Date', as_index=False).agg(agg_dict)
    
    # 4. Fill NaNs
    # Only fill rate columns with 0
    rate_cols = ['Unified_Oil', 'Unified_Water', 'Unified_Gas']
    for col in rate_cols:
        if col in df_clean.columns:
            df_clean[col] = df_clean[col].fillna(0.0)

    # 5. Clip Negatives
    for col in rate_cols:
        if col in df_clean.columns:
            df_clean[col] = df_clean[col].clip(lower=0.0)

    return df_clean
