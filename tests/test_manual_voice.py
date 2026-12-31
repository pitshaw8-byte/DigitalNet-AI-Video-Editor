import pathlib,sys,tempfile,subprocess,shutil,unittest,json,os,zipfile,io,re
from types import SimpleNamespace
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import auto_series,common,series,manual_voice,subtitles,visual_engine
from test_auto_series import opts,MY,make_source
from test_visual import silent_source,observation

class FakeNarrationWhisper:
    def __init__(self):self.calls=0
    def transcribe(self,file,**kwargs):
        self.calls+=1
        assert kwargs["language"]=="my" and kwargs["word_timestamps"]
        return iter([SimpleNamespace(start=.15,end=1.5,text=MY,words=[])]),SimpleNamespace(language="my")

def offline_env():
    # Keep Windows executable lookup and temp directories, exclude cloud credentials.
    return {k:v for k,v in os.environ.items() if k.upper() in
            {"PATH","PATHEXT","SYSTEMROOT","WINDIR","TEMP","TMP","COMSPEC"}}

def make_mp3(path,seconds=2):
    subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i","anullsrc=r=24000:cl=mono","-t",str(seconds),"-c:a","libmp3lame",str(path)],check=True)

class TimingTests(unittest.TestCase):
    def test_measured_segments_and_words(self):
        data=[{"start":100,"end":2000,"text":"မြန်မာ စာတန်း","words":[{"start":100,"end":500,"text":"မြန်မာ "},{"start":800,"end":1500,"text":"စာတန်း"}]},
              {"start":2300,"end":2800,"text":"စမ်းသပ်မှု။","words":[]}]
        cues,fallback=manual_voice.make_cues(data,3)
        self.assertEqual(cues[0]["start"],100);self.assertEqual(cues[0]["end"],1500)
        self.assertEqual(cues[-1]["start"],2300);self.assertEqual(cues[-1]["end"],2800)
        self.assertEqual(fallback,1)
    def test_unrecognized_speech(self):
        with self.assertRaisesRegex(ValueError,"No usable Burmese"):
            manual_voice.make_cues([{"start":100,"end":800,"text":"hello","words":[]}],1)
    def test_split_long_segment(self):
        data=[{"start":200,"end":4900,"text":MY*6,"words":[]}]
        cues,fallback=manual_voice.make_cues(data,5)
        self.assertGreater(len(cues),1);self.assertEqual(cues[0]["start"],200);self.assertEqual(cues[-1]["end"],4900)
        self.assertTrue(all(a["end"]<=b["start"] for a,b in zip(cues,cues[1:])))

@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
class ManualTests(unittest.TestCase):
    def setup_job(self,p,count=2):
        src=p/"source.mp4";silent_source(src);root=p/"job"
        cfg=common.validated_settings({"MOVIE_PATH":str(src),"OUTPUT_FORMAT":"source","OUTPUT_FPS":24})
        options=opts(count=count,visual_enabled=True,voice_mode="manual",cloud_consent=False)
        job=auto_series.prepare(root,cfg,options)
        self.assertEqual(auto_series.voice_mode(job),"manual");self.assertFalse(job["cloud_consent"])
        with patch.object(auto_series,"preflight"),patch.object(visual_engine,"request_observation",side_effect=observation),patch.object(series,"ollama_chunk",return_value=MY),patch.object(series,"azure_wav",side_effect=AssertionError("No Azure")),patch.dict(os.environ,offline_env(),clear=True):
            summary=auto_series.run(root)
        self.assertEqual(summary["scripts_ready"],count);self.assertEqual(summary["drafts"],0)
        self.assertEqual(auto_series.read_status(root)["stage"],"awaiting_voice")
        return root
    def test_manual_preflight_no_azure(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=pathlib.Path(tmp);src=p/"test.mp4";silent_source(src)
            job=auto_series.prepare(p/"job",common.validated_settings({"MOVIE_PATH":str(src)}),opts(visual_enabled=True,voice_mode="manual",cloud_consent=False))
            from unittest.mock import MagicMock
            response=MagicMock();response.__enter__.return_value.read.return_value='{"models":[]}'
            with patch.dict(os.environ,offline_env(),clear=True),patch.object(auto_series,"urlopen",return_value=response),patch.object(visual_engine,"check_model",return_value="local"):
                auto_series.preflight(job)
    def test_manual_partial_batch_resume_caption_edit_and_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=pathlib.Path(tmp);root=self.setup_job(p)
            folder=p/"voices";folder.mkdir();a=folder/"Part_01.mp3";b=folder/"Part_02.mp3"
            make_mp3(a)
            with self.assertRaisesRegex(ValueError,"right to use"):
                manual_voice.import_folder(root,folder,False)
            self.assertEqual(manual_voice.import_folder(root,folder,True),[1])
            fake=FakeNarrationWhisper()
            with patch.object(auto_series,"make_whisper",return_value=fake),patch.object(series,"azure_wav",side_effect=AssertionError("No Azure")):
                summary=manual_voice.run(root)
                self.assertEqual(summary["drafts"],1);self.assertEqual(fake.calls,1)
                m=series.load(root);first,second=m["parts"]
                self.assertTrue(series.draft_valid(root,first));self.assertFalse(first["approved_hash"])
                self.assertFalse(second.get("draft_output"))
                d=series.part_dir(root,first);out=d/first["draft_output"]
                self.assertTrue(out.is_file());self.assertTrue(subtitles.parse_srt((d/"subtitles.srt").read_text(),True))
                stamp=out.stat().st_mtime_ns
                manual_voice.run(root);self.assertEqual(fake.calls,1);self.assertEqual(out.stat().st_mtime_ns,stamp)
                corrected=(d/"subtitles.srt").read_text().replace(MY,MY+" စာတန်း။")
                manual_voice.edit_captions(root,1,corrected)
                self.assertFalse(series.draft_valid(root,series.load(root)["parts"][0]))
                manual_voice.run(root,1);self.assertEqual(fake.calls,1)
                self.assertIn("စာတန်း။",(d/"subtitles.srt").read_text())
                make_mp3(b)
                self.assertEqual(set(manual_voice.import_folder(root,folder,True)),{1,2})
                summary=manual_voice.run(root);self.assertEqual(summary["drafts"],2);self.assertEqual(fake.calls,2)
                series.review_all_drafts(root,True,True,True);series.run_render(root)
                self.assertTrue(all(x["output"] for x in series.load(root)["parts"]))
                series.edit_part(root,1,MY+" ပြင်ဆင်ချက်။")
                self.assertFalse(manual_voice.assigned(root,series.load(root)["parts"][0]))
                with self.assertRaisesRegex(ValueError,"no matching MP3"):manual_voice.run(root,1)
    def test_script_bundle_and_http(self):
        from urllib.request import urlopen,Request
        from urllib.error import HTTPError
        with tempfile.TemporaryDirectory() as tmp:
            p=pathlib.Path(tmp);root=self.setup_job(p,1)
            proc=subprocess.Popen([sys.executable,str(ROOT/"app.py"),"--no-browser"],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,env={**os.environ,"DIGITALNET_PROJECTS":str(p/"projects")})
            try:
                address=proc.stdout.readline().split()[-1].strip().rstrip("/")
                page=urlopen(address).read().decode();token=re.search(r'name="dn-token" content="([^"]+)"',page)[1]
                self.assertIn('value="manual"',page);self.assertIn('value="edge" selected',page);self.assertIn("manual-batch",page)
                def api(path,body=None):
                    req=Request(address+path,headers={"X-DN-Token":token,"Content-Type":"application/json"},data=json.dumps(body).encode() if body is not None else None)
                    return json.load(urlopen(req,timeout=30))
                data=api("/api/create",{"name":"Manual API test"})
                dest=p/"projects"/data["id"]/"series";root.rename(dest)
                # Re-root only affects local voice staging, not original source fingerprint.
                self.assertEqual(api("/api/series/auto?id="+data["id"])["job"]["voice_mode"],"manual")
                recording=p/"Part_01.mp3";make_mp3(recording)
                manual_voice.assign(dest,{1:recording},True)
                req=Request(address+"/media/series?id="+data["id"]+"&part=1&kind=mp3&download=1",headers={"X-DN-Token":token})
                with urlopen(req) as resp:
                    self.assertIn("Part_01.mp3",resp.headers["Content-Disposition"])
                    self.assertEqual(resp.read(),recording.read_bytes())
                with urlopen(Request(address+"/media/manual-scripts?id="+data["id"],headers={"X-DN-Token":token})) as res:
                    with zipfile.ZipFile(io.BytesIO(res.read())) as z:
                        self.assertEqual(z.read("Part_01.txt").decode(),MY)
                        self.assertIn("Part_Timeline.txt",z.namelist())
                with self.assertRaises(HTTPError):api("/api/series/manual-start",{"id":data["id"],"action":"folder","folder":str(p),"authorized":False})
                with self.assertRaises(HTTPError):api("/api/series/start",{"id":data["id"],"action":"synthesize","cloud_consent":True})
            finally:proc.terminate();proc.wait(timeout=10);proc.stdout.close()
    def test_duplicate_and_out_of_range(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=pathlib.Path(tmp);root=self.setup_job(p,1);folder=p/"voices";folder.mkdir()
            (folder/"Part_01.mp3").touch();(folder/"Part_01.wav").touch()
            with self.assertRaisesRegex(ValueError,"Duplicate"):manual_voice.folder_files(folder,series.load(root))
            (folder/"Part_01.wav").unlink();(folder/"Part_02.mp3").touch()
            with self.assertRaisesRegex(ValueError,"no such part"):manual_voice.folder_files(folder,series.load(root))

if __name__=="__main__":unittest.main()
