import io, json, pathlib, tempfile, unittest, sys, subprocess, shutil, wave
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import series, subtitles, common
MY="ဇာတ်ကြောင်းကို အသေးစိတ် ပြန်လည်ပြောပြနေပါသည်။"
def wav(path,seconds):
    with wave.open(str(path),"wb") as f:
        f.setparams((1,2,24000,0,"NONE","not compressed"));f.writeframes(b"\0\0"*round(seconds*24000))
class SeriesTests(unittest.TestCase):
    def test_source_partition(self):
        ranges=series.split_ranges(7801,"duration",10,10)
        self.assertEqual(len(ranges),14);self.assertEqual(ranges[0],(0,600));self.assertEqual(ranges[-1],(7800,7801))
        self.assertTrue(all(x[1]==y[0] for x,y in zip(ranges,ranges[1:])))
        self.assertEqual(series.split_ranges(7801,"fixed",10,10)[-1][1],7801)
        self.assertEqual(len(series.split_ranges(7801,"fixed",10,10)),10)
    def test_clean_timestamp_and_route(self):
        raw="Chapter 1: Opening\n\n1\n00:00:00,000 --> 00:00:02,000\nHello [ __ ] there.\n\n2\n00:00:03,000 --> 00:00:04,000\nSecond event."
        e,t=series.parse_transcript(raw);self.assertTrue(t);self.assertEqual([x["text"] for x in e],["Hello there.","Second event."])
        self.assertEqual(series.distribute(e,t,[(0,3),(3,5)],5),["Hello there.","Second event."])
        e,t=series.parse_transcript("Opening narrative.\n\nNext narrative.")
        self.assertFalse(t);parts=series.distribute(e,t,[(0,3),(3,6)],6)
        self.assertEqual("".join("".join(parts).split()),"Openingnarrative.Nextnarrative.")
    def test_ollama_response_and_no_truncation(self):
        class Resp:
            def __enter__(self):return self
            def __exit__(self,*a):pass
            def read(self):return json.dumps({"response":json.dumps({"narration":MY}),"done_reason":"stop"}).encode()
        with patch.object(series,"urlopen",return_value=Resp()) as call:
            self.assertEqual(series.ollama_chunk("local","Source details","",1,1,1,200),MY)
            self.assertIn("Never invent",json.loads(call.call_args.args[0].data)["prompt"])
    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_real_two_part_render_and_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=pathlib.Path(tmp);source=p/"source.mp4"
            subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i","testsrc2=s=360x640:r=10:d=4","-c:v","libx264",str(source)],check=True)
            cfg=common.validated_settings({"MOVIE_PATH":str(source),"OUTPUT_FORMAT":"source","OUTPUT_FPS":24,"ENABLE_ZOOM":False})
            root=p/"series";opts={"mode":"fixed","count":2,"authorized":True,"rights_note":"Original synthetic footage and test script"}
            m=series.create(root,cfg,"[00:00] Original first scene.\n[00:02] Original second scene.",opts)
            self.assertEqual(len(m["parts"]),2);self.assertTrue(m["timed"])
            with patch.object(series,"ollama_chunk",return_value=MY) as mock:
                series.generate(root);self.assertEqual(mock.call_count,2)
                series.generate(root);self.assertEqual(mock.call_count,2)
            for n in (1,2):
                part=series.edit_part(root,n,MY,True);self.assertEqual(part["state"],"approved")
                audio=p/f"voice{n}.wav";srt=p/f"voice{n}.srt";wav(audio,2.2)
                srt.write_text(subtitles.build_srt([{"start":0,"end":2000,"text":MY}]),encoding="utf-8")
                series.import_voice(root,n,audio,srt)
            with self.assertRaisesRegex(ValueError,"final media review"):series.run_render(root)
            for n in (1,2):series.media_review(root,n,True)
            series.run_render(root)
            m=series.load(root)
            for part in m["parts"]:
                d=series.part_dir(root,part);out=d/part["output"]
                self.assertTrue(out.is_file());self.assertAlmostEqual(common.ffprobe(out)["duration"],2.2,delta=.3)
                self.assertIn(MY,(d/"cache/series_caption.ass").read_text(encoding="utf-8").replace(chr(92)+"N"," "))
                self.assertIn("အပိုင်း",(d/"cache/series_caption.ass").read_text(encoding="utf-8"))
            first=series.part_dir(root,m["parts"][0])/m["parts"][0]["output"];mtime=first.stat().st_mtime_ns
            series.run_render(root);self.assertEqual(first.stat().st_mtime_ns,mtime)
            series.edit_part(root,1,MY+" နောက်တစ်ကြောင်း။",True)
            self.assertFalse(series.voice_valid(root,series.load(root)["parts"][0]))
    @unittest.skipUnless(shutil.which("ffmpeg"),"FFmpeg required")
    def test_interrupted_generation_resumes_chunk(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=pathlib.Path(tmp);source=p/"source.mp4"
            subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i","color=c=blue:s=64x64:r=5:d=1","-c:v","libx264",str(source)],check=True)
            root=p/"series";cfg=common.validated_settings({"MOVIE_PATH":str(source)})
            series.create(root,cfg,"[00:00] "+"A detailed event. "*250,{"mode":"fixed","count":1,"authorized":True,"rights_note":"Own fixture"})
            with patch.object(series,"ollama_chunk",side_effect=[MY,RuntimeError("failure"),RuntimeError("failure")]):
                with self.assertRaises(RuntimeError):series.generate(root)
            self.assertEqual(series.load(root)["parts"][0]["chunks_done"],1)
            with patch.object(series,"ollama_chunk",return_value=MY) as retry:
                series.generate(root);part=series.load(root)["parts"][0]
                self.assertEqual(retry.call_count,part["chunks_total"]-1)
                self.assertEqual(part["chunks_done"],part["chunks_total"])
    @unittest.skipUnless(shutil.which("ffmpeg"),"FFmpeg required")
    def test_mock_azure_audio_and_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=pathlib.Path(tmp);source=p/"source.mp4"
            subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i","color=c=blue:s=64x64:r=5:d=2","-c:v","libx264",str(source)],check=True)
            root=p/"series";cfg=common.validated_settings({"MOVIE_PATH":str(source)})
            series.create(root,cfg,"[00:00] Own story.",{"mode":"fixed","count":1,"authorized":True,"rights_note":"Own fixture"})
            with patch.object(series,"ollama_chunk",return_value=MY):series.generate(root)
            series.edit_part(root,1,MY,True)
            payload=io.BytesIO()
            with wave.open(payload,"wb") as f:
                f.setparams((1,2,24000,0,"NONE","not compressed"));f.writeframes(b"\0\0"*24000)
            with patch.object(series,"azure_wav",return_value=payload.getvalue()) as synth:
                series.synthesize(root);self.assertGreater(synth.call_count,0);calls=synth.call_count
                series.synthesize(root);self.assertEqual(synth.call_count,calls)
            part=series.load(root)["parts"][0];self.assertTrue(series.voice_valid(root,part))
            self.assertTrue(subtitles.parse_srt((series.part_dir(root,part)/"subtitles.srt").read_text(encoding="utf-8"),True,part["voice_duration"]))
    @unittest.skipUnless(shutil.which("ffmpeg"),"FFmpeg required")
    def test_http_series_workflow(self):
        import os,re
        from urllib.request import urlopen,Request
        with tempfile.TemporaryDirectory() as tmp:
            p=pathlib.Path(tmp);source=p/"source.mp4"
            subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i","color=c=blue:s=64x64:r=5:d=2","-c:v","libx264",str(source)],check=True)
            proc=subprocess.Popen([sys.executable,str(ROOT/"app.py"),"--no-browser"],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,env={**os.environ,"DIGITALNET_PROJECTS":str(p/"projects")})
            try:
                address=proc.stdout.readline().split()[-1].strip().rstrip("/")
                page=urlopen(address).read().decode();token=re.search(r'name="dn-token" content="([^"]+)"',page)[1]
                def api(path,body=None):
                    req=Request(address+path,headers={"X-DN-Token":token,"Content-Type":"application/json"},data=json.dumps(body).encode() if body is not None else None)
                    return json.load(urlopen(req,timeout=30))
                self.assertIn("series-parts",page)
                self.assertIn("refreshSeries",urlopen(address+"/series.js").read().decode())
                data=api("/api/create",{"name":"Series test"});data["settings"]["MOVIE_PATH"]=str(source)
                self.assertEqual(api("/api/series?id="+data["id"])["parts"],[])
                m=api("/api/series/create",{**data,"transcript":"[00:00] First event."+chr(10)+"[00:01] Second event.","options":{"mode":"fixed","count":2,"authorized":True,"rights_note":"Own test media"}})
                self.assertEqual(len(m["parts"]),2)
                detail=api("/api/series/part?id="+data["id"]+"&part=2");self.assertIn("Second event",detail["source"])
            finally:proc.terminate();proc.wait(timeout=10);proc.stdout.close()
if __name__=="__main__":unittest.main()
