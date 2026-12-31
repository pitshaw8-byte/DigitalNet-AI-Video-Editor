"""Shared schema for project settings and safe local file handling."""
import win_runtime
from pathlib import Path
import json, math, re, shutil, subprocess, sys, os, hashlib

PROFILES = {
    "custom":{"label":"Custom","format":None,"fps":None,"platforms":["youtube","tiktok"],"file":"final_video.mp4"},
    "tiktok":{"label":"TikTok • 1080 × 1920","format":"9:16","fps":30,"platforms":["tiktok"],"file":"tiktok.mp4"},
    "youtube_shorts":{"label":"YouTube Shorts • 1080 × 1920","format":"9:16","fps":30,"platforms":["youtube"],"file":"youtube_shorts.mp4"},
    "youtube_long":{"label":"YouTube • 1920 × 1080","format":"16:9","fps":30,"platforms":["youtube"],"file":"youtube_long.mp4"},
    "both_short":{"label":"TikTok + YouTube Shorts • 1080 × 1920","format":"9:16","fps":30,"platforms":["youtube","tiktok"],"file":"both_short.mp4"}
}
ASSET_ROOT=Path(__file__).resolve().parent/"assets"
BRAND_LOGO=ASSET_ROOT/"movie_recap_mm.webp"
DEFAULTS = {
    "MOVIE_PATH":"","SCRIPT_PATH":"narration.txt","LOGO_PATH":"","USE_BRAND_LOGO":True,"LOGO_POSITION":"top_left","BANNER_PATH":"","BGM_DIR":"",
    "TEMP_DIR":"cache","SRT_PATH":"subtitles.srt","FINAL_VIDEO":"final_video.mp4",
    "PREVIEW_IMAGE":"preview.jpg","PLAN_PATH":"scene_plan.json",
    "MOVIE_START_TIME":"00:00","MOVIE_END_TIME":"full",
    "VOICE_NAME":"am_michael","VOICE_SPEED":1.15,"SENTENCE_PAUSE_SEC":0.12,"PARAGRAPH_PAUSE_SEC":0.28,
    "FLIP_VIDEO":False,"SPEED_FACTOR":1.0,"ENABLE_COLOR_GRADE":False,
    "ENABLE_ZOOM":False,"ZOOM_MIN":1.02,"ZOOM_MAX":1.08,
    "ENABLE_FREEZE_FRAME":False,"FREEZE_DURATION":0.5,"FREEZE_MIN_CLIP_DUR":3.0,"FREEZE_INTERVAL_SEC":8.0,
    "MAX_VISUAL_BEAT_SEC":4.0,"RENDER_WORKERS":2,
    "LOGO_OPACITY":100,"VIDEO_QUALITY":21,"LOGO_WIDTH":155,"LOGO_MARGIN_X":18,"LOGO_MARGIN_Y":18,
    "BURN_SUBTITLES":True,"SUBTITLE_WORDS_PER_CUE":5,"SUBTITLE_FONT_SIZE":28,"SUBTITLE_MARGIN_V":25,
    "SUBTITLE_MODE":"my_auto","SUBTITLE_MODEL":"llama3.2:3b","MYANMAR_SRT_PATH":"",
    "SUBTITLE_PANEL":True,"COVER_SOURCE_CAPTIONS":True,"SOURCE_CAPTION_TOP":78,"SOURCE_CAPTION_HEIGHT":20,
    "SUBTITLE_PANEL_HEIGHT":18,"SUBTITLE_PANEL_POSITION":"auto","SUBTITLE_PANEL_TOP":78,
    "BGM_VOLUME":0.14,"BGM_USE_DUCKING":True,"BGM_MOOD_MATCHING":True,"BGM_MOOD_BLOCK_SEC":35.0,
    "BGM_PREFER_LONG_TRACKS":False,"BGM_CROSSFADE_SEC":2.0,
    "AUTO_RESUME":True,"AUTO_CLEAN_TEMP":False,"INDEX_FPS":0.5,"CLIP_MODEL_NAME":"ViT-B-32",
    "CLIP_PRETRAINED":"laion2b_s34b_b79k","CLIP_BATCH_SIZE":16,"TIMELINE_PENALTY":0.25,
    "OUTPUT_FORMAT":"9:16","FIT_MODE":"contain","OUTPUT_FPS":30,"DEVICE_MODE":"auto","ENCODER_MODE":"cpu",
    "FALLBACK_SCORE":0.18,"WORD_ALIGNMENT":False,
    "OUTPUT_PROFILE":"custom","CONTENT_MODE":"source","CARD_TITLE":"Movie review","CARD_STYLE":"midnight","CARD_INTERVAL":3
}
FIXED = {k:DEFAULTS[k] for k in ("TEMP_DIR","SCRIPT_PATH","SRT_PATH","FINAL_VIDEO","PREVIEW_IMAGE","PLAN_PATH","CLIP_MODEL_NAME","CLIP_PRETRAINED")}
CHOICES = {"LOGO_POSITION":["top_left","top_right"],"SUBTITLE_MODE":["my_auto","my_srt","en"],"SUBTITLE_PANEL_POSITION":["auto","bottom","manual"],"OUTPUT_PROFILE":list(PROFILES),"CONTENT_MODE":["source","mixed","original"],"CARD_STYLE":["midnight","teal","paper"],"OUTPUT_FORMAT":["source","9:16","16:9","1:1","4:5"],"FIT_MODE":["contain","cover"],
    "DEVICE_MODE":["auto","cpu"],"ENCODER_MODE":["auto","cpu"],"VOICE_NAME":["am_michael","am_adam","af_heart","af_bella"]}
RANGES = {"LOGO_OPACITY":(0,100),"VIDEO_QUALITY":(16,32),"SOURCE_CAPTION_TOP":(60,95),"SOURCE_CAPTION_HEIGHT":(5,40),"SUBTITLE_PANEL_HEIGHT":(10,36),"SUBTITLE_PANEL_TOP":(45,90),"CARD_INTERVAL":(2,10),"VOICE_SPEED":(0.7,1.6),"SPEED_FACTOR":(0.75,1.5),"SENTENCE_PAUSE_SEC":(0,2),
    "PARAGRAPH_PAUSE_SEC":(0,3),"ZOOM_MIN":(1,1.5),"ZOOM_MAX":(1,1.5),
    "FREEZE_DURATION":(0,2),"FREEZE_MIN_CLIP_DUR":(1,10),"FREEZE_INTERVAL_SEC":(1,30),
    "MAX_VISUAL_BEAT_SEC":(1,12),"RENDER_WORKERS":(1,8),"LOGO_WIDTH":(40,400),"LOGO_MARGIN_X":(0,180),
    "LOGO_MARGIN_Y":(0,180),"SUBTITLE_WORDS_PER_CUE":(1,10),"SUBTITLE_FONT_SIZE":(10,40),"SUBTITLE_MARGIN_V":(0,100),
    "BGM_VOLUME":(0,0.5),"BGM_MOOD_BLOCK_SEC":(10,120),"BGM_CROSSFADE_SEC":(0.1,5),
    "INDEX_FPS":(0.25,2),"CLIP_BATCH_SIZE":(1,64),"TIMELINE_PENALTY":(0,1),"OUTPUT_FPS":(24,60),"FALLBACK_SCORE":(0,1)}
def parse_time(value):
    if value is None or str(value).strip().lower() in ("","full","none","all"): return None
    parts = str(value).strip().split(":")
    if len(parts)>3 or not all(re.fullmatch(r"\d+(?:\.\d+)?",x) for x in parts): raise ValueError("Time must be seconds, MM:SS or HH:MM:SS.")
    result=0
    for x in parts: result=result*60+float(x)
    if not math.isfinite(result): raise ValueError("Invalid time.")
    return result

def validated_settings(raw, require_files=False):
    if not isinstance(raw,dict): raise ValueError("Settings must be an object.")
    result=DEFAULTS.copy()
    for k,default in DEFAULTS.items():
        if k in FIXED: continue
        v=raw.get(k,default)
        if k in CHOICES:
            if v not in CHOICES[k]: raise ValueError(f"Invalid {k}")
        elif k in RANGES:
            if isinstance(v,bool): raise ValueError(f"Invalid {k}")
            v=float(v)
            low,high=RANGES[k]
            if not math.isfinite(v) or not low<=v<=high: raise ValueError(f"{k} must be between {low} and {high}")
            if isinstance(default,int):
                if v!=int(v): raise ValueError(f"{k} must be an integer")
                v=int(v)
        elif isinstance(default,bool):
            if not isinstance(v,bool): raise ValueError(f"{k} must be true/false")
        elif not isinstance(v,str): raise ValueError(f"Invalid {k}")
        result[k]=v
    profile=PROFILES[result["OUTPUT_PROFILE"]]
    result["FINAL_VIDEO"]=profile["file"]
    if profile["format"]:
        result["OUTPUT_FORMAT"]=profile["format"]
    if "PORTRAIT_WIDTH" in raw and (result["OUTPUT_PROFILE"]=="tiktok" or str(raw.get("PORTRAIT_LAYOUT","")).startswith(("fill_","speaker_"))):
        import portrait
        result=portrait.settings(result,raw["PORTRAIT_WIDTH"],raw.get("PORTRAIT_LAYOUT","cover"))
    result["CARD_TITLE"]=result["CARD_TITLE"].strip()[:90] or "Original commentary"
    if result["USE_BRAND_LOGO"]:result["LOGO_PATH"]=str(BRAND_LOGO)
    if result["SOURCE_CAPTION_TOP"]+result["SOURCE_CAPTION_HEIGHT"]>100:raise ValueError("Source caption strip must stay within the frame.")
    if not re.fullmatch(r"[\w.:/-]{1,120}",result["SUBTITLE_MODEL"]):raise ValueError("Enter a valid installed Ollama model name.")
    if result["MYANMAR_SRT_PATH"]:
        srt=Path(result["MYANMAR_SRT_PATH"].strip().strip(chr(34))).expanduser().resolve()
        result["MYANMAR_SRT_PATH"]=str(srt)
        if require_files and result["SUBTITLE_MODE"]=="my_srt" and not srt.is_file():raise ValueError("Myanmar SRT file not found.")
    elif require_files and result["SUBTITLE_MODE"]=="my_srt":raise ValueError("Choose a Myanmar SRT file.")
    if not result["BURN_SUBTITLES"]:
        result["COVER_SOURCE_CAPTIONS"]=False;result["SUBTITLE_PANEL"]=False

    if result["CONTENT_MODE"]=="original" and result["OUTPUT_FORMAT"]=="source":
        result["OUTPUT_FORMAT"]="9:16"
    start=parse_time(result["MOVIE_START_TIME"]) or 0
    end=parse_time(result["MOVIE_END_TIME"])
    if end is not None and end<=start: raise ValueError("End time must be after start.")
    if result["ZOOM_MAX"]<result["ZOOM_MIN"]: raise ValueError("Zoom maximum must be above minimum.")
    for k in ("MOVIE_PATH","LOGO_PATH","BANNER_PATH","BGM_DIR"):
        v=result[k].strip().strip('"')
        if v:
            p=Path(v).expanduser()
            if require_files and not (k=="MOVIE_PATH" and result["CONTENT_MODE"]=="original") and not (p.is_dir() if k=="BGM_DIR" else p.is_file()): raise ValueError(f"Cannot find {k}: {v}")
            result[k]=str(p.resolve())
        elif require_files and k=="MOVIE_PATH" and result["CONTENT_MODE"]!="original": raise ValueError("Choose a source video first.")
        else: result[k]=""
    return result

def write_json(path,data):
    p=Path(path); tmp=p.with_suffix(p.suffix+".tmp")
    tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8"); tmp.replace(p)

def valid_id(value):
    if not isinstance(value,str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}",value): raise ValueError("Invalid project ID.")
    return value

def ffprobe(path):
    if not shutil.which("ffprobe"): raise ValueError("FFprobe is not installed or not on PATH.")
    res=subprocess.run(["ffprobe","-v","error","-show_entries","stream=codec_type,codec_name,width,height,avg_frame_rate:stream_disposition=attached_pic:stream_tags=language:format=duration","-of","json",str(path)],capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=30)
    if res.returncode: raise ValueError("Cannot open source video: "+res.stderr[-500:])
    data=json.loads(res.stdout)
    streams=data.get("streams",[])
    v=next((s for s in streams if s.get("codec_type")=="video" and not s.get("disposition",{}).get("attached_pic")),None)
    if not v:raise ValueError("No playable video stream. Choose MP4, MKV, MOV or AVI.")
    seconds=float(data.get("format",{}).get("duration") or 0)
    if not math.isfinite(seconds) or seconds<=0:raise ValueError("Video duration is unavailable.")
    tracks=[{"codec":s.get("codec_name","?"),"language":s.get("tags",{}).get("language","und")} for s in streams if s.get("codec_type")=="audio"]
    return {"width":v["width"],"height":v["height"],"fps":v.get("avg_frame_rate"),"duration":seconds,"audio_tracks":tracks,"audio_count":len(tracks),"codec":v.get("codec_name","?")}

def plan_basis(cfg,script):
    keys=("CONTENT_MODE","CARD_INTERVAL","MOVIE_START_TIME","MOVIE_END_TIME","VOICE_NAME","VOICE_SPEED","SENTENCE_PAUSE_SEC","PARAGRAPH_PAUSE_SEC","MAX_VISUAL_BEAT_SEC","INDEX_FPS","CLIP_MODEL_NAME","CLIP_PRETRAINED","TIMELINE_PENALTY","FALLBACK_SCORE")
    vals={k:cfg.get(k,DEFAULTS[k]) for k in keys}
    if vals["CONTENT_MODE"]!="original":
        p=Path(cfg.get("MOVIE_PATH","")).resolve()
        try:
            st=p.stat();vals["source"]=[str(p),st.st_size,st.st_mtime_ns]
        except OSError:vals["source"]=[str(p),None,None]
    return hashlib.sha256(json.dumps([vals,script],ensure_ascii=False,sort_keys=True).encode()).hexdigest()
