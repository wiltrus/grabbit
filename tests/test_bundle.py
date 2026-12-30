"""The DMG must not rely on the build machine's download tools."""
import importlib.util
import json
import re
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("save", ROOT / "save.py")
save = importlib.util.module_from_spec(spec)
spec.loader.exec_module(save)
FFMPEG = ROOT / "build/Grabbit.app/Contents/Resources/bin/ffmpeg"


class Bundle(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.app = self.root / "My App"
        self.support = self.root / "support"
        for package in ("yt_dlp", "gallery_dl", "yt_dlp_ejs/yt/solver"):
            (self.app / "vendor" / package).mkdir(parents=True)
        for script in ("core.min.js", "lib.min.js"):
            (self.app / "vendor/yt_dlp_ejs/yt/solver" / script).write_text("test")
        (self.app / "bin").mkdir()
        for name in ("ffmpeg", "qjs"):
            path = self.app / "bin" / name
            path.touch(mode=0o755)
        patch = mock.patch.multiple(save, HERE=self.app, SUPPORT=self.support, BUNDLED=True, ROOT=self.root)
        patch.start()
        self.addCleanup(patch.stop)
        self.post = save.parse("https://www.youtube.com/watch?v=jNQXAC9IVRw")

    def make_vendor(self, folder, version, solver=True):
        for package in ("yt_dlp", "gallery_dl"):
            (folder / "vendor" / package).mkdir(parents=True, exist_ok=True)
            (folder / "vendor" / package / "version.py").write_text(f"__version__ = '{version}'\n")
        if solver and folder != self.app:
            shutil.copytree(self.app / "vendor/yt_dlp_ejs", folder / "vendor/yt_dlp_ejs", dirs_exist_ok=True)

    def test_the_app_has_every_file_of_the_engine(self):
        copied = re.search(r"^cp (.+) \"\$RES/\"$", (ROOT / "scripts/build-app.sh").read_text(), re.M)[1].split()
        self.assertLessEqual({path.name for path in ROOT.glob("*.py")} | {"capture.js"}, set(copied))
        self.make_vendor(self.app, "2026.12.12")
        for command in (save.ytdlp_command(), save.gallery_command(), save.together(save.gallery_command())):
            self.assertIn(str(self.app / "guard.py"), command[3])

    def test_every_tool_in_the_app_is_in_the_notices(self):
        tools = {name: tool for name, tool in json.loads((ROOT / "scripts/tools.json").read_text()).items() if name[0] != "_"}
        notices = (ROOT / "THIRD_PARTY_NOTICES.md").read_text().lower()
        for name in [*tools, *(extra.split("==")[0] for tool in tools.values() for extra in tool.get("extras", {}))]:
            with self.subTest(name=name):
                self.assertIn(name, notices)

    def test_what_gallery_dl_keeps_goes_when_grabbit_does(self):
        self.make_vendor(self.app, "2026.12.12")
        for command in (save.gallery_command(), save.together(save.gallery_command())):
            self.assertEqual(command[command.index("-o") + 1], f"cache.file={self.support / 'gallery-dl.sqlite3'}")

    def test_local_runtime_with_bundled_and_updated_downloader(self):
        self.make_vendor(self.app, "2026.12.12")
        for folder, version in ((self.app, "2026.12.12"), (self.support, "2027.1.2")):
            self.make_vendor(folder, version)
            commands, missing = save.build_commands(self.post, str(self.root), {})
            self.assertFalse(missing)
            cmd = commands[0][0]
            self.assertIn(str(folder / "vendor"), cmd)
            i = cmd.index("--no-js-runtimes")
            self.assertEqual(cmd[i+1:i+3], ["--js-runtimes", "quickjs:" + str(self.app / "bin/qjs")])
            self.assertEqual(cmd[cmd.index("--cache-dir") + 1], str(self.support / "cache"))  # Goes when Grabbit is removed.
            self.assertNotIn("--cookies-from-browser", cmd)

    def test_app_update_wins_over_older_or_broken_tools(self):
        # Left in Application Support by an earlier Grabbit.
        self.make_vendor(self.app, "2026.12.12")
        for version, solver in (("2026.9.30", True), ("2026.12.12", True), ("2027.1.2", False)):
            with self.subTest(version=version, solver=solver):
                shutil.rmtree(self.support, ignore_errors=True)
                self.make_vendor(self.support, version, solver)
                self.assertEqual(save.vendor_with("yt_dlp"), self.app / "vendor")
                self.assertTrue(save.youtube_ready())

    def test_missing_package_never_falls_back_to_system_tool(self):
        (self.app / "vendor/yt_dlp").rmdir()
        with mock.patch.object(save.shutil, "which", return_value="/usr/local/bin/yt-dlp"):
            self.assertIsNone(save.ytdlp_command())
            self.assertEqual(save.download(self.post)["message"], save.REINSTALL)
            self.assertEqual(save.update()["message"], save.REINSTALL)

    def test_missing_runtime_or_solver_fails_before_download(self):
        for relative in ("bin/qjs", "vendor/yt_dlp_ejs/yt/solver/core.min.js", "bin/ffmpeg"):
            with self.subTest(relative=relative), mock.patch.object(save, "run_download") as run:
                path = self.app / relative
                path.rename(path.with_suffix(".removed"))
                self.assertEqual(save.download(self.post)["message"], save.REINSTALL)
                run.assert_not_called()
                path.with_suffix(".removed").rename(path)

    def test_doctor_needs_no_aside(self):
        with mock.patch.object(save, "version_of", return_value="1"):
            checks = save.doctor()["checks"]
        self.assertEqual({c["name"] for c in checks}, {"Python", "yt-dlp", "gallery-dl", "ffmpeg", "QuickJS-ng"})
        self.assertTrue(all(c["ok"] for c in checks))

    def test_youtube_has_extra_startup_time(self):
        with mock.patch.object(save, "run_download", return_value=(1, 0, "")) as run:
            start = time.monotonic()
            save.download(self.post)
        self.assertGreater(run.call_args.args[2], start + save.IDLE_SECONDS)

    def test_errors_offer_a_reinstall(self):
        for errors, missing in [(["ffmpeg not found"], []), ([], ["yt-dlp"]), (["No module named gallery_dl"], [])]:
            message = save.explain(errors, missing)[1]
            self.assertIn("Download Grabbit again", message)
            self.assertNotRegex(message, "brew|Terminal|xcode-select|ffmpeg|yt-dlp|gallery")


@unittest.skipUnless(FFMPEG.is_file(), "needs a built app with tools")
class OwnFfmpeg(unittest.TestCase):
    """The one in the app has only the filters that somebody thought of. The other tests use the one on this Mac."""

    def test_a_picture_from_a_see_through_film(self):
        # Its colours are mixed with black already, and ffmpeg puts in a filter of its own to undo that.
        with tempfile.TemporaryDirectory() as tmp:
            film, picture = Path(tmp, "film.mov"), Path(tmp, "picture.png")
            subprocess.run([str(FFMPEG), "-v", "error", "-f", "rawvideo", "-pix_fmt", "argb", "-s", "2x2", "-i", "-",
                            "-vf", "setparams=alpha_mode=premultiplied", "-c:v", "rawvideo", str(film)], input=bytes([128, 100, 50, 0]) * 4, check=True)
            told = subprocess.run([str(FFMPEG), "-hide_banner", "-i", str(film)], capture_output=True, text=True).stderr
            subprocess.run([str(FFMPEG), "-nostdin", "-v", "error", "-i", str(film), "-vf", save.as_a_browser(told), "-frames:v", "1", str(picture)], check=True)
            dots = subprocess.run([str(FFMPEG), "-nostdin", "-v", "error", "-i", str(picture), "-pix_fmt", "argb", "-f", "rawvideo", "-"],
                                  capture_output=True, check=True).stdout
            for got, wanted in zip(dots, [128, 199, 100, 0]):
                self.assertAlmostEqual(got, wanted, delta=1)


if __name__ == "__main__":
    unittest.main()
