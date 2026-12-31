"""Local Myanmar Unicode subtitles, verified SRT, and readable ASS replacement panels."""
from pathlib import Path
import json, hashlib, math, os, re, shutil, unicodedata
from urllib.request import Request, urlopen
from PIL import ImageFont
from common import ASSET_ROOT, DEFAULTS, write_json

FONT_DIR=ASSET_ROOT/"fonts"
FONT_FILE=FONT_DIR/"NotoSansMyanmar-Bold.ttf"
SRT_RE=re.compile(r"^(\d{2,}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(\d{2,}):(\d{2}):(\d{2})[,.](\d{3})(?:\s+.*)?$")
MY_RE=re.compile(r"[\u1000-\u109f\uaa60-\uaa7f\ua9e0-\ua9ff]")
SAMPLE_MY="ဒီဇာတ်လမ်းမှာ ဘာတွေဖြစ်လာမလဲ။\nဆက်လက်ကြည့်ရှုလိုက်ပါ။"

def digest(data):return hashlib.sha256(json.dumps(data,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
def srt_digest(text):return hashlib.sha256(text.encode("utf-8")).hexdigest()
def basis(cfg,script):
    keys=("SUBTITLE_MODE","SUBTITLE_MODEL","VOICE_NAME","VOICE_SPEED","SENTENCE_PAUSE_SEC","PARAGRAPH_PAUSE_SEC","WORD_ALIGNMENT","SUBTITLE_WORDS_PER_CUE")
    data={k:cfg.get(k,DEFAULTS[k]) for k in keys}
    if data["SUBTITLE_MODE"]=="my_srt":
        p=Path(cfg.get("MYANMAR_SRT_PATH",""))
        try:data["import"]=[str(p.resolve()),hashlib.sha256(p.read_bytes()).hexdigest()]
        except OSError:data["import"]=[str(p),None]
    return digest([data,script])

def parse_ts(parts):
    h,m,s,ms=map(int,parts)
    if m>=60 or s>=60:raise ValueError("Invalid timestamp minute/second.")
    return ((h*60+m)*60+s)*1000+ms
def fmt_ts(ms):
    ms=max(0,int(round(ms)));h,ms=divmod(ms,3600000);m,ms=divmod(ms,60000);s,ms=divmod(ms,1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"
def plain(text):
    # Keep user text, strip markup that could interfere with ASS. No code execution or HTML.
    text=re.sub(r"</?(?:i|b|u|font)(?:\s[^<>]*)?>","",str(text),flags=re.I)
    return unicodedata.normalize("NFC",text).strip()
def parse_srt(text,require_myanmar=False,max_duration=None):
    if not isinstance(text,str) or len(text)>2_000_000:raise ValueError("Subtitle text is too large.")
    text=text.lstrip("\ufeff").replace("\r\n","\n").replace("\r","\n").strip()
    blocks=re.split(r"\n[ \t]*\n+",text) if text else []
    cues=[];prev_end=0
    for i,block in enumerate(blocks):
        rows=block.splitlines()
        if rows and rows[0].strip().isdigit():rows=rows[1:]
        if len(rows)<2:raise ValueError(f"SRT cue {i+1}: missing timestamp or text.")
        mat=SRT_RE.fullmatch(rows[0].strip())
        if not mat:raise ValueError(f"SRT cue {i+1}: invalid timestamp.")
        start=parse_ts(mat.groups()[:4]);end=parse_ts(mat.groups()[4:])
        caption=plain("\n".join(rows[1:]))
        if not caption or end<=start or start<prev_end:raise ValueError(f"SRT cue {i+1}: empty, overlapping, or invalid time.")
        if len(caption)>1500:raise ValueError(f"SRT cue {i+1}: split very long captions into shorter cues.")
        if max_duration is not None and end>round(max_duration*1000)+50:raise ValueError(f"SRT cue {i+1}: end is beyond narration duration.")
        if max_duration is not None:end=min(end,round(max_duration*1000))
        if end<=start:raise ValueError(f"SRT cue {i+1}: outside narration duration.")
        cues.append({"start":start,"end":end,"text":caption});prev_end=end
    if not cues:raise ValueError("No valid subtitle cues found.")
    if require_myanmar and not any(MY_RE.search(c["text"]) for c in cues):raise ValueError("No Myanmar Unicode text found. Choose a Myanmar Unicode SRT.")
    return cues
def build_srt(cues):
    return "\n\n".join(f"{i+1}\n{fmt_ts(c['start'])} --> {fmt_ts(c['end'])}\n{c['text']}" for i,c in enumerate(cues))+"\n"
def atomic_text(path,text):
    p=Path(path);p.parent.mkdir(parents=True,exist_ok=True)
    temp=p.with_suffix(p.suffix+".tmp");temp.write_text(text,encoding="utf-8");temp.replace(p)

def clusters(text):
    """Conservative Unicode combining/virama grouping. Never cut a combining mark."""
    out=[]
    for ch in text:
        cat=unicodedata.category(ch)
        if out and (cat.startswith("M") or ch in ("\u200c","\u200d") or out[-1].endswith(("\u1039","\u200d","\u200c"))):
            out[-1]+=ch
        else:out.append(ch)
    return out
def split_caption(text,limit=32):
    # Prefer whitespace/burmese punctuation; fallback to complete Myanmar syllable clusters.
    units=clusters(re.sub(r"\s+"," ",plain(text)).strip())
    if not units:return []
    result=[]
    while units:
        if len(units)<=limit:result.append("".join(units).strip());break
        cut=limit
        for i in range(limit-1,max(10,limit//2)-1,-1):
            if units[i].isspace() or units[i] in ("၊","။",",",".",";"):cut=i+1;break
        result.append("".join(units[:cut]).strip());units=units[cut:]
    return [x for x in result if x]

def translate_batch(texts,model):
    prompt=("Translate the following original English review narration into natural, concise Myanmar (Burmese) Unicode subtitles. "
            "Use fluent Burmese script, no Zawgyi, no English commentary, no invented facts, no timestamps. Preserve meaning, names and numbers. "
            "Return ONLY a JSON object with a translations array of exactly "+str(len(texts))+" strings in the exact input order.\n"
            +json.dumps(texts,ensure_ascii=False))
    payload=json.dumps({"model":model,"prompt":prompt,"format":"json","stream":False,"options":{"temperature":0.15}}).encode()
    try:
        with urlopen(Request("http://127.0.0.1:11434/api/generate",data=payload,headers={"Content-Type":"application/json"}),timeout=300) as r:
            result=json.load(r)
        obj=json.loads(result["response"]);translations=obj["translations"]
    except Exception as exc:
        raise RuntimeError("Myanmar translation failed. Start local Ollama and install the selected model, or choose Import Myanmar SRT. "+str(exc)) from exc
    if not isinstance(translations,list) or len(translations)!=len(texts) or any(not isinstance(t,str) or not t.strip() for t in translations):
        raise RuntimeError("Ollama returned an invalid subtitle translation. Try another model or import a Myanmar SRT.")
    translations=[plain(t).replace("\n"," ") for t in translations]
    if not any(MY_RE.search(t) for t in translations):raise RuntimeError("Ollama did not return Myanmar Unicode subtitles. Choose a Burmese-capable model or import SRT.")
    for src,tr in zip(texts,translations):
        if re.search(r"[A-Za-z]{3,}",src) and not MY_RE.search(tr):
            raise RuntimeError("A translation cue contains no Myanmar script. Review model support or import a Myanmar SRT.")
    return translations

def translate_segments(segments,model,cache_path,allow_resume=True,on_progress=None):
    key=digest([model,[s["text"] for s in segments],"my-local-v1"])
    stored={}
    p=Path(cache_path)
    if allow_resume and p.exists():
        try:
            o=json.loads(p.read_text(encoding="utf-8"))
            if o["key"]==key:stored=o["items"]
        except Exception:pass
    total=len(segments)
    for start in range(0,total,6):
        indexes=[i for i in range(start,min(start+6,total)) if str(i) not in stored]
        if indexes:
            translations=translate_batch([segments[i]["text"] for i in indexes],model)
            stored.update({str(i):text for i,text in zip(indexes,translations)})
            write_json(p,{"key":key,"items":stored})
        if on_progress:on_progress(min(start+6,total),total)
    out=[]
    for i,seg in enumerate(segments):
        chunks=split_caption(stored[str(i)])
        start=round(seg["start"]*1000);end=round(seg.get("speech_end",seg["end"])*1000)
        if end<=start or not chunks:continue
        # Cue lengths proportional to translated syllables, preserving original sentence boundaries.
        if end-start<len(chunks)*300:chunks=[" ".join(chunks)]
        weights=[max(1,len(clusters(x))) for x in chunks];cumulative=0;last=start
        for j,(chunk,weight) in enumerate(zip(chunks,weights)):
            cumulative+=weight;stop=end if j==len(chunks)-1 else start+round((end-start)*cumulative/sum(weights))
            if stop>last:out.append({"start":last,"end":stop,"text":chunk})
            last=stop
    return out

def metadata(path,cfg,script,total,text,source):
    data={"basis":basis(cfg,script),"sha256":srt_digest(text),"duration":float(total),"mode":cfg["SUBTITLE_MODE"],"source":source}
    write_json(path,data);return data

def existing(project,cfg,script):
    p=Path(project);f=p/"subtitles.srt";m=p/"subtitle_meta.json"
    try:
        t=f.read_text(encoding="utf-8");meta=json.loads(m.read_text(encoding="utf-8"))
        if meta["basis"]!=basis(cfg,script) or meta["sha256"]!=srt_digest(t):return None
        parse_srt(t,require_myanmar=cfg["SUBTITLE_MODE"]!="en",max_duration=meta["duration"])
        return {"text":t,"meta":meta}
    except Exception:return None

def prepare(cfg,script,segments,total,english_srt,temp_dir,use_reviewed=False,force=False,on_progress=None):
    dest=Path("subtitles.srt");mode=cfg["SUBTITLE_MODE"]
    if mode=="en":
        t=Path(english_srt).read_text(encoding="utf-8")
        cues=parse_srt(t,max_duration=total)
        t=build_srt(cues);atomic_text(dest,t);metadata("subtitle_meta.json",cfg,script,total,t,"English narration");return cues
    if use_reviewed:
        saved=existing(Path.cwd(),cfg,script)
        if not saved:raise RuntimeError("Myanmar subtitles are missing or stale. Analyze scenes again, then review subtitles in the dashboard.")
        if abs(saved["meta"]["duration"]-total)>.05:raise RuntimeError("Narration timing changed. Analyze and review Myanmar captions again.")
        return parse_srt(saved["text"],True,total)
    # Preserve an edited translation if the narration, model, and timing have not changed.
    saved=existing(Path.cwd(),cfg,script) if not force else None
    if saved and abs(saved["meta"]["duration"]-total)<=.05:return parse_srt(saved["text"],True,total)
    if mode=="my_srt":
        raw=Path(cfg["MYANMAR_SRT_PATH"]).read_text(encoding="utf-8-sig")
        cues=parse_srt(raw,True,total);source="Imported Myanmar SRT"
    else:
        cues=translate_segments(segments,cfg["SUBTITLE_MODEL"],Path(temp_dir)/"my_translation_cache.json",not force,on_progress);source="Local Ollama translation"
    t=build_srt(cues);cues=parse_srt(t,True,total)
    atomic_text(dest,t);metadata("subtitle_meta.json",cfg,script,total,t,source)
    return cues

def edit(project,cfg,script,text):
    old=existing(project,cfg,script)
    if old is None:raise ValueError("Analyze scenes first to create current subtitles.")
    total=old["meta"]["duration"]
    cues=parse_srt(text,cfg["SUBTITLE_MODE"]!="en",total)
    normalized=build_srt(cues)
    atomic_text(Path(project)/"subtitles.srt",normalized)
    meta=metadata(Path(project)/"subtitle_meta.json",cfg,script,total,normalized,"User-reviewed subtitle edit")
    return {"text":normalized,"meta":meta}

def panel_layout(cfg,source_w,source_h,w,h):
    panel_h=max(2,round(h*cfg["SUBTITLE_PANEL_HEIGHT"]/100))
    mode=cfg["SUBTITLE_PANEL_POSITION"];math_top=round(h*cfg["SUBTITLE_PANEL_TOP"]/100)
    if mode=="manual":y=math_top
    elif mode=="auto" and cfg["COVER_SOURCE_CAPTIONS"] and cfg["CONTENT_MODE"]=="source" and source_w>0 and source_h>0:
        ratio=(max if cfg["FIT_MODE"]=="cover" else min)(w/source_w,h/source_h)
        sh=source_h*ratio;offset=(h-sh)/2
        lo=offset+sh*cfg["SOURCE_CAPTION_TOP"]/100;hi=offset+sh*(cfg["SOURCE_CAPTION_TOP"]+cfg["SOURCE_CAPTION_HEIGHT"])/100
        # Raw subtitle strip is covered in source clips before scaling; align final band to actual visible area.
        lo=max(0,min(h,lo));hi=max(lo,min(h,hi))
        if hi-lo>=2:panel_h=max(panel_h,math.ceil(hi-lo));y=round((lo+hi-panel_h)/2)
        else:y=h-panel_h-round(min(w,h)*cfg["SUBTITLE_MARGIN_V"]/384)
    else:y=h-panel_h-round(min(w,h)*cfg["SUBTITLE_MARGIN_V"]/384)
    panel_h=min(h,panel_h); y=max(0,min(h-panel_h,y))
    return (y//2*2,max(2,min(h-y,panel_h)//2*2))

def copy_fonts(temp_dir):
    dest=Path(temp_dir)/"subtitle_fonts";dest.mkdir(parents=True,exist_ok=True)
    for name in ("NotoSansMyanmar-Regular.ttf","NotoSansMyanmar-Bold.ttf"):
        if not (dest/name).exists():shutil.copy2(FONT_DIR/name,dest/name)
    return os.path.relpath(dest,Path.cwd()).replace(os.sep,"/")

def wrap_lines(text,font,width):
    # Explicit wrapping, including unspaced Myanmar Unicode.
    lines=[]
    for paragraph in plain(text).splitlines():
        line=""
        for unit in clusters(paragraph):
            cand=line+unit
            if line and font.getlength(cand)>width:
                # Prefer existing whitespace if it doesn't leave a very short line.
                cut=line.rfind(" ")
                if cut>len(line)//2:
                    lines.append(line[:cut].strip());line=line[cut+1:]+unit
                else:lines.append(line.strip());line=unit
            else:line=cand
        if line.strip():lines.append(line.strip())
    return lines or [""]
def ass_time(ms):
    cs=max(0,int(round(ms/10)));h,cs=divmod(cs,360000);m,cs=divmod(cs,6000);s,cs=divmod(cs,100)
    return f"{h}:{m:02}:{s:02}.{cs:02}"
def esc_ass(text):
    return text.replace("\\","＼").replace("{","｛").replace("}","｝")
def ass_file(path,cues,cfg,w,h,panel):
    y,ph=panel;base=max(14,round(cfg["SUBTITLE_FONT_SIZE"]*min(w,h)/384));minsize=max(11,round(base*.68))
    pad=max(6,round(w*.055));width=w-pad*2;height=ph-max(8,round(ph*.12))
    center_x=w//2;center_y=y+ph//2
    header=f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 2
ScaledBorderAndShadow: yes
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Caption,Noto Sans Myanmar,{base},&H00FFFFFF,&H000000FF,&H00151515,&H00000000,-1,0,0,0,100,100,0,0,1,{max(1,round(base*.055))},0,5,{pad},{pad},0,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    rows=[]
    for i,c in enumerate(cues):
        size=base
        while True:
            f=ImageFont.truetype(str(FONT_FILE),size)
            lines=wrap_lines(c["text"],f,width)
            asc,desc=f.getmetrics()
            line_height=max(size*1.3,min(asc+desc,size*1.72))
            if len(lines)*line_height<=height and len(lines)<=3:break
            if size<=minsize:
                raise ValueError(f"Subtitle cue {i+1} is too long for the caption panel. Split it into shorter SRT cues or enlarge the panel.")
            size-=1
        text=r"\N".join(esc_ass(t) for t in lines)
        override="{\\an5\\pos("+str(center_x)+","+str(center_y)+")\\fs"+str(size)+"}"
        start=ass_time(c["start"]);end=ass_time(max(c["end"],c["start"]+10))
        rows.append(f"Dialogue: 0,{start},{end},Caption,,0,0,0,,{override}{text}")
    atomic_text(path,header+"\n".join(rows)+"\n")
    return str(path)
