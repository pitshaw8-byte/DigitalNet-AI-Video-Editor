"""Import a checked, scene-timed narration package without modifying job settings."""
import json, time, wave, os, shutil, unicodedata
from pathlib import Path
import series,subtitles,auto_series as auto

def wait_for(queue,i,root,base):
    f=queue/f"{i}.json"
    auto.progress(root,"prepare",base,f"Part {i:02d}: waiting for scene-timed narration",i)
    for _ in range(3600):
        if f.exists():return json.loads(f.read_text("utf8"))
        time.sleep(3)
    raise TimeoutError("Narration package pending. Resume when ready.")

def bind(root,i,item):
    q=root/"timed_queue"
    m=series.load(root);p=series.part_at(m,i);d=series.part_dir(root,p)
    script=item["script"];duration=p["end"]-p["start"]
    assert item['part']==i and not p.get("script_hash")
    with wave.open(str(q/f"{i}.wav")) as z:
        assert abs(z.getnframes()/z.getframerate()-duration)<.05
    cues=subtitles.parse_srt(item["srt"],True,duration)
    def norm(t):return "".join(unicodedata.normalize("NFC",t).split())
    assert norm(script)==norm(''.join(c['text'] for c in cues))
    assert not any((d/f).exists() for f in ("script.txt","narration.wav","narration.mp3","subtitles.srt"))
    series.edit_part(root,i,script,False)
    m=series.load(root);p=series.part_at(m,i)
    for ext in ["wav","mp3"]:shutil.copy2(q/f"{i}.{ext}",d/f"narration.{ext}")
    series.atomic_text(d/"subtitles.srt",item["srt"])
    series.bind_voice(root,m,p,"Edge online my-MM-ThihaNeural · scene timed")
    p.update(tiktok_blur_1080=True,edge_voice=True,caption_warning="Scene-timed Burmese recap. Internal subtitle timing estimated from speech pauses. Review before publication.",approved_hash="")
    series.save(root,m)
    return m

