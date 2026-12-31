"""Mask hardcoded subtitles inside the fitted picture, before adding Myanmar text."""
from pathlib import Path
from functools import lru_cache
import subtitles as s

def geometry(sw,sh,w,h,fill=False):
    if fill:
        # Keep the original caption baseline when the source is cropped vertically.
        scaled=max(h,sh*w/sw)
        cy=round(h/2+.338*scaled)
        half=round(min(w,h)*.079)
        cy=min(cy,h-half-round(.04*h))
        return (cy-half)//2*2,half*2
    ratio=min(w/sw,h/sh)
    ih=int(sh*ratio)//2*2
    top=((h-ih)//2)//2*2
    cy=top+round(ih*.838)
    half=min(round(ih*.152),round(w*.072))
    return (cy-half)//2*2,half*2

def fit(sw,sh,w,h,fill=False,focus=None):
    y,band=geometry(sw,sh,w,h,fill)
    if fill:
        # Crop before scaling to avoid upscaling pixels that will be discarded.
        cw=max(2,int(min(sw,sh*w/h))//2*2)
        ch=max(2,int(min(sh,sw*h/w))//2*2)
        crop=f"crop={cw}:{ch}" if focus is None else f"crop@focus={cw}:{ch}:{focus}:0"
        resize=f"{crop},scale={w}:{h},setsar=1"
        # If the crop clips the source text, blur the residual bottom edge as well.
        band=min(h-y,max(band,round(h/2+.39*sh*w/sw)//2*2-y))
    else:
        resize=(f"scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
                f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1")
    # Work on the strip alone. The black letterbox remains untouched.
    return (f"{resize},split=2[sharp][strip];"
            f"[strip]crop={w}:{band}:0:{y},scale={w//12//2*2}:{max(4,band//16*2)},"
            f"gblur=sigma=2.6,eq=brightness=-0.16:contrast=0.62,scale={w}:{band}[soft];"
            f"[sharp][soft]overlay=0:{y}:format=yuv420")

def lines(text,limit):
    text=" ".join(text.split())
    font=s.ImageFont.truetype(str(s.FONT_FILE),100)
    units=sum(font.getmetrics())
    @lru_cache(None)
    def width(t):return font.getlength(t)/units
    if width(text)<=limit:return [text],width(text)
    def options(cuts):
        return [(max(width(a),width(b)),[a,b]) for k in cuts
                if (a:=text[:k].strip()) and (b:=text[k:].strip())]
    opts=options(i for i,x in enumerate(text) if x==" " or (i and text[i-1]=="၊"))
    if not opts or min(opts)[0]>limit*1.28:
        c=s.clusters(text)
        opts+=options(len("".join(c[:i])) for i in range(1,len(c)) if "်" not in c[i] and "္" not in c[i])
    length,pair=min(opts or [(width(text),[text])])
    return pair,length

def layer(filters,curr,cues,sw,sh,w,h,cache,cfg):
    y,band=geometry(sw,sh,w,h,cfg.get("FIT_MODE")=="cover")
    path=Path(cache)/"series_caption.ass"
    s.ass_file(path,[],dict(cfg,SUBTITLE_FONT_SIZE=29),w,h,(y,band))
    fonts=s.copy_fonts(cache)
    # Keep the existing blur strip. Allow larger Myanmar glyphs on portrait video.
    portrait=h>w
    base=round(min(w*.100,band*.64)) if portrait else round(min(w*.076,band*.52))
    minimum=round(min(w*.076,band*.52))*.55
    rows=[]
    for cue in cues:
        pair,length=lines(cue["text"],w*.84/base)
        size=min(base,int(w*.84/max(.01,length)))
        if size<minimum:raise ValueError(f"Split long subtitle near {cue['start']/1000:.1f}s.")
        for k,part in enumerate(pair):
            cy=y+band//2+round((k-(len(pair)-1)/2)*size*(.79 if portrait else .86))
            override=rf"{{\an5\pos({w//2},{cy})\fs{size}\bord{max(1,round(w*(.004 if portrait else .003)))}}}"
            rows.append(f"Dialogue: 0,{s.ass_time(cue['start'])},{s.ass_time(cue['end'])},Caption,,0,0,0,,{override}{s.esc_ass(part)}\n")
    with path.open("a",encoding="utf8") as f:f.writelines(rows)
    filters.append(f"{curr}ass=filename='{path.as_posix()}':fontsdir='{fonts}':shaping=complex[v_out]")
    return "[v_out]"

