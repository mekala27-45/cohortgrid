import json, sys, tempfile, unittest
from datetime import date
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from cohortgrid.cohorts import build, period_start
from cohortgrid.evaluate import run_evaluation
from cohortgrid.export import to_html,to_json,to_markdown
from cohortgrid.ingest import IngestError, load, validate
from cohortgrid.sample import sample_events
from cohortgrid.store import RunStore

class CohortTests(unittest.TestCase):
    def test_periods(self):
        self.assertEqual(period_start(date(2026,1,7),"weekly"),date(2026,1,5))
        self.assertEqual(period_start(date(2026,1,7),"monthly"),date(2026,1,1))
    def test_validation(self):
        with self.assertRaises(IngestError): validate([{"date":"2026-01-01"}])
        with self.assertRaises(IngestError): validate([{"user_id":"x","date":"bad"}])
        with self.assertRaises(IngestError): validate([])
    def test_dedupe_and_matrix(self):
        rows=[{"user_id":"a","date":"2026-01-05","event_type":"signup"}]*2+[{"user_id":"a","date":"2026-01-13"}]
        events,dup=validate(rows); r=build(events,dup,"weekly",date(2026,1,28),3)
        self.assertEqual(dup,1); self.assertEqual(r.cells[1].rate,1.0)
    def test_censoring(self):
        r=build(sample_events(),0,"weekly",date(2026,2,12),6)
        self.assertTrue(any(not c.mature and c.rate is None for c in r.cells))
    def test_monthly(self):
        r=build(sample_events(),0,"monthly",date(2026,3,31),3)
        self.assertEqual(r.grain,"monthly"); self.assertTrue(r.weighted)
    def test_segments_and_weighted(self):
        r=build(sample_events(),0,"weekly",date(2026,2,12),6)
        self.assertIn("pro",r.segments); self.assertGreater(r.segments["pro"][1],r.segments["free"][1])
    def test_exports(self):
        r=build(sample_events(),0,"weekly",date(2026,2,12),6)
        self.assertIn("immature",to_markdown(r)); self.assertIn("<table>",to_html(r)); self.assertEqual(json.loads(to_json(r))["users"],136)
    def test_store_hash_only(self):
        events=sample_events(); r=build(events,0,"weekly",date(2026,2,12),6)
        with tempfile.TemporaryDirectory() as d:
            store=RunStore(Path(d)/"runs.db"); h=store.record(events,r)
            self.assertEqual(len(h),64); self.assertEqual(store.count(),1); store.close()
    def test_evaluation(self): self.assertTrue(run_evaluation()["passed"])
    def test_example_loads(self):
        events,dup=load(Path(__file__).resolve().parents[1]/"examples"/"events.csv")
        self.assertGreater(len(events),20); self.assertEqual(dup,0)
    def test_bad_grain(self):
        with self.assertRaises(ValueError): build(sample_events(),0,"daily")
if __name__=="__main__": unittest.main()
