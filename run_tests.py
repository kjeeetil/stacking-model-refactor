import subprocess
import sys
import os

def run_command(command):
    print(f"Running: {' '.join(command)}")
    try:
        result = subprocess.run(command, check=False)
        return result.returncode
    except FileNotFoundError:
        return None

def main():
    print("=== Lightweight Test Framework ===")
    
    # 1. Try running pytest
    # We use sys.executable to ensure we use the same python environment
    print("\nAttempting to run tests with pytest...")
    pytest_code = run_command([sys.executable, "-m", "pytest", "-v"])
    
    if pytest_code is not None:
        if pytest_code == 0:
            print("\n[PASS] All tests passed (pytest)")
        else:
            print(f"\n[FAIL] Some tests failed (pytest exit code: {pytest_code})")
        sys.exit(pytest_code)
        
    # 2. Fallback to unittest
    print("\npytest not found. Falling back to unittest discovery...")
    unittest_code = run_command([sys.executable, "-m", "unittest", "discover", "-p", "test_*.py", "-v"])
    
    if unittest_code is not None:
        if unittest_code == 0:
            print("\n[PASS] All tests passed (unittest)")
            print("\nTIP: Install pytest for better test reporting: pip install pytest")
        else:
            print(f"\n[FAIL] Some tests failed (unittest exit code: {unittest_code})")
        sys.exit(unittest_code)
        
    print("\n[ERROR] Neither pytest nor unittest discovery could be executed.")
    sys.exit(1)

if __name__ == "__main__":
    main()
