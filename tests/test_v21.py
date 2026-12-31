import pathlib, tempfile, unittest, sys, subprocess, shutil
from unittest.mock import patch
from PIL import Image
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import common, engine, subtitles, compliance
from test_editor import cwd
from test_v2 import sample_plan, signoff
MY="ဒီဇာတ်လမ်းကို ဆက်လက်ကြည့်ရှုပါ။"
class MyanmarTests(unittest.TestCase):
    def test_defaults(self):
        c=common.validated_settings({})
        self.assertEqual(c["LOGO_POSITION"],"top_left")
        self.assertEqual(pathlib.Path(c["LOGO_PATH"]),common.BRAND_LOGO)
        self.assertTrue(common.BRAND_LOGO.is_file())
        self.assertEqual(c["SUBTITLE_MODE"],"my_auto")
        self.assertTrue(c["COVER_SOURCE_CAPTIONS"])
        self.assertGreaterEqual(c["SUBTITLE_FONT_SIZE"],24)
    def test_import_and_edit_invalidates_review(self):
        with tempfile.TemporaryDirectory() as tmp,cwd(tmp):
            p=pathlib.Path(tmp);src=p/"input.srt";script="Our original review."
            src.write_text(subtitles.build_srt([{"start":0,"end":2000,"text":MY}]),encoding="utf-8")
            cfg=common.validated_settings({"CONTENT_MODE":"original","SUBTITLE_MODE":"my_srt","MYANMAR_SRT_PATH":str(src)})
            sample_plan(p,cfg,script)
            self.assertFalse(signoff(p,cfg,script)["ready"])
            subtitles.prepare(cfg,script,[],2,None,"cache")
            self.assertTrue(signoff(p,cfg,script)["ready"])
            subtitles.edit(p,cfg,script,subtitles.build_srt([{"start":0,"end":2000,"text":"သုံးသပ်ချက်ကို ဖတ်ရှုပါ။"}]))
            self.assertFalse(compliance.preflight(p,cfg,script)["fresh"])
            self.assertTrue(signoff(p,cfg,script)["ready"])
            src.write_text(src.read_text(encoding="utf-8")+"\n",encoding="utf-8")
            self.assertIsNone(subtitles.existing(p,cfg,script))
            with self.assertRaises(ValueError):subtitles.parse_srt("1\n00:00:00,000 --> 00:00:01,000\nEnglish only",True,2)
    def test_translation_timing_and_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=pathlib.Path(tmp)/"translation.json"
            seg=[{"text":"Our original review.","start":0,"speech_end":2,"end":2.2},{"text":"Another scene.","start":2.2,"speech_end":4,"end":4}]
            with patch.object(subtitles,"translate_batch",return_value=[MY,"နောက်ထပ်ဇာတ်ဝင်ခန်း။"]) as mock:
                a=subtitles.translate_segments(seg,"local",p)
                b=subtitles.translate_segments(seg,"local",p)
                self.assertEqual(a,b);self.assertEqual(mock.call_count,1)
            self.assertEqual(a[0]["start"],0);self.assertEqual(a[-1]["end"],4000)
            self.assertTrue(subtitles.parse_srt(subtitles.build_srt(a),True,4))
    @unittest.skipUnless(shutil.which("ffmpeg"),"FFmpeg required")
    def test_preview_logo_and_caption_coverage(self):
        with tempfile.TemporaryDirectory() as tmp,cwd(tmp):
            src=pathlib.Path(tmp)/"fixture.mp4"
            subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i","color=c=blue:s=720x1280:d=1:r=5","-vf","drawbox=x=100:y=1100:w=520:h=40:color=white:t=fill","-c:v","libx264",str(src)],check=True)
            cfg=common.validated_settings({"MOVIE_PATH":str(src),"OUTPUT_PROFILE":"tiktok","ENABLE_ZOOM":False,"ENABLE_COLOR_GRADE":False,"FLIP_VIDEO":False})
            common.write_json("config.json",cfg)
            with patch.object(sys,"argv",["engine.py","--config","config.json","--preview","0"]):engine.main()
            with Image.open("preview.jpg") as img:
                self.assertEqual(img.size,(1080,1920));r,g,b=img.getpixel((30,1650));self.assertLess(max(r,g,b),40)
                # Logo changes upper-left region; same-height right side remains blue.
                left=img.crop((18,18,173,173));right=img.crop((907,18,1062,173));self.assertNotEqual(left.tobytes(),right.tobytes())
                white=sum(1 for r,g,b in img.crop((200,1550,880,1850)).getdata() if min(r,g,b)>185);self.assertGreater(white,100)
            self.assertIn("ဒီဇာတ်လမ်း",pathlib.Path("cache/preview_caption.ass").read_text(encoding="utf-8"))
if __name__=="__main__":unittest.main()
