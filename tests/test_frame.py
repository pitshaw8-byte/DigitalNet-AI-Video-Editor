import unittest,portrait,caption_strip as c,common
class Frames(unittest.TestCase):
 def test_sizes(self):
  for mode,(x,y) in portrait.FULL.items():
   for short in (544 if x==4 else 540,720,1080):
    w=short if x<=y else short*x//y
    cfg=portrait.settings(common.DEFAULTS,w,mode)
    cfg=common.validated_settings(common.validated_settings(cfg))
    self.assertEqual((w*y//x)%2,0)
    self.assertEqual(cfg['OUTPUT_FORMAT'],f'{x}:{y}')
    self.assertEqual(cfg['FIT_MODE'],'cover')
    self.assertEqual(portrait.dimensions(cfg['PORTRAIT_WIDTH'],cfg['PORTRAIT_LAYOUT']),(w,w*y//x))
    for sw,sh in ((1280,720),(1080,1920)):
     f=c.fit(sw,sh,w,w*y//x,True)
     self.assertNotIn('pad=',f)
     self.assertIn('crop=',f)
 def test_bad(self):
  for w,m in [(1080,'fill_16x9'),(1920,'fill_9x16'),(540,'fill_bad')]:
   with self.assertRaises(ValueError):portrait.check(w,m)

