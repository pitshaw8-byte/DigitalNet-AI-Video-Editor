import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
import app
import frame_preview
from test_visual import silent_source


class PreviewRules(unittest.TestCase):
    def test_defaults(self):
        with tempfile.TemporaryDirectory() as td, patch.object(app, "PROJECTS", Path(td)):
            cfg = app.create_project("preview")["settings"]
            self.assertEqual((cfg["OUTPUT_PROFILE"], cfg["OUTPUT_FORMAT"], cfg["PORTRAIT_WIDTH"],
                              cfg["PORTRAIT_LAYOUT"], cfg["FIT_MODE"], cfg["OUTPUT_FPS"]),
                             ("tiktok", "9:16", 1080, "speaker_9x16", "cover", 30))

    def test_read_only_time_and_cache(self):
        with tempfile.TemporaryDirectory() as td, patch.object(app, "PROJECTS", Path(td)):
            project = app.create_project("preview")
            root = Path(td) / project["id"]
            source = Path(td) / "test.mp4"
            silent_source(source)
            cfg = dict(project["settings"], MOVIE_PATH=str(source), USE_BRAND_LOGO=False, LOGO_PATH="")
            def snapshot():
                return {p.name:p.read_bytes() for p in root.iterdir()}
            before = snapshot()
            def at(t):
                return frame_preview.frame(root, dict(settings=cfg,preview_time=t))
            first = at("00:00")
            self.assertIs(first, at("00:00"))
            last = at("00:03")
            a,b = [Image.open(io.BytesIO(x)) for x in (first,last)]
            self.assertEqual(a.size, (1080,1920))
            self.assertGreater(a.getpixel((540,960))[0],180)
            self.assertGreater(b.getpixel((540,960))[2],180)
            cfg["MOVIE_PATH"] = ""
            with self.assertRaises(ValueError):
                at("00:00")
            self.assertEqual(before,snapshot())

