"""Optional community edge-tts client. Not a website API or officially supported service.
Only enabled after explicit consent and voice usage authorization. No key/token scraping.
"""
import asyncio, hashlib, json, math, re, subprocess, unicodedata, wave
from pathlib import Path
import series, subtitles
from common import write_json

VERSION=1
VOICES=("my-MM-ThihaNeural","my-MM-NilarNeural")

async def _stream(text,voice,rate,path):
    import edge_tts
    # Public package API; no private website endpoint or access-limit bypass.
    client=edge_tts.Communicate(text,voice,rate=f"{rate:+d}%")
    boundaries=[]
    with Path(path).open("wb") as out:
        async for chunk in client.stream():
            kind=chunk.get("type")
            if kind=="audio":out.write(chunk["data"])
            elif kind in ("WordBoundary","SentenceBoundary"):
                boundaries.append({"kind":kind,"offset":chunk["offset"],"duration":chunk["duration"],"text":chunk["text"]})
    return boundaries

def stream_mp3(text,voice,rate,path):
    # Each text chunk sent sequentially. If service denies/rate-limits/fails, stop and let user decide.
    return asyncio.run(asyncio.wait_for(_stream(text,voice,rate,path),timeout=300))

def file_hash(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as f:
        for buf in iter(lambda:f.read(1024*1024),b""):h.update(buf)
    return h.hexdigest()

def boundary_cues(records,duration,text):
    """Use service timings, measured audio length, never fabricated entire-script timestamps."""
    limit=round(duration*1000);raw=[]
    for r in records:
        start=float(r["offset"])/10000;end=(float(r["offset"])+float(r["duration"]))/10000
        if not math.isfinite(start) or not math.isfinite(end) or end<=start:raise ValueError("Invalid Edge speech timing.")
        if start<-.01 or end>limit+250:raise ValueError("Edge speech timing differs from audio length. Import a manually verified recording instead.")
        a=max(0,min(limit,round(start)));b=max(a,min(limit,round(end)))
        cap=" ".join(subtitles.plain(r["text"]).split())
        if b>a and cap:raw.append({"start":a,"end":b,"text":cap,"kind":r["kind"]})
    if not raw or not any(subtitles.MY_RE.search(r["text"]) for r in raw):
        raise ValueError("Edge did not provide usable Myanmar speech metadata. No subtitles were invented.")
    # Prefer sentence metadata. A single request should supply only one type.
    if any(x["kind"]=="SentenceBoundary" for x in raw):raw=[x for x in raw if x["kind"]=="SentenceBoundary"]
    raw.sort(key=lambda r:(r["start"],r["end"]))
    def letters(s):return "".join(c for c in unicodedata.normalize("NFC",s) if unicodedata.category(c)[0] in "LMN")
    expected=letters(text);observed=letters("".join(x["text"] for x in raw))
    if len(observed)<max(1,.65*len(expected)):
        raise ValueError("Edge speech metadata appears incomplete. Stop and review the narration; no missing cues were fabricated.")
    cues=[];proportional=0
    def emit(a,b,cap):
        if cues:a=max(a,cues[-1]["end"])
        if b<=a:
            if cues:cues[-1]["text"]+=" "+cap
            return
        cues.append({"start":a,"end":b,"text":cap})
    if all(x["kind"]=="WordBoundary" for x in raw):
        # Preserve readable text while grouping measured word boundaries.
        g=[]
        for row in raw:
            cand=" ".join(x["text"] for x in g+[row])
            if g and (len(subtitles.clusters(cand))>40 or row["end"]-g[0]["start"]>5000 or row["start"]-g[-1]["end"]>650):
                emit(g[0]["start"],g[-1]["end"]," ".join(x["text"] for x in g));g=[]
            g.append(row)
        if g:emit(g[0]["start"],g[-1]["end"]," ".join(x["text"] for x in g))
    else:
        for row in raw:
            a=row["start"];b=row["end"];chunks=subtitles.split_caption(row["text"],42)
            if b-a<len(chunks)*250:chunks=[row["text"]]
            if len(chunks)>1:proportional+=1
            weights=[max(1,len(subtitles.clusters(c))) for c in chunks];used=0;t=a
            for c,w in zip(chunks,weights):
                used+=w;stop=a+round((b-a)*used/sum(weights));emit(t,stop,c);t=stop
    return subtitles.parse_srt(subtitles.build_srt(cues),True,duration),proportional

def align_outer_silence(wav,cues):
    """Trim excess service padding only at the outer edges of a speech chunk."""
    import numpy as np
    with wave.open(str(wav),"rb") as f:
        if (f.getnchannels(),f.getsampwidth())!=(1,2):return cues
        rate=f.getframerate()
        first=last=None
        while True:
            pos=f.tell()
            buf=f.readframes(rate)
            if not buf:break
            samples=np.frombuffer(buf,dtype="<i2").astype(np.int32)
            active=np.flatnonzero(np.abs(samples)>260)  # -42 dBFS
            if active.size:
                if first is None:first=pos+int(active[0])
                last=pos+int(active[-1])
    if first is None or not cues:return cues
    start=max(cues[0]["start"],round(first*1000/rate)-20)
    end=min(cues[-1]["end"],round(last*1000/rate)+20)
    if end-start<250 or cues[0]["end"]-start<250 or end-cues[-1]["start"]<250:return cues
    result=[dict(c) for c in cues]
    result[0]["start"]=start
    result[-1]["end"]=end
    return result

def cached_chunk(cache,text,voice,rate):
    key=series.hash_json([text,voice,rate,VERSION]);wav=cache/(key+".wav");meta=cache/(key+".json")
    if wav.is_file() and meta.is_file():
        try:
            saved=json.loads(meta.read_text(encoding="utf-8"))
            if saved["sha256"]==file_hash(wav):
                duration=series.probe_audio(wav);cues,approx=boundary_cues(saved["boundaries"],duration,text)
                return wav,align_outer_silence(wav,cues),approx
        except Exception:pass
    tmp_mp3=cache/(key+".tmp.mp3");tmp_wav=cache/(key+".tmp.wav")
    try:
        records=stream_mp3(text,voice,rate,tmp_mp3)
        if not tmp_mp3.is_file() or tmp_mp3.stat().st_size<100:raise ValueError("No Edge MP3 received.")
        subprocess.run(["ffmpeg","-v","error","-y","-i",str(tmp_mp3),"-map","0:a:0","-vn","-ac","1","-ar","24000","-c:a","pcm_s16le",str(tmp_wav)],check=True)
        duration=series.probe_audio(tmp_wav);cues,approx=boundary_cues(records,duration,text)
        tmp_wav.replace(wav);write_json(meta,{"sha256":file_hash(wav),"boundaries":records})
        return wav,align_outer_silence(wav,cues),approx
    finally:tmp_mp3.unlink(missing_ok=True);tmp_wav.unlink(missing_ok=True)

# Light speech EQ, restrained peaks and no time stretching. Boundary times stay sample-aligned.
SPEECH_FILTER=("highpass=f=75,equalizer=f=235:t=q:w=1.0:g=-1.8,"
               "equalizer=f=3200:t=q:w=0.9:g=1.7,"
               "acompressor=threshold=0.16:ratio=1.8:attack=12:release=130:makeup=1.28,"
               "alimiter=limit=0.89:level=0:latency=1")
def polish_voice(path):
    temp=path.with_suffix(".eq.wav")
    try:
        subprocess.run(["ffmpeg","-v","error","-y","-i",str(path),"-af",SPEECH_FILTER,
                        "-ar","24000","-ac","1","-c:a","pcm_s16le",str(temp)],check=True)
        with wave.open(str(path)) as src,wave.open(str(temp)) as dst:
            if src.getnframes()!=dst.getnframes():raise ValueError("Voice processing changed caption timing.")
        temp.replace(path)
    finally:temp.unlink(missing_ok=True)

def synthesize(root,number,job):
    root=Path(root);m=series.load(root);series.check_source(m);p=series.part_at(m,number)
    # Guard independently of auto worker; no cloud calls without consent.
    if job.get("voice_mode")!="edge" or job.get("edge_consent") is not True or job.get("edge_rights") is not True or m.get("auto_job_signature")!=job.get("signature"):
        raise ValueError("Edge voice requires explicit consent and confirmed usage rights.")
    voice=job["voice"];rate=job["rate"]
    if voice not in VOICES or not -25<=rate<=25:raise ValueError("Invalid Myanmar voice/rate.")
    text=series.current_script(root,p);d=series.part_dir(root,p)
    # Respect completed, edited or manually supplied voice, including the Edge fallback.
    if series.voice_valid(root,p):return
    if not text.strip() and p.get("auto_no_speech"):
        import manual_voice
        manual_voice.prepare_voice(root,job,number);return
    import manual_voice
    if manual_voice.assigned(root,p):
        # User chose a manual replacement. No cloud fallback unless they explicitly change workflow.
        raise ValueError(f"Part {number:02d} has an assigned manual MP3. Use Resume assigned MP3 drafts.")
    cache=d/"edge_cache";cache.mkdir(exist_ok=True)
    chunks=series.partition_text(text,1200);cues=[];frames=0;approx=0
    staged=d/"edge_narration.tmp.wav";mp3=d/"edge_narration.tmp.mp3"
    try:
        with wave.open(str(staged),"wb") as out:
            out.setparams((1,2,24000,0,"NONE","not compressed"))
            for i,chunk in enumerate(chunks):
                series.event("voice",100*i/len(chunks),f"Part {number:02d}: Edge TTS chunk {i+1}/{len(chunks)}")
                wfile,cc,estimated=cached_chunk(cache,chunk,voice,rate);approx+=estimated
                with wave.open(str(wfile),"rb") as w:
                    if (w.getnchannels(),w.getsampwidth(),w.getframerate())!=(1,2,24000):raise ValueError("Unexpected Edge audio format.")
                    n=w.getnframes();out.writeframes(w.readframes(n))
                base=round(frames/24)
                for c in cc:
                    a=base+c["start"];b=min(base+c["end"],round((frames+n)/24))
                    if cues:a=max(a,cues[-1]["end"])
                    if b>a:cues.append({"start":a,"end":b,"text":c["text"]})
                frames+=n
                # Small natural pause between independently synthesized chunks.
                if i<len(chunks)-1:out.writeframes(b"\0\0"*2400);frames+=2400
        if m.get("clean_parts"):polish_voice(staged)
        duration=series.probe_audio(staged)
        result=subtitles.build_srt(subtitles.parse_srt(subtitles.build_srt(cues),True,duration))
        subprocess.run(["ffmpeg","-v","error","-y","-i",str(staged),"-c:a","libmp3lame","-b:a","96k",str(mp3)],check=True)
        staged.replace(d/"narration.wav");mp3.replace(d/"narration.mp3");series.atomic_text(d/"subtitles.srt",result)
        series.bind_voice(root,m,p,"Edge online "+voice+f" {rate:+d}%")
        p.update(approved_hash="",caption_warning=f"Edge timing checked against audio at each chunk boundary; {approx} long sentence(s) split with approximate internal timing. Review speech, subtitles and permission.",edge_voice=True)
        series.save(root,m);series.event("voice",100,"Edge voice and timed captions ready.")
    finally:staged.unlink(missing_ok=True);mp3.unlink(missing_ok=True)


def check_service(body):
    """Only query the catalogue on explicit request. Never send a project script."""
    if body.get("consent") is not True or body.get("rights") is not True:
        raise ValueError("Confirm online consent and applicable voice rights first.")
    voice=body.get("voice")
    if voice not in VOICES:raise ValueError("Select a supported Myanmar voice.")
    try:
        import edge_tts
        async def fetch():
            return await asyncio.wait_for(edge_tts.list_voices(),timeout=15)
        voices=asyncio.run(fetch())
    except ImportError as exc:
        raise ValueError("Run Install_Edge_Voice.bat first.") from exc
    except Exception as exc:
        raise ValueError("Voice list unavailable. Check the network or use manual MP3.") from exc
    if not any(v.get("ShortName")==voice for v in voices):
        raise ValueError("This voice is unavailable. Use manual MP3.")
    return {"available":True,"voice":voice}
