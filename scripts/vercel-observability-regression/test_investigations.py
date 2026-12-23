import unittest
from decimal import Decimal
from investigations import estimate

class InvestigationTests(unittest.TestCase):
    def run_case(self, **kw):
        base=dict(created_on="2026-12-22",verified=True,plus=True,agent_enabled=True,
                  allowance=10,used=0,mode="AUTO",tokens=1000000,provider_cost=Decimal("0.5"),
                  auto_enabled=True,project_selected=True,severity="HIGH")
        return estimate(**(base|kw))
    def test_inclusive_boundary(self):
        self.assertEqual(self.run_case()["charge"],Decimal("0.75"))
    def test_legacy_allowance(self):
        self.assertEqual(self.run_case(created_on="2026-12-21")["state"],"INCLUDED")
    def test_exhausted_legacy(self):
        self.assertEqual(self.run_case(created_on="2026-12-21",used=10)["charge"],Decimal("0.80"))
    def test_manual_and_rerun_not_stopped_by_auto(self):
        for mode in ("MANUAL","RERUN"):
            self.assertEqual(self.run_case(mode=mode,auto_enabled=False)["state"],"ESTIMATE")
    def test_unknown_cohort(self):
        for delta in (dict(created_on=None),dict(verified=False),dict(created_on="bad"),dict(created_on="2026-12-21",allowance=None)):
            self.assertEqual(self.run_case(**delta)["state"],"UNKNOWN_COHORT")
    def test_auto_disabled(self):
        self.assertEqual(self.run_case(auto_enabled=False)["state"],"AUTO_DISABLED_OR_EXCLUDED")
    def test_threshold(self):
        self.assertEqual(self.run_case(severity="MEDIUM")["state"],"AUTO_INELIGIBLE")
        self.assertEqual(self.run_case(severity="MEDIUM",minimum="MEDIUM")["state"],"ESTIMATE")
    def test_unknown_cost(self):
        for delta in (dict(tokens=True),dict(provider_cost=None),dict(provider_cost=Decimal("NaN"))):
            self.assertEqual(self.run_case(**delta)["state"],"UNKNOWN_COST")
    def test_no_prerequisites(self):
        self.assertEqual(self.run_case(agent_enabled=False)["state"],"PREREQUISITES_NOT_ESTABLISHED")
