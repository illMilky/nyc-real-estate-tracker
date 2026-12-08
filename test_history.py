import unittest
from tracker import reconcile
from history import enrich, property_key

def row(address="100 TEST STREET, 4B", unit="", price="385000", sold="2026-10-01", **extra):
    base = dict(borough="4", neighborhood="FOREST HILLS", block="123", lot="45",
                address=address, apartment_number=unit, sale_price=price, sale_date=sold,
                building_class_category="10 COOPS - ELEVATOR APARTMENTS")
    base.update(extra)
    return base

def snapshot(rows, old=None, revision=1):
    old = old or {}
    sales = reconcile(rows, old, "2026-12-08")
    return {"transactions": sales, "source_revision": revision, **enrich(sales, old, "2026-12-08", revision)}

class HistoryTests(unittest.TestCase):
    def test_exact_apartment_repeat(self):
        out = snapshot([row(), row(address="100 TEST STREET", unit="4B", price="450000", sold="2026-11-01")])
        self.assertEqual(out["transactions"][0]["previous_sale"]["price"], 385000)
        self.assertEqual(out["transactions"][0]["previous_sale"]["price_change"], 65000)
        self.assertEqual(out["change_history"], [])
    def test_different_units(self):
        out = snapshot([row(), row(address="100 TEST STREET, 4C", sold="2026-11-01")])
        self.assertIsNone(out["transactions"][0]["previous_sale"])
    def test_missing_or_conflicting_unit(self):
        out = snapshot([row(address="100 TEST STREET"), row(unit="4C", sold="2026-11-01")])
        self.assertTrue(all(property_key(s) is None for s in out["transactions"]))
    def test_nominal_intervening_transfer(self):
        out = snapshot([row(), row(price="0", sold="2026-10-15"), row(sold="2026-11-01")])
        self.assertIsNone(out["transactions"][0]["previous_sale"])
    def test_same_day_ambiguity(self):
        out = snapshot([row(), row(price="390000"), row(sold="2026-11-01")])
        self.assertIsNone(out["transactions"][0]["previous_sale"])
    def test_price_correction_candidate(self):
        old = snapshot([row()])
        new = snapshot([row(price="399000")], old, 2)
        events = [e for e in new["change_history"] if e["type"] == "POSSIBLE_PRICE_CORRECTION"]
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["before"], 385000)
        self.assertEqual(events[0]["after"], 399000)
    def test_fields_changed(self):
        old = snapshot([row(year_built="1960")])
        new = snapshot([row(year_built="1961")], old, 2)
        self.assertEqual(new["change_history"][0]["changes"]["year_built"], {"before": 1960, "after": 1961})
    def test_no_false_discovery_on_migration(self):
        old = {"source_revision": 1, "transactions": reconcile([row()], {}, "2026-12-07")}
        new = snapshot([row()], old, 1)
        self.assertEqual(new["change_history"], [])
        self.assertEqual(new["transactions"][0]["first_detected"], "2026-12-07")
    def test_archival_and_reappearance(self):
        old = snapshot([row(), row(address="100 TEST STREET, 4C", sold="2026-09-01")])
        new = snapshot([row(address="100 TEST STREET, 4C", sold="2026-09-01")], old, 2)
        self.assertEqual(new["transactions"][0]["record_status"], "ABSENT_REVIEW")
        again = snapshot([row(), row(address="100 TEST STREET, 4C", sold="2026-09-01")], new, 3)
        self.assertEqual(again["transactions"][0]["record_status"], "CURRENT")
        self.assertEqual(again["change_history"][-1]["type"], "REAPPEARED")
    def test_new_discovery(self):
        old = snapshot([row()])
        new = snapshot([row(), row(sold="2026-11-01")], old, 2)
        self.assertEqual(new["latest_change_counts"]["DISCOVERED"], 1)
        self.assertFalse(new["transactions"][0]["baseline"])

if __name__ == "__main__":
    unittest.main()
