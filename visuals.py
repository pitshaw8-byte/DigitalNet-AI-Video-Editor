"""Original, local motion-card artwork (Pillow + FFmpeg, not a generative image model).
All graphics are procedural, with user-authored narration and no external artwork.
"""
from pathlib import Path
import os, math, re
from PIL import Image, ImageDraw, ImageFont

PALETTES={
    "midnight":("#111a2c","#283e63","#79e8c6","#f3f7fd","#b6cbe2"),
    "teal":("#0c2c2a","#185152","#92f0c8","#effef9","#a6d8d0"),
    "paper":("#eee6d5","#cfbea4","#344f55","#152c38","#38515b")
}
def font(size,bold=False):
    candidates=[Path(os.environ.get("WINDIR","C:/Windows"))/"Fonts"/("segoeuib.ttf" if bold else "segoeui.ttf"),
        Path("/usr/share/fonts/truetype/dejavu")/("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf")]
    for p in candidates:
        if p.is_file():return ImageFont.truetype(str(p),size)
    try:return ImageFont.truetype("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf",size)
    except OSError:return ImageFont.load_default(size=size)

def wrap(draw,text,f,max_width):
    words=text.split();lines=[];line=""
    for word in words:
        candidate=(line+" "+word).strip()
        if draw.textlength(candidate,font=f)<=max_width:line=candidate
        else:
            if line:lines.append(line)
            line=""
            # Break very long tokens safely.
            for ch in word:
                if line and draw.textlength(line+ch,font=f)>max_width:lines.append(line);line=ch
                else:line+=ch
    if line:lines.append(line)
    return lines

def render_card(path,text,title="Movie review",style="midnight",width=1080,height=1920,index=0,total=1):
    if width<2 or height<2: raise ValueError("Invalid card dimensions.")
    palette=PALETTES.get(style,PALETTES["midnight"])
    from PIL import ImageColor
    a,b=[ImageColor.getrgb(c) for c in palette[:2]]
    img=Image.new("RGB",(width,height));draw=ImageDraw.Draw(img)
    for y in range(height):
        q=y/max(1,height-1)
        rgb=tuple(round(a[i]*(1-q)+b[i]*q) for i in range(3))
        draw.line((0,y,width,y),fill=rgb)
    pad=max(20,round(min(width,height)*.085));accent,ink,muted=palette[2:]
    # Native art: concentric geometry and a clean off-center editorial layout.
    r=int(min(width,height)*.68)
    for k in range(4):
        delta=k*max(10,int(r*.11))
        draw.ellipse((width-r+delta,-r//2+delta,width+r-delta,r-delta),outline=accent,width=max(1,min(width,height)//350))
    # Opaque editorial panel for legibility.
    y0=int(height*.13); y1=int(height*.70)
    draw.rounded_rectangle((pad,y0,width-pad,y1),radius=max(10,pad//3),fill=palette[0])
    inner=pad*2; available=max(1,width-4*pad)
    title_font=font(max(14,int(min(width,height)*.035)),True)
    title=re.sub(r"\s+"," ",title).strip() or "Review"
    title_lines=wrap(draw,title,title_font,available)[:2]
    line_h=int(min(width,height)*.048)
    ty=y0+pad
    for line in title_lines:draw.text((inner,ty),line,font=title_font,fill=accent);ty+=line_h
    draw.line((inner,ty+pad//4,inner+min(available,pad*2),ty+pad//4),fill=accent,width=max(3,pad//12))
    clean=re.sub(r"\s+"," ",text).strip() or "Original commentary"
    # Design target: concise excerpt, with full narration remaining in audio/subtitles.
    words=clean.split()
    if len(words)>30:clean=" ".join(words[:30])+"…"
    top=ty+pad; bottom=y1-pad
    size=max(18,int(min(width,height)*.069));min_size=max(12,int(min(width,height)*.026))
    while True:
        f=font(size,True);lines=wrap(draw,clean,f,available)
        lh=round(size*1.30)
        if len(lines)*lh<=bottom-top or size<=min_size:break
        size=max(min_size,size-2)
    cap=max(1,(bottom-top)//lh)
    if len(lines)>cap:
        lines=lines[:cap]; lines[-1]=lines[-1].rstrip("…")+"…"
        while len(lines[-1])>1 and draw.textlength(lines[-1],font=f)>available:lines[-1]=lines[-1][:-2]+"…"
    y=top+max(0,(bottom-top-len(lines)*lh)//2)
    for line in lines:draw.text((inner,y),line,font=f,fill=ink);y+=lh
    # Progress line corresponds to actual narration scene ordering.
    bar_y=int(height*.73); bar_w=width-2*pad
    draw.rounded_rectangle((pad,bar_y,width-pad,bar_y+max(5,pad//9)),radius=max(2,pad//14),fill=palette[1])
    end=pad+max(1,int(bar_w*min(1,(index+1)/max(1,total))))
    draw.rounded_rectangle((pad,bar_y,end,bar_y+max(5,pad//9)),radius=max(2,pad//14),fill=accent)
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(".tmp.png");img.save(tmp,format="PNG");tmp.replace(path)
    return path
