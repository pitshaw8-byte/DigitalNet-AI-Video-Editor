"""Local preview worker. Only write to a disposable directory, never to the series."""
import json, os, subprocess, sys, tempfile, threading
from pathlib import Path
import series, subtitles
from common import parse_time, validated_settings, ffprobe
from functools import lru_cache

slot = threading.BoundedSemaphore(1)

def clip(project,body):
    root=project/"series"
    if not series.manifest_path(root).is_file():
        raise ValueError("မြန်မာအသံနဲ့ စာတန်းကို အရင်ပြင်ဆင်ပါ။")
    m=series.load(root)
    series.check_source(m)
    cfg=validated_settings(body["settings"])
    if cfg["CONTENT_MODE"]=="original" or not cfg["MOVIE_PATH"] or series.fingerprint(cfg["MOVIE_PATH"])!=m["source"]:
        raise ValueError("ဒီဗီဒီယိုအတွက် မြန်မာအသံနဲ့ စာတန်း မရှိသေးပါ။")
    start=parse_time(body.get("preview_time")) or 0
    p=next((p for p in m["parts"] if p["start"]<=start<p["end"]),None)
    if not p: raise ValueError("အချိန်ကို ပြင်ဆင်ပြီးသား အပိုင်းအတွင်း ရွေးပါ။")
    if p.get("auto_no_speech") or not series.voice_valid(root,p):
        raise ValueError("ဒီအပိုင်းမှာ အသံနဲ့ စာတန်း အဆင်သင့်မဖြစ်သေးပါ။")
    series.current_script(root,p)
    d=series.part_dir(root,p)
    offset=round(start-p["start"],3)
    length=min(20,p["end"]-start)
    if length<.05 or offset>=p["voice_duration"]:
        raise ValueError("အသံပါဝင်တဲ့ အချိန်ကို ရွေးပါ။")
    captions=body.get("captions")
    if captions is None: captions=(d/"subtitles.srt").read_text("utf8")
    cues=subtitles.parse_srt(captions,True,p["voice_duration"])
    job=dict(root=str(root),cfg=cfg,start=start,offset=offset,length=length,part=p["number"],
             count=m.get("count",len(m["parts"])),audio=str(d/"narration.wav"),cues=cues,
             assets=[series.fingerprint(cfg[k]) for k in ("LOGO_PATH","BANNER_PATH") if cfg[k]],
             source=m["source"],voice=p["audio_hash"])
    from frame_preview import _final_at
    ready=_final_at(project,cfg,start) if body.get("captions") is None and m.get("clean_parts") else None
    with slot:
        data=None
        if ready:
            video,local=ready
            srt=video.with_suffix(".srt")
            if srt.exists() and srt.read_text("utf8")==captions and all(x["mtime_ns"]<=video.stat().st_mtime_ns for x in job["assets"]):
                try:
                    data=existing(str(video),video.stat().st_mtime_ns,local,length)
                except (OSError,subprocess.SubprocessError):
                    pass
        if not data:
            data=build(json.dumps(job,ensure_ascii=False,sort_keys=True))
    if not series.voice_valid(root,p):raise ValueError("အသံဖိုင်ပြောင်းသွားပါတယ်။ ပြန်စမ်းပါ။")
    return data,p["number"],length

@lru_cache(maxsize=2)
def existing(video,mtime,offset,length):
    with tempfile.TemporaryDirectory(prefix="dn-play-") as folder:
        subprocess.run(["ffmpeg","-v","error","-threads","2","-ss",str(offset),"-i",video,
            "-t",str(length),"-map","0:v:0","-map","0:a:0","-vf",
            "scale='min(960,iw)':'min(960,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1",
            "-c:v","libx264","-threads","3","-preset","ultrafast","-crf","23","-pix_fmt","yuv420p",
            "-c:a","aac","-b:a","160k","-movflags","+faststart","play.mp4"],cwd=folder,
            capture_output=True,check=True,timeout=30)
        return Path(folder,"play.mp4").read_bytes()

@lru_cache(maxsize=2)
def build(payload):
    with tempfile.TemporaryDirectory(prefix="dn-play-") as folder:
        Path(folder,"job.json").write_text(payload,"utf8")
        proc=subprocess.run([sys.executable,str(Path(__file__).resolve())],cwd=folder,
             env=dict(os.environ,PYTHONUTF8="1"),capture_output=True,timeout=100)
        if proc.returncode:
            print(proc.stderr.decode("utf8","replace")[-1200:],file=sys.stderr)
            raise ValueError("Preview ပြင်ဆင်မရပါ။ ဗီဒီယို၊ အသံနဲ့ စာတန်းဖိုင်တွေကို စစ်ပါ။")
        return Path(folder,"play.mp4").read_bytes()

def render(root,cfg,start,offset,length,part,count,audio,cues,assets,source,voice):
    import engine,portrait
    root=Path(root)
    source=source["path"]
    info=ffprobe(source)
    sw,sh=info["width"],info["height"]
    logo,banner=cfg["LOGO_PATH"],cfg["BANNER_PATH"]
    portrait_width=cfg.get("PORTRAIT_WIDTH")
    Path("cache").mkdir()
    # Use part-relative milliseconds for both voice and captions, even across a cue.
    lo=round(offset*1000)
    hi=lo+round(length*1000)
    cues=[dict(c,start=max(c["start"],lo)-lo,end=min(c["end"],hi)-lo)
          for c in cues if c["end"]>lo and c["start"]<hi]
    # Set renderer geometry/branding without using English TTS/CLIP.
    for k,v in cfg.items():
        if hasattr(engine,k):setattr(engine,k,v)
    engine.CONTENT_MODE="source";engine.BURN_SUBTITLES=True
    w,h=engine.output_size(sw,sh)
    cache_dir="cache"
    if portrait_width:
        w,h=portrait.dimensions(portrait_width,cfg["PORTRAIT_LAYOUT"])
        if max(w,h)>960:
            scale=960/max(w,h)
            w,h=round(w*scale/2)*2,round(h*scale/2)*2
        engine.LOGO_WIDTH=round(cfg["LOGO_WIDTH"]*w/1080)
        Path(cache_dir).mkdir(exist_ok=True,parents=True)
    full=cfg.get("PORTRAIT_LAYOUT") in portrait.FULL
    strip=full or (portrait_width and cfg.get("PORTRAIT_LAYOUT")=="caption")
    if strip:
        import caption_strip
        prefix,focus="",None
        if cfg.get("PORTRAIT_LAYOUT")=="speaker_9x16":
            import reframe
            prefix,focus=reframe.filter_prefix(source,start,length,root,sw,sh,w,h,cache_dir,
                lambda ratio:None)
        fit=prefix+caption_strip.fit(sw,sh,w,h,full,focus)
    else:fit=portrait.fit(cfg["PORTRAIT_LAYOUT"],w,h) if portrait_width else engine.resize_filter(w,h)
    # Chronological source interval only; no copyrighted soundtrack is copied.
    filters=[f"[0:v]trim=duration={length:.6f},setpts=PTS-STARTPTS[v0]"];curr="[v0]"
    if not strip and cfg["COVER_SOURCE_CAPTIONS"]:
        y=round(sh*cfg["SOURCE_CAPTION_TOP"]/100)//2*2;hh=max(2,min(sh-y,round(sh*cfg["SOURCE_CAPTION_HEIGHT"]/100))//2*2)
        filters.append(f"{curr}drawbox=x=0:y={y}:w=iw:h={hh}:color=black:t=fill[v1]");curr="[v1]"
    filters.append(f"{curr}{fit},fps={cfg['OUTPUT_FPS']},setsar=1,tpad=stop_mode=clone:stop_duration={.1:.6f}[vfit]");curr="[vfit]"
    inputs=["-ss",f"{start:.6f}","-i",source,"-ss",str(offset),"-i",audio]
    next_input=2
    if banner:
        inputs+=["-i",banner];filters.append(f"[{next_input}:v]scale={w}:{h}[bn];{curr}[bn]overlay=0:0[v_banner]");curr="[v_banner]";next_input+=1
    if logo:
        inputs+=["-i",logo];filters.append(engine.logo_filter(next_input,curr,w));curr="[v_logo]"
    if strip:
        curr=caption_strip.layer(filters,curr,cues,sw,sh,w,h,cache_dir,cfg)
    else:curr=engine.append_caption_layer(filters,curr,cues,sw,sh,w,h,cache_dir,"series_caption.ass")
    if offset<5:
        align=7 if cfg["LOGO_POSITION"]=="top_right" else 9
        x=24 if align==7 else w-24
        with Path(cache_dir,"series_caption.ass").open("a",encoding="utf8") as f:
            f.write(f"Dialogue: 1,0:00:00.00,{subtitles.ass_time(round(min(5-offset,length)*1000))},Caption,,0,0,0,,{{\\an{align}\\pos({x},{max(24,round(h*.035))})\\fs{max(15,round(min(w,h)*.054))}}}အပိုင်း {part:02d} / {count:02d}\n")
    filters.append(f"{curr}scale='min(960,iw)':'min(960,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1[out]")
    filters.append(f"[1:a]aresample=48000,apad,atrim=duration={length:.6f},asetpts=PTS-STARTPTS,alimiter=limit=0.9[a]")
    subprocess.run(["ffmpeg","-v","error","-filter_complex_threads","1",*inputs,"-filter_complex",";".join(filters),
        "-map","[out]","-map","[a]","-t",str(length),"-c:v","libx264","-threads","3","-preset","ultrafast",
        "-crf","23","-pix_fmt","yuv420p","-c:a","aac","-b:a","160k","-movflags","+faststart","play.mp4"],check=True)

if __name__=="__main__":
    render(**json.loads(Path("job.json").read_text("utf8")))

