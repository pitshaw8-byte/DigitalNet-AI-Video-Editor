import base64,json,pathlib,shutil,subprocess,sys,tempfile,unittest
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import auto_series,common,series,visual_engine
from test_auto_series import opts,MY,audio_bytes,make_source,FakeWhisper

def observation(model,images):
    for image in images:
        assert base64.b64decode(image).startswith(b"\xff\xd8")
    return {"frames":[{"index":i+1,"usable":True,"description":"A colorful geometric test image."} for i in range(len(images))],"change":"","uncertainty":"Sampled frames only."}

def silent_source(path):
    subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i","color=red:size=360x640:rate=10:duration=2","-f","lavfi","-i","color=blue:size=360x640:rate=10:duration=2","-filter_complex","[0:v][1:v]concat=n=2:v=1:a=0[v]","-map","[v]","-c:v","libx264",str(path)],check=True)

class VisualUnitTests(unittest.TestCase):
    def test_windows(self):
        windows=visual_engine.windows(0,105,[3,6,9,35,41,66],20)
        self.assertEqual(windows[0][0],0);self.assertEqual(windows[-1][1],105)
        for a,b,times in windows:
            self.assertLessEqual(b-a,20.000001);self.assertLessEqual(len(times),4)
            self.assertTrue(all(a<t<b for t in times))
        self.assertEqual([b for a,b,t in windows[:-1]],[a for a,b,t in windows[1:]])
    def test_validate(self):
        with self.assertRaises(ValueError):visual_engine.validate({"frames":[]},1)
        with self.assertRaises(ValueError):visual_engine.validate({"frames":[{"index":1,"usable":"yes","description":"test"}],"change":"","uncertainty":""},1)
        self.assertFalse(visual_engine.local_model("qwen3-vl:cloud"))
        self.assertTrue(visual_engine.local_model("qwen2.5vl:3b"))
        with patch.object(visual_engine,"api",return_value={"capabilities":["completion"]}):
            with self.assertRaisesRegex(ValueError,"vision capability"):visual_engine.check_model("qwen2.5vl:3b",[{"name":"qwen2.5vl:3b"}],True)
    def test_api_payload(self):
        result=observation("test",[base64.b64encode(b"\xff\xd8fake").decode()])
        with patch.object(visual_engine,"api",return_value={"response":json.dumps(result)}) as mock:
            self.assertEqual(visual_engine.request_observation("qwen2.5vl:3b",["image"]),result)
            self.assertEqual(mock.call_args.args[0],"/api/generate")
            self.assertEqual(mock.call_args.args[1]["images"],["image"])

@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
class VisualIntegrationTests(unittest.TestCase):
    def test_silent_full_workflow_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=pathlib.Path(tmp);source=p/"silent.mp4";silent_source(source)
            self.assertEqual(auto_series.audio_tracks(str(source)),0)
            self.assertAlmostEqual(visual_engine.scene_cuts(str(source),0,4)[0],2,delta=.2)
            root=p/"job";cfg=common.validated_settings({"MOVIE_PATH":str(source),"OUTPUT_FORMAT":"source","OUTPUT_FPS":24})
            job=auto_series.prepare(root,cfg,opts(visual_enabled=True,count=1))
            self.assertFalse(job["audio_available"])
            with patch.object(auto_series,"preflight"),patch.object(auto_series,"make_whisper") as whisper,patch.object(visual_engine,"request_observation",side_effect=observation) as vision,patch.object(series,"ollama_chunk",return_value=MY) as narrator,patch.object(series,"azure_wav",return_value=audio_bytes(2)):
                summary=auto_series.run(root)
                self.assertEqual(summary["drafts"],1)
                self.assertEqual(summary["visual_only_parts"],[1]);self.assertEqual(summary["silent_parts"],[])
                self.assertEqual((root/"transcript_auto.srt").read_text(),"")
                self.assertFalse(whisper.called);self.assertTrue(vision.called);self.assertTrue(narrator.called)
                self.assertIn("[VISUAL sampled frame",narrator.call_args.args[1])
                part=series.load(root)["parts"][0];d=series.part_dir(root,part)
                self.assertTrue((d/"visual_evidence.txt").is_file())
                self.assertTrue((d/"subtitles.srt").read_text().strip())
                self.assertFalse(part["approved_hash"]);self.assertFalse(part["output"])
                self.assertTrue((d/part["draft_output"]).is_file())
                self.assertTrue(series.draft_valid(root,part))
                before=(vision.call_count,narrator.call_count)
                auto_series.run(root)
                self.assertEqual(before,(vision.call_count,narrator.call_count))
    def test_mixed_and_visual_only_part(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=pathlib.Path(tmp);source=p/"test.mp4";make_source(source)
            root=p/"job";cfg=common.validated_settings({"MOVIE_PATH":str(source),"OUTPUT_FORMAT":"source","OUTPUT_FPS":24})
            job=auto_series.prepare(root,cfg,opts(visual_enabled=True))
            with patch.object(auto_series,"make_whisper",return_value=FakeWhisper()):
                transcript=auto_series.transcribe(root,job)
            with patch.object(visual_engine,"request_observation",side_effect=observation):
                records=visual_engine.analyze(root,job,lambda *a:None)
            m=auto_series.ensure_series(root,job,transcript,records)
            a,b=m["parts"]
            first=(root/"Part_01/source.txt").read_text()
            self.assertTrue(first.startswith("[SPEECH 0.100s]"))
            self.assertIn("[VISUAL sampled frame",first)
            self.assertFalse(a["visual_only"]);self.assertTrue(b["visual_only"]);self.assertFalse(b.get("auto_no_speech"))
    def test_unusable_visual_no_fabrication(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=pathlib.Path(tmp);source=p/"silent.mp4";silent_source(source);root=p/"job"
            job=auto_series.prepare(root,common.validated_settings({"MOVIE_PATH":str(source)}),opts(visual_enabled=True,count=1))
            r={"part":1,"start":0,"end":4,"timestamps":[1],"frames":[{"index":1,"usable":False,"description":"Blank"}],"change":"unverified change","uncertainty":"Nothing reliable"}
            m=auto_series.ensure_series(root,job,"",[r])
            self.assertTrue(m["parts"][0]["auto_no_speech"])
            self.assertEqual((root/"Part_01/source.txt").read_text(),"")
            self.assertIn("Unusable",(root/"Part_01/visual_evidence.txt").read_text())

if __name__=="__main__":unittest.main()
