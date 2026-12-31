import unittest,tempfile,re
from pathlib import Path
import portrait,caption_strip as c

class StripLayout(unittest.TestCase):
 def test_target(self):
  for w in (540,720,1080):
   h=w*16//9
   y,band=c.geometry(1280,720,w,h)
   self.assertLess(y,(h-w*9/16)/2+.80*w*9/16)
   self.assertGreater(y+band,(h-w*9/16)/2+.88*w*9/16)
   self.assertLessEqual(y+band,(h+w*9/16)/2)
   self.assertEqual((y%2,band%2),(0,0))
   self.assertIn(f'crop={w}:{band}:0:{y}',c.fit(1280,720,w,h))
   self.assertEqual(portrait.settings({},w,'caption')['FIT_MODE'],'contain')
 def test_readable(self):
  text="ဈေးသက်သာတဲ့ဆိုင်ထဲ ဝင်လာတဲ့ ကုချွမ်းမှာ အကြံတစ်ခု ရှိနေပါတယ်။"
  for w in (540,720,1080):
   with tempfile.TemporaryDirectory(dir=".") as d:
    d=Path(d).relative_to(Path.cwd()) if Path(d).is_absolute() else Path(d)
    c.layer([],'[a]',[dict(text=text,start=140,end=3100)],1280,720,w,w*16//9,d,{})
    rows=[x for x in (d/'series_caption.ass').read_text('utf8').splitlines() if x.startswith("Dialogue:")]
    self.assertEqual(len(rows),2)
    self.assertEqual(' '.join(x.split('}')[-1] for x in rows),text)
    for x in rows:
     self.assertIn("0:00:00.14,0:00:03.10",x)
     self.assertGreater(int(re.search(r'\\fs(\d+)',x)[1]),w*.068)
 def test_legacy(self):
  self.assertIn('gblur',portrait.fit('blur',1080,1920))
  self.assertNotIn('gblur',portrait.fit('contain',1080,1920))
  self.assertIn('crop',portrait.fit('cover',1080,1920))

