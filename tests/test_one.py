"""One picture of a post at a time, when "Save every picture in a post" is off in Settings.
Run with: python3 -m unittest discover -s tests"""
import importlib.util
import io
import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import quote

HOME = tempfile.TemporaryDirectory(prefix="grabbit-home-")  # No test may find a login in a browser on this Mac.
os.environ["HOME"] = HOME.name
ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("save_one", ROOT / "save.py")
save = importlib.util.module_from_spec(spec)
spec.loader.exec_module(save)

ON = {"details": False, "commonPictures": False}  # No wholePosts, as in a file from 0.9.0.
OFF = {**ON, "wholePosts": False}


def at(post, place=None, shown=None, video=False):
    """The link capture.js gives for a picture in a post."""
    return (post + save.FROM_PAGE + quote(post, safe="") + "&grabbit-one" + (f"={place}" if place else "")
            + ("&grabbit-video" if video else "") + ("&grabbit-image=" + quote(shown, safe="") if shown else ""))


# For each site: a post, the addresses its files have in the list, and what the page showed for some of them, by its place.
# All from real posts. Those of a video are its still.
SITES = {
    "x": ("https://x.com/oshtru/status/1577855540407197696",
          ["https://pbs.twimg.com/media/FeWrKrMaYAELAxK?format=jpg&name=orig",
           "https://video.twimg.com/ext_tw_video/1577855447914409984/pu/vid/720x900/Dn3XhZkvCK_gMg0d.mp4?tag=12"],
          {1: "https://pbs.twimg.com/media/FeWrKrMaYAELAxK?format=jpg&name=360x360",
           2: "https://pbs.twimg.com/ext_tw_video_thumb/1577855447914409984/pu/img/5V20pjPHBu3nz6jb.jpg"}),
    "bluesky": ("https://bsky.app/profile/theonion.com/post/3n5dq3lamd22r",
                ["https://inkcap.us-east.host.bsky.network/xrpc/com.atproto.sync.getBlob?did=did:plc:a4pqq234yw7fqbddawjo7y35&cid=" + cid
                 for cid in ("bafkreifsx7jw2pbeaiwxohxrah5dzxq77aimh", "bafkreieuzqwhhrue53j7tbkqwd73ohzwb2o3fuayvijmpfzzcfderr3x2e",
                             "bafkreie6idvdk3zf5azrso3aa47eokqasdhu6ckcztn4w6neze2hph6sxe")],
                {n: "https://cdn.bsky.app/img/feed_thumbnail/plain/did:plc:a4pqq234yw7fqbddawjo7y35/" + cid for n, cid in (
                    (2, "bafkreieuzqwhhrue53j7tbkqwd73ohzwb2o3fuayvijmpfzzcfderr3x2e"),
                    (3, "bafkreie6idvdk3zf5azrso3aa47eokqasdhu6ckcztn4w6neze2hph6sxe"))}),
    "instagram": ("https://www.instagram.com/p/DgqSvVqn29N/",
                  ["https://scontent.cdninstagram.com/v/t51.82787-15/946301959_18676285936049152_8966813607639299285_n.jpg?stp=dst-jpg_e35",
                   "https://scontent.cdninstagram.com/v/t51.82787-15/948791045_18676285945049152_7771956880178757902_n.jpg?stp=dst-jpg_e35",
                   "https://scontent.cdninstagram.com/v/t51.82787-15/944853496_18676285960049152_505696052745618775_n.jpg?stp=dst-jpg_e35"],
                  {2: "https://instagram.fosl3-2.fna.fbcdn.net/v/t51.82787-15/948791045_18676285945049152_7771956880178757902_n.jpg?stp=dst-jpg_e35_tt6",
                   3: "https://instagram.fosl3-2.fna.fbcdn.net/v/t51.82787-15/944853496_18676285960049152_505696052745618775_n.jpg?stp=dst-jpg_e35_tt6"}),
    "facebook": ("https://www.facebook.com/NASA/posts/1711555837006452",
                 ["https://scontent.fosl3-2.fna.fbcdn.net/v/t39.99422-6/934423505_1192640456611635_7301641737301951464_n.png?ctp=s1080x1350",
                  "https://scontent.fosl3-2.fna.fbcdn.net/v/t39.99422-6/933003923_2352634711977303_2851530888492056972_n.png?ctp=s1080x1350",
                  "https://scontent.fosl3-1.fna.fbcdn.net/v/t39.99422-6/939641125_1722131782771031_3144448033486445087_n.png?ctp=s1080x1350"],
                 {2: "https://scontent.fosl3-2.fna.fbcdn.net/v/t39.99422-6/933003923_2352634711977303_2851530888492056972_n.png?ctp=p960x960"}),
    "tiktok": ("https://www.tiktok.com/@nasa/photo/7720719284049022221",
               ["https://p16-common-sign.tiktokcdn-eu.com/tos-maliva-i-photomode-us/986af90ed8f343aaa3d41b71ec2bb73d~tplv-photomode-image.jpeg?dr=1",
                "https://p16-common-sign.tiktokcdn-eu.com/tos-maliva-i-photomode-us/7a05f100e43047a48fa66e10ba2d93b1~tplv-photomode-image.jpeg?dr=1",
                "https://sf19-music.tiktokcdn-eu.com/obj/tos-alisg-ve-2774/oIi4oBM1lQDfgNCXI5YtBlqjVQFVZIoEgEi1fb.mp3"],
               {2: "https://p19-common-sign.tiktokcdn-us.com/tos-maliva-i-photomode-us/7a05f100e43047a48fa66e10ba2d93b1~tplv-photomode-image.webp?x=2"}),
    "artstation": ("https://www.artstation.com/artwork/V8G8Wn",
                   ["https://cdna.artstation.com/p/assets/images/images/105/035/100/8k/kim-jaehyun-261009-insideofcave-s.jpg?1797863414",
                    "https://cdnb.artstation.com/p/assets/images/images/105/035/107/8k/kim-jaehyun-261012-swimmingriver-s.jpg?1797863422",
                    "https://cdna.artstation.com/p/assets/images/images/105/035/112/8k/kim-jaehyun-261019-soldiersredcliff-s.jpg?1797863429"],
                   {2: "https://cdnb.artstation.com/p/assets/images/images/105/035/107/large/kim-jaehyun-261012-swimmingriver-s.jpg?1797863422",
                    3: "https://cdna.artstation.com/p/assets/images/images/105/035/112/medium/kim-jaehyun-261019-soldiersredcliff-s.jpg?1797863429"}),
    "behance": ("https://www.behance.net/gallery/260159335",
                ["https://mir-s3-cdn-cf.behance.net/project_modules/source/f3394f260159335.6b252e705440d.gif",
                 "https://mir-s3-cdn-cf.behance.net/project_modules/source/8d718c260159335.6b252e7055de8.png",
                 "https://mir-s3-cdn-cf.behance.net/project_modules/source/3d4386260159335.6b252e7055111.png"],
                {2: "https://mir-s3-cdn-cf.behance.net/project_modules/max_1200_webp/8d718c260159335.6b252e7055de8.png",
                 3: "https://mir-s3-cdn-cf.behance.net/project_modules/1400/3d4386260159335.6b252e7055111.png"}),
    "pinterest": ("https://www.pinterest.com/pin/12345/",
                  ["https://i.pinimg.com/originals/6b/3a/86/6b3a867456658a07571e9da93b79bc89.jpg",
                   "https://i.pinimg.com/originals/9d/bf/cd/9dbfcddbe56af32c187ebd71a9f328ca.jpg"],
                  {2: "https://i.pinimg.com/736x/9d/bf/cd/9dbfcddbe56af32c187ebd71a9f328ca.jpg"}),
    "mastodon": ("https://mastodon.social/@Gargron/117836567239385294",
                 ["https://files.mastodon.social/media_attachments/files/117/836/557/294/048/487/original/4b416626df68670c.jpeg",
                  "https://files.mastodon.social/media_attachments/files/117/836/557/295/775/558/original/42fe06f0e16a1403.jpeg"],
                 {2: "https://files.mastodon.social/media_attachments/files/117/836/557/295/775/558/small/42fe06f0e16a1403.jpeg"}),
    "linkedin": ("https://www.linkedin.com/feed/update/urn:li:activity:7539091194685865985/",
                 ["https://media.licdn.com/dms/image/v2/D4E10AQGXSnkbc0PDyQ/image-shrink_1280/B4EaKA7fe5KEAc-/0/1797459409506?e=2",
                  "https://media.licdn.com/dms/image/v2/D4E10AQE6MLDZiuJysA/image-shrink_1280/B4EaKA7fmxKkAk-/0/1797459409699?e=2"],
                 {2: "https://media.licdn.com/dms/image/v2/D4E10AQE6MLDZiuJysA/image-shrink_800/B4EaKA7fmxKkAk-/0/1797459409699?e=9"}),
    "reddit": ("https://www.reddit.com/comments/abc123/",
               ["https://i.redd.it/8f3kq2xv1z9e1.jpg", "https://i.redd.it/h7d02mvn5x9e1.png"],
               {2: "https://preview.redd.it/two-cats-in-a-box-v0-h7d02mvn5x9e1.png?width=1080&format=png&auto=webp&s=0a1b2c3d4e5f"}),
    "tumblr": ("https://www.tumblr.com/nasa/834726497019379712",
               ["https://64.media.tumblr.com/f1d7506987bde7f28dfb883a021e7646/565d4ec742e0c5e9-8d/s2048x3072/508c887df31b7d34545b877990e07d90c8a47e4d.pnj",
                "https://64.media.tumblr.com/1c16cadd42010c9d8b6cd889398cb47c/565d4ec742e0c5e9-88/s1280x1920/a4ebf4cf5614f97dc503dd8388b022384ae37f23.jpg",
                "https://64.media.tumblr.com/332c34a0c0259aeea77e02aa7785fa41/565d4ec742e0c5e9-6d/s720/a6869b34f5716922b5eb656bb44ea743e04e0254.mov"],
               {2: "https://64.media.tumblr.com/1c16cadd42010c9d8b6cd889398cb47c/565d4ec742e0c5e9-88/s640x960/e9250a1d0e9300d8b004645eef4a2850ac2d897c.jpg",
                3: "https://44.media.tumblr.com/332c34a0c0259aeea77e02aa7785fa41/565d4ec742e0c5e9-6d/s1920x1080_f1/05b82dea51fa533a4739c4bcc4e307d1c26a0933.jpg"}),
    "threads": ("https://www.threads.com/@nasa/post/DgqUeutEh_9",
                ["https://scontent.cdninstagram.com/v/t51.82787-15/951733777_18132394183960389_4944049916495270270_n.jpg?stp=a",
                 "https://scontent.cdninstagram.com/v/t51.82787-15/948743819_18132394216960389_7992281718517933663_n.jpg?stp=a"],
                {2: "https://instagram.fosl3-2.fna.fbcdn.net/v/t51.82787-15/948743819_18132394216960389_7992281718517933663_n.jpg?stp=b"}),
}


class Asked(unittest.TestCase):
    """What a link says about which one it is."""

    def ask(self, link, config=OFF):
        with mock.patch.object(save, "load_config", lambda: dict(config)):
            return save.asked_one(link, save.parse(link)["site"])

    def test_only_when_the_setting_is_off(self):
        link = at(SITES["x"][0], 2)
        for config in (ON, {**ON, "wholePosts": True}):
            self.assertIsNone(self.ask(link, config))
        self.assertEqual(self.ask(link)["place"], 2)

    def test_the_setting_is_on_until_it_is_turned_off(self):
        for written, expected in (("{}", True), ('{"wholePosts": false}', False), ('{"quality": "best"}', True)):
            with tempfile.TemporaryDirectory() as tmp:
                (Path(tmp) / "config.json").write_text(written)
                run = subprocess.run([save.sys.executable, "-IB", "-c", "import importlib.util as u, sys; s = u.spec_from_file_location('s', sys.argv[1]); "
                                      "m = u.module_from_spec(s); s.loader.exec_module(m); print(m.load_config()['wholePosts'])", str(ROOT / "save.py")],
                                     capture_output=True, text=True, env={"HOME": tmp, "GRABBIT_SUPPORT": tmp})
                self.assertEqual(run.stdout.strip(), str(expected), run.stderr)

    def test_every_site_with_several_in_a_post(self):
        several = {p.stem for p in (ROOT / "sites").glob("*.json") if json.loads(p.read_text()).get("several")}
        self.assertLessEqual(set(SITES), several)
        for name, (post, _, shown) in SITES.items():
            with self.subTest(name):
                self.assertEqual(self.ask(at(post, None, list(shown.values())[0]))["shown"], list(shown.values())[0])
        # Dribbble's own pattern gives the file under the pointer already, and the others have one video in a post.
        for link in ("https://dribbble.com/shots/27998324", "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "https://vimeo.com/76979871"):
            self.assertIsNone(self.ask(at(link, 2)))

    def test_a_link_without_the_pointer(self):
        for link, place, video in (("https://www.instagram.com/p/DgqSvVqn29N/?img_index=3", 3, False),
                                   ("https://www.instagram.com/nasa/p/DgqSvVqn29N/?igsh=x&img_index=12", 12, False),
                                   ("https://x.com/perrypumas/status/894001459754180609/photo/2", 2, False),
                                   ("https://x.com/oshtru/status/1577855540407197696/video/2", 2, True)):
            with self.subTest(link):
                one = self.ask(link)
                self.assertEqual((one["place"], one["video"], one["pointed"]), (place, video, False))
                self.assertIsNone(self.ask(link, ON))
        for link in ("https://www.instagram.com/p/DgqSvVqn29N/", "https://x.com/perrypumas/status/894001459754180609"):
            self.assertIsNone(self.ask(link))


class Which(unittest.TestCase):
    """Telling a post's pictures apart."""

    def pick(self, parts, **one):
        with tempfile.TemporaryDirectory() as tmp:
            got = save.pick(parts, {"place": 0, "shown": None, "video": False, "pointed": True, **one}, tmp)
            self.assertEqual(save.picked_in(tmp), got if isinstance(got, dict) else None)
            return got

    def test_by_the_picture_on_every_site(self):
        for name, (_, files, shown) in SITES.items():
            for place, picture in shown.items():
                with self.subTest(name, place=place):
                    parts = [save.part_of([x]) for x in files]
                    self.assertEqual(self.pick(parts, shown=picture)["number"], place)
                    # A place that is wrong, as when the page counts something else, doesn't matter.
                    self.assertEqual(self.pick(parts, shown=picture, place=1)["number"], place)

    def test_by_the_place(self):
        parts = [save.part_of([x]) for x in SITES["instagram"][1]]
        self.assertEqual(self.pick(parts, place=3)["number"], 3)
        # Never a picture nobody pointed at.
        self.assertIsNone(self.pick(parts))
        self.assertIsNone(self.pick(parts, place=4))
        self.assertIsNone(self.pick(parts, shown="https://scontent.cdninstagram.com/v/another_18676285000000000_picture_n.jpg"))
        # Number 3, and the site only told about one of them. That can be any of them, unless the picture is the same.
        self.assertIsNone(self.pick(parts[:1], place=3, shown=SITES["instagram"][2][3]))
        self.assertEqual(self.pick(parts[:1], place=1)["number"], 1)
        self.assertEqual(self.pick(parts[1:2], place=3, shown=SITES["instagram"][2][2])["number"], 1)
        self.assertEqual(self.pick(parts[:1], place=3, pointed=False)["number"], 1)
        # A link says it's number 9 of 3: then it's the post.
        self.assertEqual(self.pick(parts, place=9, pointed=False), save.ALL)

    def test_a_name_they_all_have_says_nothing(self):
        cover = "https://i.pinimg.com/736x/9d/bf/cd/9dbfcddbe56af32c187ebd71a9f328ca.jpg"
        story = [save.part_of([f"https://v1.pinimg.com/videos/mc/hls/b707094737465004380648820255f7a{n}.m3u8", cover], "video") for n in range(3)]
        self.assertIsNone(self.pick(story, shown=cover, video=True))

    def test_a_size_is_not_a_name(self):
        """A picture from another post, which Tumblr shows below this one. Both have a folder called s2048x3072."""
        stranger = "https://64.media.tumblr.com/6a7eaa92184ef92aa941b8383dce7ca4/f614df2607a4953f-c2/s2048x3072/5662589f8898cc03807e2c9f7d6ec07f48fc151d.jpg"
        parts = [save.part_of([x]) for x in SITES["tumblr"][1]]
        self.assertIsNone(self.pick(parts, shown=stranger))
        linkedin = [save.part_of([x]) for x in (SITES["linkedin"][1][0], SITES["linkedin"][1][1].replace("shrink_1280", "shrink_800"))]
        self.assertIsNone(self.pick(linkedin, shown="https://media.licdn.com/dms/image/v2/D4E10AQXXXXXXXXXXXXX/image-shrink_800/B4EaXXXXXXXXXX-/0/1700000000000?e=9"))
        for names in (save.names_in([stranger]), save.names_in(SITES["linkedin"][1])):
            self.assertFalse([x for x in names if "x3072" in x or "shrink" in x])
        # What Reddit calls a picture can be letters only. Longer and shorter words are names of folders.
        self.assertEqual(save.names_in(["https://preview.redd.it/qwertyuiopasd.jpg?width=640"]), {"qwertyuiopasd"})
        self.assertEqual(save.names_in(["https://files.example/media_attachments/attachments/communications/a.jpg"]), set())

    def test_a_video_among_pictures(self):
        picture, video = (save.part_of([x]) for x in SITES["x"][1])
        self.assertEqual(self.pick([picture, picture, video], video=True)["number"], 3)  # Without a still, but there is only one.
        self.assertIsNone(self.pick([picture, video, video], video=True))
        self.assertIsNone(self.pick([picture, video, video], video=True, place=1))  # That one is a picture.
        self.assertEqual(self.pick([picture, video, video], video=True, place=3)["number"], 3)

    def test_music_is_not_one_of_them(self):
        parts = [save.part_of([x]) for x in SITES["tiktok"][1]]
        parts = [parts[2] | {"kind": "audio"}, *parts[:2]]
        got = self.pick(parts, place=2)
        self.assertEqual((got["at"], got["number"], got["of"]), (3, 2, 2))

    def test_only_the_sound(self):
        picture, video = (save.part_of([x]) for x in SITES["x"][1])
        music = picture | {"kind": "audio"}
        # Named by its place among the videos, as when all the sound of a post is saved.
        self.assertEqual(self.pick([picture, video, video], video=True, place=3, sound=True)["number"], 2)
        # Pictures with music: the music is the only sound there is.
        self.assertEqual(self.pick([picture, picture, music], place=2, sound=True), save.ALL)


class Grabs(unittest.TestCase):
    """The whole way through, with a stand-in for gallery-dl that lists the post's files and leaves those it is asked for."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / "Refs"
        self.folder.mkdir()
        self.asked = Path(temp.name) / "asked"
        self.post = "https://www.instagram.com/p/DgqSvVqn29N/"
        self.pictures = [f"https://scontent.cdninstagram.com/v/t51/94{n:07}_1867628594504915{n}_777195688017875790{n}_n.jpg" for n in range(10)]

    def stand_in(self, files, answer=None):
        listed = json.dumps([[3, link, {"num": n, "count": len(files), "extension": link.rsplit(".", 1)[-1], "username": "nasa"}]
                             for n, link in enumerate(files, 1)] if answer is None else answer)
        script = f'''echo "$*" >> {self.asked}
case "$*" in *" -j "*|"-j "*) printf '%s' '{listed}'; exit 0;; esac
only=; while [ $# -gt 0 ]; do [ "$1" = --range ] && only=$2; shift; done
mkdir -p g; '''
        for n, link in enumerate(files, 1):
            name = f"g/{n:03}.{link.rsplit('.', 1)[-1]}"
            meta = json.dumps({"num": n, "count": len(files), "username": "nasa"})
            script += f'''[ -n "$only" ] && [ "$only" != {n} ] || {{ printf 'file {n}' > {name}; printf '%s' '{meta}' > {name}.json; }}; '''
        return ["/bin/sh", "-c", script + "true", "sh", self.post]

    def grab(self, link, config=OFF, mode="url", files=None, answer=None, commands=None, day="2026-12-28"):
        commands = commands or [(self.stand_in(files or self.pictures, answer), "g")]
        with mock.patch.object(save, "ROOT", self.folder), mock.patch.object(save, "load_config", lambda: dict(config)), \
                mock.patch.object(save, "build_commands", return_value=(commands, [])), mock.patch.object(save, "is_local", lambda host: False), \
                mock.patch.object(save, "day", lambda: day), mock.patch.object(save, "ONLY_SOUND", False):
            answer = save.main(mode, link.encode())
        # What was said about the pointer never gets further than this.
        self.assertNotIn("grabbit-", json.dumps(answer))
        for path in self.folder.iterdir():
            self.assertNotIn("grabbit-", path.name)
        return answer

    def names(self):
        return {p.name.removeprefix("2026-12-28_IG_DgqSvVqn29N_"): p.read_text() for p in sorted(self.folder.iterdir())}

    def test_a_later_gallery_dl_made_in_another_way(self):
        # The weekly update can bring one that TOGETHER doesn't fit. By itself it still knows the post.
        crash = lambda cmd: ["/bin/sh", "-c", "echo \"AttributeError: module 'extractor' has no attribute 'modules'\" >&2; exit 1", *cmd[3:]]
        with mock.patch.object(save, "together", crash):
            answer = self.grab(at(self.post, 2, self.pictures[1]))
        self.assertEqual((answer["ok"], self.names()), (True, {"02.jpg": "file 2"}))

    def test_a_slow_site_gets_as_long_the_second_time(self):
        """The post is asked for twice: which files it has, and then for the one. Both can take a while to answer."""
        slow = self.stand_in(self.pictures)
        slow[2] = "sleep 1; " + slow[2]
        with mock.patch.multiple(save, START_SECONDS=3, IDLE_SECONDS=.5):
            answer = self.grab(at(self.post, 2, self.pictures[1]), commands=[(slow, "g")])
        self.assertEqual((answer["reason"], self.names()), (None, {"02.jpg": "file 2"}))

    def test_two_and_then_eight_and_then_all(self):
        second = self.grab(at(self.post, 2, self.pictures[1]))
        self.assertEqual((second["message"], second["reason"]), ("Saved 1 from Instagram to Refs", None))
        self.assertEqual(self.names(), {"02.jpg": "file 2"})
        eighth = self.grab(at(self.post, 8, self.pictures[7]))
        self.assertEqual([Path(f).name[-6:] for f in eighth["files"]], ["08.jpg"])  # Only that one, not the one from before.
        self.assertEqual(self.names(), {"02.jpg": "file 2", "08.jpg": "file 8"})

        self.asked.unlink()
        for n in (2, 8):
            again = self.grab(at(self.post, n, self.pictures[n - 1]))
            self.assertEqual((again["message"], [Path(f).name[-6:] for f in again["files"]]), ("Already in Refs", [f"0{n}.jpg"]))
        self.assertFalse(self.asked.exists())  # Without asking the site.

        whole = self.grab(self.post, ON)
        self.assertEqual((whole["ok"], whole["reason"], len(whole["files"])), (True, None, 10))
        self.assertEqual(self.names(), {f"{n:02}.jpg": f"file {n}" for n in range(1, 11)})
        self.asked.unlink()
        self.assertEqual(self.grab(self.post, ON)["message"], "Already in Refs")
        self.assertFalse(self.asked.exists())
        # And with the setting off again, all of them are here.
        self.assertEqual(self.grab(at(self.post, 5, self.pictures[4]))["message"], "Already in Refs")
        self.assertEqual(len(self.names()), 10)

    def test_a_picture_that_is_here_is_known_by_its_place_too(self):
        self.grab(at(self.post, 2))
        self.assertEqual(self.names(), {"02.jpg": "file 2"})
        again = self.grab(at(self.post, 2))
        self.assertEqual((again["message"], len(self.names())), ("Already in Refs", 1))

    def test_on_another_day(self):
        self.grab(at(self.post, 8, self.pictures[7]))
        self.grab(at(self.post, 2, self.pictures[1]), day="2026-12-29")
        self.assertEqual(self.grab(at(self.post, 8, self.pictures[7]), day="2026-12-30")["message"], "Already in Refs")
        whole = self.grab(self.post, ON, day="2026-12-30")
        self.assertEqual([re.search(r"_(\d+)\.jpg", f)[1] for f in whole["files"]], [f"{n:02}" for n in range(1, 11)])

    def test_the_last_one_makes_it_whole(self):
        files = self.pictures[:3]
        for n in (3, 1, 2):
            self.grab(at(self.post, n, files[n - 1]), files=files)
        whole = self.grab(self.post, ON, files=files)
        self.assertEqual((whole["message"], len(whole["files"])), ("Already in Refs", 3))
        self.assertEqual(self.names(), {f"0{n}.jpg": f"file {n}" for n in (1, 2, 3)})

    def test_with_the_setting_on_the_pointer_changes_nothing(self):
        said = []
        for link in (self.post, at(self.post, 2, self.pictures[1])):
            said.append(self.grab(link, ON))
            said[-1]["names"] = self.names()
            said[-1]["asked"] = self.asked.read_text()
            for path in [*self.folder.iterdir(), self.asked]:
                path.unlink()
        self.assertEqual(said[0], said[1])
        self.assertEqual(len(said[0]["names"]), 10)
        self.assertNotIn("-j", said[0]["asked"])  # Nor is the post asked for twice.

    def test_a_link_says_which_only_with_the_setting_off(self):
        self.grab(self.post + "?img_index=3")
        self.assertEqual(self.names(), {"03.jpg": "file 3"})
        self.grab(self.post + "?img_index=3", ON)
        self.assertEqual(len(self.names()), 10)

    def test_a_number_the_post_does_not_go_to(self):
        """Then it is about all of it, and that isn't saved once more when it's here."""
        said = [self.grab(self.post + "?img_index=12")["message"] for _ in range(2)]
        self.assertEqual((said, len(self.names())), (["Saved 10 from Instagram to Refs", "Already in Refs"], 10))

    def test_the_song_of_a_post_is_saved_once(self):
        """The only sound there is, so it is saved whichever of the pictures is pointed at."""
        files = [*self.pictures[:3], "https://scontent.cdninstagram.com/v/t39/a_song_from_the_radio.m4a"]
        with mock.patch.object(save, "sound_in", return_value=True), mock.patch.object(save, "just_sound", lambda path, *_: path):
            said = [self.grab(at(self.post, n, files[n - 1]), files=files, mode="sound")["message"] for n in (2, 2, 3)]
        self.assertEqual((said, len(self.names())), (["Saved the sound from Instagram to Refs"] + ["Already in Refs"] * 2, 1))

    def test_a_post_from_before_the_order_was_right(self):
        """0.9.0 numbered these by name. Then file four can be picture one, and doesn't say that picture four is here."""
        self.post, _, _ = SITES["artstation"]
        files = [f"https://cdna.artstation.com/p/assets/images/images/078/{n}00/{n}00/large/a-picture-{n}00{n}00{n}00.jpg" for n in (4, 1, 3, 2)]
        ids = [104, 101, 103, 102]
        listed = lambda ids: [[3, x, {"num": n, "extension": "jpg", "asset": {"id": i}}] for n, (x, i) in enumerate(zip(files, ids), 1)]
        # What was thrown away, what is pointed at, and which files that gives: all of them, a new one, and only that one.
        for ids, gone, at_, message, shows in ((ids, None, 4, "Already in Refs", 4), (ids, 4, 4, "Saved 1 from ArtStation to Refs", 1),
                                               (sorted(ids), 2, 4, "Already in Refs", 1), (sorted(ids), 2, 2, "Saved 1 from ArtStation to Refs", 1)):
            with self.subTest(ids=ids, gone=gone, at=at_):
                for number, i in enumerate(sorted(ids), 1):
                    if ids.index(i) + 1 != gone:
                        (self.folder / f"2026-12-20_{save.parse(self.post)['key']}_{number:02}.jpg").write_text(f"file {ids.index(i) + 1}")
                grab = lambda: self.grab(at(self.post, at_, files[at_ - 1]), commands=[(self.stand_in(files, listed(ids)), "g")])
                answer = grab()
                self.assertEqual((answer["message"], len(answer["files"])), (message, shows))
                self.assertIn(f"file {at_}", [Path(f).read_text() for f in answer["files"]])
                here = len(list(self.folder.iterdir()))
                self.assertEqual((grab()["message"], len(list(self.folder.iterdir()))), ("Already in Refs", here))
                if gone:  # A video, or a link, can have only the number. The one that came is known by its name.
                    by_number = self.grab(at(self.post, at_), commands=[(self.stand_in(files, listed(ids)), "g")])
                    self.assertEqual((by_number["message"], len(list(self.folder.iterdir()))), ("Already in Refs", here))
                for path in self.folder.iterdir():
                    path.unlink()

    def test_a_link_without_a_number_is_the_post(self):
        self.grab(self.post)
        self.assertEqual(len(self.names()), 10)

    def test_a_post_with_only_one(self):
        self.grab(at(self.post, None, self.pictures[0]), files=self.pictures[:1])
        self.assertEqual(self.names(), {"01.jpg": "file 1"})
        # It is the whole post, and nothing is missing.
        self.assertEqual(self.grab(self.post, ON, files=self.pictures[:1])["message"], "Already in Refs")

    def test_a_post_that_is_one_video(self):
        """TikTok, Reddit and Facebook's reels, where yt-dlp comes first and lists nothing."""
        post = "https://www.tiktok.com/@nasa/video/7720719284049022221"
        video = [(["/bin/sh", "-c", f"echo x >> {self.asked}; mkdir -p v; printf '\\000\\001'$$ > v/1.mp4", "yt-dlp", post], "v")]
        for link in (at(post, video=True), at(post, None, "https://p16-sign.tiktokcdn-us.com/tos/oY7fB2kQz1~tplv.webp"), at(post, video=True)):
            answer = self.grab(link, commands=video)
            self.assertEqual([Path(f).name for f in answer["files"]], ["2026-12-28_TikTok_7720719284049022221_01.mp4"])
        self.assertEqual((answer["message"], self.asked.read_text()), ("Already in Refs", "x\n"))
        # Also when it came with the setting on.
        self.assertEqual(len(list(self.folder.iterdir())), 1)

    def test_a_video_among_pictures(self):
        post, files, shown = SITES["x"]
        self.grab(at(post, None, shown[2], video=True), files=files[:1] + ["https://video.twimg.com/ext_tw_video/1577855447914409984/a.mp4"])
        self.assertEqual([p.name[-6:] for p in self.folder.iterdir()], ["02.mp4"])

    def test_one_of_several_videos_on_facebook(self):
        """yt-dlp gets the first one, and that needn't be it."""
        post = "https://www.facebook.com/NASA/posts/111"
        video = (["/bin/sh", "-c", f"echo x >> {self.asked}; mkdir -p v; printf '\\000\\001' > v/1.mp4", "yt-dlp", post], "v")
        for more, reason in ((save.MORE_FILMS, "which"), ("", None)):
            with self.subTest(more), mock.patch.object(save, "facebook_post", return_value=("111", "", "https://www.facebook.com/watch/?v=8" + more)), \
                    mock.patch.object(save, "cookie_args", return_value=[]):
                self.assertEqual(self.grab(at(post, video=True), commands=[video])["reason"], reason)
                self.assertEqual(self.asked.exists(), not reason)

    def test_only_the_sound_of_a_picture(self):
        """The video next to it has sound, but nobody pointed at that one."""
        video = (["/bin/sh", "-c", "mkdir -p v; echo film > v/1.mp4", "yt-dlp", self.post], "v")
        answer = self.grab(at(self.post, 2, self.pictures[1]), mode="sound", commands=[(self.stand_in(self.pictures), "g"), video])
        self.assertEqual((answer["reason"], answer["message"]), ("nosound", save.NO_SOUND))
        self.assertEqual(self.names(), {})

    def test_only_the_sound_of_a_picture_next_to_saved_ones(self):
        """The sounds are numbered by the videos, so number two isn't about picture two."""
        for n in (1, 2):
            (self.folder / f"2026-12-28_IG_DgqSvVqn29N_Sound_{n:02}.m4a").write_text(f"sound {n}")
        files = self.pictures[:2] + [f"https://scontent.cdninstagram.com/o1/v/t2/f2/m86/A{n}QOh7hjCy3nXw5vHsZ{n}.mp4" for n in (1, 2)]
        answer = self.grab(at(self.post, 2, files[1]), files=files, mode="sound")
        self.assertEqual((answer["reason"], answer["message"]), ("nosound", save.NO_SOUND))
        answer = self.grab(at(self.post, 4, files[3], video=True), files=files, mode="sound")
        self.assertEqual((answer["message"], [Path(f).name[-6:] for f in answer["files"]]), ("Already in Refs", ["02.m4a"]))

    def test_when_nobody_can_tell_it_is_the_picture_itself(self):
        """The picture under the pointer, and neither another one nor the whole post."""
        alone, save_generic = [], save.generic

        def generic(link):
            alone.append(link)
            return {**save_generic(link), "source": link}

        stranger = "https://scontent.cdninstagram.com/v/t51/1111111111_22222222222222222_n.jpg"
        done = {"ok": True, "message": "Saved 1", "files": ["/a.jpg"], "reason": None}
        download = save.download
        with mock.patch.object(save, "generic", generic), \
                mock.patch.object(save, "download", lambda post: done if post["site"]["key"] == "Web" else download(post)):
            answer = self.grab(at(self.post, None, stranger))
        self.assertEqual(answer["message"], "Saved 1")
        self.assertEqual(alone, [stranger + save.FROM_PAGE + quote(self.post, safe="") + "&grabbit-picture"])
        self.assertEqual(self.names(), {})
        # The still of a video isn't the video.
        answer = self.grab(at(self.post, None, stranger, video=True))
        self.assertEqual((answer["ok"], answer["message"]), (False, save.CANT_TELL))
        self.assertEqual(self.names(), {})

    def test_a_post_that_needs_a_login_says_so(self):
        """gallery-dl -j ends well then, and says it only in the list."""
        wrong = [[-1, {"error": "HttpError", "message": "'401 Unauthorized' for 'https://www.instagram.com/api/v1/media/1/info/'"}]]
        answer = self.grab(at(self.post, 2, self.pictures[1]), answer=wrong)
        self.assertEqual((answer["ok"], answer["reason"]), (False, "login"))

    def test_a_page_gallery_dl_cannot_read_is_asked_for_again(self):
        """Facebook sends one now and then. When all of a post is wanted, it is tried again too."""
        for n, error, times in ((2, "IndexError", 3), (3, "NotFoundError", 1)):
            crash = json.dumps([[-1, {"error": error, "message": "list index out of range"}]])
            files = self.stand_in(self.pictures)
            files[2] = f"[ -e {self.asked} ] || {{ echo first > {self.asked}; echo '{crash}'; exit; }}; " + files[2]
            with self.subTest(error):
                answer = self.grab(at(self.post, n, self.pictures[n - 1]), commands=[(files, "g")])
                self.assertEqual((answer["ok"], len(self.asked.read_text().splitlines())), (times > 1, times))
            self.asked.unlink()

    def test_a_partly_saved_post(self):
        """Some came yesterday and some didn't. Which place those have isn't known, so nothing is guessed from the names."""
        broken = [(["/bin/sh", "-c", """mkdir -p g; for n in 1 3; do printf "file $n" > g/$n.jpg; echo '{"count": 10}' > g/$n.jpg.json; done; exit 4""",
                    "sh", self.post], "g")]
        self.assertEqual(self.grab(self.post, ON, commands=broken)["reason"], "partial")
        self.assertEqual(self.names(), {"01.jpg": "file 1", "02.jpg": "file 3"})
        answer = self.grab(at(self.post, 2, self.pictures[1]))
        self.assertTrue(answer["message"].startswith("Saved 1"))
        self.assertIn("file 2", self.names().values())
        self.assertEqual(self.grab(at(self.post, 3, self.pictures[2]))["message"], "Already in Refs")
        self.assertEqual(self.grab(self.post, ON)["reason"], None)
        self.assertEqual(sorted(self.names().values()), sorted(f"file {n}" for n in range(1, 11)))


class FromVideos(unittest.TestCase):
    """yt-dlp has only the videos of a post."""

    def one(self, count, about, sure=True, **one):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / save.VIDEOS_FILE).write_text("".join(json.dumps({"thumbnail": x}) + "\n" for x in about))
            files = [Path(tmp) / f"{n}.mp4" for n in range(1, count + 1)]
            got = save.one_by_ytdlp(files, {"place": 0, "shown": None, "video": True, **one}, tmp, sure)
            return got and got.name

    def test_by_its_still(self):
        stills = [f"https://pbs.twimg.com/ext_tw_video_thumb/157785544791440998{n}/pu/img/a.jpg" for n in range(3)]
        self.assertEqual(self.one(3, stills, shown=stills[1] + "?name=small"), "2.mp4")
        self.assertIsNone(self.one(3, stills))
        self.assertIsNone(self.one(3, stills[:2], shown=stills[1]))  # Not known which is which.

    def test_the_only_one(self):
        self.assertEqual(self.one(1, []), "1.mp4")
        # Pointing at a picture, and gallery-dl found nothing: then the video isn't it.
        self.assertIsNone(self.one(1, [], sure=False, video=False))


class FromPages(unittest.TestCase):
    """The sites whose page save.py reads itself."""

    def read(self, reader, url, text, one):
        fetched = []

        def the_page(cmd, found):
            answer = found(text)
            return (answer, text, 0, "") if answer else (None, f"{text}\n200 {url}", 0, "")

        def curl(cmd, **kw):
            fetched.append(cmd[-1])
            Path(cmd[cmd.index("-o") + 1]).write_text("x")
            return mock.Mock(returncode=0)

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "page_as_it_comes", the_page), mock.patch.object(save.subprocess, "run", curl), \
                mock.patch.object(save, "name_by_type"), mock.patch("sys.stderr", new_callable=io.StringIO):
            code = save.page_main([reader, url, tmp + "/p", *([json.dumps(one)] if one else [])])
            return code, sorted(p.name for p in (Path(tmp) / "p").iterdir()), fetched, save.picked_in(tmp)

    def one(self, shown=None, **more):
        return {"place": 0, "shown": shown, "video": False, "pointed": True, **more}

    PAGES = {
        "linkedin": lambda files: '<script type="application/ld+json">' + json.dumps(
            {"@type": "SocialMediaPosting", "image": [{"url": x, "@type": "ImageObject"} for x in files]}) + "</script>",
        "mastodon": lambda files: json.dumps({"media_attachments": [
            {"type": "image", "url": x, "preview_url": x.replace("original", "small")} for x in files]}),
        "reddit": lambda files: json.dumps([{"data": {"children": [{"data": {
            "gallery_data": {"items": [{"media_id": x.split("/")[-1].split(".")[0]} for x in files]},
            "media_metadata": {x.split("/")[-1].split(".")[0]: {"id": x.split("/")[-1].split(".")[0], "m": "image/" + x[-3:], "s": {}} for x in files}}}]}}, {}]),
        "threads": lambda files: '<script type="application/json">' + json.dumps({"post": {"code": "DgqUeutEh_9", "carousel_media": [
            {"image_versions2": {"candidates": [{"url": x, "width": 1080, "height": 1080}]}} for x in files]}}) + "</script>",
    }

    def test_only_the_one_is_fetched(self):
        for reader, page in self.PAGES.items():
            with self.subTest(reader):
                post, files, shown = SITES[reader]
                code, names, fetched, picked = self.read(reader, post, page(files), self.one(shown[2]))
                self.assertEqual((code, names, len(fetched), picked and picked["number"]), (0, ["002"], 1, 2))
                self.assertEqual(save.names_in(fetched) & save.names_in([shown[2]]) != set(), True)
                # Without it, all of them, as before.
                self.assertEqual(self.read(reader, post, page(files), None)[1], ["001", "002"])
                # Nothing when nobody can tell, and nothing when it's here.
                self.assertEqual(self.read(reader, post, page(files), self.one())[1:3], ([], []))
                self.assertEqual(self.read(reader, post, page(files), self.one(shown[2], here=[2]))[1:3], ([], []))

    def test_the_still_of_a_video(self):
        post, files, _ = SITES["mastodon"]
        video = {"type": "video", "url": files[1].replace("42fe06f0e16a1403.jpeg", "aaaabbbbcccc.mp4"), "preview_url": "https://files.mastodon.social/cache/99887766554433.png"}
        page = json.dumps({"media_attachments": [{"type": "image", "url": files[0]}, video, {**video, "url": files[0] + ".mp4", "preview_url": None}]})
        _, names, fetched, _ = self.read("mastodon", post, page, self.one(video["preview_url"], video=True))
        self.assertEqual((names, fetched), (["002"], [video["url"]]))


if __name__ == "__main__":
    unittest.main()
