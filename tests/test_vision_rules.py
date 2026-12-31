"""Offline regression tests for constrained local multimodal contexts."""
import base64,io,json,pathlib,tempfile,unittest
from unittest.mock import patch
from urllib.error import HTTPError
from PIL import Image
import visual_engine as v

def image(rgb):
    buf=io.BytesIO()
    Image.new("RGB",(392,220),rgb).save(buf,"JPEG")
    return base64.b64encode(buf.getvalue()).decode()

def answer(n):
    return dict(frames=[dict(index=i+1,usable=True,description=f"frame {i+1}") for i in range(n)],change="",uncertainty="")

class VisionRules(unittest.TestCase):
    def test_four_samples_one_attachment_and_budget(self):
        images=[image(c) for c in ['red','green','blue','white']]
        with patch.object(v,"api",return_value={"response":json.dumps(answer(4))}) as call:
            got=v.request_observation(v.DEFAULT_MODEL,images)
        payload=call.call_args.args[1]
        self.assertEqual(len(payload["images"]),1)
        self.assertEqual(payload["options"]["num_ctx"],4096)
        self.assertLessEqual(payload["options"]["num_predict"],1024)
        sheet=Image.open(io.BytesIO(base64.b64decode(payload["images"][0])))
        self.assertEqual(sheet.size,(784,492))
        self.assertEqual(got,answer(4))
        for i,ch in enumerate([0,1,2]):
            rgb=sheet.getpixel((392*(i%2)+100,246*(i//2)+100))
            self.assertEqual(max(rgb),rgb[ch])
    def test_context_overflow_splits_in_order(self):
        bad=v.VisionHTTPError(400,"request (4324 tokens) exceeds the available context size (4096 tokens)")
        with patch.object(v,"_observe",side_effect=[bad,answer(2),answer(2)]) as call:
            result=v.request_observation(v.DEFAULT_MODEL,list("abcd"))
        self.assertEqual([x.args[1] for x in call.call_args_list],[list("abcd"),list("ab"),list("cd")])
        self.assertEqual([f["index"] for f in result["frames"]],[1,2,3,4])
        self.assertFalse(result["change"])
    def test_single_failure_does_not_invent_success(self):
        with patch.object(v,"_observe",side_effect=v.VisionHTTPError(400,"context size")) as call:
            with self.assertRaisesRegex(ValueError,"context size"):v.request_observation(v.DEFAULT_MODEL,["a"])
            call.assert_called_once()
    def test_invalid_frame_count_splits(self):
        with patch.object(v,"api",side_effect=[{"response":json.dumps(answer(1))}]*3) as call:
            result=v.request_observation(v.DEFAULT_MODEL,[image("blue"),image("white")])
        self.assertEqual(len(result['frames']),2)
        self.assertEqual(call.call_count,3)
    def test_bad_request_detail_and_no_repeated_400(self):
        err=HTTPError("http://127.0.0.1:11434",400,"Bad Request",{},io.BytesIO(b'{"error":"invalid model configuration"}'))
        with tempfile.TemporaryDirectory() as tmp,patch.object(v,'urlopen',side_effect=err) as send,patch.object(v,'scene_cuts',return_value=[]),patch.object(v,'frame',return_value=(.1,image("red"))):
            job=dict(source={"path":"test"},duration=5,mode="fixed",count=1,minutes=10,visual_model=v.DEFAULT_MODEL,visual_quality="fast")
            with self.assertRaisesRegex(ValueError,"invalid model configuration"):v.analyze(tmp,job,lambda *args:None)
            send.assert_called_once()
            self.assertFalse(list(pathlib.Path(tmp).rglob('window_*.json')))
    def test_invalid_input_rejected(self):
        for images in [[],['x']*5]:
            with self.assertRaises(ValueError):v.request_observation(v.DEFAULT_MODEL,images)

