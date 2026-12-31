import pathlib,sys,tempfile,unittest,shutil
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import auto_series,series,edge_voice,common,subtitles,manual_voice,visual_engine
from test_auto_series import opts,MY
from test_visual import silent_source,observation
from test_manual_voice import make_mp3,FakeNarrationWhisper

def metadata(text):
    return [{"kind":"SentenceBoundary","offset":1000000,"duration":14000000,"text":text}]

class EdgeTimingTests(unittest.TestCase):
    def test_outer_silence(self):
        import wave
        with tempfile.TemporaryDirectory() as tmp:
            f=pathlib.Path(tmp)/"voice.wav"
            with wave.open(str(f),"wb") as w:
                w.setparams((1,2,24000,0,"NONE","not compressed"))
                w.writeframes(bytes(12000)+bytes([0,4])*24000+bytes(36000))
            cues=[dict(start=100,end=1500,text=MY)]
            aligned=edge_voice.align_outer_silence(f,cues)
            self.assertEqual((aligned[0]["start"],aligned[0]["end"]),(230,1270))
            self.assertEqual(cues[0]["end"],1500)

    def test_silent_and_multi_cue_edges(self):
        import wave
        cues=[dict(start=0,end=800,text=MY),dict(start=850,end=2000,text=MY)]
        with tempfile.TemporaryDirectory() as tmp:
            f=pathlib.Path(tmp)/"sample.wav"
            for signal in (bytes(24000),bytes([0,8])*12000):
                with wave.open(str(f),"wb") as w:
                    w.setparams((1,2,12000,0,"NONE","not compressed"))
                    w.writeframes(bytes(6000)+signal+bytes(18000))
                rows=edge_voice.align_outer_silence(f,cues)
                if not any(signal):self.assertEqual(rows,cues)
                else:self.assertEqual([(row["start"],row["end"]) for row in rows],[(230,800),(850,1270)])

    def test_measured_sentence(self):
        cues,approx=edge_voice.boundary_cues(metadata(MY),2,MY)
        self.assertEqual(cues[0]["start"],100)
        self.assertEqual(cues[-1]["end"],1500)
        self.assertTrue(all(a["end"]<=b["start"] for a,b in zip(cues,cues[1:])))
    def test_reject_invalid_or_incomplete_metadata(self):
        for invalid in ([],metadata("စာ"),metadata("hello"),[dict(metadata(MY)[0],duration=40000000)]):
            with self.assertRaises(ValueError):edge_voice.boundary_cues(invalid,2,MY)

@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
class EdgeIntegrationTests(unittest.TestCase):
    def setup_job(self,p,count=2):
        src=p/"source.mp4";silent_source(src);root=p/"job"
        cfg=common.validated_settings({"MOVIE_PATH":str(src),"OUTPUT_FORMAT":"source","OUTPUT_FPS":24})
        options=opts(count=count,visual_enabled=True,voice_mode="edge",cloud_consent=False,edge_consent=True,edge_rights=True)
        with self.assertRaisesRegex(ValueError,"usage rights"):
            auto_series.prepare(root,cfg,dict(options,edge_rights=False))
        job=auto_series.prepare(root,cfg,options)
        self.assertFalse(job["cloud_consent"])
        return root,job
    @staticmethod
    def fake_online(text,voice,rate,path):
        make_mp3(path,2);return metadata(text)
    def test_thiha_fresh_and_cached_match(self):
        import subprocess
        def simulated(text,voice,rate,path):
            self.assertEqual(voice,"my-MM-ThihaNeural")
            subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i",
                            "sine=frequency=440:sample_rate=24000:duration=1",
                            "-af","adelay=250:all=1,apad=pad_dur=0.75","-c:a","libmp3lame",str(path)],check=True)
            return metadata(text)
        with tempfile.TemporaryDirectory() as tmp,patch.object(edge_voice,"stream_mp3",side_effect=simulated) as service:
            args=(pathlib.Path(tmp),MY,"my-MM-ThihaNeural",0)
            fresh=edge_voice.cached_chunk(*args)
            # MP3 compression can extend the tone. Compare against independently
            # measured edges in the decoded audio, not the input generator clock.
            import re
            log=subprocess.run(["ffmpeg","-hide_banner","-i",str(fresh[0]),"-af",
                "silencedetect=noise=-42dB:d=0.04","-f","null","-"],
                check=True,capture_output=True,encoding="utf8",errors="replace").stderr
            onset=float(re.findall(r"silence_end: ([0-9.]+)",log)[0])*1000
            offset=float(re.findall(r"silence_start: ([0-9.]+)",log)[-1])*1000
            self.assertAlmostEqual(fresh[1][0]["start"],onset-20,delta=2)
            self.assertAlmostEqual(fresh[1][-1]["end"],offset+20,delta=2)
            self.assertEqual(fresh,edge_voice.cached_chunk(*args))
            service.assert_called_once()

    def test_generate_resume_edit_and_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            root,job=self.setup_job(pathlib.Path(tmp))
            with patch.object(auto_series,"preflight"),patch.object(visual_engine,"request_observation",side_effect=observation),patch.object(series,"ollama_chunk",return_value=MY),patch.object(series,"azure_wav",side_effect=AssertionError("No Azure")),patch.object(edge_voice,"stream_mp3",side_effect=self.fake_online) as client:
                summary=auto_series.run(root)
                self.assertEqual(summary["drafts"],2);self.assertEqual(client.call_count,2)
                for p in series.load(root)["parts"]:
                    self.assertTrue(p["edge_voice"]);self.assertTrue(series.draft_valid(root,p));self.assertFalse(p["approved_hash"])
                    d=series.part_dir(root,p);self.assertTrue((d/"narration.mp3").is_file())
                    srt=(d/"subtitles.srt").read_text();self.assertTrue(subtitles.parse_srt(srt,True))
                auto_series.run(root);self.assertEqual(client.call_count,2)
                p=series.load(root)["parts"][0];d=series.part_dir(root,p)
                corrected=(d/"subtitles.srt").read_text().replace("။"," စမ်းသပ်။")
                manual_voice.edit_captions(root,1,corrected)
                manual_voice.run(root,1);self.assertEqual(client.call_count,2)
                self.assertIn("စမ်းသပ်",(d/"subtitles.srt").read_text())
                series.review_all_drafts(root,True,True,True);series.run_render(root)
                self.assertTrue(all(p["output"] for p in series.load(root)["parts"]))
    def test_failure_keeps_all_scripts_for_manual(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=pathlib.Path(tmp);root,job=self.setup_job(p)
            with patch.object(auto_series,"preflight"),patch.object(visual_engine,"request_observation",side_effect=observation),patch.object(series,"ollama_chunk",return_value=MY),patch.object(series,"azure_wav",side_effect=AssertionError("No Azure")),patch.object(edge_voice,"stream_mp3",side_effect=RuntimeError("Service unavailable")) as client:
                with self.assertRaisesRegex(RuntimeError,"Service unavailable"):auto_series.run(root)
                self.assertEqual(client.call_count,1)
                self.assertTrue(all(x["script_hash"] for x in series.load(root)["parts"]))
                with self.assertRaisesRegex(ValueError,"explicit consent"):edge_voice.synthesize(root,1,dict(job,edge_consent=False))
                recording=p/"Part_01.mp3";make_mp3(recording)
                manual_voice.assign(root,{1:recording},True)
                with patch.object(auto_series,"make_whisper",return_value=FakeNarrationWhisper()):
                    summary=manual_voice.run(root)
                self.assertEqual(summary["drafts"],1);self.assertEqual(client.call_count,1)

if __name__=="__main__":unittest.main()
