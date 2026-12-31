"""Regression coverage: a length-limited Ollama reply must never become a narration."""
import unittest,sys,json,io,pathlib
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
import series

class TokenTests(unittest.TestCase):
    def test_recover_and_preserve_order(self):
        inputs=[]
        source="\n".join("[SPEECH %ss] The student visits the store."%n for n in range(16))
        def fake(request,timeout):
            payload=json.loads(request.data)
            current=json.loads(payload["prompt"].split("Source excerpt JSON: ")[-1].split("Evidence: ")[-1])
            if len(current)>190:
                return io.BytesIO(b'{"done_reason":"length","response":"invalid"}')
            inputs.append(current)
            sections=["လူငယ်တစ်ယောက် ဈေးဝယ်ထွက်တယ်။","ရှန့်ကွမ်းချန်က သူနဲ့အတူ ပါလာတယ်။","အရောင်းဝန်ထမ်းက အင်္ကျီကို ထုပ်ပေးတယ်။","နောက်ဆုံးမှာ သူတို့ အိမ်ပြန်လာကြတယ်။"]
            return io.BytesIO(json.dumps(dict(response=json.dumps(dict(narration=sections[len(inputs)-1])))).encode())
        with patch.object(series,"urlopen",side_effect=fake):
            out=series.ollama_chunk("mock",source,"",2,2,14,130)
        self.assertEqual("".join(source.split()),"".join("".join(inputs).split()))
        self.assertEqual(len(inputs),len(out.splitlines()))
        self.assertGreater(len(inputs),1)

    def test_reject_recycled_halves(self):
        text="သူငယ်ချင်းတွေနဲ့ အတူတူ ဈေးဝယ်ထွက်ခဲ့ကြတယ်။ နောက်တော့ အိမ်ပြန်လာကြတယ်။"
        with patch.object(series,"_request_chunk",side_effect=[ValueError("token limit"),text,text]):
            with self.assertRaisesRegex(ValueError,"Repeated previous"):
                series.ollama_chunk("mock","first "*12+"\n"+"second "*12,"",2,2,14,130)

    def test_bound_and_reject_truncation(self):
        with patch.object(series,"urlopen",side_effect=lambda *a,**k:io.BytesIO(b'{"done_reason":"length"}')) as api:
            with self.assertRaisesRegex(ValueError,"token limit"):
                series.ollama_chunk("mock","source","",2,2,14,130)
            self.assertEqual(api.call_count,2)

    def test_prior_part_not_replayed(self):
        old="သူငယ်ချင်းတွေနဲ့ အတူတူ ဈေးဝယ်ထွက်ခဲ့ကြတယ်။ နောက်တော့ အိမ်ပြန်လာကြတယ်။"
        with patch.object(series,"_request_chunk",return_value=old):
            with self.assertRaisesRegex(ValueError,"Repeated previous"):
                series.ollama_chunk("mock","new",old,2,1,14,130)

