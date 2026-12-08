import unittest
from tracker import normalize, reconcile, classify

def row(**changes):
    return dict(borough="4", neighborhood="FOREST HILLS", block="123", lot="45",
                address="100 TEST STREET 4B", sale_price="385000", sale_date="2026-10-01T00:00:00",
                building_class_category="10 COOPS - ELEVATOR APARTMENTS", **changes)

class TrackerTests(unittest.TestCase):
    def test_coop_identity(self):
        a = normalize(row())
        self.assertEqual(a["property_type"], "CO-OP")
        self.assertEqual(a["bbl"], "4001230045")
        self.assertEqual(a["sale_date"], "2026-10-01")
    def test_duplicate_and_archive(self):
        original = reconcile([row(), row()], {}, "2026-12-07")
        self.assertEqual(len(original), 1)
        self.assertEqual(original[0]["source_occurrences"], 2)
        self.assertTrue(original[0]["baseline"])
        changed = row()
        changed["address"] = "100 TEST STREET 4C"
        updated = reconcile([changed], {"transactions": original}, "2027-01-15")
        self.assertEqual(len(updated), 2)
        active = next(x for x in updated if x["in_current_source"])
        self.assertFalse(active["baseline"])
        self.assertEqual(active["first_detected"], "2027-01-15")
        archived = next(x for x in updated if not x["in_current_source"])
        self.assertEqual(archived["first_detected"], "2026-12-07")
    def test_nominal(self):
        a = row()
        a["sale_price"] = "0"
        self.assertEqual(normalize(a)["price_flag"], "NOMINAL / REVIEW")
    def test_classification(self):
        self.assertEqual(classify("01 ONE FAMILY DWELLINGS"), "SINGLE FAMILY")
        self.assertEqual(classify("13 CONDOS - ELEVATOR APARTMENTS"), "CONDO")

if __name__ == "__main__":
    unittest.main()
