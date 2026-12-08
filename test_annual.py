import unittest
from annual import discover, parse

HEADER=["BOROUGH","NEIGHBORHOOD","BUILDING CLASS CATEGORY","BLOCK","LOT","ADDRESS","APARTMENT NUMBER","SALE PRICE","SALE DATE"]
def row(area,address="65-18 AUSTIN STREET, 2B",price=300000,unit="",category="09 COOPS - WALKUP APARTMENTS"):
    return [4,area,category,{"FOREST HILLS":3104,"REGO PARK":3105,"KEW GARDENS":3106,"KEW GARDENS HILLS":3107}[area],35,address,unit,price,"2003-08-12"]

class AnnualTests(unittest.TestCase):
    def test_links(self):
        html='<a href="/assets/finance/downloads/sales_queens_03.xls">old</a><a href="/assets/finance/downloads/excel/rolling_sales/sales_2007_queens.xls">legacy</a><a href="/assets/finance/downloads/pdf/09pdf/rolling_sales/sales_2008_queens.xls">legacy</a><a href="/assets/finance/2025/2025_queens.xlsx">new</a><a href="https://example.com/2024_queens.xlsx">bad</a>'
        self.assertEqual(set(discover(html)),{2003,2007,2008,2025})
    def test_exact_area_and_duplicates(self):
        rows=[["report"],HEADER,row("FOREST HILLS"),row("FOREST HILLS"),row("REGO PARK"),row("KEW GARDENS"),row("KEW GARDENS HILLS")]
        data=parse(rows,2003)
        self.assertEqual(len(data["transactions"]),3)
        self.assertEqual(sum(s["source_occurrences"] for s in data["transactions"]),4)
        self.assertEqual(data["rejected_rows"],0)
        self.assertTrue(all(s["property_id"] for s in data["transactions"]))
    def test_missing_year_or_area(self):
        with self.assertRaises(ValueError):parse([HEADER,row("FOREST HILLS")],2003)
        with self.assertRaises(ValueError):parse([HEADER,row("FOREST HILLS"),row("REGO PARK"),row("KEW GARDENS")],2004)
    def test_ambiguous_unit(self):
        data=parse([HEADER,row("FOREST HILLS",unit="3B"),row("REGO PARK"),row("KEW GARDENS")],2003)
        self.assertIsNone(next(s for s in data["transactions"] if s["neighborhood"]=="FOREST HILLS")["property_id"])
