"""Manual Myanmar narration: local audio import, real speech timing, resumable draft rendering.
Only user-supplied narration is used. No cloud TTS, automatic approval, or source soundtrack.
"""
import argparse, difflib, hashlib, json, math, re, shutil, subprocess, unicodedata, zipfile
from pathlib import Path
import series, subtitles, auto_series
from common import write_json

VERSION=1

def job_for(root):
    job=auto_series.validate_job(root)
    if auto_series.voice_mode(job) not in ("manual","edge"):raise ValueError("This project does not support the manual MP3 workflow.")
    m=series.load(root);series.check_source(m)
    if m.get("auto_job_signature")!=job["signature"]:raise ValueError("Finish generating scripts before importing audio.")
    return job,m

def sha_file(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as f:
        for buf in iter(lambda:f.read(1024*1024),b""):h.update(buf)
    return h.hexdigest()

def input_path(root,p):
    return series.part_dir(root,p)/"manual_voice_input.audio"

def meta_path(root,p):
    return series.part_dir(root,p)/"manual_voice_input.json"

def assigned(root,p):
    try:
        meta=json.loads(meta_path(root,p).read_text(encoding="utf-8"))
        return meta["script_hash"]==p["script_hash"] and input_path(root,p).is_file() and meta["fingerprint"]==series.fingerprint(input_path(root,p))
    except (OSError,ValueError,KeyError):return False

def validate_audio(path):
    path=Path(str(path).strip().strip('"')).resolve()
    if path.suffix.lower() not in (".mp3",".wav") or not path.is_file():raise ValueError("Choose a local MP3 or WAV narration file.")
    series.probe_audio(path)
    return path

def folder_files(folder,m):
    directory=Path(str(folder).strip().strip('"')).resolve()
    if not directory.is_dir():raise ValueError("Choose the folder containing Part_01.mp3, Part_02.mp3, etc.")
    mapping={}
    for f in directory.iterdir():
        match=re.fullmatch(r"Part_(\d{2,3})\.(mp3|wav)",f.name,re.I)
        if not match or not f.is_file():continue
        num=int(match.group(1))
        if not 1<=num<=len(m["parts"]):raise ValueError(f"{f.name}: no such part in this project.")
        if num in mapping:raise ValueError(f"Duplicate audio for Part {num:02d}; keep only one MP3 or WAV.")
        mapping[num]=f
    if not mapping:raise ValueError("No matching Part_01.mp3 / Part_02.mp3 files found.")
    return mapping

def assign(root,files,authorized):
    """Validate all requested files before invalidating any existing part. Store local copies."""
    if authorized is not True:raise ValueError("Confirm your right to use the imported spoken narration.")
    job,m=job_for(root)
    pairs=[]
    for num,path in files.items():
        p=series.part_at(m,int(num));script=series.current_script(root,p)
        if not script.strip():raise ValueError(f"Part {num:02d} has no verified script. Write and save narration first, or explicitly leave it silent.")
        src=validate_audio(path);pairs.append((p,src,sha_file(src)))
    for p,src,digest in pairs:
        dest=input_path(root,p);meta_file=meta_path(root,p)
        if assigned(root,p):
            old=json.loads(meta_file.read_text(encoding="utf-8"))
            if old["sha256"]==digest:continue
        temp=dest.with_suffix(".tmp")
        try:
            shutil.copyfile(src,temp)
            if sha_file(temp)!=digest:raise ValueError("Audio changed during copy. Retry.")
            temp.replace(dest)
        finally:temp.unlink(missing_ok=True)
        meta={"name":src.name,"sha256":digest,"fingerprint":series.fingerprint(dest),"script_hash":p["script_hash"],"authorized":True}
        write_json(meta_file,meta)
        p.update(state="voice_assigned",edge_voice=False,manual_voice_name=src.name,manual_voice_sha256=digest,manual_voice_binding="",audio_hash="",approved_hash="",media_review="",output="",draft_output="",draft_render_key="",draft_fingerprint=None,caption_warning="",error="")
        series.save(root,m)
    return [p["number"] for p,_,_ in pairs]

def import_folder(root,folder,authorized):
    _,m=job_for(root)
    return assign(root,folder_files(folder,m),authorized)

def normalize(text):
    return " ".join(series.clean_line(str(text)).split())

def actual_segments(model,wav,duration):
    """Keep ASR speech timing in milliseconds; don't read or redistribute the generated script."""
    stream,info=model.transcribe(str(wav),language="my",task="transcribe",beam_size=5,vad_filter=True,condition_on_previous_text=False,word_timestamps=True,temperature=0.0)
    out=[];limit=round(duration*1000)
    for seg in stream:
        text=normalize(seg.text)
        if not text or not any(c.isalpha() or c.isdecimal() for c in text):continue
        if re.fullmatch(r"[\[(]\s*(?:music|silence|singing|applause|laughter|background noise)\s*[\])]",text,re.I):continue
        a=float(seg.start);b=float(seg.end)
        if not math.isfinite(a) or not math.isfinite(b):raise ValueError("Whisper produced invalid timing.")
        start=max(0,min(limit,round(a*1000)));end=max(start,min(limit,round(b*1000)))
        if end<=start:continue
        words=[]
        for w in getattr(seg,"words",None) or []:
            try:
                x,y=float(w.start),float(w.end)
                if not math.isfinite(x) or not math.isfinite(y):continue
                x=max(start,min(end,round(x*1000)));y=max(x,min(end,round(y*1000)))
                if y>x and str(w.word).strip():words.append({"start":x,"end":y,"text":str(w.word)})
            except (TypeError,ValueError,AttributeError):continue
        out.append({"start":start,"end":end,"text":text,"words":words})
    return out

def make_cues(segments,duration):
    """Word timestamps when complete, otherwise measured segment boundaries with proportional splits."""
    limit=round(duration*1000);cues=[];fallback=0
    def push(start,end,text):
        if cues:start=max(start,cues[-1]["end"])
        if end<=start:
            if cues:cues[-1]["text"]+=" "+text
            return
        cues.append({"start":start,"end":end,"text":text})
    for seg in sorted(segments,key=lambda s:(s["start"],s["end"])):
        s=max(0,min(limit,int(seg["start"])));e=max(s,min(limit,int(seg["end"])));text=normalize(seg["text"])
        if e<=s or not text:continue
        words=seg.get("words",[])
        same=lambda t:re.sub(r"\s+","",normalize(t))
        if words and same("".join(w["text"] for w in words))==same(text) and all(s<=w["start"]<w["end"]<=e for w in words) and all(a["end"]<=b["start"] for a,b in zip(words,words[1:])) and all(len(subtitles.clusters(w["text"].strip()))<=42 for w in words):
            group=[]
            for w in words:
                candidate="".join(z["text"] for z in group+[w]).strip()
                if group and (len(subtitles.clusters(candidate))>42 or w["end"]-group[0]["start"]>5500 or w["start"]-group[-1]["end"]>650):
                    push(group[0]["start"],group[-1]["end"],"".join(z["text"] for z in group).strip());group=[]
                group.append(w)
            if group:push(group[0]["start"],group[-1]["end"],"".join(z["text"] for z in group).strip())
        else:
            fallback+=1
            chunks=subtitles.split_caption(text,42);weights=[max(1,len(subtitles.clusters(c))) for c in chunks]
            if e-s<len(chunks)*250:chunks=[text];weights=[1]
            t=s;used=0
            for chunk,weight in zip(chunks,weights):
                used+=weight;stop=s+round((e-s)*used/sum(weights))
                push(t,stop,chunk);t=stop
    if not cues or not any(subtitles.MY_RE.search(c["text"]) for c in cues):
        raise ValueError("No usable Burmese speech recognized in the MP3. Check language/audio, try a stronger Whisper model in a new project, or import a verified SRT using the manual workflow.")
    return subtitles.parse_srt(subtitles.build_srt(cues),True,duration),fallback

def script_zip(root):
    _,m=job_for(root);path=Path(root)/"Myanmar_Scripts.zip";temp=path.with_suffix(".tmp")
    with zipfile.ZipFile(temp,"w",compression=zipfile.ZIP_DEFLATED) as z:
        rows=["Read/review each script, then record matching Part_XX.mp3 (or .wav). Empty scripts are silent until you write verified narration."]
        for p in m["parts"]:
            text=series.current_script(root,p)
            z.writestr(f"Part_{p['number']:02d}.txt",text)
            rows.append(f"Part_{p['number']:02d}: source {p['start']:.3f}–{p['end']:.3f}s")
        z.writestr("Part_Timeline.txt","\n".join(rows))
    temp.replace(path);return path

def rough_match(script,cues):
    def letters(s):return "".join(ch for ch in unicodedata.normalize("NFC",s) if unicodedata.category(ch)[0] in "LMN")
    a=letters(script)[:6000];b=letters(" ".join(c["text"] for c in cues))[:6000]
    return difflib.SequenceMatcher(None,a,b,autojunk=True).ratio()

def pending_captions(root,p):
    if not assigned(root,p) or series.voice_valid(root,p):return ""
    d=series.part_dir(root,p)
    try:
        meta=json.loads((d/"pending_captions.json").read_text(encoding="utf8"))
        if meta["binding"]!=[p["script_hash"],p["manual_voice_sha256"],series.fingerprint(d/"pending.wav")]:return ""
        return meta["text"]
    except (KeyError,OSError,ValueError):return ""

def edit_captions(root,number,text):
    job,m=job_for(root);p=series.part_at(m,number)
    if pending_captions(root,p):
        d=series.part_dir(root,p)
        dur=series.probe_audio(d/"pending.wav")
        cues=subtitles.parse_srt(text,True,dur)
        if sha_file(input_path(root,p))!=p["manual_voice_sha256"]:raise ValueError("Audio changed. Import again.")
        shutil.copyfile(d/"pending.wav",d/"narration.tmp.wav")
        (d/"narration.tmp.wav").replace(d/"narration.wav")
        series.atomic_text(d/"subtitles.srt",subtitles.build_srt(cues))
        series.bind_voice(root,m,p,"Manual correction of Whisper timestamps")
        key=series.hash_json([p["manual_voice_sha256"],p["script_hash"],job["asr_model"],job["device"],VERSION])
        p.update(approved_hash="",manual_voice_binding=key,manual_caption_edited=True,caption_warning="Check corrected subtitles against the recording.")
        series.save(root,m)
        return
    if not series.voice_valid(root,p) or not (assigned(root,p) or p.get("edge_voice")):raise ValueError("Prepare a current manual or Edge voice first.")
    if p.get("auto_no_speech"):raise ValueError("Silent part has no captions to edit.")
    d=series.part_dir(root,p)
    result=subtitles.build_srt(subtitles.parse_srt(text,True,p["voice_duration"]))
    series.atomic_text(d/"subtitles.srt",result)
    method=p["voice_method"];series.bind_voice(root,m,p,method)
    p.update(approved_hash="",caption_warning="User-edited SRT; review timing with the audio.",manual_caption_edited=True)
    series.save(root,m)

def prepare_voice(root,job,num,model=None):
    m=series.load(root);p=series.part_at(m,num);d=series.part_dir(root,p)
    script=series.current_script(root,p)
    if not script.strip() and p.get("auto_no_speech"):
        # Deliberately silent, no external TTS call. Preserve full interval.
        if series.voice_valid(root,p):return model
        import wave
        tmp=d/"narration.tmp.wav"
        with wave.open(str(tmp),"wb") as w:
            w.setparams((1,2,24000,0,"NONE","not compressed"))
            count=max(1,round((p["end"]-p["start"])*24000))
            while count:
                n=min(count,24000);w.writeframes(b"\0\0"*n);count-=n
        tmp.replace(d/"narration.wav");series.atomic_text(d/"subtitles.srt","");series.bind_voice(root,m,p,"Silent: no usable narration evidence")
        return model
    if not assigned(root,p):
        if p.get("edge_voice") and series.voice_valid(root,p):return model
        raise ValueError(f"Part {num:02d}: no matching MP3 assigned to current script. Import again after script edits.")
    metadata=json.loads(meta_path(root,p).read_text(encoding="utf-8"))
    if metadata.get("authorized") is not True or sha_file(input_path(root,p))!=metadata["sha256"]:raise ValueError("Assigned narration changed. Import again.")
    key=series.hash_json([metadata["sha256"],p["script_hash"],job["asr_model"],job["device"],VERSION])
    if p.get("manual_voice_binding")==key and series.voice_valid(root,p):return model
    staging=d/"manual_voice.tmp.wav"
    try:
        subprocess.run(["ffmpeg","-v","error","-y","-i",str(input_path(root,p)),"-map","0:a:0","-vn","-ac","1","-ar","24000","-c:a","pcm_s16le",str(staging)],check=True)
        dur=series.probe_audio(staging)
        if model is None:model=auto_series.make_whisper(job)
        segments=actual_segments(model,staging,dur)
        if segments and not any(subtitles.MY_RE.search(s["text"]) for s in segments):
            rows=[]
            for s in segments:
                a=max(s["start"],rows[-1]["end"] if rows else 0)
                if a<s["end"]:rows.append(dict(start=a,end=s["end"],text=s["text"]))
            staging.replace(d/"pending.wav")
            write_json(d/"pending_captions.json",{"binding":[p["script_hash"],metadata["sha256"],series.fingerprint(d/"pending.wav")],"text":subtitles.build_srt(rows)})
            raise ValueError(f"Part {num:02d}: Whisper did not recognize Myanmar. Correct the measured SRT in the part editor, save captions and resume.")
        cues,fallback=make_cues(segments,dur)
        text=subtitles.build_srt(cues)
        staging.replace(d/"narration.wav");series.atomic_text(d/"subtitles.srt",text)
        write_json(d/"manual_voice_asr.json",{"model":job["asr_model"],"language":"my","audio_sha256":metadata["sha256"],"segments":segments,"segment_timing_fallbacks":fallback})
        series.bind_voice(root,m,p,"Imported Myanmar voice + local Whisper captions")
        match=rough_match(script,cues)
        caution=" Recording may not match this part's script, or ASR may have misrecognized it." if match<.45 else ""
        p.update(manual_voice_binding=key,approved_hash="",manual_caption_edited=False,caption_warning=f"Check Whisper transcription and timing against the MP3. {fallback} segment(s) used approximate intra-segment timing."+caution)
        series.save(root,m)
        return model
    finally:staging.unlink(missing_ok=True)

def run(root,number=0):
    root=Path(root).resolve();job,m=job_for(root)
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):raise ValueError("Install FFmpeg and FFprobe.")
    selected=[series.part_at(m,number)] if number else [p for p in m["parts"] if assigned(root,p) or (p.get("edge_voice") and series.voice_valid(root,p)) or (p.get("auto_no_speech") and p.get("script_hash"))]
    if not selected:raise ValueError("No matching MP3 files assigned. Import Part_01.mp3, etc.")
    model=None
    try:
        for index,p in enumerate(selected):
            num=p["number"];base=100*index/len(selected);width=100/len(selected)
            auto_series.progress(root,"voice",base,f"Part {num:02d}: preparing local MP3 captions",num)
            model=prepare_voice(root,job,num,model)
            with auto_series.phase(root,num,"render",base+width*.65,width*.35):
                series.run_render(root,num,draft=True)
        m=series.load(root);count=sum(series.draft_valid(root,p) for p in m["parts"])
        old={}
        if (root/"auto_summary.json").exists():old=json.loads((root/"auto_summary.json").read_text(encoding="utf-8"))
        old.update(parts=len(m["parts"]),drafts=count,voice_mode=auto_series.voice_mode(job),publication_ready=False)
        write_json(root/"auto_summary.json",old)
        auto_series.progress(root,"complete" if count==len(m["parts"]) else "awaiting_voice",100,f"{count}/{len(m['parts'])} drafts ready. Review captions and footage; import remaining MP3 files if needed.")
        return old
    except Exception as e:
        old=auto_series.read_status(root);auto_series.progress(root,"error",old.get("percent",0),f"{type(e).__name__}: {str(e)[:450]}",old.get("part",0));raise

def main():
    parser=argparse.ArgumentParser();parser.add_argument("--root",required=True);parser.add_argument("--part",type=int,default=0);args=parser.parse_args();run(args.root,args.part)

if __name__=="__main__":main()
