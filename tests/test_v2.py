"""V2 offline integration tests. Synthetic footage and silent fixture audio only."""
import json, os, pathlib, tempfile, unittest, sys, subprocess, shutil, wave, re, time
from unittest.mock import patch
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from html.parser import HTMLParser
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import common, compliance, engine, visuals, subtitles
from test_editor import cwd

def sample_plan(path,cfg,script):
    plan={"signature":"fixture","basis":common.plan_basis(cfg,script),"scenes":[{"text":script,"duration":2.0,"start":0.0,"end":2.0,"movie_start":0.0,"movie_max_end":2.0,"clip_score":0.5,"needs_review":False,"visual":"card" if cfg["CONTENT_MODE"]=="original" else "source"}]}
    common.write_json(path/"scene_plan.json",plan)
def signoff(path,cfg,script,platforms=None):
    assets=compliance.assets(cfg,script)
    rights={a["id"]:{"status":"owned","evidence":"Synthetic fixture created locally","credit":"Original synthetic test","platforms":platforms or ["youtube","tiktok"],"commercial":True,"attribution_required":False,"verified":True} for a in assets}
    flags=compliance.flags(script,compliance.plan_data(path))
    return compliance.save_state(path,cfg,script,{"rights":rights,"scope":"commercial","disclosure":"not_required","ai_note":"Generic test narration and abstract original cards.","checks":{k:True for k in compliance.CHECKS},"reviewed":[x["id"] for x in flags],"signoff":True})

class ComplianceTests(unittest.TestCase):
    def test_profiles(self):
        for profile,fmt,file in [("tiktok","9:16","tiktok.mp4"),("youtube_shorts","9:16","youtube_shorts.mp4"),("youtube_long","16:9","youtube_long.mp4")]:
            cfg=common.validated_settings({"SUBTITLE_MODE":"en","USE_BRAND_LOGO":False,"OUTPUT_PROFILE":profile,"OUTPUT_FORMAT":"1:1"})
            self.assertEqual(cfg["OUTPUT_FORMAT"],fmt);self.assertEqual(cfg["FINAL_VIDEO"],file)
        cfg=common.validated_settings({"SUBTITLE_MODE":"en","USE_BRAND_LOGO":False,"CONTENT_MODE":"original"},require_files=True);self.assertEqual(cfg["MOVIE_PATH"],"")
    def test_rights_flags_stale_and_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=pathlib.Path(tmp);music=p/"licensed";music.mkdir()
            # This is a silent test audio file, not music. No third-party recording.
            with wave.open(str(music/"test.wav"),"wb") as f:
                f.setparams((1,2,24000,0,"NONE","not compressed"));f.writeframes(b"\0\0"*24000)
            src=p/"source.mp4";src.write_bytes(b"fixture")
            script="Our review addresses danger and injury in the fictional scene."
            cfg=common.validated_settings({"SUBTITLE_MODE":"en","USE_BRAND_LOGO":False,"MOVIE_PATH":str(src),"BGM_DIR":str(music),"OUTPUT_PROFILE":"youtube_long"})
            sample_plan(p,cfg,script)
            pre=compliance.preflight(p,cfg,script);self.assertFalse(pre["ready"]);self.assertFalse(pre["audio_ready"]);self.assertGreater(len(pre["flags"]),0)
            blocked=signoff(p,cfg,script,["tiktok"]);self.assertFalse(blocked["ready"]);self.assertTrue(any("platform" in b.lower() for b in blocked["blockers"]))
            ready=signoff(p,cfg,script,["youtube"]);self.assertTrue(ready["ready"],ready["blockers"]);self.assertTrue(ready["audio_ready"])
            data=compliance.report(p,"Fixture <review>",cfg,script)
            self.assertEqual(data["result"],"Self-check complete")
            html=(p/"compliance_youtube_long_draft.html").read_text();self.assertIn("Fixture &lt;review&gt;",html);self.assertIn("Original synthetic test",html)
            src.write_bytes(b"changed source")
            stale=compliance.preflight(p,cfg,script);self.assertFalse(stale["ready"]);self.assertFalse(stale["fresh"])
            self.assertTrue(any("stale" in b.lower() for b in stale["blockers"]))
    def test_original_card_asset_and_disclosure(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=pathlib.Path(tmp);cfg=common.validated_settings({"SUBTITLE_MODE":"en","USE_BRAND_LOGO":False,"CONTENT_MODE":"original","OUTPUT_PROFILE":"tiktok"})
            script="Our original interpretation centers on visual storytelling."
            sample_plan(p,cfg,script);state=signoff(p,cfg,script)
            self.assertTrue(state["ready"],state["blockers"]);self.assertEqual({a["kind"] for a in state["assets"]},{"Narration script","Original graphics"})
            old=state["state"];old["disclosure"]="required";old["ai_note"]="Realistic synthetic image";old["signoff"]=True
            state=compliance.save_state(p,cfg,script,old);self.assertTrue(state["ready"]);self.assertIn("AI-assisted",state["caption"])
            self.assertFalse(compliance.preflight(p,cfg,script+" Changed.")["ready"])
    def test_static_dashboard(self):
        class Parser(HTMLParser):
            ids=[]
            def handle_starttag(self,tag,attrs):
                attrs=dict(attrs)
                if "id" in attrs:self.ids.append(attrs["id"])
        p=Parser();p.feed((ROOT/"web/index.html").read_text())
        self.assertEqual(len(p.ids),len(set(p.ids)),"duplicate HTML ids")
        for name in ("panel-compliance","rights-list","checklist","make-report","preview-card","profile","content-mode","ai-viewpoint","export-select"):self.assertIn(name,p.ids)
    def test_review_prompt(self):
        import app
        class Response:
            def __enter__(self):return self
            def __exit__(self,*a):pass
            def read(self):return b'{"response":"An original critical review."}'
        with self.assertRaises(ValueError):app.generate_script({"mode":"review","model":"local","notes":"Notes","seconds":60})
        with patch.object(app,"urlopen",return_value=Response()) as req:
            result=app.generate_script({"mode":"review","model":"local","notes":"Notes","viewpoint":"The visual choices build empathy.","seconds":60})
            self.assertIn("critical review",result["script"])
            sent=json.loads(req.call_args.args[0].data);self.assertIn("visual choices build empathy",sent["prompt"])
    def test_preflight_gate_before_process(self):
        import app
        with tempfile.TemporaryDirectory() as tmp,patch.object(app,"PROJECTS",pathlib.Path(tmp)),patch.object(app,"capabilities",return_value={"ffmpeg":True,"ai":True}),patch.object(app.subprocess,"Popen") as spawn:
            p=app.create_project("Blocked");p["settings"]["CONTENT_MODE"]="original";p["script"]="Own commentary."
            with self.assertRaisesRegex(ValueError,"Preflight blocked"):app.start_job({**p,"mode":"render"})
            spawn.assert_not_called()

@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
class VisualTests(unittest.TestCase):
    def test_original_render_with_fixture_narration(self):
        import numpy
        with tempfile.TemporaryDirectory() as tmp,cwd(tmp):
            p=pathlib.Path(tmp);script="A thoughtful original review."
            (p/"narration.txt").write_text(script,encoding="utf-8")
            cfg=common.validated_settings({"CONTENT_MODE":"original","OUTPUT_PROFILE":"tiktok","ENCODER_MODE":"cpu","DEVICE_MODE":"cpu","RENDER_WORKERS":1})
            common.write_json("config.json",cfg)
            class Cuda:
                @staticmethod
                def is_available():return False
            class Torch: cuda=Cuda()
            def voice(paragraphs,raw,path,srt,temp,device,allow_resume=True):
                with wave.open(path,"wb") as f:
                    f.setparams((1,2,24000,0,"NONE","not compressed"));f.writeframes(b"\0\0"*24000)
                pathlib.Path(srt).write_text("1\n00:00:00,000 --> 00:00:01,000\nA thoughtful original review.\n",encoding="utf-8")
                return [{"text":script,"anchor_sec":None,"start":0,"speech_end":1,"end":1,"duration":1}],1.0
            with patch.multiple(engine,load_ai=lambda:None,torch=Torch(),np=numpy,generate_voiceover_and_srt=voice),patch.object(subtitles,"translate_batch",return_value=["ဒီဇာတ်လမ်းကို သုံးသပ်ကြည့်ပါ။"]):
                with patch.object(sys,"argv",["engine.py","--config","config.json","--plan-only"]):engine.main()
                self.assertEqual(compliance.plan_data(p)["scenes"][0]["visual"],"card")
                self.assertEqual(compliance.plan_data(p)["basis"],common.plan_basis(cfg,script))
                self.assertTrue(signoff(p,cfg,script)["ready"])
                with patch.object(sys,"argv",["engine.py","--config","config.json","--use-plan"]):engine.main()
                info=common.ffprobe("tiktok.mp4")
                self.assertEqual((info["width"],info["height"]),(1080,1920))
                self.assertIn("ဒီဇာတ်လမ်း", (p/"subtitles.srt").read_text(encoding="utf-8"))
                self.assertIn("ဒီဇာတ်လမ်း", (p/"cache/final_caption.ass").read_text(encoding="utf-8"))
                self.assertAlmostEqual(info["duration"],1,delta=.25)
                self.assertTrue((p/"cache/0001_clip.mp4.png").is_file())
                self.assertTrue(compliance.preflight(p,cfg,script)["ready"])
    def test_graphic_and_profile_preview(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp,cwd(tmp):
            cfg=common.validated_settings({"SUBTITLE_MODE":"en","USE_BRAND_LOGO":False,"CONTENT_MODE":"original","OUTPUT_PROFILE":"youtube_long","CARD_STYLE":"paper"})
            common.write_json("config.json",cfg);pathlib.Path("narration.txt").write_text("An original graphic",encoding="utf-8")
            with patch.object(sys,"argv",["engine.py","--config","config.json","--preview","0"]):engine.main()
            with Image.open("preview.jpg") as img:self.assertEqual(img.size,(1920,1080))
    def test_mixed_source_card_concat_and_export_report(self):
        import app
        with tempfile.TemporaryDirectory() as tmp,cwd(tmp):
            p=pathlib.Path(tmp);src=p/"source.mp4"
            subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i","testsrc2=s=320x180:r=25:d=3","-c:v","libx264",str(src)],check=True)
            cfg=common.validated_settings({"SUBTITLE_MODE":"en","USE_BRAND_LOGO":False,"CONTENT_MODE":"mixed","MOVIE_PATH":str(src),"OUTPUT_FORMAT":"source"})
            script="An original perspective."
            common.write_json("project.json",{"name":"Fixture","settings":cfg})
            pathlib.Path("narration.txt").write_text(script,encoding="utf-8")
            sample_plan(p,cfg,script);snap=signoff(p,cfg,script)
            with patch.multiple(engine,OUTPUT_PROFILE="custom",OUTPUT_FORMAT="source",FIT_MODE="contain",FLIP_VIDEO=False,ENABLE_ZOOM=False,CARD_STYLE="teal"):
                base={"orig_w":320,"orig_h":180,"fps":30,"encoder":"libx264","movie_path":str(src),"movie_start":0.0,"movie_max_end":1.2,"total_frames":30,"motion_frames":30,"text":"An original perspective.","total_scenes":2}
                engine.render_single_clip({**base,"idx":0,"out_path":"source_clip.mp4","visual":"source"})
                engine.render_single_clip({**base,"idx":1,"out_path":"card_clip.mp4","visual":"card"})
                pathlib.Path("concat.txt").write_text("file 'source_clip.mp4'\nfile 'card_clip.mp4'\n",encoding="utf-8")
                subprocess.run(["ffmpeg","-v","error","-y","-f","concat","-safe","0","-i","concat.txt","-c","copy","final_video.mp4"],check=True)
                self.assertAlmostEqual(common.ffprobe("final_video.mp4")["duration"],2,delta=.15)
            pathlib.Path("subtitles.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nAn original perspective.\n")
            class FakeProcess:
                stdout=iter(["DN_EVENT {"+'"stage":"complete","percent":100,"message":"Done"}'+"\n"])
                def wait(self):return 0
            with patch.object(app,"STATE",{"running":True,"logs":[]}),patch.object(app,"STOP",False):
                app.read_job(FakeProcess(),p,"render",cfg,{"name":"Fixture","script":script},snap)
                self.assertEqual(app.STATE["stage"],"complete",app.STATE)
            data=json.loads(pathlib.Path("compliance_custom_export.json").read_text())
            self.assertEqual(data["export_metadata"]["width"],320)
            self.assertTrue(pathlib.Path("final_video.srt").exists())
            self.assertEqual(data["result"],"Self-check complete")
    def test_v2_http(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=pathlib.Path(tmp); env={**os.environ,"DIGITALNET_PROJECTS":str(p/"projects")}
            proc=subprocess.Popen([sys.executable,str(ROOT/"app.py"),"--no-browser"],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,env=env)
            try:
                address=proc.stdout.readline().split()[-1].strip().rstrip("/")
                html=urlopen(address).read().decode();token=re.search(r'name="dn-token" content="([^"]+)"',html)[1]
                def api(path,body=None):
                    req=Request(address+path,headers={"X-DN-Token":token,"Content-Type":"application/json"},data=json.dumps(body).encode() if body is not None else None)
                    return json.load(urlopen(req,timeout=30))
                self.assertIn("refreshCompliance",urlopen(address+"/compliance.js").read().decode())
                d=api("/api/create",{"name":"Original project"});d["settings"].update(CONTENT_MODE="original",OUTPUT_PROFILE="tiktok",SUBTITLE_MODE="en",USE_BRAND_LOGO=False,LOGO_PATH="");d["script"]="A creator's original analysis."
                d=api("/api/save",d);pid=d["id"];project=p/"projects"/pid
                api("/api/visual",{"id":pid,"text":"Original artwork"})
                card=urlopen(address+"/media/card?id="+pid+"&token="+token).read();self.assertTrue(card.startswith(b"\x89PNG"))
                sample_plan(project,d["settings"],d["script"])
                pre=api("/api/compliance?id="+pid);self.assertFalse(pre["ready"])
                rights={a["id"]:{"status":"owned","evidence":"Original fixture","credit":"Test author","platforms":["tiktok"],"commercial":True,"verified":True} for a in pre["assets"]}
                ready=api("/api/compliance/save",{"id":pid,"rights":rights,"scope":"commercial","disclosure":"not_required","ai_note":"Non-realistic original graphics","checks":{k:True for k in compliance.CHECKS},"reviewed":[],"signoff":True})
                self.assertTrue(ready["ready"],ready["blockers"])
                result=api("/api/compliance/report",{"id":pid})
                self.assertEqual(result["result"],"Self-check complete")
                response=urlopen(address+"/media/report?id="+pid+"&profile=tiktok&kind=draft&token="+token).read()
                self.assertIn(b"Self-check complete",response)
            finally:proc.terminate();proc.wait(timeout=10);proc.stdout.close()

if __name__=="__main__":unittest.main()
