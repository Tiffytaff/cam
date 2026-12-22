"""Fast tests without ffmpeg or MediaMTX: settings, checks, generated MediaMTX config."""
import os
import unittest
from pathlib import Path
from unittest import mock

from helpers import FTP_BLOCK, PROGRAM_DIR, ProgramTest, camera_toml, cambridge

RTSP_BLOCK = '''[camera.rtsp]
ip = "192.0.2.1"
user = "admin"
password_env = "CAMBRIDGE_TEST_PWD"
channel = 1
path = "/Preview_02_main"
'''


class Settings(ProgramTest):

    def test_example_settings_load(self):
        """The example in the repository must always be valid."""
        with mock.patch.dict(os.environ, {"REOLINK_CAM_PWD": "x"}):
            config = cambridge.load_config(PROGRAM_DIR / "cambridge.example.toml")
        names = [c["name"] for c in config["camera"]]
        self.assertEqual(len(names), len(set(names)))
        for camera in config["camera"]:
            self.assertEqual(camera["black_file"], f"black_{camera['name']}.mp4")
            self.assertTrue(camera["url"].endswith("/" + camera["name"]))
            self.assertIn(camera["upload_type"], ("ftp", "rtsp"))
        self.assertEqual(config["ftp"]["user"], "anonymous")

    def test_bom_is_ignored(self):
        path = self.write_config(camera_toml(block=FTP_BLOCK))
        path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())
        config = cambridge.load_config(path)
        self.assertEqual(config["camera"][0]["name"], "cam")

    def test_ftp_camera(self):
        config = cambridge.load_config(self.write_config(camera_toml(block=FTP_BLOCK)))
        camera = config["camera"][0]
        self.assertEqual(camera["match"], "Cam_")
        self.assertEqual(camera["gap_seconds"], 1)
        self.assertFalse(camera["transcode"])
        self.assertEqual(camera["url"], "rtsp://127.0.0.1:8554/cam")

    def test_rtsp_camera(self):
        with mock.patch.dict(os.environ, {"CAMBRIDGE_TEST_PWD": "p@ss word"}):
            config = cambridge.load_config(self.write_config(
                camera_toml(upload_type="rtsp", block=RTSP_BLOCK + "follow_seconds = 0\n")))
        camera = config["camera"][0]
        self.assertEqual(camera["password"], "p@ss word")
        self.assertEqual((camera["hub_path"], camera["hub_port"], camera["channel"]),
                         ("/Preview_02_main", 554, 1))
        self.assertEqual(camera["types"], {"people", "dog_cat"})
        self.assertEqual(camera["times"]["follow_seconds"], 0)
        self.assertEqual(camera["times"]["buffer_seconds"], 6)
        # the password is hidden plain and URL-encoded
        self.assertIn("p@ss word", cambridge.HideSecrets.secrets)
        self.assertIn("p%40ss%20word", cambridge.HideSecrets.secrets)

    def test_unused_block_is_ignored(self):
        block = FTP_BLOCK + RTSP_BLOCK.replace("password_env", "#")   # broken, but not used
        config = cambridge.load_config(self.write_config(camera_toml(block=block)))
        self.assertNotIn("rtsp", config["camera"][0])

    def test_disabled_camera_is_left_out(self):
        text = camera_toml(block=FTP_BLOCK) + camera_toml(
            name="off", block="enabled = false\n" + FTP_BLOCK)
        config = cambridge.load_config(self.write_config(text))
        self.assertEqual([c["name"] for c in config["camera"]], ["cam"])


class SettingErrors(ProgramTest):

    def check(self, text, message):
        self.assertExits(message, cambridge.load_config, self.write_config(text))

    def test_missing_file(self):
        self.assertExits("is missing", cambridge.load_config, self.folder / "nothing.toml")

    def test_no_camera(self):
        self.check("[global]\n", "no enabled camera")

    def test_name_twice(self):
        self.check(camera_toml(block=FTP_BLOCK) * 2, "used twice")

    def test_bad_name(self):
        self.check(camera_toml(name="magic 2", block=FTP_BLOCK), "only letters")

    def test_bad_upload_type(self):
        self.check(camera_toml(upload_type="both", block=FTP_BLOCK), "upload_type must be")

    def test_block_missing(self):
        self.check(camera_toml(upload_type="rtsp", block=FTP_BLOCK), "[camera.rtsp] is missing")

    def test_ftp_without_match(self):
        self.check(camera_toml(block="[camera.ftp]\ngap_seconds = 1\n"), "needs 'match'")

    def test_rtsp_without_ip(self):
        with mock.patch.dict(os.environ, {"CAMBRIDGE_TEST_PWD": "x"}):
            self.check(camera_toml(upload_type="rtsp", block=RTSP_BLOCK.replace("ip =", "#")),
                       "needs 'ip'")

    def test_rtsp_password_not_set(self):
        with mock.patch.dict(os.environ, {"CAMBRIDGE_TEST_PWD": ""}):
            self.check(camera_toml(upload_type="rtsp", block=RTSP_BLOCK), "CAMBRIDGE_TEST_PWD is empty")


class FtpLogin(ProgramTest):

    def test_default_is_anonymous(self):
        config = cambridge.load_config(self.write_config(camera_toml(block=FTP_BLOCK)))
        self.assertEqual(config["ftp"]["user"], "anonymous")
        self.assertNotIn("password", config["ftp"])

    def test_user_with_password(self):
        text = '[ftp]\nuser = "cam"\npassword_env = "CAMBRIDGE_TEST_FTP"\n' + camera_toml(block=FTP_BLOCK)
        with mock.patch.dict(os.environ, {"CAMBRIDGE_TEST_FTP": "secret"}):
            config = cambridge.load_config(self.write_config(text))
        self.assertEqual(config["ftp"]["password"], "secret")
        self.assertIn("secret", cambridge.HideSecrets.secrets)

    def test_user_without_password_env(self):
        text = '[ftp]\nuser = "cam"\n' + camera_toml(block=FTP_BLOCK)
        self.assertExits("needs 'password_env'", cambridge.load_config, self.write_config(text))

    def test_user_password_not_set(self):
        text = '[ftp]\nuser = "cam"\npassword_env = "CAMBRIDGE_TEST_FTP"\n' + camera_toml(block=FTP_BLOCK)
        with mock.patch.dict(os.environ, {"CAMBRIDGE_TEST_FTP": ""}):
            self.assertExits("CAMBRIDGE_TEST_FTP is empty", cambridge.load_config, self.write_config(text))


class MediamtxConfig(ProgramTest):

    def cameras(self):
        return cambridge.load_config(self.write_config(
            camera_toml(block=FTP_BLOCK) + camera_toml(name="cam2", block=FTP_BLOCK)))["camera"]

    def test_defaults_and_paths(self):
        text = cambridge.write_mediamtx_config(self.cameras(), "127.0.0.1", 8554, {}).read_text()
        self.assertIn('rtspAddress: "127.0.0.1:8554"', text)
        self.assertIn("writeQueueSize: 4096", text)
        self.assertIn("  cam2:\n    source: publisher\n    alwaysAvailable: true\n"
                      "    alwaysAvailableFile: ./black_cam2.mp4", text)
        self.assertEqual((self.folder / "mediamtx.generated.yml").read_text(), text)

    def test_extra_replaces_default(self):
        extra = {"logLevel": "debug", "writeQueueSize": 8192, "readTimeout": "20s"}
        text = cambridge.write_mediamtx_config(self.cameras(), "0.0.0.0", 8554, extra).read_text()
        keys = [line.split(":")[0] for line in text.splitlines() if line and line[0].isalpha()]
        self.assertEqual(len(keys), len(set(keys)), "a key appears twice")
        self.assertIn('logLevel: "debug"', text)
        self.assertIn("writeQueueSize: 8192", text)
        self.assertIn('readTimeout: "20s"', text)

    def test_paths_not_allowed(self):
        self.assertExits("'paths' is made by cambridge",
                         cambridge.write_mediamtx_config, self.cameras(), "127.0.0.1", 8554, {"paths": {}})


class Helpers(ProgramTest):

    def test_hide_secrets(self):
        cambridge.HideSecrets.secrets = ("geheim", "ge%40heim")
        cambridge.log("rtsp://admin:ge%40heim@hub geheim")
        self.assertEqual(self.log.lines[-1], "rtsp://admin:***@hub ***")

    def test_find_camera(self):
        cameras = [{"name": "m2", "match": "Magic 2_"}, {"name": "k", "match": "Klingel_"}]
        self.assertEqual(cambridge.find_camera("magic 2_01_Hub_1.mp4", cameras)["name"], "m2")
        self.assertEqual(cambridge.find_camera("Klingel_00_1.mp4", cameras)["name"], "k")
        self.assertIsNone(cambridge.find_camera("Magic 1_00_Hub_1.mp4", cameras))

    def test_cleanup_never_deletes_data_folder(self):
        self.assertExits("must not be", cambridge.start_cleanup, self.folder.parent, 14)
        self.assertExits("must not be", cambridge.start_cleanup, self.folder, 14)

    def test_ffmpeg_missing(self):
        config = {"global": {"ffmpeg": "nothing/ffmpeg.exe"}}
        self.assertExits("ffmpeg not found", cambridge.prepare, config)

    def test_ffmpeg_from_path(self):
        exe = ".exe" if os.name == "nt" else ""
        tools = self.folder / "tools"
        tools.mkdir()
        for name in ("ffmpeg", "ffprobe"):
            (tools / (name + exe)).write_bytes(b"")
            (tools / (name + exe)).chmod(0o755)
        with mock.patch.dict(os.environ, {"PATH": str(tools)}):
            cambridge.prepare({"global": {"ffmpeg": "ffmpeg"}})
        self.assertEqual(Path(cambridge.FFMPEG), tools / ("ffmpeg" + exe))
        self.assertEqual(Path(cambridge.FFPROBE), tools / ("ffprobe" + exe))

    def test_mediamtx_from_path(self):
        exe = ".exe" if os.name == "nt" else ""
        tools = self.folder / "tools"
        tools.mkdir()
        (tools / ("mediamtx" + exe)).write_bytes(b"")
        (tools / ("mediamtx" + exe)).chmod(0o755)
        with mock.patch.dict(os.environ, {"PATH": str(tools)}):
            self.assertEqual(cambridge.find_program("mediamtx", "MediaMTX"), tools / ("mediamtx" + exe))
        self.assertExits("MediaMTX not found", cambridge.find_program, "mediamtx/none.exe", "MediaMTX")


if __name__ == "__main__":
    unittest.main()
