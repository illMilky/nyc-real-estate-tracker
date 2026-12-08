import unittest
from parcels import tract_map,index_parcels
class ParcelTests(unittest.TestCase):
    def test_exact_neighborhoods(self):
        rows=[{"boroct2020":"4000001","ntaname":"Forest Hills"},{"boroct2020":"4000002","ntaname":"Rego Park"},{"boroct2020":"4000003","ntaname":"Kew Gardens"},{"boroct2020":"4000004","ntaname":"Kew Gardens Hills"}]
        tracts=tract_map(rows)
        self.assertEqual(len(tracts),3)
        lots=[{"bbl":f"400001000{i}","bct2020":f"400000{i}","address":"TEST","latitude":"40.725","longitude":"-73.85"} for i in range(1,4)]
        self.assertEqual(len(index_parcels(lots,tracts)),3)
        with self.assertRaises(ValueError):index_parcels(lots+[{"bbl":"4000010004","bct2020":"4000004"}],tracts)
    def test_incomplete_scope(self):
        with self.assertRaises(ValueError):tract_map([{"boroct2020":"4000001","ntaname":"Forest Hills"}])
