"""The forms on GitHub and what Grabbit fills in there. Run with: python3 -m unittest discover -s tests"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FORMS = ROOT / ".github/ISSUE_TEMPLATE"


class Help(unittest.TestCase):
    def setUp(self):
        self.app = (ROOT / "Sources/Help.swift").read_text()
        self.bug, self.idea = ((FORMS / name).read_text() for name in ("bug.yml", "idea.yml"))

    def ids(self, form):
        return re.findall(r"^    id: (\S+)$", form, re.M)

    def test_grabbit_and_the_form_have_the_same_fields(self):
        fields = re.search(r"enum Field: String, CaseIterable \{ case ([\w, ]+) \}", self.app)[1].split(", ")
        # Someone has to write what happened. Everything else is filled in.
        self.assertEqual(self.ids(self.bug), ["what", *fields])
        self.assertEqual(self.ids(self.idea), ["idea"])

    def test_the_forms_grabbit_opens_are_there(self):
        self.assertEqual(set(re.findall(r"template=([\w.]+)", self.app)), {"bug.yml", "idea.yml"})

    def test_every_report_is_heard_about_and_says_that_it_is_public(self):
        for form, label in ((self.bug, "bug"), (self.idea, "enhancement")):
            with self.subTest(label=label):
                self.assertIn(f"\nlabels: [{label}]\nassignees: [wiltrus]\n", form)
                self.assertIn("**Everyone can read this page.** Leave out private links, passwords", form)
        self.assertIn("\nblank_issues_enabled: false\n", (FORMS / "config.yml").read_text())

    def test_the_guide_is_where_the_links_go(self):
        self.assertIn('repository + "/blob/main/docs/guide.md"', self.app)
        self.assertIn("/blob/main/docs/guide.md", (FORMS / "config.yml").read_text())
        self.assertTrue((ROOT / "docs/guide.md").is_file())
