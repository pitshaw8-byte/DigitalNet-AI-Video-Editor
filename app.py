"""DigitalNet AI Video Editor — loopback-only dashboard and project runner."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs
from urllib.request import Request, urlopen
from urllib.error import URLError
import argparse, json, os, re, secrets, signal, subprocess, sys, threading, time, uuid, webbrowser, mimetypes, shutil, importlib.util
from common import DEFAULTS, PROFILES, validated_settings, parse_time, ffprobe, valid_id, write_json
import compliance, subtitles, series, auto_series, manual_voice

if hasattr(sys.stdout,"reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8",errors="replace")
if hasattr(sys.stderr,"reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8",errors="replace")

ROOT=Path(__file__).resolve().parent
PROJECTS=Path(os.environ.get("DIGITALNET_PROJECTS",ROOT/"projects")).resolve()
PROJECTS.mkdir(parents=True,exist_ok=True)
TOKEN=secrets.token_urlsafe(32)
GUARD=threading.RLock()
STATE={"running":False,"stage":"idle","percent":0,"message":"Ready","project":"","mode":"","logs":[]}
PROC=None
STOP=False
PORT=0

def project(pid):
    path=PROJECTS/valid_id(pid)
    if not (path/"project.json").is_file(): raise ValueError("Project not found.")
    return path

def load_project(pid):
    p=project(pid); raw=json.loads((p/"project.json").read_text(encoding="utf-8"))
    settings=validated_settings(raw["settings"]);profile=settings["OUTPUT_PROFILE"]
    exports=[{"profile":k,"name":v["file"],"label":v["label"],"srt":(p/(Path(v["file"]).stem+".srt")).is_file(),"report":(p/("compliance_"+k+"_export.html")).is_file()} for k,v in PROFILES.items() if (p/v["file"]).is_file()]
    return {"id":pid,"name":raw["name"],"settings":settings,"exports":exports,
            "script":(p/"narration.txt").read_text(encoding="utf-8") if (p/"narration.txt").exists() else "",
            "preview":(p/"preview.jpg").is_file(),"output":(p/settings["FINAL_VIDEO"]).is_file(),
            "plan":(p/"scene_plan.json").is_file(),"srt":(p/(Path(settings["FINAL_VIDEO"]).stem+".srt")).is_file(),
            "folder":str(p)}
def create_project(name):
    name=str(name).strip()
    if not name or len(name)>100: raise ValueError("Project name must be 1–100 characters.")
    pid=uuid.uuid4().hex[:12]; p=PROJECTS/pid; p.mkdir()
    import portrait
    cfg=portrait.settings(dict(DEFAULTS,ENCODER_MODE="auto"),1080,"speaker_9x16")
    write_json(p/"project.json",{"name":name,"settings":cfg})
    (p/"narration.txt").write_text("",encoding="utf-8")
    return load_project(pid)
def list_projects():
    result=[]
    for p in PROJECTS.iterdir():
        if not p.is_dir() or not (p/"project.json").exists(): continue
        try: result.append({"id":p.name,"name":json.loads((p/"project.json").read_text(encoding="utf-8"))["name"],"modified":(p/"project.json").stat().st_mtime})
        except Exception: pass
    return sorted(result,key=lambda d:d["modified"],reverse=True)
def save_project(body):
    pid=body["id"]; p=project(pid)
    with GUARD:
        if STATE["running"] and STATE["project"]==pid: raise ValueError("Stop the active job before editing this project.")
        settings=validated_settings(body.get("settings",{}))
        name=str(body.get("name","")).strip()
        if not name or len(name)>100: raise ValueError("Invalid project name.")
        script=str(body.get("script",""))
        if len(script)>500000: raise ValueError("Script is too long.")
        write_json(p/"project.json",{"name":name,"settings":settings})
        temp=p/"narration.txt.tmp"; temp.write_text(script,encoding="utf-8"); temp.replace(p/"narration.txt")
    return load_project(pid)

def capabilities():
    mods={m:importlib.util.find_spec(m) is not None for m in ["torch","torchvision","open_clip","kokoro","soundfile","numpy","PIL","faster_whisper"]}
    return {"version":"2.6.3","profiles":PROFILES,"edge_installed":importlib.util.find_spec("edge_tts") is not None,"ffmpeg":bool(shutil.which("ffmpeg") and shutil.which("ffprobe")),
        "ai":all(v for k,v in mods.items() if k!="faster_whisper"),"modules":mods,"python":sys.version.split()[0],"projects":str(PROJECTS)}

def start_job(body):
    global PROC,STOP
    pid=body["id"]; mode=body.get("mode","render")
    if mode not in ("preview","plan","render","reviewed"): raise ValueError("Invalid render mode.")
    with GUARD:
        if STATE["running"]: raise ValueError("Another job is running. Stop it first.")
        # Save changes before executing. No job can start concurrently.
        data=save_project(body); cfg=validated_settings(data["settings"],require_files=True)
        caps=capabilities()
        if not caps["ffmpeg"]: raise ValueError("Install FFmpeg, then restart the dashboard.")
        if mode!="preview" and not caps["ai"]: raise ValueError("AI libraries missing. Run Setup_Windows.bat first.")
        if mode!="preview" and not data["script"].strip(): raise ValueError("Enter an English narration script.")
        if mode=="reviewed" and not data["plan"]: raise ValueError("Create a scene plan before rendering from review.")
        if cfg["CONTENT_MODE"]!="original":
            info=ffprobe(cfg["MOVIE_PATH"]); start=parse_time(cfg["MOVIE_START_TIME"]) or 0
            end=parse_time(cfg["MOVIE_END_TIME"]); end=min(end,info["duration"]) if end is not None else info["duration"]
            if not start<end: raise ValueError("Selected source range is empty.")
        p=project(pid); snapshot=None
        if mode in ("render","reviewed"):
            snapshot=compliance.preflight(p,cfg,data["script"])
            if not snapshot["ready"]:raise ValueError("Preflight blocked: "+ " | ".join(snapshot["blockers"][:4])+" — Open Compliance to resolve.")
        cmd=[sys.executable,"-u",str(ROOT/"engine.py"),"--config","project.json"]
        # Config is wrapped on disk; provide engine schema only.
        write_json(p/"render_config.json",cfg); cmd[-1]="render_config.json"
        if mode=="preview":
            preview_time=parse_time(body.get("preview_time","00:00"))
            cmd+=["--preview",str(preview_time or 0)]
        elif mode=="plan": cmd+=["--plan-only"]
        elif mode in ("render","reviewed"): cmd+=["--use-plan"]
        if body.get("force"): cmd+=["--no-cache","--no-resume"]
        STOP=False
        STATE.update(running=True,stage="starting",percent=0,message="Starting "+mode,project=pid,mode=mode,logs=[])
        kwargs={"creationflags":subprocess.CREATE_NEW_PROCESS_GROUP} if os.name=="nt" else {"start_new_session":True}
        try:
            PROC=subprocess.Popen(cmd,cwd=p,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,encoding="utf-8",errors="replace",bufsize=1,**kwargs)
        except Exception:
            STATE.update(running=False,stage="error",message="Could not launch engine")
            raise
        threading.Thread(target=read_job,args=(PROC,p,mode,cfg,data,snapshot),daemon=True).start()
    return {"ok":True}

def read_job(proc,p,mode,cfg,data,snapshot):
    global PROC
    try:
        with (p/"render.log").open("w",encoding="utf-8") as log:
            for line in proc.stdout:
                log.write(line); log.flush()
                line=line.rstrip()
                with GUARD:
                    if line.startswith("DN_EVENT "):
                        try:
                            ev=json.loads(line[9:]); STATE.update(stage=ev["stage"],percent=ev["percent"],message=ev["message"]); continue
                        except Exception: pass
                    STATE["logs"].append(line); STATE["logs"]=STATE["logs"][-180:]
        rc=proc.wait()
        with GUARD:
            if STOP:
                STATE.update(stage="stopped",message="Stopped. Verified cached clips can be resumed.")
            elif rc:
                STATE.update(stage="error",message="Job failed. See render log.")
            else:
                warning=""
                if mode in ("render","reviewed"):
                    output=p/cfg["FINAL_VIDEO"]
                    if not output.is_file():raise RuntimeError("Expected exported video is missing.")
                    subtitle=p/cfg["SRT_PATH"]; side=p/(output.stem+".srt")
                    if subtitle.is_file(): shutil.copy2(subtitle,side)
                    fresh=compliance.preflight(p,cfg,data["script"])
                    if fresh["signature"]!=snapshot["signature"]:
                        snapshot=dict(snapshot);snapshot["ready"]=False;snapshot["fresh"]=False
                        snapshot["blockers"]=[*snapshot["blockers"],"Project assets or plan changed during rendering; recheck before publication."]
                        warning="; inputs changed during render — recheck"
                    compliance.report(p,data["name"],cfg,data["script"],output=output.name,snapshot=snapshot)
                STATE.update(stage="complete",percent=100,message={"preview":"Preview ready","plan":"Scene plan ready","render":"Video exported","reviewed":"Reviewed video exported"}[mode]+warning)
    except Exception as e:
        with GUARD: STATE.update(stage="error",message=str(e))
    finally:
        with GUARD: STATE["running"]=False; PROC=None

def series_dir(pid):
    return project(pid)/"series"

def start_portrait(body):
    import portrait
    global PROC,STOP
    pid=body["id"];root=series_dir(pid)
    number=int(body["part"])
    width,layout=portrait.check(body["width"],body["layout"])
    with GUARD:
        if STATE["running"]:raise ValueError("Another job is running.")
        m=series.load(root);series.check_source(m);p=series.part_at(m,number)
        series.current_script(root,p)
        if not series.voice_valid(root,p):raise ValueError("Finish narration first.")
        if portrait.ready(root,p,width,layout):return {"ready":True}
        cmd=[sys.executable,"-u",str(ROOT/"portrait.py"),str(root),str(number),str(width),layout]
        STOP=False
        kwargs={"creationflags":subprocess.CREATE_NEW_PROCESS_GROUP} if os.name=="nt" else {"start_new_session":True}
        PROC=subprocess.Popen(cmd,cwd=root,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,encoding="utf8",errors="replace",**kwargs)
        STATE.update(running=True,stage="render",percent=0,message="MP4",project=pid,mode="portrait",logs=[])
        threading.Thread(target=read_series_job,args=(PROC,root),daemon=True).start()
    return {"ready":False}

def start_series_job(body):
    global PROC,STOP
    pid=body["id"];root=series_dir(pid);action=body.get("action")
    if action not in ("generate","synthesize","render"):raise ValueError("Invalid series action.")
    with GUARD:
        if STATE["running"]:raise ValueError("Another job is running.")
        m=series.load(root);number=int(body.get("part",0))
        if number:series.part_at(m,number)
        voice=body.get("voice","my-MM-ThihaNeural");rate=int(body.get("rate",0))
        if action=="synthesize" and (root/"auto_job.json").exists() and auto_series.voice_mode(auto_series.load_job(root)) in ("manual","edge"):raise ValueError("This voice workflow does not send narration to Azure.")
        if action=="synthesize" and body.get("cloud_consent") is not True:raise ValueError("Azure speech sends narration text to the service and may incur charges. Confirm before starting.")
        cmd=[sys.executable,"-u",str(ROOT/"series.py"),"--root",str(root),"--action",action,"--part",str(number)]
        if action=="render" and "frame" in body:
            import portrait
            frame=body["frame"]
            width,layout=portrait.check(frame["width"],frame["layout"])
            cmd+=["--frame",str(width),layout]
        if action=="synthesize":cmd+=["--voice",str(voice),"--rate="+str(rate)]
        STOP=False;STATE.update(running=True,stage="starting",percent=0,message="Starting series "+action,project=pid,mode="series_"+action,logs=[])
        kwargs={"creationflags":subprocess.CREATE_NEW_PROCESS_GROUP} if os.name=="nt" else {"start_new_session":True}
        try:PROC=subprocess.Popen(cmd,cwd=root,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,encoding="utf-8",errors="replace",bufsize=1,**kwargs)
        except Exception:STATE.update(running=False,stage="error",message="Could not start series");raise
        threading.Thread(target=read_series_job,args=(PROC,root),daemon=True).start()
    return {"ok":True}
def start_auto_job(body):
    global PROC,STOP
    pid=body["id"];root=series_dir(pid)
    with GUARD:
        if STATE["running"]:raise ValueError("Another job is running.")
        if body.get("resume") is True:
            job=auto_series.validate_job(root)
            if auto_series.voice_mode(job)=="azure" and body.get("cloud_consent") is not True:raise ValueError("Confirm Azure narration text and possible charges before resuming.")
            if auto_series.voice_mode(job)=="edge" and (body.get("edge_consent") is not True or body.get("edge_rights") is not True):raise ValueError("Confirm Edge online text transmission and usage rights before resuming.")
        else:
            data=save_project(body)
            auto_series.prepare(root,data["settings"],body.get("options",{}))
        # Keep the pre-export stop across interrupted preparation and app restarts.
        review_flag=root/"prepare_voice_only.flag"
        if body.get("prepare_voice") is True:
            review_flag.write_text("1",encoding="ascii")
        elif (body.get("resume") is True and body.get("continue_after_preview") is True
              and auto_series.read_status(root).get("stage")=="preview_ready"):
            review_flag.unlink(missing_ok=True)
        cmd=[sys.executable,"-u",str(ROOT/"auto_series.py"),"--root",str(root)]
        if body.get("resume") is True and body.get("stream") in ("smart","full") and not series.manifest_path(root).exists():
            cmd.extend(["--stream",body["stream"]])
        STOP=False;STATE.update(running=True,stage="starting",percent=0,message="Starting One-Click",project=pid,mode="series_auto",logs=[])
        kwargs={"creationflags":subprocess.CREATE_NEW_PROCESS_GROUP} if os.name=="nt" else {"start_new_session":True}
        try:PROC=subprocess.Popen(cmd,cwd=root,env=dict(os.environ,DN_VOICE_ONLY="1" if review_flag.exists() else "0"),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,encoding="utf-8",errors="replace",bufsize=1,**kwargs)
        except Exception:STATE.update(running=False,stage="error",message="Could not start One-Click worker");raise
        threading.Thread(target=read_series_job,args=(PROC,root),daemon=True).start()
    return {"ok":True}

def start_manual_job(body):
    global PROC,STOP
    pid=body["id"];root=series_dir(pid)
    with GUARD:
        if STATE["running"]:raise ValueError("Another job is running.")
        job,m=manual_voice.job_for(root)
        action=body.get("action");number=int(body.get("part",0))
        if action=="folder":
            manual_voice.import_folder(root,body["folder"],body.get("authorized"));number=0
        elif action=="part":
            part=series.part_at(m,number)
            manual_voice.assign(root,{number:body["audio"]},body.get("authorized"))
        elif action in ("resume","render"):
            selected=[series.part_at(m,number)] if number else m["parts"]
            if not any(manual_voice.assigned(root,p) or (p.get("edge_voice") and series.voice_valid(root,p)) or (p.get("auto_no_speech") and p.get("script_hash")) for p in selected):
                raise ValueError("No matching MP3 assigned to the current script. Import the recording first.")
        else:raise ValueError("Invalid manual voice action.")
        cmd=[sys.executable,"-u",str(ROOT/"manual_voice.py"),"--root",str(root),"--part",str(number)]
        STOP=False;STATE.update(running=True,stage="starting",percent=0,message="Starting local MP3 captions and drafts",project=pid,mode="series_manual_voice",logs=[])
        kwargs={"creationflags":subprocess.CREATE_NEW_PROCESS_GROUP} if os.name=="nt" else {"start_new_session":True}
        try:PROC=subprocess.Popen(cmd,cwd=root,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,encoding="utf-8",errors="replace",bufsize=1,**kwargs)
        except Exception:STATE.update(running=False,stage="error",message="Could not start manual voice worker");raise
        threading.Thread(target=read_series_job,args=(PROC,root),daemon=True).start()
    return {"ok":True}

def read_series_job(proc,root):
    global PROC
    try:
        with (root/("portrait.log" if STATE.get("mode")=="portrait" else "series.log")).open("w",encoding="utf-8") as log:
            for line in proc.stdout:
                log.write(line);log.flush();line=line.rstrip()
                with GUARD:
                    if line.startswith("DN_EVENT "):
                        try:
                            ev=json.loads(line[9:]);STATE.update(stage=ev["stage"],percent=ev["percent"],message=ev["message"]);continue
                        except Exception:pass
                    STATE["logs"].append(line);STATE["logs"]=STATE["logs"][-180:]
        rc=proc.wait()
        with GUARD:
            if STOP:
                STATE.update(stage="stopped",message="Series stopped. Completed chunks and parts retained; run again to resume.")
                if STATE.get("mode") in ("series_auto","series_manual_voice"):
                    status=auto_series.read_status(root);status.update(stage="stopped",message=STATE["message"])
                    write_json(root/"auto_status.json",status)
            elif rc:
                message=auto_series.read_status(root).get("message","One-Click failed.") if STATE.get("mode") in ("series_auto","series_manual_voice") else "Series action failed. Check the activity log, fix the issue, and resume."
                if rc & 0xffffffff == 0xc0000005:
                    message="Native AI library crashed. Check the x64 VC++ runtime and try CPU mode. Saved stages are retained."
                    write_json(root/"auto_status.json",dict(stage="error",percent=STATE["percent"],message=message))
                STATE.update(stage="error",message=message)
            else:
                message=auto_series.read_status(root).get("message","One-Click completed.") if STATE.get("mode") in ("series_auto","series_manual_voice") else "Series action completed."
                STATE.update(stage=auto_series.read_status(root).get("stage","complete") if STATE.get("mode") in ("series_auto","series_manual_voice") else "complete",percent=100,message=message)
    finally:
        with GUARD:STATE["running"]=False;PROC=None

def stop_job():
    global STOP
    with GUARD:
        proc=PROC
        if not proc or proc.poll() is not None: return {"ok":True}
        STOP=True; STATE.update(message="Stopping render…",stage="stopping")
    try:
        if os.name=="nt": subprocess.run(["taskkill","/PID",str(proc.pid),"/T","/F"],capture_output=True,timeout=15)
        else: os.killpg(proc.pid,signal.SIGTERM)
    except (ProcessLookupError,subprocess.TimeoutExpired): pass
    return {"ok":True}

def pick(kind):
    if kind not in ("movie","image","directory","script","srt","transcript","audio"): raise ValueError("Invalid file picker.")
    # Native dialog runs independently, keeping the HTTP request thread and render separate.
    p=subprocess.run([sys.executable,str(ROOT/"app.py"),"--pick",kind],capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=300)
    if p.returncode: raise ValueError("Native file dialog unavailable; paste an absolute file path instead.")
    return {"path":p.stdout.strip()}
def native_pick(kind):
    import tkinter as tk
    from tkinter import filedialog
    root=tk.Tk(); root.withdraw(); root.attributes("-topmost",True)
    types={"movie":[("Video files","*.mp4 *.mkv *.mov *.avi *.webm"),("All files","*.*")],
           "image":[("Images","*.png *.jpg *.jpeg *.webp"),("All files","*.*")],"script":[("Text","*.txt"),("All files","*.*")],"srt":[("SubRip subtitles","*.srt")],"transcript":[("Transcript","*.txt *.srt *.vtt")],"audio":[("Audio","*.wav *.mp3 *.m4a *.flac *.ogg")]}
    result=filedialog.askdirectory() if kind=="directory" else filedialog.askopenfilename(filetypes=types[kind])
    root.destroy()
    if result: print(result)

def generate_script(body):
    notes=str(body.get("notes","")).strip(); model=str(body.get("model","")).strip()
    if not notes or len(notes)>50000: raise ValueError("Enter source notes or a transcript (up to 50,000 characters).")
    if not model or len(model)>120 or not re.fullmatch(r"[\w.:/-]+",model): raise ValueError("Enter an installed Ollama model name.")
    seconds=max(15,min(3600,int(body.get("seconds",60))))
    words=round(seconds*2.3)
    viewpoint=str(body.get("viewpoint","")).strip()[:10000]
    mode=body.get("mode","review")
    if mode=="review":
        if not viewpoint:raise ValueError("Enter your personal interpretation or critical viewpoint for the review.")
        prompt=f"""Write about {words} words of original English movie-review commentary for spoken narration. Lead with a critical thesis, briefly establish context from the notes, analyze storytelling or character choices, develop the creator's own viewpoint and end with a takeaway. Use only the supplied facts; separate opinion from fact. Do not quote or reconstruct original dialogue, retell the entire plot, invent events, or reproduce protected text. Plain narration only.
SOURCE NOTES:
{notes}
CREATOR VIEWPOINT:
{viewpoint}"""
    else:
        prompt=f"Write a concise English original voiceover of about {words} words based only on these creator notes. Do not invent facts or reproduce dialogue. Plain narration only.\nSOURCE NOTES:\n{notes}"
    payload=json.dumps({"model":model,"prompt":prompt,"stream":False}).encode()
    try:
        with urlopen(Request("http://127.0.0.1:11434/api/generate",data=payload,headers={"Content-Type":"application/json"}),timeout=180) as response:
            data=json.load(response)
    except Exception as e: raise ValueError(f"Local Ollama unavailable or model not installed: {e}")
    result=str(data.get("response","")).strip()
    if not result: raise ValueError("Local model returned empty text.")
    return {"script":result}

class Handler(BaseHTTPRequestHandler):
    server_version="DigitalNet/2.0"
    def log_message(self,*args): pass
    def reply(self,data,status=200):
        content=json.dumps(data,ensure_ascii=False).encode()
        self.send_response(status); self.send_header("Content-Type","application/json; charset=utf-8"); self.send_header("Cache-Control","no-store"); self.send_header("Content-Length",str(len(content))); self.end_headers(); self.wfile.write(content)
    def authorized(self,qs):
        expected={"127.0.0.1:"+str(PORT),"localhost:"+str(PORT)}
        if self.headers.get("Host") not in expected: return False
        origin=self.headers.get("Origin")
        if origin and origin not in {"http://"+x for x in expected}: return False
        return secrets.compare_digest(self.headers.get("X-DN-Token") or qs.get("token",[""])[0],TOKEN)
    def send_file(self,path,download=False,download_name=None):
        if not path.is_file(): return self.reply({"error":"File not found."},404)
        size=path.stat().st_size; start=0; end=size-1; status=200
        rng=self.headers.get("Range")
        if rng and size:
            m=re.fullmatch(r"bytes=(\d*)-(\d*)",rng)
            if not m or not (m[1] or m[2]): return self.reply({"error":"Invalid range"},416)
            if m[1]: start=int(m[1]); end=min(end,int(m[2])) if m[2] else end
            else: start=max(0,size-int(m[2]))
            if start>end: return self.reply({"error":"Invalid range"},416)
            status=206
        self.send_response(status); self.send_header("Content-Type",mimetypes.guess_type(download_name or path.name)[0] or "application/octet-stream")
        self.send_header("Content-Length",str(max(0,end-start+1))); self.send_header("Accept-Ranges","bytes"); self.send_header("Cache-Control","no-store")
        if status==206: self.send_header("Content-Range",f"bytes {start}-{end}/{size}")
        if download: self.send_header("Content-Disposition",f'attachment; filename="{download_name or path.name}"')
        self.end_headers()
        with path.open("rb") as f:
            f.seek(start); remain=end-start+1
            while remain>0:
                chunk=f.read(min(262144,remain))
                if not chunk: break
                self.wfile.write(chunk); remain-=len(chunk)
    def do_GET(self):
        url=urlparse(self.path); q=parse_qs(url.query)
        try:
            if self.headers.get("Host") not in {"127.0.0.1:"+str(PORT),"localhost:"+str(PORT)}: return self.reply({"error":"Invalid host"},403)
            if url.path=="/":
                page=(ROOT/"web/index.html").read_text(encoding="utf-8").replace("__SESSION_TOKEN__",TOKEN).encode()
                self.send_response(200); self.send_header("Content-Type","text/html; charset=utf-8"); self.send_header("Cache-Control","no-store"); self.send_header("Content-Length",str(len(page))); self.end_headers(); self.wfile.write(page); return
            if url.path in ("/style.css","/app.js","/compliance.js","/series.js"): return self.send_file(ROOT/"web"/url.path[1:])
            if url.path=="/fonts/NotoSansMyanmar-Regular.ttf": return self.send_file(ROOT/"assets/fonts/NotoSansMyanmar-Regular.ttf")
            if not self.authorized(q): return self.reply({"error":"Unauthorized"},403)
            if url.path=="/api/projects": return self.reply(list_projects())
            if url.path=="/api/capabilities": return self.reply(capabilities())
            if url.path=="/api/status":
                with GUARD: return self.reply({**STATE,"logs":STATE["logs"][:]})
            pid=q.get("id",[""])[0]
            if url.path=="/api/project": return self.reply(load_project(pid))
            if url.path=="/api/series/auto":
                root=series_dir(pid);job=auto_series.load_job(root) if (root/"auto_job.json").exists() else None
                return self.reply({"exists":bool(job),"status":auto_series.read_status(root) if job else None,"job":job,"visual_ready":(root/"visual_observations.json").is_file() and (root/"visual_observations.txt").is_file(),"transcript_ready":(root/"transcript_auto.srt").is_file(),"summary":json.loads((root/"auto_summary.json").read_text(encoding="utf-8")) if (root/"auto_summary.json").is_file() else None,"edge_installed":importlib.util.find_spec("edge_tts") is not None,"azure_configured":bool(os.environ.get("SPEECH_KEY") and os.environ.get("SPEECH_REGION"))})
            if url.path=="/media/manual-scripts":
                root=series_dir(pid)
                with GUARD:
                    if STATE["running"]:raise ValueError("Wait until the current job finishes.")
                    output=manual_voice.script_zip(root)
                return self.send_file(output,download=True)
            if url.path=="/media/auto-visual":
                root=series_dir(pid);kind=q.get("kind",["txt"])[0]
                if kind not in ("txt","json"):raise ValueError("Invalid visual evidence kind.")
                return self.send_file(root/f"visual_observations.{kind}",download=True)
            if url.path=="/media/auto-transcript":
                root=series_dir(pid);kind=q.get("kind",["srt"])[0]
                if kind not in ("txt","srt"):raise ValueError("Invalid automatic transcript kind.")
                return self.send_file(root/f"transcript_auto.{kind}",download=True)
            if url.path=="/api/series":
                root=series_dir(pid)
                m=series.load(root) if series.manifest_path(root).exists() else {"parts":[]}
                if (root/"auto_job.json").exists() and auto_series.voice_mode(auto_series.load_job(root)) in ("manual","edge"):
                    for p in m["parts"]:
                        p["manual_voice_assigned"]=manual_voice.assigned(root,p)
                        p["edge_mp3_ready"]=bool(p.get("edge_voice") and series.voice_valid(root,p))
                return self.reply(m)
            if url.path=="/api/series/part":
                root=series_dir(pid);m=series.load(root);part=series.part_at(m,int(q.get("part",["0"])[0]));d=series.part_dir(root,part)
                return self.reply({"part":part,"pending_captions":manual_voice.pending_captions(root,part),"manual_voice_assigned":manual_voice.assigned(root,part),"edge_mp3_ready":bool(part.get("edge_voice") and series.voice_valid(root,part) and (d/"narration.mp3").is_file()),"script":(d/"script.txt").read_text(encoding="utf-8") if (d/"script.txt").exists() else "","source":(d/"source.txt").read_text(encoding="utf-8"),"visual":(d/"visual_evidence.txt").read_text(encoding="utf-8") if (d/"visual_evidence.txt").is_file() else "","voice_ready":series.voice_valid(root,part),"captions":(d/"subtitles.srt").read_text(encoding="utf-8") if series.voice_valid(root,part) else ""})
            if url.path in ("/api/portrait","/media/portrait"):
                import portrait
                root=series_dir(pid);p=series.part_at(series.load(root),int(q["part"][0]))
                width,layout=portrait.check(int(q["width"][0]),q["layout"][0])
                ready=portrait.ready(root,p,width,layout)
                if url.path=="/api/portrait":return self.reply({"ready":ready})
                if not ready:raise ValueError("Make this TikTok copy first.")
                return self.send_file(portrait.location(root,p,width,layout),download=q.get("download",["0"])[0]=="1")
            if url.path=="/media/series":
                root=series_dir(pid);m=series.load(root);part=series.part_at(m,int(q.get("part",["0"])[0]));d=series.part_dir(root,part);kind=q.get("kind",["video"])[0]
                names={"script":"script.txt","source":"source.txt","audio":"narration.wav","mp3":"narration.mp3","srt":"subtitles.srt","video":f"Movie_Recap_Part_{part['number']:02d}.mp4","draft":f"Draft_Movie_Recap_Part_{part['number']:02d}.mp4"}
                if kind=="mp3" and not part.get("edge_voice") and manual_voice.assigned(root,part):
                    if not part.get("manual_voice_name","").lower().endswith(".mp3"):
                        raise ValueError("Assigned recording is not MP3.")
                    f=manual_voice.input_path(root,part)
                    if manual_voice.sha_file(f)!=part.get("manual_voice_sha256"):
                        raise ValueError("Recording changed. Import it again.")
                    return self.send_file(f,True,"Part_%02d.mp3"%part["number"])
                if kind not in names:raise ValueError("Invalid series file.")
                if kind=="video" and not part.get("output"):raise ValueError("Export this part first.")
                if kind=="draft" and not series.draft_valid(root,part):raise ValueError("Current draft is not ready. Generate or resume first.")
                if kind=="mp3" and not part.get("edge_voice"):raise ValueError("No current Edge MP3.")
                if kind in ("audio","srt","mp3") and not series.voice_valid(root,part):raise ValueError("Current voice track is not ready.")
                return self.send_file(d/names[kind],download=q.get("download",["0"])[0]=="1")
            if url.path=="/api/plan": return self.reply(json.loads((project(pid)/"scene_plan.json").read_text(encoding="utf-8")))
            if url.path=="/api/subtitles":
                data=load_project(pid);return self.reply(subtitles.existing(project(pid),data["settings"],data["script"]) or {"text":"","meta":None})
            if url.path=="/api/compliance":
                data=load_project(pid);return self.reply(compliance.preflight(project(pid),data["settings"],data["script"]))
            if url.path=="/api/profiles":return self.reply(PROFILES)
            if url.path=="/api/probe":
                data=load_project(pid); return self.reply({"original":True} if data["settings"]["CONTENT_MODE"]=="original" else ffprobe(data["settings"]["MOVIE_PATH"]))
            files={"/media/preview":"preview.jpg","/media/card":"card_preview.png","/media/log":"render.log"}
            if url.path in files: return self.send_file(project(pid)/files[url.path],download=q.get("download",["0"])[0]=="1")
            if url.path in ("/media/video","/media/srt","/media/report","/media/report-json"):
                p=project(pid);data=load_project(pid)
                pr=q.get("profile",[data["settings"]["OUTPUT_PROFILE"]])[0]
                if pr not in PROFILES:raise ValueError("Invalid output profile.")
                name=PROFILES[pr]["file"]
                if url.path=="/media/srt":name=Path(name).stem+".srt"
                if url.path in ("/media/report","/media/report-json"):
                    kind=q.get("kind",["draft"])[0]
                    if kind not in ("draft","export"):raise ValueError("Invalid report type.")
                    name="compliance_"+pr+"_"+kind+(".html" if url.path=="/media/report" else ".json")
                return self.send_file(p/name,download=q.get("download",["0"])[0]=="1")
            return self.reply({"error":"Not found"},404)
        except (BrokenPipeError,ConnectionResetError): return
        except (ConnectionAbortedError,ConnectionResetError,BrokenPipeError):return
        except Exception as e: self.reply({"error":str(e)},400)
    def do_POST(self):
        q=parse_qs(urlparse(self.path).query)
        try:
            if not self.authorized(q): return self.reply({"error":"Unauthorized"},403)
            size=int(self.headers.get("Content-Length",0))
            if size<0 or size>4_000_000: raise ValueError("Request too large.")
            body=json.loads(self.rfile.read(size) or b"{}")
            path=urlparse(self.path).path
            if path=="/api/play-preview":
                from clip_preview import clip
                data,n,length=clip(project(body["id"]),body)
                self.send_response(200)
                self.send_header("Content-Type","video/mp4")
                self.send_header("Cache-Control","no-store")
                self.send_header("Content-Length",str(len(data)))
                self.send_header("X-Part",str(n))
                self.send_header("X-Seconds",str(length))
                self.end_headers()
                self.wfile.write(data)
                return
            if path=="/api/frame":
                from frame_preview import frame
                data=frame(project(body["id"]),body)
                self.send_response(200)
                self.send_header("Content-Type","image/jpeg")
                self.send_header("Cache-Control","no-store")
                self.send_header("Content-Length",str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            if path=="/api/portrait":return self.reply(start_portrait(body))
            if path=="/api/inspect":
                source=Path(str(body.get("path","")).strip().strip('"'))
                if not source.is_absolute() or not source.is_file():raise ValueError("Choose an existing video using its full path.")
                return self.reply(ffprobe(source))
            if path=="/api/edge-check":
                import edge_voice
                return self.reply(edge_voice.check_service(body))
            if path=="/api/series/start":return self.reply(start_series_job(body))
            if path=="/api/series/auto-start":return self.reply(start_auto_job(body))
            if path=="/api/series/manual-start":return self.reply(start_manual_job(body))
            if path.startswith("/api/series/"):
                pid=body["id"];root=series_dir(pid)
                with GUARD:
                    if STATE["running"]:raise ValueError("Stop the active job before editing a series.")
                    if path=="/api/series/create":
                        if (root/"auto_job.json").is_file():raise ValueError("One-Click job exists. Use Resume or create a new project.")
                        data=save_project(body)
                        raw=str(body.get("transcript",""));file=str(body.get("transcript_path","")).strip().strip('"')
                        if file:
                            f=Path(file)
                            if not f.is_file() or f.stat().st_size>8_000_000:raise ValueError("Choose a transcript file under 8 MB.")
                            raw=f.read_text(encoding="utf-8-sig")
                        return self.reply(series.create(root,data["settings"],raw,body.get("options",{})))
                    if path=="/api/series/edit":return self.reply(series.edit_part(root,body["part"],body["script"],body.get("approve") is True))
                    if path=="/api/series/manual-captions":manual_voice.edit_captions(root,body["part"],body["captions"]);return self.reply({"ok":True})
                    if path=="/api/series/import":series.import_voice(root,body["part"],body["audio"],body["srt"]);return self.reply({"ok":True})
                    if path=="/api/series/review":return self.reply(series.media_review(root,body["part"],body.get("confirmed"),body.get("duration_override")))
                    if path=="/api/series/review-all":return self.reply(series.review_all_drafts(root,body.get("confirmed"),body.get("duration_override"),body.get("accept_silent")))
                    raise ValueError("Invalid series action.")
            if path=="/api/create": return self.reply(create_project(body["name"]))
            if path=="/api/save": return self.reply(save_project(body))
            if path=="/api/start": return self.reply(start_job(body))
            if path=="/api/stop": return self.reply(stop_job())
            if path=="/api/pick": return self.reply(pick(body["kind"]))
            if path=="/api/generate": return self.reply(generate_script(body))
            if path=="/api/read-script":
                src=Path(str(body["path"])).expanduser()
                if not src.is_file() or src.stat().st_size>1_000_000: raise ValueError("Choose a text file under 1 MB.")
                return self.reply({"script":src.read_text(encoding="utf-8-sig")})
            if path=="/api/open-folder":
                p=project(body["id"])
                if os.name=="nt": os.startfile(p)
                elif sys.platform=="darwin": subprocess.Popen(["open",str(p)])
                else: subprocess.Popen(["xdg-open",str(p)])
                return self.reply({"ok":True})
            if path=="/api/subtitles/save":
                pid=body["id"];p=project(pid)
                with GUARD:
                    if STATE["running"] and STATE["project"]==pid:raise ValueError("Stop active render first.")
                    data=load_project(pid)
                    if data["settings"]["SUBTITLE_MODE"]=="en":raise ValueError("Choose a Myanmar subtitle mode to edit the translation.")
                    return self.reply(subtitles.edit(p,data["settings"],data["script"],str(body["text"])))
            if path=="/api/compliance/save":
                pid=body["id"];p=project(pid)
                with GUARD:
                    if STATE["running"] and STATE["project"]==pid:raise ValueError("Stop active render first.")
                    data=load_project(pid)
                    return self.reply(compliance.save_state(p,data["settings"],data["script"],body))
            if path=="/api/compliance/report":
                pid=body["id"];p=project(pid);data=load_project(pid)
                with GUARD:
                    if STATE["running"] and STATE["project"]==pid:raise ValueError("Stop active render first.")
                    result=compliance.report(p,data["name"],data["settings"],data["script"])
                return self.reply({"ok":True,"profile":data["settings"]["OUTPUT_PROFILE"],"result":result["result"]})
            if path=="/api/visual":
                from visuals import render_card
                pid=body["id"];p=project(pid);data=load_project(pid);cfg=data["settings"]
                with GUARD:
                    if STATE["running"] and STATE["project"]==pid:raise ValueError("Stop active render first.")
                    sizes={"9:16":(1080,1920),"16:9":(1920,1080),"1:1":(1080,1080),"source":(1280,720)}
                    w,h=sizes[cfg["OUTPUT_FORMAT"]]
                    if cfg["OUTPUT_PROFILE"]=="custom":
                        w,h={"9:16":(720,1280),"16:9":(1280,720),"1:1":(1080,1080),"source":(1280,720)}[cfg["OUTPUT_FORMAT"]]
                    if cfg["OUTPUT_FORMAT"]=="source" and cfg["MOVIE_PATH"]:
                        info=ffprobe(cfg["MOVIE_PATH"]);w,h=info["width"]//2*2,info["height"]//2*2
                    text=str(body.get("text",data["script"]))[:4000] or "Your original commentary"
                    render_card(p/"card_preview.png",text,cfg["CARD_TITLE"],cfg["CARD_STYLE"],w,h,0,1)
                return self.reply({"ok":True})
            if path=="/api/edit-plan":
                pid=body["id"]; p=project(pid)
                with GUARD:
                    if STATE["running"] and STATE["project"]==pid: raise ValueError("Stop the render first.")
                    plan=json.loads((p/"scene_plan.json").read_text(encoding="utf-8"))
                    if body.get("signature")!=plan["signature"]: raise ValueError("Plan has changed. Reload.")
                    scenes=plan["scenes"]; edits=body["starts"]; visuals=body.get("visuals",[s.get("visual","source") for s in scenes])
                    if len(edits)!=len(scenes) or len(visuals)!=len(scenes): raise ValueError("Scene count changed.")
                    cfg=load_project(pid)["settings"]; start=parse_time(cfg["MOVIE_START_TIME"]) or 0
                    end=1.0 if cfg["CONTENT_MODE"]=="original" else ffprobe(cfg["MOVIE_PATH"])["duration"]
                    if cfg["CONTENT_MODE"]!="original":end=min(end,parse_time(cfg["MOVIE_END_TIME"]) or end)
                    allowed={"source":["source"],"mixed":["source","card"],"original":["card"]}[cfg["CONTENT_MODE"]]
                    for scene,t,visual in zip(scenes,edits,visuals):
                        if visual not in allowed:raise ValueError("Visual type not available in selected content mode.")
                        scene["visual"]=visual
                        if visual=="card":
                            if cfg["CONTENT_MODE"]=="original":scene["movie_start"]=0.0;scene["movie_max_end"]=1.0
                        else:
                            t=float(t)
                            if not start<=t<end:raise ValueError("Scene time is outside source range.")
                            if abs(t-float(scene["movie_start"]))>.001:scene["movie_max_end"]=min(end,t+float(scene["duration"])*cfg["SPEED_FACTOR"]+.6)
                            if scene.get("movie_max_end",0)<=t:scene["movie_max_end"]=min(end,t+float(scene["duration"])+.6)
                            scene["movie_start"]=t
                    write_json(p/"scene_plan.json",plan)
                return self.reply({"ok":True})
            return self.reply({"error":"Not found"},404)
        except (BrokenPipeError,ConnectionResetError): return
        except (ConnectionAbortedError,ConnectionResetError,BrokenPipeError):return
        except Exception as e: self.reply({"error":str(e)},400)

def main():
    global PORT
    parser=argparse.ArgumentParser(); parser.add_argument("--pick",choices=["movie","image","directory","script","srt","transcript","audio"]); parser.add_argument("--no-browser",action="store_true"); parser.add_argument("--port",type=int,default=0)
    args=parser.parse_args()
    if args.pick: native_pick(args.pick); return
    server=ThreadingHTTPServer(("127.0.0.1",args.port),Handler); PORT=server.server_port
    address=f"http://127.0.0.1:{PORT}/"; print(f"DigitalNet AI Video Editor: {address}\nKeep this window open. Ctrl+C to exit.",flush=True)
    if not args.no_browser: webbrowser.open(address)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: stop_job(); server.server_close()
if __name__=="__main__": main()
