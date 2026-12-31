import unittest,tempfile,json,pathlib,sys
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
import series,auto_series as a,visual_engine as v,stream_parts as s,common
from test_auto_series import FakeWhisper,make_source,MY,opts,audio_bytes
from test_visual import observation
class StreamTests(unittest.TestCase):
 def test_priority(self):
    plan=v.windows(0,600,list(range(1,600)),40)
    chosen=v.smart_indices(plan,0,600,[dict(start=0,end=50000)])
    self.assertEqual(len(chosen),10)
    self.assertGreaterEqual(plan[chosen[0]-1][0],50)
 def test_retry(self):
    with tempfile.TemporaryDirectory() as tmp,patch.object(s.time,'sleep') as sleep:
        from unittest.mock import Mock
        fn=Mock(side_effect=[TimeoutError(),ConnectionError(),42])
        self.assertEqual(s.recover(pathlib.Path(tmp),1,'voice',20,fn),42)
        self.assertEqual(sleep.call_count,2)
        with self.assertRaises(ValueError):s.recover(pathlib.Path(tmp),1,'voice',20,Mock(side_effect=ValueError("rights")))
 def test_restart(self):
    with tempfile.TemporaryDirectory() as tmp:
        root=pathlib.Path(tmp)/'series';video=root.parent/'src.mp4';make_source(video)
        cfg=common.validated_settings(dict(MOVIE_PATH=str(video),OUTPUT_FORMAT="source",OUTPUT_FPS=24))
        a.prepare(root,cfg,opts(visual_enabled=True,visual_quality="smart"))
        orig=v.analyze
        def stop(*args,**kwargs):
            if kwargs["only"]==2:raise RuntimeError("interrupt")
            return orig(*args,**kwargs)
        with patch.object(a,'preflight'),patch.object(a,'make_whisper',return_value=FakeWhisper()),patch.object(v,'request_observation',side_effect=observation),patch.object(series,'ollama_chunk',return_value=MY),patch.object(series,'azure_wav',return_value=audio_bytes()):
            with patch.object(v,'analyze',side_effect=stop):
                with self.assertRaisesRegex(RuntimeError,"interrupt"):a.run(root)
            m=series.load(root);p=m["parts"][0]
            self.assertEqual(len(m["parts"]),1)
            self.assertTrue(series.draft_valid(root,p))
            with self.assertRaisesRegex(ValueError,'Resume all'):series.review_all_drafts(root,True)
            before=p['draft_fingerprint']
            self.assertEqual(a.run(root)['drafts'],2)
            self.assertEqual(a.run(root)['drafts'],2)
            self.assertEqual(series.load(root)["parts"][0]['draft_fingerprint'],before)
            self.assertFalse(series.load(root)["parts"][1]["output"])

    # end
 def test_edge_legacy_resume(self):
    import test_edge_voice,edge_voice
    helper=test_edge_voice.EdgeIntegrationTests()
    with tempfile.TemporaryDirectory() as tmp:
        root,job=helper.setup_job(pathlib.Path(tmp))
        original=(root/"auto_job.json").read_bytes()
        tries=[]
        def online(*args):
            tries.append(1)
            if len(tries)==1:raise TimeoutError("temporary")
            return helper.fake_online(*args)
        with patch.object(a,"preflight"),patch.object(v,"request_observation",side_effect=observation),patch.object(series,"ollama_chunk",return_value=MY),patch.object(edge_voice,"stream_mp3",side_effect=online),patch.object(s.time,'sleep'):
            self.assertEqual(a.run(root,"smart")["drafts"],2)
            self.assertEqual(a.run(root)["drafts"],2)
            self.assertEqual(len(tries),3)
            self.assertEqual(original,(root/"auto_job.json").read_bytes())
            series.review_all_drafts(root,True,True,True)
            series.run_render(root)
            self.assertTrue(all(p["output"] for p in series.load(root)["parts"]))
 def test_manual_turbo(self):
    with tempfile.TemporaryDirectory() as tmp:
        root=pathlib.Path(tmp)/'series';video=root.parent/'src.mp4';make_source(video)
        a.prepare(root,common.validated_settings(dict(MOVIE_PATH=str(video))),opts(stream_parts=True,voice_mode='manual'))
        with patch.object(a,'preflight'),patch.object(a,'make_whisper',return_value=FakeWhisper()),patch.object(series,'ollama_chunk',return_value=MY):
            self.assertEqual(a.run(root)["scripts_ready"],2)
            self.assertEqual(a.read_status(root)["stage"],"awaiting_voice")

