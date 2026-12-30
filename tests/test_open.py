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


def embed(more="", **post):
    said = html.escape(json.dumps({"post": {"nsfw": False, "created_timestamp": 1797600441693, **post}}))
    return (f'<div id="canonical-url-updater" value="https://www.reddit.com/r/pics/comments/abc123/two_cats/"></div>'
            f'<shreddit-screenview-data data="{said}"></shreddit-screenview-data><a href="https://www.reddit.com/user/Some-One_1/">x</a>'
            f'<h1 class="a">Two &amp; cats</h1>{more}')


class Reddit(unittest.TestCase):
    PICTURE = "https://i.redd.it/8f3kq2xv1z9e1.jpeg"

    def test_a_picture(self):
        page = embed(type="image", url=self.PICTURE)
        self.assertEqual(save.reddit_media(page, ""), [[self.PICTURE]])
        self.assertEqual(save.reddit_words(page, ""), {"uploader": "Some-One_1", "title": "Two & cats", "upload_date": "2026-12-18"})

    def test_a_gallery_in_order_and_each_once(self):
        copy = "https://cf.preview.redd.it/two-cats-v0-{}.jpeg?width=640&amp;crop=smart&amp;s=1"
        shown = "".join(f'<faceplate-img src="{copy.format(x)}"></faceplate-img><img src="{copy.format(x)}">' for x in ("3ltvhkj3qpai1", "9e5clsv3qpai1"))
        found = save.reddit_media(embed(shown, type="gallery", url="https://www.reddit.com/gallery/abc123"), "")
        self.assertEqual([x[0] for x in found], ["https://i.redd.it/3ltvhkj3qpai1.jpeg", "https://i.redd.it/9e5clsv3qpai1.jpeg"])
        self.assertEqual(found[0][1], html.unescape(copy.format("3ltvhkj3qpai1")))

    def test_a_video_in_its_largest_size(self):
        size = lambda n: {"source": {"url": f"https://packaged-media.redd.it/a/pb/{n}p.mp4?s=1&e=2", "bitrateBps": n, "dimensions": {"width": n, "height": n}}}
        player = f'<shreddit-player src="https://v.redd.it/a/HLSPlaylist.m3u8?a=1&amp;v=1" packaged-media-json="%s">'
        both = html.escape(json.dumps({"playbackMp4s": {"permutations": [size(480), size(720), size(220)]}}))
        page = embed(player % both, type="video", url="https://v.redd.it/a")
        self.assertEqual(save.reddit_media(page, ""), [[f"https://packaged-media.redd.it/a/pb/{n}p.mp4?s=1&e=2" for n in (720, 480, 220)]])
        for less in ("", "{", html.escape('{"playbackMp4s": null}')):
            with self.assertRaises(save.Elsewhere) as there:
                save.reddit_media(embed(player % less, type="video", url="https://v.redd.it/a"), "")
            self.assertEqual(str(there.exception), "https://v.redd.it/a/HLSPlaylist.m3u8?a=1&v=1")

    def test_what_it_does_not_show_needs_a_login(self):
        for page in ("<shreddit-app>", embed(type="image", url=self.PICTURE, nsfw=True), embed(type="gallery", url="https://www.reddit.com/gallery/abc123")):
            with self.assertRaises(save.CantRead) as why:
                save.reddit_media(page, "")
            self.assertEqual(save.explain([str(why.exception)], [])[0], "blocked")

    def test_words_only_and_links(self):
        self.assertEqual(save.reddit_media(embed(type="text", url="https://www.reddit.com/r/a/comments/abc123/t/"), ""), [])
        self.assertEqual(save.reddit_media(embed(type="link", url="https://example.com/story"), ""), [])
        with self.assertRaises(save.Elsewhere):
            save.reddit_media(embed(type="link", url="https://www.youtube.com/watch?v=dQw4w9WgXcQ"), "")

    def test_where_it_is(self):
        with mock.patch.object(save, "read_page", return_value=embed(type="image", url=self.PICTURE)) as read:
            self.assertEqual(save.page_address("reddit", "https://www.reddit.com/comments/abc123/"), "https://embed.reddit.com/r/pics/comments/abc123/")
            self.assertEqual(save.page_address("reddit", "https://www.reddit.com/comments/abc123/", True),
                             "https://www.reddit.com/comments/abc123/.json?raw_json=1")
        self.assertEqual(read.call_count, 1)
        with mock.patch.object(save, "read_page", return_value=""):
            self.assertEqual(save.page_address("reddit", "https://www.reddit.com/comments/abc123/"), "https://embed.reddit.com/r/all/comments/abc123/")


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
