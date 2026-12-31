"""Checkpointed, ordered draft worker for DigitalNet 2.6.3."""
import contextlib, json, os, subprocess, time
from urllib.error import HTTPError, URLError
import auto_series as auto
import series, visual_engine as vision
from common import write_json

@contextlib.contextmanager
def awake():
    if os.name=="nt":
        import ctypes
        state=ctypes.windll.kernel32.SetThreadExecutionState
        state(0x80000001)
    try:yield
    finally:
        if os.name=="nt":state(0x80000000)

def temporary(exc):
    while exc:
        code=getattr(exc,"status",None) or getattr(exc,"code",None)
        if isinstance(code,int):return code in (408,429) or 500<=code<600
        if isinstance(exc,(TimeoutError,ConnectionError,URLError,subprocess.TimeoutExpired,PermissionError)):return True
        if type(exc).__module__.startswith(("aiohttp","edge_tts")) and type(exc).__name__ in (
            "ClientConnectorError","ServerDisconnectedError","ClientOSError","NoAudioReceived","ClientPayloadError"):return True
        if any(x in str(exc).lower() for x in ("timed out","connection reset","connection refused","service unavailable","temporarily unavailable","winerror 10061")):return True
        exc=exc.__cause__
    return False

def recover(root,part,stage,pct,fn,attempts=3):
    for i in range(attempts):
        try:return fn()
        except Exception as exc:
            if i+1==attempts or not temporary(exc):raise
            delay=5*(3**i)
            auto.progress(root,"retry",pct,f"Part {part:02d} · {stage} · retry {i+1}/{attempts-1} in {delay}s · {type(exc).__name__}",part)
            time.sleep(delay)

def run(root,job,mode):
    with awake():
        recover(root,0,"preflight",0,lambda:auto.preflight(job))
        transcript=recover(root,0,"transcribe",0,lambda:auto.transcribe(root,job))
        return process(root,job,mode,transcript)

def process(root,job,mode,transcript):
    ranges=series.split_ranges(job["duration"],job["mode"],job["minutes"],job["count"])
    n=len(ranges)
    visual=job.get("visual_enabled")
    smart=mode=="smart" and visual
    cues=json.loads((root/"transcript_auto.json").read_text(encoding="utf8"))["cues"] if smart else []
    voice=auto.voice_mode(job)
    manual=voice=="manual"
    stream=dict(job=job["signature"],mode=mode,transcript=series.hash_text(transcript))
    opts={k:job[k] for k in ("mode","minutes","count","model","authorized","rights_note")}
    m=series.load(root) if series.manifest_path(root).exists() else {"parts":[]}
    if m.get("parts") and m.get("stream")!=stream:raise ValueError("Saved series or transcript differs. Existing work preserved.")
    review=os.environ.get("DN_VOICE_ONLY")=="1" and not manual
    step=70/n
    queue=root/"timed_queue"
    use_queue=(queue/"job.txt").is_file() and (queue/"job.txt").read_text("utf8").strip()==job["signature"]
    for i,(start,end) in enumerate(ranges,1):
        base=30+(i-1)*step
        def report(stage,pct,msg,number):
            frac=max(0,min(1,(pct-30)*n/25-(i-1)))
            auto.progress(root,stage,base+step*.4*frac,msg,i)
        prepared=use_queue and i>=2 and (len(m["parts"])<i or not m["parts"][i-1].get("script_hash"))
        if prepared:
            import timed_import
            item=timed_import.wait_for(queue,i,root,base)
        if len(m["parts"])<i:
            rows=None
            if visual:
                local=[c for c in cues if c["start"]<end*1000 and c["end"]>start*1000] if smart else None
                rows=item["observations"] if prepared else recover(root,i,"visual",base,lambda:vision.analyze(root,job,report,only=i,smart_cues=local))
                write_json(root/f"observations_{i:02d}.json",rows)
            m=series.create(root,job["settings"],transcript,dict(opts,stream=stream,part=i),visual_evidence=rows)
        if prepared:
            m=timed_import.bind(root,i,item)
        p=series.part_at(m,i)
        d=series.part_dir(root,p)
        if p.get("script_hash"):
            series.current_script(root,p)
        elif not (d/"source.txt").read_text(encoding="utf8").strip():
            if p["source_hash"]!=series.hash_text(""):raise ValueError("Source changed")
            series.atomic_text(d/"script.txt","")
            p.update(state="no_speech",asr_no_speech=True,auto_no_speech=True,script_hash=series.hash_text(""),word_count=0,warning="Silent draft. Verify against source.")
            series.save(root,m)
        if not p.get("script_hash"):
            def generate():
                with auto.phase(root,i,"generate",base+step*.4,step*(.6 if manual else .2)):
                    series.generate(root,i)
            auto.progress(root,"generate",base+step*.4,f"Part {i:02d}/{n}: narration",i)
            recover(root,i,"generate",base+step*.4,generate)
            m=series.load(root)
            p=series.part_at(m,i)
        if not manual and not series.draft_valid(root,p):
            def speak():
                with auto.phase(root,i,"voice",base+step*.6,step*.2):
                    if voice=="edge":
                        import edge_voice
                        edge_voice.synthesize(root,i,job)
                    else:series.synthesize(root,i,job["voice"],job["rate"],draft=True)
            if not series.voice_valid(root,p):
                auto.progress(root,"voice",base+step*.6,f"Part {i:02d}/{n}: voice",i)
                recover(root,i,"voice",base+step*.6,speak,1 if voice=="azure" else 3)
            if review:
                auto.progress(root,"checkpoint",base+step,f"Part {i:02d}/{n} · Voice & SRT ready",i)
                m=series.load(root)
                continue
            def render():
                with auto.phase(root,i,"render",base+step*.8,step*.2):
                    series.run_render(root,i,draft=True)
            auto.progress(root,"render",base+step*.8,f"Part {i:02d}/{n}: draft",i)
            recover(root,i,"render",base+step*.8,render)
            m=series.load(root)
            if not series.draft_valid(root,series.part_at(m,i)):raise ValueError(f"Draft {i} failed validation")
        auto.progress(root,"checkpoint",base+step,f"Part {i:02d}/{n} saved",i)
    rows=[]
    if visual:
        for i in range(1,n+1):
            rows.extend(json.loads((root/f"observations_{i:02d}.json").read_text(encoding="utf8")))
        vision.save_observations(root,job["visual_model"],"smart" if smart else job["visual_quality"],rows)
    parts=m["parts"]
    summary=dict(parts=n,drafts=sum(series.draft_valid(root,p) for p in parts),scripts_ready=len(parts),
        voice_mode=voice,publication_ready=False,visual_enabled=visual,visual_windows=len(rows),
        silent_parts=[p["number"] for p in parts if p.get("auto_no_speech")],
        visual_only_parts=[p["number"] for p in parts if p.get("visual_only")])
    write_json(root/"auto_summary.json",summary)
    if review:
        auto.progress(root,"preview_ready",100,"Play preview · Resume to render MP4",n)
        return summary
    auto.progress(root,"awaiting_voice" if manual else "complete",100,
        "Review scripts and import MP3 files." if manual else (f"{n}/{n} MP4 files ready to download. Review before publishing." if m.get("clean_parts") else f"{n}/{n} drafts ready for review."),n)
    return summary

