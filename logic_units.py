import pandas as pd # type: ignore
import numpy as np # type: ignore
from typing import Dict, Any, Optional

# ==============================================================================
# CONSTANTS
# ==============================================================================

# Liquid Factors (Base: stb/d)
LIQUID_FACTORS = {
    'stb/d': 1.0,
    'k bbl/d': 1000.0,
    'sm3/d': 6.2898,   # 1 sm3 = 6.2898 bbl
    'M sm3/d': 6289.8,
    'kSm3/d': 6289.8   # Alias for M sm3/d
}

# Gas Factors (Base: mcf/d)
GAS_FACTORS = {
    'scf/d': 0.001,    # To mcf/d
    'mcf/d': 1.0,
    'mmscf/d': 1000.0,
    'sm3/d': 0.035315, # 1 sm3 = 35.315 scf = 0.035315 mcf
    'kSm3/d': 35.315,   # 1000 sm3 = 35.315 mcf
    'M sm3/d': 35315.0  # 1e6 sm3 = 35315 mcf
}

# ==============================================================================
# NORMALIZATION LOGIC
# ==============================================================================

def to_numeric_robust(series: pd.Series, locale: str = 'US') -> pd.Series:
    """
    Converts a series to numeric, handling different locale separators.
    locale='US': 1,000.00
    locale='EU': 1.000,00
    """
    s = series.astype(str).str.strip()
    
    if locale == 'EU':
        # Remove thousands separator (.) and replace decimal (,) with (.)
        s = s.str.replace('.', '', regex=False).str.replace(',', '.', regex=False)
    else:
        # Remove thousands separator (,)
        s = s.str.replace(',', '', regex=False)
        
    return pd.to_numeric(s, errors='coerce').fillna(0.0)

def normalize_profile(df: pd.DataFrame, map_cfg: Dict[str, Any]) -> pd.DataFrame:
    """
    Standardizes dataframe to [Unified_Date, Unified_Oil, Unified_Water, Unified_Gas].
    Converts everything to BASE units (Oil/Water -> stb/d, Gas -> mcf/d).
    """
    if df.empty:
        return pd.DataFrame()

    temp = df.copy()
    
    # Check if already normalized
    if 'Unified_Date' in temp.columns:
        # Even if "normalized", ensure unified columns exist for safety
        for c in ['Unified_Oil', 'Unified_Water', 'Unified_Gas']:
            if c not in temp.columns:
                # Map from legacy names if exists
                legacy_map = {'Unified_Oil': 'Oil_Rate', 'Unified_Water': 'Water_Rate', 'Unified_Gas': 'Gas_Rate'}
                if legacy_map[c] in temp.columns:
                    temp[c] = temp[legacy_map[c]]
                else:
                    temp[c] = 0.0
        return temp[['Unified_Date', 'Unified_Oil', 'Unified_Water', 'Unified_Gas']]

    # 1. Locale & Factors
    locale = map_cfg.get('Number_Format', 'US')
    l_unit = map_cfg.get('Liquid_Unit', 'stb/d')
    g_unit = map_cfg.get('Gas_Unit', 'mcf/d')
    l_factor = LIQUID_FACTORS.get(l_unit, 1.0)
    g_factor = GAS_FACTORS.get(g_unit, 1.0)
    
    skip_n = map_cfg.get('Skip', 0)
    if skip_n > 0:
        temp = temp.iloc[skip_n:]

    # 2. Date Handling
    date_col = map_cfg.get('Date')
    if date_col == "(Index)":
        temp['Unified_Date'] = temp.index
    elif date_col in temp.columns:
        d_fmt = map_cfg.get('Date_Format', None)
        if d_fmt and str(d_fmt).strip():
            temp['Unified_Date'] = pd.to_datetime(temp[date_col], format=str(d_fmt).strip(), errors='coerce')
        else:
            temp['Unified_Date'] = pd.to_datetime(temp[date_col], errors='coerce')
            
        # Fallback to numeric if datetime fails
        if temp['Unified_Date'].isna().all():
            temp['Unified_Date'] = pd.to_numeric(temp[date_col], errors='coerce').fillna(0)
    else:
        return pd.DataFrame()

    # 3. Phase Handling
    # Oil
    col_o = map_cfg.get('Oil')
    if col_o and col_o in temp.columns:
        temp['Unified_Oil'] = to_numeric_robust(temp[col_o], locale) * l_factor
    else:
        temp['Unified_Oil'] = 0.0

    # Water
    col_w = map_cfg.get('Water')
    if col_w and col_w in temp.columns:
        temp['Unified_Water'] = to_numeric_robust(temp[col_w], locale) * l_factor
    else:
        temp['Unified_Water'] = 0.0

    # Gas
    col_g = map_cfg.get('Gas')
    if col_g and col_g in temp.columns:
        temp['Unified_Gas'] = to_numeric_robust(temp[col_g], locale) * g_factor
    else:
        temp['Unified_Gas'] = 0.0

    # Clean & Deduplicate
    clean_df = temp[['Unified_Date', 'Unified_Oil', 'Unified_Water', 'Unified_Gas']].dropna(subset=['Unified_Date'])
    # Convert Unified_Date to datetime if numeric to ensure resampling works later
    if not pd.api.types.is_datetime64_any_dtype(clean_df['Unified_Date']):
        # If it's numeric, we keep it as is, but simulation usually expects datetime or step
        pass

    return clean_df

def parse_availability(val: Any, total_steps: int, start_date: Optional[pd.Timestamp] = None) -> np.ndarray:
    """
    Parses availability input into an array of factors (0.0 to 1.0) of length total_steps.
    Input formats:
    - Scalar (float, int, string): e.g. 0.95, "95%", "0.95"
    - Schedule (string): "date1, date2; val1, val2" e.g. "01-01-2025, 01-01-2026; 90, 95"
    """
    default_arr = np.ones(total_steps, dtype=float)
    
    if val is None: return default_arr
    
    # 1. Scalar Handling
    try:
        if isinstance(val, (int, float)):
            return np.full(total_steps, float(val) if val <= 1.0 else val/100.0)
        
        s_val = str(val).strip()
        if ';' not in s_val:
            # Try scalar parse
            # Handle comma decimal (e.g. "96,0")
            clean_val = s_val.replace('%', '').replace(',', '.')
            f_val = float(clean_val)
            if f_val > 1.0: f_val /= 100.0
            return np.full(total_steps, f_val)
    except:
        pass # Fallthrough to schedule parse

    # 2. Schedule Handling
    # Format: "d1, d2, ... ; v1, v2, ..."
    if ';' in str(val) and start_date is not None:
        try:
            parts = str(val).split(';')
            if len(parts) != 2: return default_arr
            
            d_str = parts[0].strip()
            v_str = parts[1].strip()
            
            dates = [pd.to_datetime(d.strip(), dayfirst=True) for d in d_str.split(',') if d.strip()]
            values = []
            for v in v_str.split(','):
                vf = float(v.strip().replace('%',''))
                if vf > 1.0: vf /= 100.0
                values.append(vf)
                
            if len(dates) != len(values): return default_arr
            
            # Application
            # Sort by date
            sched = sorted(zip(dates, values), key=lambda x: x[0])
            
            arr = np.ones(total_steps, dtype=float)
            
            # Create timestamp index for steps
            # Assuming monthly steps from start_date
            step_dates = pd.date_range(start=start_date, periods=total_steps, freq='MS')
            
            # Apply stepped values
            # Value applies FROM date onwards until next date
            # Default before first date? Assume 1.0 or first value? 
            # Usually strict: 1.0 unless specified. 
            # But let's assume default is 1.0
            
            current_val = 1.0
            
            # Optimization: Vectorized application
            # But loop is fine for simulation scale
            
            # Find intervals
            # If no dates -> 1.0
            # If d1 -> 1.0 until d1 then v1
            
            # Actually, standard behavior: initial value?
            # User request: "01-01-2025, 01-01-2026; 92%, 96%"
            # Implications: 
            # - Before 2025? Maybe 100%? Or 92% backward extended?
            # - Let's assume 1.0 until first date.
            
            for d, v in sched:
                mask = step_dates >= d
                arr[mask] = v
                
            return arr
            
        except Exception as e:
            print(f"Availability Schedule Parse Error: {e}")
            return default_arr
            
    return default_arr
