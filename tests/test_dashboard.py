"""HTTP integration test for local project API and real FFmpeg preview."""
import json, os, pathlib, re, shutil, subprocess, sys, tempfile, time, unittest
from urllib.request import Request,urlopen
from urllib.error import HTTPError
ROOT=pathlib.Path(__file__).resolve().parents[1]
@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
class DashboardTests(unittest.TestCase):
    def test_project_preview_and_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=pathlib.Path(tmp)
            movie=p/"source.mp4"
            subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i","testsrc2=s=320x180:d=3:r=25","-c:v","libx264",str(movie)],check=True)
            env={**os.environ,"DIGITALNET_PROJECTS":str(p/"projects")}
            proc=subprocess.Popen([sys.executable,str(ROOT/"app.py"),"--no-browser"],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,env=env)
            try:
                address=proc.stdout.readline().split()[-1].strip().rstrip("/")
                html=urlopen(address).read().decode()
                token=re.search(r'name="dn-token" content="([^"]+)"',html)[1]
                def api(path,body=None):
                    req=Request(address+path,headers={"X-DN-Token":token,"Content-Type":"application/json"},data=json.dumps(body).encode() if body is not None else None)
                    return json.load(urlopen(req,timeout=30))
                with self.assertRaises(HTTPError) as ctx: urlopen(address+"/api/projects")
                self.assertEqual(ctx.exception.code,403)
                self.assertIn("v2.6.3",html)
                self.assertIn("my-MM-ThihaNeural",html)
                self.assertEqual(api("/api/capabilities")["version"],"2.6.3")
                first=api("/api/create",{"name":"Preview project"})
                second=api("/api/create",{"name":"Separate project"})
                self.assertNotEqual(first["id"],second["id"])
                first["settings"]["MOVIE_PATH"]=str(movie)
                first["script"]="A synthetic scene."
                saved=api("/api/save",first)
                self.assertEqual(api("/api/project?id="+first["id"])["script"],"A synthetic scene.")
                self.assertEqual(api("/api/project?id="+second["id"])["script"],"")
                info=api("/api/probe?id="+first["id"]);self.assertEqual(info["width"],320)
                api("/api/start",{**saved,"mode":"preview","preview_time":"0"})
                deadline=time.time()+35
                while time.time()<deadline:
                    state=api("/api/status")
                    if not state["running"]: break
                    time.sleep(.15)
                self.assertEqual(state["stage"],"complete",state)
                self.assertTrue(api("/api/project?id="+first["id"])["preview"])
                self.assertFalse(api("/api/project?id="+second["id"])["preview"])
                data=urlopen(address+"/media/preview?id="+first["id"]+"&token="+token).read()
                self.assertTrue(data.startswith(b"\xff\xd8"))
                self.assertEqual(len(api("/api/projects")),2)
            finally:
                proc.terminate();proc.wait(timeout=10)
                proc.stdout.close()
if __name__=="__main__": unittest.main()
