import io,json,os,pathlib,tempfile,unittest,sys,subprocess,shutil,wave
from types import SimpleNamespace
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import auto_series,series,common,subtitles
MY="ဒီအဖြစ်အပျက်ကို သေချာစွာ ပြန်လည်ပြောပြနေပါတယ်။"
def audio_bytes(seconds=1):
    f=io.BytesIO()
    with wave.open(f,"wb") as w:
        w.setparams((1,2,24000,0,"NONE","not compressed"));w.writeframes(b"\0\0"*round(seconds*24000))
    return f.getvalue()
def make_source(path):
    subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i","testsrc2=s=360x640:r=10:d=4","-f","lavfi","-i","anullsrc=r=16000:cl=mono","-t","4","-c:v","libx264","-c:a","aac",str(path)],check=True)
def opts(**more):
    return {"mode":"fixed","count":2,"visual_enabled":False,"authorized":True,"cloud_consent":True,"rights_note":"Own synthetic test media",**more}
class FakeWhisper:
    def __init__(self):
        self.calls=0
    def transcribe(self,file,**kwargs):
        with wave.open(file,"rb") as w:
            assert w.getframerate()==16000 and w.getnchannels()==1 and w.getnframes()>0
        self.calls+=1
        if self.calls==1:
            return iter([SimpleNamespace(start=.1,end=1.5,text="An original scene happens.")]),SimpleNamespace(language="en")
        return iter([]),SimpleNamespace(language="en")
@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
class AutoTests(unittest.TestCase):
    def test_full_workflow_and_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=pathlib.Path(tmp);source=p/"source.mp4";make_source(source);root=p/"series"
            cfg=common.validated_settings({"MOVIE_PATH":str(source),"OUTPUT_FORMAT":"source","OUTPUT_FPS":24})
            job=auto_series.prepare(root,cfg,opts())
            self.assertEqual(len(auto_series.intervals(job)),2)
            fake=FakeWhisper()
            with patch.object(auto_series,"preflight"),patch.object(auto_series,"make_whisper",return_value=fake) as asr,patch.object(series,"ollama_chunk",return_value=MY) as generator,patch.object(series,"azure_wav",return_value=audio_bytes(1)) as tts:
                summary=auto_series.run(root)
                self.assertEqual(summary["drafts"],2)
                self.assertEqual(summary["silent_parts"],[2])
                self.assertFalse(summary["publication_ready"])
                self.assertEqual(fake.calls,2);self.assertEqual(generator.call_count,1);self.assertGreater(tts.call_count,0)
                self.assertTrue((root/"transcript_auto.txt").is_file())
                self.assertEqual(subtitles.parse_srt((root/"transcript_auto.srt").read_text(encoding="utf-8"))[0]["start"],100)
                m=series.load(root);a,b=m["parts"]
                self.assertEqual(a["approved_hash"],"");self.assertEqual(a["media_review"],"");self.assertFalse(a["output"])
                self.assertTrue(b["auto_no_speech"]);self.assertEqual(b["word_count"],0)
                for part in (a,b):
                    d=series.part_dir(root,part);out=d/part["draft_output"]
                    self.assertTrue(out.is_file());self.assertGreater(common.ffprobe(out)["duration"],1.9)
                    self.assertIn("DRAFT", (d/"cache/series_caption.ass").read_text(encoding="utf-8"))
                    self.assertTrue(series.voice_valid(root,part))
                f=series.part_dir(root,a)/a["draft_output"];mtime=f.stat().st_mtime_ns;tts_calls=tts.call_count
                auto_series.run(root)
                self.assertEqual(f.stat().st_mtime_ns,mtime);self.assertEqual(fake.calls,2);self.assertEqual(asr.call_count,1);self.assertEqual(generator.call_count,1);self.assertEqual(tts.call_count,tts_calls)
                with self.assertRaisesRegex(ValueError,"approved"):series.run_render(root,1)
                series.edit_part(root,1,MY,True)
                self.assertTrue(series.voice_valid(root,series.load(root)["parts"][0]))
                with self.assertRaisesRegex(ValueError,"final media review"):series.run_render(root,1)
                series.media_review(root,1,True,duration_override=True);series.run_render(root,1)
                self.assertTrue(series.load(root)["parts"][0]["output"])
                with self.assertRaisesRegex(ValueError,"Review every"):series.review_all_drafts(root,False,True,True)
                with self.assertRaisesRegex(ValueError,"no recognized speech"):series.review_all_drafts(root,True,True,False)
                self.assertFalse(series.load(root)["parts"][1]["approved_hash"])
                series.review_all_drafts(root,True,True,True)
                series.run_render(root)
                self.assertTrue(series.load(root)["parts"][1]["output"])
                self.assertTrue(series.load(root)["parts"][1]["human_bulk_review"])
                series.edit_part(root,1,MY+" ပြင်ဆင်ချက်။",True)
                self.assertFalse(series.voice_valid(root,series.load(root)["parts"][0]))
                with self.assertRaisesRegex(ValueError,"unchanged review draft"):series.review_all_drafts(root,True,True,True)
    def test_authorization_and_cloud_consent(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=pathlib.Path(tmp);source=p/"source.mp4";make_source(source)
            cfg=common.validated_settings({"MOVIE_PATH":str(source)})
            with self.assertRaisesRegex(ValueError,"permission"):auto_series.prepare(p/"a",cfg,opts(authorized=False))
            with self.assertRaisesRegex(ValueError,"Azure"):auto_series.prepare(p/"b",cfg,opts(cloud_consent=False))
            root=p/"job";auto_series.prepare(root,cfg,opts())
            self.assertTrue((root/"auto_job.json").exists());self.assertNotIn("SPEECH_KEY",(root/"auto_job.json").read_text())
            with self.assertRaisesRegex(ValueError,"already exists"):auto_series.prepare(root,cfg,opts())
            source.write_bytes(source.read_bytes()+b"changed")
            with self.assertRaisesRegex(ValueError,"changed"):auto_series.validate_job(root)
    def test_transcription_resume_and_silent_all(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=pathlib.Path(tmp);source=p/"source.mp4";make_source(source);root=p/"job"
            cfg=common.validated_settings({"MOVIE_PATH":str(source)})
            job=auto_series.prepare(root,cfg,opts())
            data={"language":"en","segments":[{"start":100,"end":1400,"text":"Own scene."}]}
            with patch.object(auto_series,"make_whisper",return_value=object()),patch.object(auto_series,"asr_block",side_effect=[data,RuntimeError("interrupted")]):
                with self.assertRaises(RuntimeError):auto_series.transcribe(root,job)
            self.assertTrue((root/"asr_cache/block_0001.json").is_file())
            with patch.object(auto_series,"make_whisper",return_value=object()),patch.object(auto_series,"asr_block",return_value={"language":"en","segments":[]}) as call:
                auto_series.transcribe(root,job);self.assertEqual(call.call_count,1)
            root2=p/"silent";job2=auto_series.prepare(root2,cfg,opts())
            with patch.object(auto_series,"make_whisper",return_value=object()),patch.object(auto_series,"asr_block",return_value={"language":"en","segments":[]}):
                with self.assertRaisesRegex(ValueError,"No spoken transcript"):auto_series.transcribe(root2,job2)
            self.assertFalse(series.manifest_path(root2).exists())
    def test_local_api_auto_consent_and_plan(self):
        from urllib.request import urlopen,Request
        from urllib.error import HTTPError
        import re
        with tempfile.TemporaryDirectory() as tmp:
            p=pathlib.Path(tmp);source=p/"source.mp4";make_source(source)
            proc=subprocess.Popen([sys.executable,str(ROOT/"app.py"),"--no-browser"],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,env={**os.environ,"DIGITALNET_PROJECTS":str(p/"projects")})
            try:
                address=proc.stdout.readline().split()[-1].strip().rstrip("/")
                page=urlopen(address).read().decode();token=re.search(r'name="dn-token" content="([^"]+)"',page)[1]
                def api(path,body=None):
                    req=Request(address+path,headers={"X-DN-Token":token,"Content-Type":"application/json"},data=json.dumps(body).encode() if body is not None else None)
                    return json.load(urlopen(req,timeout=30))
                self.assertIn("auto-start",page)
                self.assertIn("Resume One-Click",page)
                self.assertIn("/api/series/auto-start",urlopen(address+"/series.js").read().decode())
                data=api("/api/create",{"name":"Automatic test"});data["settings"]["MOVIE_PATH"]=str(source)
                self.assertFalse(api("/api/series/auto?id="+data["id"])["exists"])
                with self.assertRaises(HTTPError):api("/api/series/auto-start",{**data,"options":opts(cloud_consent=False)})
                self.assertFalse(api("/api/series/auto?id="+data["id"])["exists"])
                # No network / model loading in HTTP test: create saved job, then inspect API.
                root=p/"projects"/data["id"]/"series"
                auto_series.prepare(root,common.validated_settings(data["settings"]),opts())
                self.assertTrue(api("/api/series/auto?id="+data["id"])["exists"])
                with self.assertRaises(HTTPError):api("/api/series/create",{**data,"transcript":"Own speech","options":opts()})
            finally:proc.terminate();proc.wait(timeout=10);proc.stdout.close()
if __name__=="__main__":unittest.main()
