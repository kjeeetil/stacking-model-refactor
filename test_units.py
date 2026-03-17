import pandas as pd # type: ignore
import logic_io # type: ignore

def test_unit_conversion():
    # Setup Logic IO Factors (already done in logic_io.py import)
    
    # Test Liquid
    # 1 kSm3/d -> 6289.8 stb/d
    cfg = {'Liquid_Unit': 'kSm3/d', 'Gas_Unit': 'kSm3/d', 'Oil': 'Oil', 'Gas': 'Gas', 'Date': 'Date'}
    
    df = pd.DataFrame({
        'Date': [pd.Timestamp('2020-01-01')],
        'Oil': [1.0],
        'Gas': [1.0]
    })
    
    # Manually mimic the logic in logic_io.py (lines 370+)
    # logic_io.py is where the conversion happens inside load_config_file
    # But I can just check the logic_io.LIQUID_FACTORS directly
    
    print("Testing LIQUID_FACTORS...")
    f_liq = logic_io.LIQUID_FACTORS.get('kSm3/d')
    print(f"Factor for kSm3/d (Liq): {f_liq}")
    assert f_liq == 6289.8
    
    print("Testing GAS_FACTORS...")
    f_gas = logic_io.GAS_FACTORS.get('kSm3/d')
    print(f"Factor for kSm3/d (Gas): {f_gas}")
    assert f_gas == 35.315
    
    print("Success!")

def test_normalize_profile_coverage():
    import logic_units

    # Line 99: fallback to numeric when pd.to_datetime fails
    # Let's pass a date column that is completely unparseable as datetime but parseable as numeric
    df1 = pd.DataFrame({'Date': [20200101, 20200102], 'Oil': [1, 2], 'Wat': [0, 0], 'Gas': [0, 0]})
    map_cfg1 = {'Date': 'Date', 'Oil': 'Oil', 'Water': 'Wat', 'Gas': 'Gas', 'Liquid_Unit': 'stb/d', 'Gas_Unit': 'Mscf/d'}
    # Wait, pd.to_datetime([20200101]) will actually parse to 1970-01-01 00:00:00.020200101 unless we use something else.
    # What fails to_datetime but is numeric? Strings like "abc" will fail to_datetime, but they will also fail to_numeric.
    # What about a string like "2020" ? pd.to_datetime("2020") works.
    # How to make to_datetime return all NaNs? errors='coerce'. So a string like "NotADate" -> NaT.
    # Then pd.to_numeric("NotADate", errors='coerce') -> NaN -> fillna(0) -> 0.0.
    df_fail_date = pd.DataFrame({'Date': ['NotADate'], 'Oil': [1]})
    res1 = logic_units.normalize_profile(df_fail_date, map_cfg1)
    assert res1['Unified_Date'].iloc[0] == 0.0

    # Line 109: col_o is not in df or map_cfg
    map_cfg_no_oil = {'Date': 'Date', 'Water': 'Wat', 'Gas': 'Gas', 'Liquid_Unit': 'stb/d', 'Gas_Unit': 'Mscf/d'}
    df_no_oil = pd.DataFrame({'Date': ['2020-01-01'], 'Wat': [0], 'Gas': [0]})
    res2 = logic_units.normalize_profile(df_no_oil, map_cfg_no_oil)
    assert res2['Unified_Oil'].iloc[0] == 0.0

    # Line 138: if not is_datetime64_any_dtype -> pass
    # Since we already generated a numeric date in res1 (0.0), line 138 should be hit when res1 is processed.
    assert not pd.api.types.is_datetime64_any_dtype(res1['Unified_Date'])

def test_parse_availability_coverage():
    import logic_units

    # Lines 170-171: exception in float conversion
    # pass raw that cannot be float, e.g., an object, but then it falls to schedule handling.
    # A string like "invalid" raises ValueError on float("invalid")
    res_err = logic_units.parse_availability("invalid", 5)
    # It should fall through schedule handling and return default_arr (ones)
    assert len(res_err) == 5
    assert res_err[0] == 1.0

    # Line 221: fallthrough after empty schedule
    # raw is a dict but not matching schedule format or empty
    res_dict = logic_units.parse_availability({}, 5)
    assert len(res_dict) == 5
    assert res_dict[0] == 1.0

    # Dict with invalid schedule
    res_dict2 = logic_units.parse_availability({'Random': 123}, 5)
    assert res_dict2[0] == 1.0

if __name__ == "__main__":
    test_unit_conversion()
    test_normalize_profile_coverage()
    test_parse_availability_coverage()
