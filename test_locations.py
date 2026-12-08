import unittest
from locations import match

class LocationTests(unittest.TestCase):
    def test_direct_and_condo_address(self):
        lots=[{"bbl":"4031047501","address":"65-18 AUSTIN STREET","latitude":"40.725","longitude":"-73.85"}]
        sales=[{"id":"a","bbl":"4031047501","address":"OTHER","property_type":"CONDO"},
               {"id":"b","bbl":"4031041205","address":"65-18 AUSTIN ST, 2B","property_type":"CONDO"},
               {"id":"c","bbl":"4031051205","address":"65-18 AUSTIN ST, 2B","property_type":"CONDO"}]
        self.assertEqual(set(match(sales,lots)),{"a","b"})
    def test_ambiguous_address_not_mapped(self):
        lots=[{"bbl":"4031047501","address":"65-18 AUSTIN STREET","latitude":"40.725","longitude":"-73.85"},
              {"bbl":"4031047502","address":"65-18 AUSTIN STREET","latitude":"40.726","longitude":"-73.85"}]
        sales=[{"id":"b","bbl":"4031041205","address":"65-18 AUSTIN ST, 2B","property_type":"CONDO"}]
        self.assertEqual(match(sales,lots),{})
