import unittest
from locations import match, canonical_address, enhanced_pluto, match_address_points, address_fields, house_variants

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

    def test_queens_address_normalization(self):
        self.assertEqual(canonical_address("99-60 63RD ROAD, 5K"),canonical_address("9960 63 RD."))
        self.assertEqual(canonical_address("107-40 QUEENS BLVD., 16G"),canonical_address("107-40 QUEENS BOULEVARD"))
        self.assertNotEqual(canonical_address("99-60 63 ROAD"),canonical_address("99-60 63 DRIVE"))
        self.assertIn("98-76",house_variants("9876 QUEENS BLVD, 3J"))

    def test_coop_same_block_and_address_only(self):
        lots=[{"bbl":"4021110001","address":"99-60 63 ROAD","latitude":"40.725","longitude":"-73.85"}]
        sales=[{"id":"a","bbl":"4021111002","address":"99-60 63RD ROAD, 5K","property_type":"CO-OP"},
               {"id":"b","bbl":"4021121002","address":"99-60 63RD ROAD, 5K","property_type":"CO-OP"},
               {"id":"c","bbl":"4021111002","address":"99-60 63RD ROAD, 5K","property_type":"VACANT LAND"}]
        self.assertEqual(set(enhanced_pluto(sales,lots,{})),{"a"})
        self.assertEqual(enhanced_pluto(sales,lots,{"a":{}}),{})
        lots.append({**lots[0],"bbl":"4021110002","longitude":"-73.86"})
        self.assertEqual(enhanced_pluto(sales,lots,{}),{})

    def test_addresspoint_exact_zip_and_no_ambiguous_match(self):
        rows=[{"address":"107-40 QUEENS BOULEVARD","zip":"11375","latitude":"40.725","longitude":"-73.85"}]
        sales=[{"id":"a","address":"107-40 QUEENS BLVD., 16G","zip":"11375","property_type":"CO-OP"},
               {"id":"b","address":"107-40 QUEENS BLVD., 16G","zip":"11374","property_type":"CO-OP"},
               {"id":"c","address":"107-42 QUEENS BLVD.","zip":"11375","property_type":"CONDO"}]
        self.assertEqual(set(match_address_points(sales,rows)),{"a"})
        rows.append({**rows[0],"longitude":"-73.86"})
        self.assertEqual(match_address_points(sales,rows),{})

    def test_addresspoint_metadata(self):
        meta={"columns":[{"fieldName":n} for n in ("h_no","st_name","zipcode","borocode","the_geom")]}
        self.assertEqual(address_fields(meta)["house"],"h_no")
        with self.assertRaises(ValueError):
            address_fields({"columns":[]})
