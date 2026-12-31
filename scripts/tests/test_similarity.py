"""Synthetic checks for the source-grounded incident matcher."""
import copy
from pathlib import Path
import sys
import unittest

from similarity import prepare, similar


DEFAULT = "Missing component cost after ERP release cutoff in MY"


def record(key, title=DEFAULT, when="2025-03-02", status="resolved", **kwargs):
    return dict({"id": "jira:" + key, "source": key, "title": title, "text": "",
                 "when": when, "status": status, "tickets": [key]}, **kwargs)


class SimilarityTests(unittest.TestCase):
    def setUp(self):
        self.new = record("OPS-202", when="2025-03-03T18:00:00Z", status="open")

    def test_mechanism_beats_symptom(self):
        near = record("OPS-11", title="Cost missing in ERP MY", text="A component was absent after the release cut-off")
        far = record("OPS-12", title="Cost missing in ERP MY", text="A component was absent after the mapping change")
        suggestions = similar(self.new, [far, near])
        self.assertEqual([r["source"] for r in suggestions], ["OPS-11", "OPS-12"])
        self.assertIn("cutoff", suggestions[0]["matched"])
        self.assertNotIn("cutoff", suggestions[1]["matched"])
        self.assertIn("mapping", str(suggestions[1]["differences"]))
        self.assertNotIn("text", suggestions[0])

    def test_no_representations_of_target_or_duplicate_issue(self):
        data = [record("OPS-202"), record("OPS-2", tickets=["ops-202"]),
                record("OPS-3", title="Re: [OPS-202] " + DEFAULT),
                record("OPS-4", source="ops-202"), record("OPS-5", id=self.new["id"])]
        self.assertEqual(similar(self.new, data), [])
        a = record("OPS-6")
        b = record("OPS-7", tickets=["ops-6"], status="reference", source="sample.txt")
        c = record("OPS-8", source="OPS-6")
        self.assertEqual(len(similar(self.new, [b, c, a], 4)), 1)

    def test_chronology(self):
        forbidden = ["", "June", "2025-03-03", "2025-03-04", "2025-03-03T18:00:00Z",
                     "2025-03-03T14:00:00-05:00", "2025-03-03T18:00:00.001Z"]
        self.assertEqual(similar(self.new, [record(f"OPS-{i}", when=t) for i, t in enumerate(forbidden)]), [])
        old = record("OPS-55", when="2025-03-04T00:01:30+08:00")
        self.assertEqual(similar(self.new, [old])[0]["source"], old["source"])
        self.assertEqual(similar(record("OPS-60", when=""), [old]), [])
        self.assertEqual(similar(record("OPS-61", when="2025-03-03"), [old]), [])

    def test_scope_flags(self):
        target = record("OPS-500", "MY ERP PROD component cost missing", when="2025-04-01")
        prior = record("OPS-303", "SG CRM UAT component cost blank")
        one, = similar(target, [prior])
        self.assertIn("prod", str(one["differences"]))
        self.assertIn("uat", str(one["differences"]))
        self.assertIn("MY", str(one["differences"]))
        self.assertIn("SG", str(one["differences"]))
        self.assertIn("crm", str(one["differences"]))
        self.assertEqual(one["title"], prior["title"])

    def test_no_weak_matches(self):
        for title in ("ERP missing information in MY", "CRM quote price missing in MY",
                      "Please check urgent issue", "ERP cost issue", "MY missing quote price after release"):
            with self.subTest(title=title):
                self.assertEqual(similar(self.new, [record("OPS-111", title)]), [])
        self.assertEqual(similar(self.new, []), [])

    def test_other_subjects_match_on_the_title(self):
        title = "Finance user cannot open the month-end report"
        new = record("OPS-300", title, when="2025-04-03T08:00:00Z", status="open")
        prior = record("OPS-31", title, text="The report role was not carried over.")
        hit, = similar(new, [prior])
        self.assertEqual(hit["source"], "OPS-31")
        self.assertEqual(hit["matched"], ["cannot", "finance", "month-end", "open"])
        for weak in ("Finance team asks for a new report", "Cannot open the door badge reader report",
                     "Please check the month-end closing", "User cannot log in", "Report request",
                     "Finance user cannot open the year-end report"):
            with self.subTest(title=weak):
                self.assertEqual(similar(new, [record("OPS-32", weak)]), [])

    def test_bilingual(self):
        prior = record("OPS-88", "ERP 组件成本缺失，马来西亚发布截止后")
        self.assertIn("cost", similar(self.new, [prior])[0]["matched"])
        new = record("OPS-89", "历史定价日期未显示渠道价", when="2025-03-05")
        old = record("OPS-90", "historical pricing date returns a blank channel price")
        self.assertEqual(set(similar(new, [old])[0]["matched"]), {"pricedate", "historical", "channel", "price", "missing"})

    def test_technical_ids(self):
        target = record("OPS-101", "Missing feed part AX53219", when="2025-04-03")
        prior = record("OPS-10", "feed AX53219 delayed")
        other = record("OPS-12", "feed part BX55301 missing")
        self.assertEqual(similar(target, [other, prior])[0]["source"], prior["source"])
        table = record("OPS-102", "STALE workshop.audit_log after a refresh", when="2025-04-03")
        history = record("OPS-30", "workshop.audit_log refresh failure")
        self.assertIn("workshop.audit_log", similar(table, [history])[0]["matched"])

    def test_determinism_and_limits(self):
        cases = [record(f"OPS-{n}", status="resolved" if n==2 else "open") for n in range(8)]
        copy_before = copy.deepcopy(cases)
        idx = prepare(cases)
        self.assertEqual(len(similar(self.new, idx)), 3)
        self.assertEqual(similar(self.new, idx, 1)[0]["source"], "OPS-2")
        self.assertEqual(similar(self.new, idx, 0), [])
        self.assertEqual(similar(self.new, reversed(cases)), similar(self.new, idx))
        self.assertEqual(cases, copy_before)


if __name__ == "__main__":
    unittest.main()
