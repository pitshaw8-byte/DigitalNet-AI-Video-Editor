"""Offline tests: real FFmpeg on synthetic footage, no AI weights or personal video required."""
import contextlib, io, json, os, pathlib, shutil, subprocess, sys, tempfile, time, unittest, wave
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import common, engine

@contextlib.contextmanager
def cwd(path):
    old=os.getcwd();os.chdir(path)
    try: yield
    finally: os.chdir(old)

class SchemaTests(unittest.TestCase):
    def test_settings(self):
        self.assertEqual(common.validated_settings({"OUTPUT_FORMAT":"9:16"})["OUTPUT_FPS"],30)
        for data in ({"RENDER_WORKERS":0},{"VOICE_SPEED":float("nan")},{"OUTPUT_FORMAT":"invalid"},{"MOVIE_START_TIME":"02:00","MOVIE_END_TIME":"01:00"}):
            with self.assertRaises(ValueError): common.validated_settings(data)
        self.assertEqual(common.validated_settings({"TEMP_DIR":"../outside"})["TEMP_DIR"],"cache")
        with self.assertRaises(ValueError): common.valid_id("../escape")
    def test_anchors_and_beats(self):
        parsed=engine.parse_script_with_anchors("[00:12] The first scene. The second scene.")
        self.assertEqual(parsed[0][0]["anchor_sec"],12)
        self.assertEqual(parsed[0][0]["text"],"The first scene.")
        beat=engine.split_into_visual_beats([{"text":"A long spoken sentence in the video.","anchor_sec":12,"start":0,"end":10,"duration":10}],4)
        self.assertEqual(len(beat),3); self.assertTrue(all(b["duration"]<=4 for b in beat))
        self.assertAlmostEqual(sum(b["duration"] for b in beat),10)
    def test_probe_time(self):
        self.assertEqual(common.parse_time("1:02:03"),3723)
        self.assertIsNone(common.parse_time("full"))

@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
class RenderTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.p=pathlib.Path(self.temp.name)
        self.movie=self.p/"source video.mp4"
        subprocess.run(["ffmpeg","-y","-v","error","-f","lavfi","-i","testsrc2=size=320x180:rate=25:duration=6","-c:v","libx264","-pix_fmt","yuv420p",str(self.movie)],check=True)
    def tearDown(self): self.temp.cleanup()
    def test_preview_and_clip(self):
        with cwd(self.p),patch.multiple(engine,OUTPUT_FORMAT="9:16",FIT_MODE="contain",PREVIEW_IMAGE="preview.jpg",LOGO_PATH="",BANNER_PATH="",BURN_SUBTITLES=True,ENABLE_ZOOM=False,FLIP_VIDEO=False):
            engine.render_layout_preview(str(self.movie),"0","cache")
            self.assertTrue(pathlib.Path("preview.jpg").exists())
            from PIL import Image
            with Image.open("preview.jpg") as img: self.assertEqual(img.size,(720,1280))
            job={"idx":0,"movie_path":str(self.movie),"out_path":"clip.mp4","orig_w":320,"orig_h":180,"fps":30,"encoder":"libx264","movie_start":1.0,"movie_max_end":2.0,"total_frames":60,"motion_frames":60}
            fp=engine.compute_clip_fingerprint(job)
            engine.render_single_clip(job)
            self.assertTrue(engine.clip_valid("clip.mp4",60,30,720,1280))
            self.assertFalse(engine.clip_valid("clip.mp4",59,30,720,1280))
            self.assertNotEqual(fp,engine.compute_clip_fingerprint({**job,"movie_start":1.5}))
            self.assertFalse(pathlib.Path("clip.mp4.partial.mp4").exists())
    def test_final_pipeline_with_fixture_narration(self):
        # Real FFmpeg compositing; replace only inference with deterministic fixtures.
        try: import numpy
        except ImportError: self.skipTest("numpy required for mocked pipeline test")
        with cwd(self.p):
            pathlib.Path("narration.txt").write_text("First scene. Second scene.",encoding="utf-8")
            cfg={**common.DEFAULTS,"SUBTITLE_MODE":"en","USE_BRAND_LOGO":False,"MOVIE_PATH":str(self.movie),"OUTPUT_FORMAT":"source","ENCODER_MODE":"cpu","DEVICE_MODE":"cpu","AUTO_CLEAN_TEMP":False,"RENDER_WORKERS":1}
            common.write_json("config.json",cfg)
            class Cuda:
                @staticmethod
                def is_available():return False
            class Torch: cuda=Cuda()
            def voice(paragraphs,raw,path,srt,temp,device,allow_resume=True):
                with wave.open(path,"wb") as f:
                    f.setparams((1,2,24000,0,"NONE","not compressed"));f.writeframes(b"\x00\x00"*24000*3)
                pathlib.Path(srt).write_text("1\n00:00:00,000 --> 00:00:01,500\nFirst scene.\n\n2\n00:00:01,500 --> 00:00:03,000\nSecond scene.\n",encoding="utf-8")
                return [{"text":"First scene.","anchor_sec":None,"start":0,"speech_end":1.5,"end":1.5,"duration":1.5},{"text":"Second scene.","anchor_sec":None,"start":1.5,"speech_end":3,"end":3,"duration":1.5}],3.0
            def plan(beats,*args):return [{**b,"movie_start":float(i*2),"movie_max_end":float(i*2+2),"clip_score":.3,"needs_review":False} for i,b in enumerate(beats)]
            with patch.multiple(engine,load_ai=lambda:None,torch=Torch(),np=numpy,generate_voiceover_and_srt=voice,build_or_load_movie_index=lambda *a,**k:(None,None,None),encode_beat_texts=lambda *a,**k:None,align_beats_dp=plan),patch.object(sys,"argv",["engine.py","--config","config.json"]):
                engine.main()
                manifest=json.loads(pathlib.Path("cache/render_manifest.json").read_text());self.assertEqual(len(manifest),2)
                result=common.ffprobe("final_video.mp4");self.assertAlmostEqual(result["duration"],3.0,delta=.25)
                self.assertEqual((result["width"],result["height"]),(320,180))
                first=pathlib.Path("cache/0001_clip.mp4").stat().st_mtime_ns
                engine.main();self.assertEqual(first,pathlib.Path("cache/0001_clip.mp4").stat().st_mtime_ns)
                pathlib.Path("cache/0001_clip.mp4").write_bytes(b"broken")
                engine.main();self.assertTrue(engine.clip_valid("cache/0001_clip.mp4",45,30,320,180))

if __name__=="__main__":unittest.main()
