import unittest
import pandas as pd # type: ignore
import numpy as np # type: ignore
from logic_units import parse_availability # type: ignore

class TestAvailability(unittest.TestCase):
    def test_scalar_availability(self):
        # Case 1: Simple scalar float
        val = 0.95
        res = parse_availability(val, total_steps=10)
        self.assertTrue(np.allclose(res, 0.95))
        self.assertEqual(len(res), 10)

    def test_scalar_string_availability(self):
        # Case 2: String representation of scalar
        val = "0.95"
        res = parse_availability(val, total_steps=10)
        self.assertTrue(np.allclose(res, 0.95))

    def test_percent_string_availability(self):
        # Case 3: Percentage string
        val = "95%"
        res = parse_availability(val, total_steps=10)
        self.assertTrue(np.allclose(res, 0.95))

    def test_schedule_availability(self):
        # Case 4: Date-based schedule
        # Format: "d1, d2; v1, v2"
        # We need a start date. The simulation logic usually tracks steps from a Project Start Date.
        # But parse_availability needs context. 
        # Actually logic_units shouldn't know about simulation steps directly if it's just parsing.
        # But to generate the array we need time basis.
        
        # Let's adjust design: parse_availability returns a callable or a structured object, 
        # and a separate function applies it to a timeline.
        
        pass 

if __name__ == '__main__':
    unittest.main()
