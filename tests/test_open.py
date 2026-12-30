"""What sites show to anyone: posts Reddit lets others show and podcasts."""
import html
import importlib.util
import json
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("grabbit_save", ROOT / "save.py")
save = importlib.util.module_from_spec(spec)
spec.loader.exec_module(save)


class LinkedIn(unittest.TestCase):
    def test_who_wrote_it(self):
        post = {"@type": "SocialMediaPosting", "author": {"name": "NASA"}, "articleBody": "2027 is near", "datePublished": "2026-12-16T18:00:00Z"}
        other = {"@type": "DiscussionForumPosting", "author": {"name": "Someone else"}}
        page = "".join(f'<script type="application/ld+json">{json.dumps(x)}</script>' for x in (post, other))
        self.assertEqual(save.linkedin_words(page, ""), {"uploader": "NASA", "description": "2027 is near", "upload_date": "2026-12-16T18:00:00Z"})
        self.assertEqual(save.linkedin_words("<html>", ""), {})
        for site, credit in (("linkedin", "NASA / LinkedIn"), ("threads", "@NASA / Threads")):
            post = {"site": json.loads((ROOT / f"sites/{site}.json").read_text()), "source": "https://example.com/"}
            self.assertEqual(save.known_about(post, "/nowhere", "p", [Path("a.jpg")], "NASA")[Path("a.jpg")]["credit"], credit)


if __name__ == "__main__":
    unittest.main()
