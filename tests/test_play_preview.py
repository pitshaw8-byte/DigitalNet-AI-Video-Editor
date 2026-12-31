import json, os, tempfile, unittest, subprocess
from pathlib import Path
from unittest.mock import patch
import clip_preview,common,auto_series as a,series,portrait
from test_auto_series import FakeWhisper,make_source,MY,opts,audio_bytes

class PlaybackTests(unittest.TestCase):
    def test_before_export_and_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            project=Path(tmp)
            root=project/"series"
            video=project/"src.mp4"
            make_source(video)
            cfg=portrait.settings(common.validated_settings(dict(MOVIE_PATH=str(video))),540,"speaker_9x16")
            a.prepare(root,cfg,opts(stream_parts=True))
            with patch.object(a,'preflight'),patch.object(a,'make_whisper',return_value=FakeWhisper()),patch.object(series,'ollama_chunk',return_value=MY),patch.object(series,'azure_wav',return_value=audio_bytes(2)):
                with patch.dict(os.environ,DN_VOICE_ONLY="1"),patch.object(series,"run_render",side_effect=AssertionError):
                    self.assertEqual(a.run(root)["drafts"],0)
                self.assertEqual(a.read_status(root)["stage"],"preview_ready")
                def snapshot():
                    return {p:p.stat().st_mtime_ns for p in root.rglob("*")}
                before=snapshot()
                data,n,length=clip_preview.clip(project,dict(settings=cfg,preview_time="00:00.25"))
                self.assertEqual((n,length),(1,1.75))
                out=project/"play.mp4"
                out.write_bytes(data)
                probe=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-of","json",str(out)]))
                streams=probe["streams"]
                self.assertEqual([s["codec_type"] for s in streams],["video","audio"])
                for s in streams:self.assertAlmostEqual(float(s["duration"]),length,delta=.06)
                with self.assertRaises(ValueError):
                    clip_preview.clip(project,dict(settings=cfg,preview_time="00:04"))
                with self.assertRaises(ValueError):
                    clip_preview.clip(project,dict(settings=cfg,preview_time="00:02.25"))
                self.assertEqual(snapshot(),before)
                with patch.object(series,'azure_wav',side_effect=AssertionError):
                    self.assertEqual(a.run(root)["drafts"],2)

