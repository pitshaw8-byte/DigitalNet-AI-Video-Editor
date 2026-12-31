"""One-click local ASR → Burmese script → Azure narrator → local draft MP4s.
User authorization and cloud consent must be explicit. Never sets human approval flags.
"""
from pathlib import Path
import argparse, contextlib, importlib.util, json, math, os, re, shutil, subprocess, sys
from urllib.request import urlopen
from common import validated_settings, ffprobe, write_json
import series, subtitles, visual_engine

ASR_MODELS=("tiny","base","small","medium","large-v3")
VOICE_CHOICES=("my-MM-ThihaNeural","my-MM-NilarNeural")
VERSION=1
ASR_BLOCK=300.0

def load_job(root):return json.loads((Path(root)/"auto_job.json").read_text(encoding="utf-8"))
def read_status(root):
    root=Path(root);f=root/"auto_status.json"
    if not f.exists():return {"stage":"queued","percent":0,"message":"Waiting to start","part":0}
    return json.loads(f.read_text(encoding="utf-8"))
def progress(root,stage,percent,message,part=0):
    data={"stage":stage,"percent":round(max(0,min(100,percent)),1),"message":message,"part":part}
    write_json(Path(root)/"auto_status.json",data)
    series.event(stage,percent,message)

def audio_tracks(path):
    probe=subprocess.run(["ffprobe","-v","error","-select_streams","a","-show_entries","stream=index","-of","json",path],capture_output=True,text=True,timeout=30)
    if probe.returncode:raise ValueError("Cannot check source audio tracks.")
    return len(json.loads(probe.stdout).get("streams",[]))

def use_audio(job):
    return job.get("audio_available", True) and job["audio_track"]>0

def voice_mode(job):
    return job.get("voice_mode","azure")  # existing v2.4 jobs remain unchanged

def prepare(root,cfg,options):
    root=Path(root);root.mkdir(parents=True,exist_ok=True)
    if (root/"auto_job.json").is_file():raise ValueError("One-click job already exists. Use Resume One-Click (saved settings).")
    if series.manifest_path(root).exists():raise ValueError("This project already has a manual series. Create a new project for One-Click.")
    if options.get("authorized") is not True or not str(options.get("rights_note","")).strip():raise ValueError("Confirm you have permission to adapt the video and spoken content. Record ownership/license evidence.")
    mode_voice=options.get("voice_mode","azure" if "cloud_consent" in options else "manual")
    if mode_voice not in ("manual","azure","edge"):raise ValueError("Choose manual MP3, experimental Edge voice or Azure voice.")
    if mode_voice=="edge" and (options.get("edge_consent") is not True or options.get("edge_rights") is not True):raise ValueError("Confirm Edge online text transmission and appropriate service/voice usage rights.")
    if mode_voice=="azure" and options.get("cloud_consent") is not True:raise ValueError("Confirm sending generated Myanmar narration text to Azure Speech and potential charges.")
    cfg=validated_settings(cfg,False)
    cfg["CONTENT_MODE"]="source";cfg["BURN_SUBTITLES"]=True
    if not cfg.get("MOVIE_PATH") or not Path(cfg["MOVIE_PATH"]).is_file():raise ValueError("Choose a local raw video in Media.")
    for field in ("LOGO_PATH","BANNER_PATH"):
        if cfg[field] and not Path(cfg[field]).is_file():raise ValueError(f"{field} file is missing.")
    duration=ffprobe(cfg["MOVIE_PATH"])["duration"];source=series.fingerprint(cfg["MOVIE_PATH"])
    mode=options.get("mode","duration");minutes=int(options.get("minutes",10));count=int(options.get("count",10))
    series.split_ranges(duration,mode,minutes,count)
    model=str(options.get("model","llama3.2:3b")).strip();asr=options.get("asr_model","small")
    language=str(options.get("language","auto")).strip().lower();device=options.get("device","cpu")
    voice=options.get("voice","my-MM-ThihaNeural");rate=int(options.get("rate",8 if cfg.get("PORTRAIT_LAYOUT")=="speaker_9x16" else 0));track=int(options.get("audio_track",1))
    if not visual_engine.local_model(model):raise ValueError("Invalid installed Ollama model name.")
    if asr not in ASR_MODELS:raise ValueError("Choose a supported multilingual Whisper model.")
    if language!="auto" and not re.fullmatch(r"[a-z]{2,3}",language):raise ValueError("Choose auto or a valid audio language code.")
    if device not in ("cpu","cuda"):raise ValueError("Choose CPU or CUDA.")
    if voice not in VOICE_CHOICES or not -25<=rate<=25:raise ValueError("Invalid Myanmar voice/rate.")
    visual_enabled=options.get("visual_enabled",True) is True
    visual_model=str(options.get("visual_model",visual_engine.DEFAULT_MODEL)).strip()
    visual_quality=options.get("visual_quality","balanced")
    if options.get("stream_parts") is True or visual_quality=="smart":
        stream_mode="smart" if visual_quality=="smart" else "full"
        if visual_quality=="smart":visual_quality="fast"
    else:stream_mode=None
    if not visual_engine.local_model(visual_model) or visual_quality not in visual_engine.QUALITY:raise ValueError("Choose a valid local vision model and quality.")
    if not 0<=track<=32:raise ValueError("Audio track must be 0 (visual only) or 1 to 32.")
    available=audio_tracks(source["path"])
    if track>available and available>0:raise ValueError("Selected audio track does not exist.")
    audio_available=track>0 and available>=track
    if not audio_available and not visual_enabled:raise ValueError("Enable Visual AI for a source with no selected audio.")
    job={"version":VERSION,"source":source,"duration":duration,"settings":cfg,"mode":mode,"minutes":minutes,"count":count,"model":model,"asr_model":asr,"language":language,"device":device,"voice":voice,"rate":rate,"audio_track":track,"rights_note":str(options["rights_note"]).strip()[:2000],"authorized":True,"cloud_consent":mode_voice=="azure","voice_mode":mode_voice}
    if mode_voice=="edge":job.update(edge_consent=True,edge_rights=True)
    job.update(visual_enabled=visual_enabled,visual_model=visual_model,visual_quality=visual_quality,audio_available=audio_available)
    if stream_mode:job["stream_parts"]=stream_mode
    job["signature"]=series.hash_json(job)
    write_json(root/"auto_job.json",job)
    write_json(root/"auto_status.json",{"stage":"queued","percent":0,"message":"One-click job ready","part":0})
    return job

def validate_job(root):
    job=load_job(root);signature=job.get("signature")
    if signature!=series.hash_json({k:v for k,v in job.items() if k!="signature"}) or job.get("authorized") is not True or voice_mode(job) not in ("manual","azure","edge") or (voice_mode(job)=="azure" and job.get("cloud_consent") is not True) or (voice_mode(job)=="edge" and (job.get("edge_consent") is not True or job.get("edge_rights") is not True)):
        raise ValueError("Saved job is invalid or missing permission. Create a new project.")
    if series.fingerprint(job["source"]["path"])!=job["source"]:raise ValueError("Original video changed. Create a new project.")
    return job

def preflight(job):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):raise ValueError("FFmpeg/FFprobe not installed. Run Setup_Windows.bat.")
    if use_audio(job) and importlib.util.find_spec("faster_whisper") is None:raise ValueError("Automatic transcription requires faster-whisper. Run Setup_Windows.bat or Install_Word_Alignment.bat.")
    if voice_mode(job)=="azure" and (not os.environ.get("SPEECH_KEY") or not re.fullmatch(r"[a-z0-9-]{2,40}",os.environ.get("SPEECH_REGION",""))):
        raise ValueError("Configure SPEECH_KEY and SPEECH_REGION before launching Dashboard. One-click Burmese TTS uses Azure Speech.")
    if voice_mode(job)=="edge" and importlib.util.find_spec("edge_tts") is None:raise ValueError("Install optional Edge client: run Install_Edge_Voice.bat. Manual MP3 mode remains available.")
    try:
        with urlopen("http://127.0.0.1:11434/api/tags",timeout=5) as r:
            models=json.load(r).get("models",[])
        visual_engine.check_model(job["model"],models)
        if job.get("visual_enabled"):
            job["visual_digest"]=visual_engine.check_model(job["visual_model"],models,vision=True)
    except ValueError:raise
    except Exception as e:raise ValueError("Ollama model check failed at localhost:11434. Start/update Ollama and install local models.") from e
    if use_audio(job) and audio_tracks(job["source"]["path"])<job["audio_track"]:
        raise ValueError("Selected audio track does not exist.")
    if not use_audio(job) and not job.get("visual_enabled"):raise ValueError("No selected audio; enable Visual AI.")


def intervals(job):
    # Align ASR chunks to series part boundaries so text never gets assigned to the wrong part.
    result=[]
    for start,end in series.split_ranges(job["duration"],job["mode"],job["minutes"],job["count"]):
        a=start
        while a<end-1e-7:
            b=min(end,a+ASR_BLOCK);result.append((a,b));a=b
    return result

def make_whisper(job):
    from faster_whisper import WhisperModel
    args=dict(device=job["device"],compute_type="int8" if job["device"]=="cpu" else "float16")
    try:return WhisperModel(job["asr_model"],local_files_only=True,**args)
    except (FileNotFoundError,OSError):pass
    except Exception as exc:
        from huggingface_hub.errors import LocalEntryNotFoundError
        if not isinstance(exc,LocalEntryNotFoundError):raise
    return WhisperModel(job["asr_model"],**args)

def asr_block(model,job,a,b,workfile):
    # Only use the user's local source. Extract spoken track to a temporary mono WAV.
    cmd=["ffmpeg","-y","-v","error","-ss",f"{a:.6f}","-i",job["source"]["path"],"-t",f"{b-a:.6f}","-map",f"0:a:{job['audio_track']-1}","-vn","-ac","1","-ar","16000","-c:a","pcm_s16le",str(workfile)]
    try:
        subprocess.run(cmd,check=True)
        args={"beam_size":5,"vad_filter":True,"condition_on_previous_text":False,"task":"transcribe","temperature":0.0}
        if job["language"]!="auto":args["language"]=job["language"]
        segments,info=model.transcribe(str(workfile),**args)
        cues=[]
        for s in segments:
            text=series.clean_line(str(s.text)).strip()
            text=" ".join(text.split()) # prevent malformed multiline SRT blocks
            if series.CHAPTER.fullmatch(text) or series.BARE_STAMP.fullmatch(text):continue
            if not text or not any(c.isalpha() or c.isdecimal() for c in text):continue
            if re.fullmatch(r"[\[(]\s*(?:music|silence|singing|applause|laughter|background noise)\s*[\])]",text,re.I):continue
            start=max(a,min(b,a+float(s.start)));end=max(start,min(b,a+float(s.end)))
            if end-start<.001:continue
            cues.append({"start":round(start*1000),"end":round(end*1000),"text":text})
        return {"language":getattr(info,"language",job["language"]),"segments":cues}
    finally:
        workfile.unlink(missing_ok=True)

def validate_block(data,a,b):
    if not isinstance(data,dict) or not isinstance(data.get("segments"),list):raise ValueError("Invalid transcription checkpoint.")
    last=round(a*1000)
    for cue in data["segments"]:
        if not isinstance(cue.get("text"),str) or not cue["text"].strip():raise ValueError("Empty ASR segment.")
        if not isinstance(cue.get("start"),int) or not isinstance(cue.get("end"),int) or not round(a*1000)<=cue["start"]<cue["end"]<=round(b*1000) or cue["start"]<last:raise ValueError("Invalid ASR timestamps.")
        last=cue["start"]
    return data

def transcribe(root,job):
    if not use_audio(job):
        series.atomic_text(root/"transcript_auto.srt","")
        series.atomic_text(root/"transcript_auto.txt","")
        write_json(root/"transcript_auto.json",{"source":job["source"],"status":"no_selected_audio","cues":[]})
        progress(root,"transcribe",30,"No selected audio; proceeding with sampled visual evidence")
        return ""
    cache=root/"asr_cache";cache.mkdir(exist_ok=True);blocks=intervals(job);all_cues=[];model=None
    source_languages={}
    for n,(a,b) in enumerate(blocks):
        signature=series.hash_json([job["source"],job["asr_model"],job["language"],job["device"],job["audio_track"],a,b,VERSION,"clean2"])
        f=cache/f"block_{n+1:04d}.json";data=None
        if f.exists():
            try:
                saved=json.loads(f.read_text(encoding="utf-8"))
                if saved.get("key")==signature:data=validate_block(saved["result"],a,b)
            except Exception:data=None
        if data is None:
            progress(root,"transcribe",5+25*n/len(blocks),f"Transcribing audio block {n+1}/{len(blocks)}")
            if model is None:
                progress(root,"transcribe",5+25*n/len(blocks),"Loading Whisper model (first run may download model weights)")
                model=make_whisper(job)
            data=validate_block(asr_block(model,job,a,b,cache/"audio.tmp.wav"),a,b)
            write_json(f,{"key":signature,"result":data})
        source_languages[str(data.get("language","unknown"))]=source_languages.get(str(data.get("language","unknown")),0)+1
        all_cues.extend(data["segments"])
        progress(root,"transcribe",5+25*(n+1)/len(blocks),f"Transcript block {n+1}/{len(blocks)} saved")
    del model
    # Whisper can emit overlapping cues. Keep all words in ordered, merged cues instead of dropping text.
    ordered=sorted(all_cues,key=lambda c:(c["start"],c["end"]))
    cues=[];part_starts={round(a*1000) for a,b in series.split_ranges(job["duration"],job["mode"],job["minutes"],job["count"])}
    previous_end=0
    for c in ordered:
        if cues and c["start"]<previous_end:
            # Never merge across series boundaries, which would mis-route a later part.
            if any(cues[-1]["start"]<v<=c["start"] for v in part_starts):
                c=dict(c,start=max(c["start"],previous_end))
                if c["end"]<=c["start"]:raise ValueError("Unexpected overlapping transcript across source intervals.")
            else:
                cues[-1]["text"]+=" "+c["text"];cues[-1]["end"]=max(cues[-1]["end"],c["end"]);previous_end=cues[-1]["end"];continue
        cues.append(dict(c));previous_end=c["end"]
    if not cues and not job.get("visual_enabled"):raise ValueError("No spoken transcript recognized. Try another audio track/language or provide your own verified transcript in a new manual series. No story has been invented.")
    text=subtitles.build_srt(cues) if cues else ""
    series.atomic_text(root/"transcript_auto.srt",text);series.atomic_text(root/"transcript_auto.txt","\n".join(x["text"] for x in cues)+"\n")
    write_json(root/"transcript_auto.json",{"source":job["source"],"model":job["asr_model"],"language_blocks":source_languages,"cues":cues})
    return text

def ensure_series(root,job,transcript,evidence=None):
    m=series.create(root,job["settings"],transcript,{"mode":job["mode"],"minutes":job["minutes"],"count":job["count"],"model":job["model"],"authorized":True,"rights_note":job["rights_note"]},visual_evidence=evidence)
    for p in m["parts"]:
        d=series.part_dir(root,p)
        if not (d/"source.txt").read_text(encoding="utf-8").strip() and not p.get("script_hash"):
            series.atomic_text(d/"script.txt","")
            p.update(state="no_speech",asr_no_speech=True,auto_no_speech=True,script_hash=series.hash_text(""),word_count=0,warning="No usable narration evidence in this interval. Silent draft only; inspect original and write verified narration if needed.")
    m["auto_job_signature"]=job["signature"];series.save(root,m)
    return m

@contextlib.contextmanager
def phase(root,part,stage,base,width):
    original=series.event
    def mapped(_stage,pct,message):
        # Avoid recursive calls since progress calls the public event.
        data={"stage":stage,"percent":round(base+width*max(0,min(100,pct))/100,1),"message":message,"part":part}
        write_json(root/"auto_status.json",data)
        original(stage,data["percent"],message)
    series.event=mapped
    try:yield
    finally:series.event=original

def run(root,resume_mode=None):
    root=Path(root).resolve();job=validate_job(root)
    try:
        progress(root,"starting",0,"Checking local tools, Ollama and selected voice workflow")
        existing=series.load(root) if series.manifest_path(root).exists() else {}
        mode=existing.get("stream",{}).get("mode") or job.get("stream_parts") or (resume_mode if not existing else None)
        if mode:
            import stream_parts
            return stream_parts.run(root,job,mode)
        preflight(job)
        transcript=transcribe(root,job)
        evidence=visual_engine.analyze(root,job,lambda stage,pct,msg,part:progress(root,stage,pct,msg,part)) if job.get("visual_enabled") else None
        m=ensure_series(root,job,transcript,evidence)
        begin=55 if job.get("visual_enabled") else 30
        n=len(m["parts"]);step=(100-begin)/n
        if voice_mode(job)=="manual":
            for idx in range(n):
                p=series.load(root)["parts"][idx]
                if not p.get("auto_no_speech"):
                    with phase(root,idx+1,"script",begin+idx*step,step):
                        series.generate(root,idx+1)
            final=series.load(root)
            summary={"parts":n,"drafts":sum(series.draft_valid(root,p) for p in final["parts"]),"scripts_ready":sum(bool(p.get("script_hash")) for p in final["parts"]),"voice_mode":"manual","publication_ready":False,"visual_enabled":bool(job.get("visual_enabled")),"visual_windows":len(evidence or []),"silent_parts":[p["number"] for p in final["parts"] if p.get("auto_no_speech")],"notice":"Download/review scripts; import your own licensed MP3 narration per part. No Azure used."}
            write_json(root/"auto_summary.json",summary)
            progress(root,"awaiting_voice",100,f"{n} script slots prepared. Download and review scripts, then import MP3 files to generate captions and drafts.")
            return summary
        if voice_mode(job)=="edge":
            # Complete all scripts before any external request, so manual fallback is ready.
            edge_base=begin+15
            for idx in range(n):
                p=series.load(root)["parts"][idx]
                if not p.get("auto_no_speech"):
                    with phase(root,idx+1,"script",begin+idx*(edge_base-begin)/n,(edge_base-begin)/n):series.generate(root,idx+1)
            begin=edge_base;step=(100-begin)/n
        for idx in range(n):
            number=idx+1;p=series.load(root)["parts"][idx];base=begin+idx*step
            if voice_mode(job)!="edge" and not p.get("auto_no_speech"):
                with phase(root,number,"script",base,step*.33):
                    series.generate(root,number)
            progress(root,"voice",base+step*.33,f"Part {number:02d}/{n}: Burmese narrator and timed subtitles",number)
            with phase(root,number,"voice",base+step*.33,step*.34):
                if voice_mode(job)=="edge":
                    import edge_voice
                    edge_voice.synthesize(root,number,job)
                else:
                    series.synthesize(root,number,job["voice"],job["rate"],draft=True)
            progress(root,"render",base+step*.67,f"Part {number:02d}/{n}: local draft video",number)
            with phase(root,number,"render",base+step*.67,step*.33):
                series.run_render(root,number,draft=True)
            progress(root,"render",base+step,f"Part {number:02d}/{n}: draft video saved",number)
        final=series.load(root);silent=[p["number"] for p in final["parts"] if p.get("auto_no_speech")]
        summary={"parts":len(final["parts"]),"drafts":sum(bool(p.get("draft_output")) for p in final["parts"]),"silent_parts":silent,"visual_enabled":bool(job.get("visual_enabled")),"visual_windows":len(evidence or []),"visual_only_parts":[p["number"] for p in final["parts"] if p.get("visual_only")],"publication_ready":False,
                 "voice_mode":voice_mode(job),"notice":"Local AI-generated review drafts; no human approval, no copyright clearance, no automatic upload.","transcript":"transcript_auto.srt"}
        write_json(root/"auto_summary.json",summary)
        msg=f"{summary['drafts']}/{n} local drafts ready. Review script, audio and visuals before final export."
        if silent:msg+=f" No usable narration evidence in {len(silent)} part(s); silent drafts preserved for review."
        progress(root,"complete",100,msg)
        return summary
    except Exception as e:
        old=read_status(root);progress(root,"error",old.get("percent",0),f"{type(e).__name__}: {str(e)[:450]}",old.get("part",0));raise

def main():
    parser=argparse.ArgumentParser();parser.add_argument("--root",required=True);parser.add_argument("--stream",choices=["smart","full"]);args=parser.parse_args();run(args.root,args.stream)
if __name__=="__main__":main()
