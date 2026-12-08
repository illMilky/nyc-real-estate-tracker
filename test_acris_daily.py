import unittest
from datetime import date
from acris_daily import parse_table,deduplicate,validate_range,search,match_documents
from unittest.mock import patch

DAY=date(2026,12,4)
HEADER=["View","Borough","Block","Reel/Pg/File","CRFN","Lot","Partial","Doc Date","Recorded / Filed","Pages","Party1","Party2","Party 3/Other","More Party 1/2 Names","Corrected/Remarks","Doc Amount"]
def row(lot="1006",amount="735,000",recorded="12/4/2026 4:05:13 PM"):
    return ["DET IMG","QUEENS","415","","2026000000001",lot,"ENTIRE LOT","11/17/2026",recorded,"4","synthetic","synthetic","","","",amount]

class AcrisDailyTests(unittest.TestCase):
    def test_multiple_lots_one_deed(self):
        rows=parse_table([HEADER,row(),row("1102")],DAY)
        docs=deduplicate(rows)
        self.assertEqual(len(docs),1)
        self.assertEqual(len(docs[0]["lots"]),2)
        self.assertEqual(docs[0]["document_amount"],"735000")
        self.assertNotIn("synthetic",str(docs))
        self.assertEqual(rows[0]["bbl"],"4004151006")
    def test_zero_and_missing_amount(self):
        self.assertEqual(parse_table([HEADER,row(amount="0")],DAY)[0]["document_amount"],"0")
        self.assertIsNone(parse_table([HEADER,row(amount="")],DAY)[0]["document_amount"])
    def test_wrong_date(self):
        with self.assertRaises(ValueError):parse_table([HEADER,row(recorded="12/5/2026 4:05:13 PM")],DAY)
    def test_conflicting_amounts(self):
        with self.assertRaises(ValueError):deduplicate(parse_table([HEADER,row(),row("1102","1")],DAY))
    def test_pagination(self):
        self.assertEqual(validate_range("Records 1 - 89",89,1),89)
        with self.assertRaises(ValueError):validate_range("Records 1 - 89",88,1)
        with self.assertRaises(ValueError):validate_range("Records 1 - 89",89,90)
    def test_authorization_guard(self):
        with patch.dict("os.environ",{"ACRIS_AUTOMATION_AUTHORIZED":"no"}):
            with self.assertRaisesRegex(RuntimeError,"authorization not confirmed"):search(DAY)

    def test_local_exact_match_preserves_document_total_lots(self):
        docs=deduplicate(parse_table([HEADER,row(),row("1102")],DAY))
        matched,unmatched=match_documents(docs,{"4004151006":{"neighborhood":"FOREST HILLS","address":"TEST"}})
        self.assertEqual(len(matched),1)
        self.assertEqual(matched[0]["total_document_lots"],2)
        self.assertEqual(len(matched[0]["lots"]),1)
        self.assertEqual(unmatched,1)
        self.assertEqual(matched[0]["document_amount"],"735000")
