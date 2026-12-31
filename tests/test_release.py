import unittest, pathlib, tempfile, subprocess, shutil, sys
from unittest.mock import patch, AsyncMock
from types import SimpleNamespace
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
import common, engine, edge_voice, series, manual_voice
import test_manual_voice as helpers

class ReleaseTests(unittest.TestCase):
    def test_settings(self):
        for profile in ("tiktok","youtube_shorts","youtube_long"):
            cfg=common.validated_settings(dict(OUTPUT_PROFILE=profile,OUTPUT_FPS=25,LOGO_OPACITY=45,VIDEO_QUALITY=22))
            self.assertEqual(cfg["OUTPUT_FPS"],25)
        for key,value in (("LOGO_OPACITY",-1),("LOGO_OPACITY",101),("VIDEO_QUALITY",33)):
            with self.assertRaises(ValueError):common.validated_settings({key:value})
        with patch.object(engine,"LOGO_OPACITY",45):
            self.assertIn("aa=0.45",engine.logo_filter(1,"[v]",1080))

    def test_voice_catalog_consent_mock(self):
        voice=edge_voice.VOICES[0]
        mock=AsyncMock(return_value=[{"ShortName":voice}])
        with patch.dict(sys.modules,{"edge_tts":SimpleNamespace(list_voices=mock)}):
            for consent,rights in [(False,False),(True,False),(False,True)]:
                with self.assertRaises(ValueError):edge_voice.check_service(dict(consent=consent,rights=rights,voice=voice))
            mock.assert_not_called()
            self.assertTrue(edge_voice.check_service(dict(consent=True,rights=True,voice=voice))["available"])

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"Needs FFmpeg")
    def test_real_formats_and_tracks(self):
        with tempfile.TemporaryDirectory() as folder:
            for ext in ("mp4","mkv","mov","avi"):
                movie=pathlib.Path(folder)/("source test."+ext)
                subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","testsrc2=s=320x180:d=1","-f","lavfi","-i","anullsrc=d=1","-map","0:v","-map","1:a","-map","1:a","-c:v","mpeg4","-c:a","aac",str(movie)],check=True)
                meta=common.ffprobe(movie)
                self.assertEqual((meta["width"],meta["height"],meta["audio_count"]),(320,180,2))
                self.assertAlmostEqual(meta["duration"],1,delta=.15)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"Needs FFmpeg")
    def test_wrong_language_recovery_and_cache(self):
        with tempfile.TemporaryDirectory() as folder:
            p=pathlib.Path(folder)
            root=helpers.ManualTests().setup_job(p,1)
            audio=p/"Part_01.mp3"
            helpers.make_mp3(audio)
            manual_voice.import_folder(root,p,True)
            with patch("auto_series.make_whisper"),patch.object(manual_voice,"actual_segments",return_value=[dict(start=120,end=1100,text="Wrong language")]):
                with self.assertRaisesRegex(ValueError,"Correct"):manual_voice.run(root)
            part=series.load(root)["parts"][0]
            srt=manual_voice.pending_captions(root,part)
            self.assertIn("00:00:00,120",srt)
            self.assertFalse(series.voice_valid(root,part))
            manual_voice.edit_captions(root,1,srt.replace("Wrong language","မင်္ဂလာပါ။"))
            with patch("auto_series.make_whisper",side_effect=AssertionError("Do not repeat ASR")):
                manual_voice.run(root)
                part=series.load(root)["parts"][0]
                self.assertTrue(series.draft_valid(root,part))
                self.assertFalse(part["approved_hash"])
                with self.assertRaises(ValueError):series.run_render(root)
                d=series.part_dir(root,part)
                sidecar=(d/part["draft_output"]).with_suffix(".srt")
                sidecar.write_text("bad",encoding="utf8")
                manual_voice.run(root)
                self.assertEqual(sidecar.read_bytes(),(d/"subtitles.srt").read_bytes())
