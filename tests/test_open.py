"""What sites show to anyone: posts Reddit lets others show and podcasts."""
import html
import importlib.util
import json
import subprocess
import sys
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


class Podcasts(unittest.TestCase):
    PAGE = '<link rel="alternate" type="application/rss+xml" href="https://feeds.example.com/a.xml">'
    ITEM = "<item><title><![CDATA[{0} & more]]></title><link>https://www.example.com/{0}</link><pubDate>{1}</pubDate><enclosure url=\"{2}\" type=\"audio/mpeg\"/></item>"

    def feed(self, *items, about="https://example.com/show/"):
        return f'<rss xmlns:itunes="x"><channel><title>A</title><link>{about}</link>' + "".join(self.ITEM.format(*x) for x in items) + "</channel></rss>"

    def named(self, url, feed, page=PAGE):
        with mock.patch.object(save, "read_page", return_value=feed), mock.patch.object(save, "is_local", lambda host: host.startswith("192.")):
            return save.episode_named_by(page, url)

    TWO = (("old", "Mon, 01 Dec 2025 10:00:00 GMT", "https://cdn.example.com/old.mp3?a=1&amp;b=2"),
           ("new", "Wed, 30 Dec 2026 10:00:00 +0100", "http://cdn.example.com/new.mp3"))

    def test_the_newest_for_the_show_and_the_right_one_for_an_episode(self):
        show = "https://www.example.com/show"
        self.assertEqual(self.named(show, self.feed(*self.TWO)), "https://cdn.example.com/new.mp3#grabbit-from=" + quote(show, safe="")
                         + "&grabbit-name=new%20%26%20more&grabbit-latest")
        self.assertEqual(self.named("https://example.com/old/?x=1", self.feed(*self.TWO)), "https://cdn.example.com/old.mp3?a=1&b=2#grabbit-from="
                         + quote("https://example.com/old/?x=1", safe="") + "&grabbit-name=old%20%26%20more")
        self.assertIn("new.mp3", self.named("https://example.com/", self.feed(*self.TWO, about="x")))

    def test_never_the_sound_of_another_page(self):
        self.assertEqual(self.named("https://example.com/about", self.feed(*self.TWO)), "")
        self.assertEqual(self.named("https://example.com/show", self.feed(*self.TWO).replace("itunes", "x")), "")  # The news of a site.
        self.assertEqual(self.named("https://example.com/show", self.feed(("a", "", "https://192.168.1.1/a.mp3"))), "")
        self.assertEqual(self.named("https://example.com/show", self.feed()), "")
        self.assertEqual(self.named("https://example.com/show", self.feed(*self.TWO), self.PAGE.replace("https://feeds.example.com", "https://192.168.1.1")), "")

    def test_pages_told_apart_by_what_comes_after_the_question_mark(self):
        one, two = (("1", "Mon, 01 Dec 2025 10:00:00 GMT", "https://cdn.example.com/1.mp3"), ("2", "Wed, 30 Dec 2026 10:00:00 GMT", "https://cdn.example.com/2.mp3"))
        site = lambda path, about="https://example.com/show": self.feed(one, two, about=about).replace("https://www.example.com/", "https://www.example.com/" + path)
        for path in ("episode?id=", "?p="):
            for number in "12":
                found = self.named(f"https://example.com/{path}{number}&utm_source=x", site(path))
                self.assertTrue(found.startswith(f"https://cdn.example.com/{number}.mp3#") and save.LATEST not in found, found)
            self.assertEqual(self.named(f"https://example.com/{path}9", site(path, "https://example.com/")), "")  # Too old for the list.
        found = self.named("https://example.com/", site("?p="))
        self.assertTrue(found.startswith("https://cdn.example.com/2.mp3#") and found.endswith(save.LATEST), found)

    def test_every_episode_leads_to_the_page_of_the_podcast(self):
        feed = self.feed(*self.TWO).replace("https://www.example.com/old", "https://example.com/show").replace("https://www.example.com/new", "https://example.com/show")
        found = self.named("https://example.com/show", feed)
        self.assertTrue(found.startswith("https://cdn.example.com/new.mp3#") and found.endswith(save.LATEST), found)

    def test_the_picture_of_a_piece_of_news_is_no_episode(self):
        self.assertEqual(self.named("https://example.com/show", self.feed(("a", "", "https://cdn.example.com/a.jpg")).replace("audio/mpeg", "image/jpeg")), "")

    def test_a_list_made_to_keep_grabbit_busy(self):
        many, item = 100_000, self.ITEM.format("a", "", "https://cdn.example.com/a.mp3")
        run = """if 1:
            import sys; sys.path.insert(0, sys.argv[1]); import save
            save.read_page, save.is_local = lambda url: sys.stdin.read(), lambda host: False
            print(save.episode_named_by(sys.argv[2], "https://www.example.com/a"))"""
        for feed in ("itunes" + "<link>" * many + item, "itunes<link>" + "<![CDATA[" * many + "</link>" + item, "itunes" + item.replace("<title>", "<title>" * many).replace("</title>", "")):
            out = subprocess.run([sys.executable, "-Bc", run, str(ROOT), self.PAGE], input=feed, capture_output=True, text=True, timeout=10)
            self.assertTrue(out.stdout.startswith("https://cdn.example.com/a.mp3#"), out)

    def test_a_film_on_a_page_that_has_a_podcast_too(self):
        page, still = "https://news.example.com/", "https://cdn.example.com/still.jpg"
        latest = "https://cdn.example.com/new.mp3#grabbit-from=" + quote(page, safe="") + "&grabbit-name=a" + save.LATEST
        with mock.patch.multiple(save, is_local=lambda host: False, video_named_by=lambda url: latest), mock.patch.object(save, "download", side_effect=lambda post: (
                save.result(False, "x", reason="unsupported") if post["methods"] == ["video"] else save.result(True, "Saved 1", [post["media"]]))):
            got = lambda more: save.save_post(page + "#grabbit-from=" + quote(page, safe="") + more)["files"]
            self.assertEqual(got("&grabbit-length=30.00&grabbit-image=" + quote(still, safe="")), [still])
            self.assertEqual(got("&grabbit-length=30.00"), [])
            self.assertEqual(got(""), ["https://cdn.example.com/new.mp3"])

    def test_apple_podcasts(self):
        show, link = "https://podcasts.apple.com/no/podcast/the-daily/id1200361736", "https://podcasts.apple.com/no/podcast/x/id1200361736?i={}&uo=4"
        found = json.dumps({"results": [{"kind": "podcast", "releaseDate": "2027"}, *(
            {"kind": "podcast-episode", "releaseDate": f"2026-12-{n}T11:00:00Z", "trackViewUrl": link.format(n)} for n in (28, 30, 29))]})
        with mock.patch.object(save, "read_page", return_value=found) as read:
            self.assertEqual(save.newest_episode(show), link.format(30))
            self.assertIn("id=1200361736&country=no&", read.call_args[0][0])
        with mock.patch.object(save, "read_page", side_effect=AssertionError("must not ask")):
            for other in (show + "?i=1", "https://podcasts.apple.com/no/charts", "https://example.com/podcast/id1"):
                self.assertEqual(save.newest_episode(other), "")
        for nothing in ("", "[]", '{"results": []}'):
            with mock.patch.object(save, "read_page", return_value=nothing):
                self.assertEqual(save.newest_episode(show), "")

    def test_it_says_that_it_is_the_newest(self):
        with mock.patch.object(save, "newest_episode", return_value="https://podcasts.apple.com/us/podcast/id12?i=345"), \
                mock.patch.object(save, "download", side_effect=lambda post: save.result(True, "Saved 1 from Apple Podcasts to Sounds")) as got:
            out = save.save_post("https://podcasts.apple.com/us/podcast/a-show/id12")
            self.assertEqual((out["message"], out["reason"]), ("Saved 1 from Apple Podcasts to Sounds. This is the newest episode.", "first"))
            self.assertEqual(got.call_args[0][0]["key"], "ApplePodcasts_345")
            self.assertNotIn("newest", save.save_post("https://podcasts.apple.com/us/podcast/a-show/id12?i=345")["message"])


class Sound(unittest.TestCase):
    def test_the_cover_of_an_album_at_the_internet_archive(self):
        page, cover = "https://archive.org/details/gd77", "https://archive.org/services/img/gd77"
        link = cover + "#grabbit-from=" + quote(page, safe="") + "&grabbit-picture"
        with mock.patch.object(save, "ONLY_SOUND", True), mock.patch.object(save, "is_local", return_value=False), \
                mock.patch.object(save, "download", side_effect=lambda post: save.result(True, post["media"])):
            self.assertEqual(save.download_alone(save.generic(link))["message"], page)
            self.assertEqual(save.download_alone(save.generic(link.replace("details", "about")))["reason"], "nosound")


if __name__ == "__main__":
    unittest.main()
