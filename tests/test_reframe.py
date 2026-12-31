import unittest
import reframe as ai,portrait,caption_strip,common

class Reframe(unittest.TestCase):
 def test_settings(self):
  for width in [540,720,1080]:
   cfg=common.validated_settings(portrait.settings(common.DEFAULTS,width,'speaker_9x16'))
   self.assertEqual(cfg['PORTRAIT_LAYOUT'],'speaker_9x16')
   self.assertEqual(portrait.dimensions(width,'speaker_9x16'),(width,width*16//9))
   f=caption_strip.fit(1280,720,width,width*16//9,True,66)
   self.assertIn('crop@focus=',f)
   self.assertEqual(f.split(',scale=',1)[1],caption_strip.fit(1280,720,width,width*16//9,True).split(',scale=',1)[1])
 def test_switch_speaker(self):
  frames=[]
  for i in range(24):
   a=[.18,.4,.12,.26,(i%2)*.38 if i<12 else .01,.9]
   b=[.78,.4,.12,.26,(i%2)*.38 if i>=12 else .01,.9]
   frames.append([i/6,i==0,[a,b] if i%2 else [b,a]])
  out=ai.shot_path(frames,.316,lambda t:True)
  self.assertAlmostEqual(out[1],.18)
  self.assertAlmostEqual(out[-1],.78)
  self.assertEqual(sum(x!=y for x,y in zip(out,out[1:])),1)
 def test_cut_and_occlusion(self):
  faces=lambda x:[[x,.5,.1,.2,None,1]]
  shots=[[0,True,faces(.08)],[.16,False,[]],[.32,False,faces(.08)],[.48,True,faces(.93)]]
  self.assertEqual(ai.camera(shots,1280,404,lambda t:False),[(0,0),(.16,0),(.32,0),(.48,876)])
 def test_no_face(self):
  self.assertEqual(ai.shot_path([[0,True,[]]],.3,lambda t:True),[.5])

