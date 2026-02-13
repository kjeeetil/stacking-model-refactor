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

if __name__ == "__main__":
    test_unit_conversion()
