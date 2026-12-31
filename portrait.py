"""TikTok series framing. Export copies are independent from the approved project."""
from pathlib import Path
import json
from common import write_json

FULL={"speaker_9x16":(9,16),"fill_9x16":(9,16),"fill_16x9":(16,9),"fill_1x1":(1,1),"fill_4x5":(4,5)}

def dimensions(width,layout):
    check(width,layout)
    x,y=FULL.get(layout,(9,16))
    return width,width*y//x

def check(width,layout):
    if isinstance(layout,str) and layout in FULL:
        if type(width)!=int or width not in ((960,1280,1920) if layout=="fill_16x9" else (544,720,1080) if layout=='fill_4x5' else (540,720,1080)):
            raise ValueError("Select a supported size for this ratio.")
        return width,layout
    if type(width)!=int or width not in (540,720,1080) or layout not in ("cover","blur","contain","caption"):
        raise ValueError("Choose a valid TikTok size and framing.")
    return width,layout

def settings(cfg,width,layout):
    check(width,layout)
    if layout in FULL:
        x,y=FULL[layout]
        profile={"speaker_9x16":"tiktok","fill_9x16":"tiktok","fill_16x9":"youtube_long"}.get(layout,"custom")
        if layout in ("fill_9x16","speaker_9x16") and cfg.get("OUTPUT_PROFILE")=="youtube_shorts":profile="youtube_shorts"
        return dict(cfg,OUTPUT_PROFILE=profile,OUTPUT_FORMAT=f"{x}:{y}",PORTRAIT_WIDTH=width,
                    PORTRAIT_LAYOUT=layout,FIT_MODE="cover",OUTPUT_FPS=30,SUBTITLE_PANEL=False)
    return dict(cfg,OUTPUT_PROFILE="tiktok",OUTPUT_FORMAT="9:16",PORTRAIT_WIDTH=width,PORTRAIT_LAYOUT=layout,
        FIT_MODE="cover" if layout=="cover" else "contain",OUTPUT_FPS=30,
        SUBTITLE_PANEL=False,SUBTITLE_PANEL_POSITION="manual",SUBTITLE_PANEL_TOP=61 if layout=="cover" else 64,
        SUBTITLE_PANEL_HEIGHT=24,SUBTITLE_FONT_SIZE=27)

def fit(layout,w,h):
    if layout=="blur":
        # Low-resolution background prevents the blur pass dominating CPU usage.
        return (f"split=2[back][front];[back]scale=144:256:force_original_aspect_ratio=increase,"
                f"crop=144:256,setsar=1,gblur=sigma=10,eq=brightness=-0.16:saturation=0.85,scale={w}:{h}[backfit];"
                f"[front]scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1[fgfit];"
                "[backfit][fgfit]overlay=(W-w)/2:(H-h)/2,setsar=1")
    if layout=="cover":return f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1"
    return f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1"

def location(root,p,width,layout):
    import series
    check(width,layout)
    return series.part_dir(root,p)/"TikTok"/f"Draft_Part_{p['number']:02d}_{width}x{dimensions(width,layout)[1]}_{layout}.mp4"

def ready(root,p,width,layout):
    import series
    f=location(root,p,width,layout)
    try:
        meta=json.loads(f.with_suffix(".json").read_text("utf8"))
        return (meta["audio"]==p["audio_hash"] and meta["file"]==series.fingerprint(f)
            and series.voice_valid(root,p) and bool(series.current_script(root,p) or p.get("auto_no_speech")))
    except (KeyError,OSError,ValueError):return False

if __name__=="__main__":
    import sys,series
    from stream_parts import awake
    root,n,width,layout=sys.argv[1:]
    with awake():
        series.run_render(root,int(n),draft=True,portrait_copy=check(int(width),layout))

