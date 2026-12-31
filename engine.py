import os
import win_runtime

os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")

import argparse
import gc
import glob
import hashlib
import json
import math
import re
import subprocess
import sys
import time
import shutil
import tempfile
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# Heavy packages load only for AI modes; preview works with FFmpeg alone.
np = open_clip = sf = torch = KPipeline = Image = None

def load_ai():
    global np, open_clip, sf, torch, KPipeline, Image
    import numpy as np
    import open_clip
    import soundfile as sf
    import torch
    from kokoro import KPipeline
    from PIL import Image

def event(stage, percent, message):
    print("DN_EVENT " + json.dumps({"stage":stage,"percent":percent,"message":message}, ensure_ascii=False), flush=True)


total_start = time.time()

# ================= 1. SETTINGS (သင့်စိတ်ကြိုက် ပြင်ဆင်ရန်) =================
MOVIE_PATH = "movie.mp4"               # မူရင်းရုပ်ရှင်ဖိုင်
SCRIPT_PATH = "script.txt"             # English Script ဖိုင် (optional [MM:SS] anchor ထည့်နိုင်သည်)
LOGO_PATH = "logo.png"
USE_BRAND_LOGO = True
LOGO_POSITION = "top_left"
BANNER_PATH = "banner.png"             # ဘောင်/Banner ပုံ (PNG)
BGM_DIR = ""        # နောက်ခံတီးလုံး Folder
TEMP_DIR = "temp_master"               # ယာယီဖိုင်များ & Index Cache သိမ်းမည့် Folder
SRT_PATH = "subtitles.srt"             # အလိုအလျောက် ထွက်မည့် SRT ဖိုင်
FINAL_VIDEO = "final_master_recap.mp4" # အပြီးသတ် ထွက်မည့် အချောသပ် ဗီဒီယို
PREVIEW_IMAGE = "preview_layout.jpg"   # --preview ဖြင့် စစ်ကြည့်မည့် 1-Frame ပုံ

# Movie Timeline Range (Default: None = ဇာတ်ကားတစ်ကားလုံး အလိုအလျောက်ရှာမည် — မိနစ် ၃၀ / ၁ နာရီ+ ဘယ်လောက်ရှည်ရှည် ရသည်)
# စမ်းသပ် Script အတိုအတွက် အချိန်ကန့်သတ်ချင်လျှင်: python auto_master_recap.py --end 03:30
MOVIE_START_TIME = None                # စတင်ရှာမည့်အချိန် (None = အစ 00:00 မှ)
MOVIE_END_TIME = None                  # အဆုံးသတ်ရှာမည့်အချိန် (None = ဇာတ်ကားအဆုံးထိ)

# Voiceover Settings (Kokoro TTS)
VOICE_NAME = "am_michael"              # 'am_michael', 'am_adam', 'af_heart', 'af_bella'
VOICE_SPEED = 1.25                     # AI အသံ အမြန်နှုန်း
SENTENCE_PAUSE_SEC = 0.08              # စာကြောင်းတစ်ကြောင်းနှင့်တစ်ကြောင်းကြား အသံရပ်ချိန်
PARAGRAPH_PAUSE_SEC = 0.25             # စာပိုဒ်တစ်ခုနှင့်တစ်ခုကြား အသံရပ်ချိန်

# Creative Video Edit Settings
FLIP_VIDEO = False                      # Optional mirror for owned footage
SPEED_FACTOR = 1.0                    # ဗီဒီယို အမြန်နှုန်း (1.05x)
ENABLE_COLOR_GRADE = False              # Creative contrast and saturation
ENABLE_ZOOM = False                     # အလယ်တည့်တည့် Dynamic Zoom-In / Zoom-Out ထည့်မည်
ZOOM_MIN = 1.08                        # Zoom အနည်းဆုံးအဆ
ZOOM_MAX = 1.16                        # Zoom အများဆုံးအဆ
ENABLE_FREEZE_FRAME = False             # Freeze Frame ထည့်မည်
FREEZE_DURATION = 1.0                  # Freeze Frame ကြာချိန် (စက္ကန့်)
FREEZE_MIN_CLIP_DUR = 3.0              # ဤကြာချိန်ကျော်သော Clip တွင် Freeze Frame ထည့်မည်
FREEZE_INTERVAL_SEC = 5.5              # ဤစက္ကန့်ပြည့်တိုင်း Freeze Frame ထည့်မည်
MAX_VISUAL_BEAT_SEC = 3.6              # Target visual beat duration
RENDER_WORKERS = 4                     # တစ်ပြိုင်နက် FFmpeg Render လုပ်မည့် Worker အရေအတွက်

# Banner, Logo & Subtitle Settings
LOGO_WIDTH = 155                       # ညာဘက်အပေါ်ထောင့် Logo အကျယ် (Pixel)
LOGO_MARGIN_X = 18                     # ညာဘက်အနားမှ အကွာအဝေး (Banner ဘောင် 40px မထပ်စေရန်)
LOGO_MARGIN_Y = 18                     # အပေါ်အနားမှ အကွာအဝေး (Banner ဘောင် 44px မထပ်စေရန်)
BURN_SUBTITLES = True                  # SRT စာတန်းထိုးကို ဗီဒီယိုထဲ တစ်ခါတည်း ကပ်ထည့်မည်
SUBTITLE_MODE = "my_auto"
SUBTITLE_MODEL = "llama3.2:3b"
MYANMAR_SRT_PATH = ""
SUBTITLE_PANEL = True
COVER_SOURCE_CAPTIONS = True
SOURCE_CAPTION_TOP = 78
SOURCE_CAPTION_HEIGHT = 20
SUBTITLE_PANEL_HEIGHT = 18
SUBTITLE_PANEL_POSITION = "auto"
SUBTITLE_PANEL_TOP = 78
SUBTITLE_WORDS_PER_CUE = 5             # Portrait ဗီဒီယိုအတွက် တစ်ကြိမ်ပြမည့် စကားလုံးအရေအတွက် (4-6 အနေတော်)
SUBTITLE_FONT_SIZE = 28                # Portrait 720x1280 အတွက် သင့်တော်သော စာလုံးအရွယ်အစား
SUBTITLE_MARGIN_V = 25                 # အောက်ခြေမှ စာတန်းအကွာအဝေး (Banner အတွင်းဘက်)

# BGM, Mood Switching & Auto-Ducking Settings
BGM_VOLUME = 0.14                      # BGM မူရင်းအသံ (စကားပြောချိန် Ducking ဖြင့် ~0.04 ထိ အလိုအလျောက်ကျမည်)
BGM_USE_DUCKING = True                 # စကားပြောချိန် BGM အလိုအလျောက် တိုးပေးမည် (sidechaincompress)
BGM_MOOD_MATCHING = True               # Script ခံစားချက် (calm / sad / suspense) အလိုက် BGM အလိုအလျောက်ပြောင်းမည်
BGM_MOOD_BLOCK_SEC = 35.0              # Mood တစ်ခုအနည်းဆုံးကြာချိန် (ခဏခဏ မပြောင်းစေရန်)
BGM_PREFER_LONG_TRACKS = True          # *_2min.* ဖိုင်ရှည်များကို ဦးစားပေးသုံးမည်
BGM_CROSSFADE_SEC = 3.0                # BGM တစ်ပုဒ်နှင့်တစ်ပုဒ်ကြား ချောမွေ့စွာ ကူးပြောင်းချိန်

# Resume, Auto-Cleanup & AI Scene Matching Settings
AUTO_RESUME = True                     # မီးပျက်/ရပ်သွားပါက ပြီးသား Voiceover & Clips များကို ပြန်မလုပ်ဘဲ ဆက်သွားမည်
AUTO_CLEAN_TEMP = True                 # Final Video အောင်မြင်စွာထွက်ပြီးလျှင် ယာယီ Clip များ ဖျက်ပေးမည် (Index Cache ချန်ထားမည်)
INDEX_FPS = 0.5                        # တစ်စက္ကန့်လျှင် 0.5 frame (2 စက္ကန့် 1 ပုံနှုန်း)
CLIP_MODEL_NAME = "ViT-B-32"
CLIP_PRETRAINED = "laion2b_s34b_b79k"
CLIP_BATCH_SIZE = 16                   # RTX 3050 4GB VRAM အတွက် ဘေးကင်းသော Batch size
TIMELINE_PENALTY = 0.25                # Timeline အစဉ်အတိုင်း လိုက်နာမှုအလေးချိန် (0.15 - 0.35)
OUTPUT_FORMAT = "source"
OUTPUT_PROFILE = "custom"
LOGO_OPACITY = 100
VIDEO_QUALITY = 21
CONTENT_MODE = "source"
CARD_TITLE = "Movie review"
CARD_STYLE = "midnight"
CARD_INTERVAL = 3
FIT_MODE = "contain"
PORTRAIT_LAYOUT = None
PORTRAIT_WIDTH = None
OUTPUT_FPS = 30
PLAN_PATH = "scene_plan.json"
DEVICE_MODE = "auto"
ENCODER_MODE = "auto"
FALLBACK_SCORE = 0.18
WORD_ALIGNMENT = False
# =========================================================================

# Emotion keywords for automatic BGM mood switching
MOOD_KEYWORDS = {
    "suspense": {
        "shocking", "shock", "fury", "furious", "angry", "rage", "snap", "snaps",
        "threat", "threaten", "threatening", "sue", "panic", "drugged", "drug",
        "poison", "danger", "dangerous", "scream", "slap", "hit", "fight", "attack",
        "murder", "kill", "dead", "blood", "gun", "knife", "trap", "scheme", "scheming",
        "secret", "betray", "betrayed", "scandal", "suspicious", "police", "arrest",
        "revenge", "enemy", "villain", "coldly", "menacingly", "confront", "exposed",
        "breaking", "entering", "assault", "terribly", "wrong", "burning", "fogging",
        "storm", "rainstorm", "urgent", "emergency", "mystery", "dark", "fear", "afraid"
    },
    "sad": {
        "sad", "cry", "crying", "tears", "tear", "weep", "heartbreak", "heartbroken",
        "pain", "painful", "hurt", "lonely", "alone", "poor", "poverty", "struggle",
        "struggling", "exhausted", "exhausting", "bad", "luck", "plagued", "nobody",
        "sorry", "apologize", "regret", "forgive", "abandoned", "divorce", "breakup",
        "hospital", "sick", "illness", "die", "dying", "funeral", "grief", "suffer",
        "suffering", "helpless", "hopeless", "desperate", "despair", "miserable",
        "broken", "lost", "miss", "missing", "farewell", "goodbye", "tragic", "tragedy",
        "unfair", "humiliated", "humiliation", "shame", "ashamed", "guilt", "guilty"
    }
}


def parse_cli_args():
    parser = argparse.ArgumentParser(description="Auto Master Movie Recap Pipeline")
    parser.add_argument("--start", type=str, default=None, help="Override MOVIE_START_TIME (e.g. 00:00)")
    parser.add_argument("--end", type=str, default=None, help="Override MOVIE_END_TIME (e.g. 03:30 or 'full')")
    parser.add_argument("--script", type=str, default=None, help="Override SCRIPT_PATH")
    parser.add_argument("--movie", type=str, default=None, help="Override MOVIE_PATH")
    parser.add_argument("--output", type=str, default=None, help="Override FINAL_VIDEO")
    parser.add_argument("--no-cache", action="store_true", help="Force rebuild movie visual index")
    parser.add_argument("--no-resume", action="store_true", help="Force re-render all clips & voiceover from scratch")
    parser.add_argument("--keep-temp", action="store_true", help="Keep temporary clip files after finishing")
    parser.add_argument(
        "--preview", nargs="?", const="00:15", default=None,
        help="Render a 1-second layout preview image (Banner + Logo + Subtitle) at given time (default 00:15)"
    )
    parser.add_argument("--config", help="Project JSON")
    parser.add_argument("--plan-only", action="store_true", help="Generate editable scene plan and narration without rendering")
    parser.add_argument("--use-plan", action="store_true", help="Render using reviewed scene plan")
    return parser.parse_args()


def format_elapsed(sec):
    m = int(sec // 60)
    s = sec % 60
    return f"{m} မိနစ် {s:.1f} စက္ကန့်" if m > 0 else f"{s:.1f} စက္ကန့်"


def format_srt_time(seconds):
    seconds = max(0.0, seconds)
    hrs = int(seconds // 3600)
    mins = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    millis = int(round((seconds - int(seconds)) * 1000))
    if millis >= 1000:
        millis -= 1000
        secs += 1
        if secs >= 60:
            secs -= 60
            mins += 1
            if mins >= 60:
                mins -= 60
                hrs += 1
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{millis:03d}"


def parse_time_str(t_val):
    if t_val is None:
        return None
    if isinstance(t_val, (int, float)):
        return float(t_val)
    s = str(t_val).strip().lower()
    if s in ("", "none", "full", "all"):
        return None
    parts = [float(p) for p in s.split(":")]
    if len(parts) == 1:
        return parts[0]
    if len(parts) == 2:
        return parts[0] * 60.0 + parts[1]
    if len(parts) == 3:
        return parts[0] * 3600.0 + parts[1] * 60.0 + parts[2]
    raise ValueError(f"Invalid time format: {t_val}")


def run_ffmpeg(cmd, desc="FFmpeg", check=True):
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
    if check and res.returncode != 0:
        lines=res.stderr.strip().splitlines()
        useful=[x for x in lines if re.search(r"error|invalid|failed|cannot",x,re.I)]
        err_tail = "\n".join((useful[-10:]+lines[-8:]) if useful else lines[-15:])
        raise RuntimeError(f"{desc} failed (exit={res.returncode}):\n{err_tail}")
    return res


def probe_video_info(video_path):
    cmd = [
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height,r_frame_rate,avg_frame_rate,duration",
        "-show_entries", "format=duration",
        "-of", "json", video_path
    ]
    res = run_ffmpeg(cmd, desc="ffprobe")
    data = json.loads(res.stdout)
    stream = data["streams"][0]
    width = int(stream["width"])
    height = int(stream["height"])

    fps_str = stream.get("avg_frame_rate") or stream.get("r_frame_rate") or "25/1"
    if "/" in fps_str:
        num, den = fps_str.split("/")
        fps = float(num) / float(den) if float(den) != 0 else 25.0
    else:
        fps = float(fps_str)
    if fps <= 1.0 or fps > 120.0:
        fps = 25.0

    dur = stream.get("duration")
    if dur in (None,"N/A",""): dur = data.get("format",{}).get("duration")
    duration = float(dur) if dur not in (None,"N/A","") else 0.0
    return width, height, fps, duration


def probe_video_encoder():
    """Auto-detect fastest working hardware H.264 encoder (NVENC -> AMF -> QSV -> libx264)."""
    for enc in ("h264_nvenc", "h264_amf", "h264_qsv"):
        test_cmd = [
            "ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=black:s=256x256:d=0.2",
            "-c:v", enc, "-pix_fmt", "yuv420p", "-f", "null", "-"
        ]
        try:
            res = subprocess.run(test_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,timeout=4)
        except subprocess.TimeoutExpired:
            continue
        if res.returncode == 0:
            return enc
    return "libx264"


def get_encoder_args(encoder, is_final=False):
    if encoder == "h264_nvenc":
        return ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", str(VIDEO_QUALITY)]
    if encoder == "h264_amf":
        quality = "balanced" if is_final else "speed"
        qp = str(VIDEO_QUALITY)
        return ["-c:v", "h264_amf", "-quality", quality, "-rc", "cqp", "-qp_i", qp, "-qp_p", qp]
    if encoder == "h264_qsv":
        return ["-c:v", "h264_qsv", "-preset", "veryfast", "-global_quality", str(VIDEO_QUALITY)]
    if is_final:
        return ["-c:v", "libx264", "-preset", "fast", "-crf", str(VIDEO_QUALITY)]
    return ["-c:v", "libx264", "-preset", "ultrafast", "-crf", str(VIDEO_QUALITY)]


def clear_cuda_memory():
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()


def make_visual_prompts(text):
    """Build 2 complementary CLIP-friendly visual queries (averaged for higher visual accuracy)."""
    stop_words = {
        "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for",
        "with", "by", "about", "as", "into", "like", "through", "after", "over",
        "between", "out", "against", "during", "without", "before", "under",
        "around", "among", "is", "are", "was", "were", "be", "been", "being",
        "have", "has", "had", "do", "does", "did", "will", "would", "shall",
        "should", "may", "might", "must", "can", "could", "that", "which",
        "who", "whom", "whose", "where", "when", "why", "how", "this", "these",
        "those", "it", "its", "they", "them", "their", "she", "her", "he", "him",
        "his", "yet", "while", "instead", "actually", "slightly", "quietly",
        "deeply", "carefully", "gently", "bravely", "coldly", "menacingly",
        "story", "begins", "understand", "ended", "seemed", "seemingly", "just",
        "really", "very", "quite", "already", "finally", "completely", "suddenly",
        "thought", "wondering", "wonders", "explicitly", "told", "another", "earth"
    }
    words = re.findall(r"[a-zA-Z]+", text.lower())
    keywords = [w for w in words if w not in stop_words and len(w) > 2]
    short_text = " ".join(text.split()[:26])
    p1 = f"A movie frame showing {short_text}"
    p2 = f"Cinema scene with {', '.join(keywords[:10])}" if keywords else p1
    return p1, p2


def parse_script_with_anchors(raw_text):
    """
    Parse paragraphs and sentences, supporting optional [MM:SS] or [HH:MM:SS] anchor tags.
    Tags are stripped before Kokoro TTS so timestamps are never read aloud.
    """
    anchor_pattern = re.compile(r"\[(\d{1,2}:\d{2}(?::\d{2})?)\]")
    paragraphs = [p.strip() for p in re.split(r"\n+", raw_text) if p.strip()]
    parsed_paragraphs = []

    for para in paragraphs:
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", para) if s.strip()]
        para_items = []
        for sent in sentences:
            m = anchor_pattern.search(sent)
            anchor_sec = parse_time_str(m.group(1)) if m else None
            clean_sent = anchor_pattern.sub("", sent).strip()
            clean_sent = re.sub(r"\s{2,}", " ", clean_sent)
            if clean_sent:
                para_items.append({"text": clean_sent, "anchor_sec": anchor_sec})
        if para_items:
            parsed_paragraphs.append(para_items)

    return parsed_paragraphs


def generate_voiceover_and_srt(parsed_paragraphs, raw_text, voice_path, srt_path, temp_dir, device, allow_resume=True):
    """
    Step 1: Generate Kokoro TTS with sample-level sentence timestamps and estimated word-group cues (optional Whisper alignment).
    Supports instant resume if script + voice settings haven't changed.
    """
    voice_meta_path = os.path.join(temp_dir, "voice_meta.json")
    voice_sig_raw = f"v2|{raw_text}|{VOICE_NAME}|{VOICE_SPEED}|{SENTENCE_PAUSE_SEC}|{PARAGRAPH_PAUSE_SEC}|{SUBTITLE_WORDS_PER_CUE}|{WORD_ALIGNMENT}"
    voice_sig = hashlib.md5(voice_sig_raw.encode("utf-8")).hexdigest()

    if allow_resume and os.path.exists(voice_path) and os.path.exists(voice_meta_path) and os.path.exists(srt_path):
        try:
            with open(voice_meta_path, "r", encoding="utf-8") as f:
                meta = json.load(f)
            if meta.get("signature") == voice_sig and os.path.getsize(voice_path) > 4096 and abs(sf.info(voice_path).duration - float(meta["total_dur"])) < .01:
                print("    -> Resume: ပြီးသား Voiceover & SRT Cache တွေ့ရှိ၍ ချက်ချင်းပြန်သုံးနေသည် (0s)...")
                return meta["segments"], float(meta["total_dur"])
        except Exception:
            pass

    if os.path.isfile(voice_meta_path):
        os.remove(voice_meta_path)
    sample_rate = 24000
    sent_pause = np.zeros(int(sample_rate * SENTENCE_PAUSE_SEC), dtype=np.float32)
    para_pause = np.zeros(int(sample_rate * PARAGRAPH_PAUSE_SEC), dtype=np.float32)

    pipeline = KPipeline(lang_code="a", device=device)
    all_chunks = []
    aligned_segments = []
    curr_samples = 0

    for p_idx, para_items in enumerate(parsed_paragraphs):
        for s_idx, item in enumerate(para_items):
            sent_text = item["text"]
            sent_audio_parts = []
            for _, _, audio in pipeline(sent_text, voice=VOICE_NAME, speed=VOICE_SPEED, split_pattern=r"\n+"):
                if audio is not None and len(audio) > 0:
                    if hasattr(audio, "detach"):
                        audio = audio.detach().cpu().numpy()
                    sent_audio_parts.append(np.asarray(audio, dtype=np.float32).reshape(-1))

            if not sent_audio_parts:
                continue

            sent_audio = np.concatenate(sent_audio_parts)
            start_t = curr_samples / sample_rate
            all_chunks.append(sent_audio)
            curr_samples += len(sent_audio)
            speech_end_t = curr_samples / sample_rate

            is_last_in_para = (s_idx == len(para_items) - 1)
            is_very_last = (p_idx == len(parsed_paragraphs) - 1 and is_last_in_para)
            if not is_very_last:
                pause = para_pause if is_last_in_para else sent_pause
                all_chunks.append(pause)
                curr_samples += len(pause)

            seg_end_t = curr_samples / sample_rate
            aligned_segments.append({
                "text": sent_text,
                "anchor_sec": item["anchor_sec"],
                "start": start_t,
                "speech_end": speech_end_t,
                "end": seg_end_t,
                "duration": seg_end_t - start_t,
            })

    del pipeline
    clear_cuda_memory()

    if not all_chunks:
        raise RuntimeError("Script မှ AI အသံဖိုင် ထုတ်ယူ၍မရပါ (script.txt ကို စစ်ဆေးပါ)။")

    final_voice = np.concatenate(all_chunks)
    sf.write(voice_path + ".tmp.wav", final_voice, sample_rate)
    os.replace(voice_path + ".tmp.wav", voice_path)
    total_dur = len(final_voice) / sample_rate

    # Write clean portrait-friendly SRT (spaced em-dashes so words never break mid-word)
    srt_entries = []
    srt_idx = 1
    for seg in aligned_segments:
        clean_for_srt = seg["text"].replace("—", " - ").replace("–", " - ")
        words = clean_for_srt.split()
        chunks = [
            " ".join(words[i:i + SUBTITLE_WORDS_PER_CUE])
            for i in range(0, len(words), SUBTITLE_WORDS_PER_CUE)
        ]
        speech_dur = max(0.001, seg["speech_end"] - seg["start"])
        total_chars = max(1, sum(len(c) for c in chunks))
        curr_t = seg["start"]
        for c in chunks:
            c_dur = speech_dur * (len(c) / total_chars)
            srt_entries.append(
                f"{srt_idx}\n{format_srt_time(curr_t)} --> {format_srt_time(curr_t + c_dur)}\n{c}\n"
            )
            curr_t += c_dur
            srt_idx += 1

    if WORD_ALIGNMENT:
        try:
            exact = whisper_srt(voice_path, aligned_segments)
            if exact:
                srt_entries = exact
                print("Subtitle timing: local Whisper word alignment.")
            else:
                print("Whisper match coverage too low; using estimated cue timing.")
        except Exception as exc:
            print(f"Word alignment unavailable; using estimated cues: {exc}")
    with open(srt_path, "w", encoding="utf-8") as f:
        f.write("\n".join(srt_entries))

    atomic_json(voice_meta_path, {"signature": voice_sig, "total_dur": total_dur, "segments": aligned_segments})

    return aligned_segments, total_dur


def whisper_srt(voice_path, aligned_segments):
    from faster_whisper import WhisperModel
    from difflib import SequenceMatcher
    model = WhisperModel("small.en", device="cpu", compute_type="int8")
    transcription, _ = model.transcribe(voice_path, language="en", word_timestamps=True)
    recognized = [w for seg in transcription for w in (seg.words or [])]
    del model
    normalize = lambda w: re.sub(r"[^a-z0-9]", "", w.lower())
    words = [w for s in aligned_segments for w in s["text"].split()]
    if not words or not recognized:
        return None
    matcher = SequenceMatcher(None,[normalize(w) for w in words],[normalize(w.word) for w in recognized],autojunk=False)
    hits = {a+k:recognized[b+k] for a,b,n in matcher.get_matching_blocks() for k in range(n)}
    if len(hits)/len(words) < .8: return None
    entries=[]; offset=0
    for seg in aligned_segments:
        sw=seg["text"].split()
        for j in range(0,len(sw),SUBTITLE_WORDS_PER_CUE):
            chunk=sw[j:j+SUBTITLE_WORDS_PER_CUE]
            n=len(sw)
            lo=seg["start"]+(seg["speech_end"]-seg["start"])*j/max(1,n)
            hi=seg["start"]+(seg["speech_end"]-seg["start"])*(j+len(chunk))/max(1,n)
            if offset+j in hits: lo=max(seg["start"],float(hits[offset+j].start))
            if offset+j+len(chunk)-1 in hits: hi=min(seg["speech_end"],float(hits[offset+j+len(chunk)-1].end))
            if hi<=lo: return None
            entries.append([lo,hi," ".join(chunk)])
        offset+=len(sw)
    for i in range(1,len(entries)):
        if entries[i][0]<entries[i-1][1]: entries[i-1][1]=entries[i][0]
        if entries[i-1][1]<=entries[i-1][0]: return None
    return [f"{i+1}\n{format_srt_time(lo)} --> {format_srt_time(hi)}\n{line}\n" for i,(lo,hi,line) in enumerate(entries)]


def split_into_visual_beats(aligned_segments, max_beat_sec):
    """Split long narration sentences into crisp 2.2s - max_beat_sec visual beats."""
    beats = []
    for seg in aligned_segments:
        dur = seg["duration"]
        words = seg["text"].split()
        n_beats = max(1, int(math.ceil(dur / max_beat_sec)))
        if n_beats == 1:
            beats.append({
                "text": seg["text"],
                "anchor_sec": seg["anchor_sec"],
                "start": seg["start"],
                "end": seg["end"],
                "duration": dur,
            })
            continue

        word_groups = []
        for b in range(n_beats):
            w_start = int(round(b * len(words) / n_beats))
            w_end = int(round((b + 1) * len(words) / n_beats))
            grp = " ".join(words[w_start:w_end]).strip()
            word_groups.append(grp if grp else seg["text"])

        total_chars = max(1, sum(len(g) for g in word_groups))
        curr_t = seg["start"]
        for b, grp in enumerate(word_groups):
            if b == n_beats - 1:
                b_end = seg["end"]
            else:
                b_dur = dur / n_beats
                b_end = curr_t + b_dur
            beats.append({
                "text": grp,
                "anchor_sec": seg["anchor_sec"] if b == 0 else None,
                "start": curr_t,
                "end": b_end,
                "duration": b_end - curr_t,
            })
            curr_t = b_end

    return beats


def build_or_load_movie_index(movie_path, start_sec, end_sec, temp_dir, device, force_rebuild=False):
    """
    Fast sequential FFmpeg frame extraction + batched OpenCLIP fp16 encoding.
    Caches index to disk so re-runs are instant and works smoothly on 110+ min AV1 movies + 4GB VRAM.
    """
    stat = os.stat(movie_path)
    key_raw = f"v2|{os.path.abspath(movie_path)}|{stat.st_size}|{stat.st_mtime_ns}|{start_sec:.6f}|{end_sec:.6f}|{INDEX_FPS}|{CLIP_MODEL_NAME}|{CLIP_PRETRAINED}"
    cache_hash = hashlib.md5(key_raw.encode("utf-8")).hexdigest()[:12]
    cache_path = os.path.join(temp_dir, f"movie_index_{cache_hash}.pt")

    if not force_rebuild and os.path.exists(cache_path):
        print(f"    -> Index Cache တွေ့ရှိပါပြီ (0s ဖြင့် ချက်ချင်းဖတ်နေသည်): {os.path.basename(cache_path)}")
        try:
            cached = torch.load(cache_path, map_location="cpu", weights_only=True)
            times, features = cached["times"], cached["features"]
            if len(times) and len(times) == len(features) and features.ndim == 2 and torch.isfinite(features).all():
                return times.numpy(), features.float(), None
        except Exception as exc:
            print(f"Index cache unusable, rebuilding: {exc}")

    orig_w, orig_h, _, _ = probe_video_info(movie_path)
    sample_w = 336
    sample_h = int(round(orig_h * (sample_w / orig_w)))
    sample_h = sample_h - (sample_h % 2)
    frame_bytes = sample_w * sample_h * 3
    range_dur = end_sec - start_sec
    index_fps = max(INDEX_FPS, 1.0 / range_dur)
    est_frames = int(math.ceil(range_dur * index_fps))

    print(f"    -> ဗီဒီယို {format_elapsed(start_sec)} မှ {format_elapsed(end_sec)} အထိ (~{est_frames} frames) ကို Sequential Index လုပ်နေသည်...")

    clip_model, _, preprocess = open_clip.create_model_and_transforms(
        CLIP_MODEL_NAME, pretrained=CLIP_PRETRAINED, device=device
    )
    clip_model.eval()

    ffmpeg_cmd = [
        "ffmpeg", "-ss", f"{start_sec:.3f}", "-t", f"{range_dur:.3f}",
        "-i", movie_path,
        "-vf", f"fps={index_fps},scale={sample_w}:{sample_h}",
        "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-loglevel", "error", "pipe:1"
    ]
    err_file = tempfile.TemporaryFile()
    proc = subprocess.Popen(ffmpeg_cmd, stdout=subprocess.PIPE, stderr=err_file)

    times_list = []
    feats_cpu = []
    batch_tensors = []
    frame_idx = 0

    def flush_batch(tensors):
        batch = torch.stack(tensors, dim=0).to(device, non_blocking=True)
        with torch.no_grad():
            if device == "cuda":
                with torch.amp.autocast("cuda", dtype=torch.float16):
                    ft = clip_model.encode_image(batch)
            else:
                ft = clip_model.encode_image(batch)
            ft = ft.float()
            ft /= ft.norm(dim=-1, keepdim=True).clamp(min=1e-6)
        feats_cpu.append(ft.to("cpu", dtype=torch.float16))

    while True:
        raw = proc.stdout.read(frame_bytes)
        if len(raw) < frame_bytes:
            break
        arr = np.frombuffer(raw, dtype=np.uint8).reshape((sample_h, sample_w, 3))
        img = Image.fromarray(arr)
        batch_tensors.append(preprocess(img))
        times_list.append(min(end_sec-0.001,start_sec + (frame_idx / index_fps)))
        frame_idx += 1

        if len(batch_tensors) >= CLIP_BATCH_SIZE:
            flush_batch(batch_tensors)
            batch_tensors.clear()
            if frame_idx % (CLIP_BATCH_SIZE * 5) == 0:
                print(f"       ... Indexed {frame_idx}/{est_frames} frames")

    if batch_tensors:
        flush_batch(batch_tensors)
        batch_tensors.clear()

    proc.wait()
    err_file.seek(0)
    stderr_out = err_file.read().decode("utf-8", errors="replace")
    err_file.close()
    proc.stdout.close()

    if proc.returncode != 0 or not feats_cpu:
        del clip_model
        clear_cuda_memory()
        raise RuntimeError(f"ဗီဒီယိုမှ Frame များ ဖတ်ယူ၍မရပါ:\n{stderr_out}")

    all_feats = torch.cat(feats_cpu, dim=0)
    all_times = torch.tensor(times_list, dtype=torch.float32)

    torch.save({"times": all_times, "features": all_feats}, cache_path + ".tmp")
    os.replace(cache_path + ".tmp", cache_path)
    print(f"    -> Index ပြီးစီးပြီး Cache သိမ်းပြီး ({len(times_list)} frames): {os.path.basename(cache_path)}")
    return all_times.numpy(), all_feats.float(), clip_model


def encode_beat_texts(beats, device, clip_model=None):
    """Encode dual visual prompts per beat, average normalized vectors, then free GPU."""
    if clip_model is None:
        clip_model, _, _ = open_clip.create_model_and_transforms(
            CLIP_MODEL_NAME, pretrained=CLIP_PRETRAINED, device=device
        )
        clip_model.eval()
    tokenizer = open_clip.get_tokenizer(CLIP_MODEL_NAME)

    prompts_a, prompts_b = [], []
    for b in beats:
        pa, pb = make_visual_prompts(b["text"])
        prompts_a.append(pa)
        prompts_b.append(pb)

    def encode_list(p_list):
        out = []
        for i in range(0, len(p_list), CLIP_BATCH_SIZE):
            tokens = tokenizer(p_list[i:i + CLIP_BATCH_SIZE]).to(device)
            with torch.no_grad():
                if device == "cuda":
                    with torch.amp.autocast("cuda", dtype=torch.float16):
                        tf = clip_model.encode_text(tokens)
                else:
                    tf = clip_model.encode_text(tokens)
                tf = tf.float()
                tf /= tf.norm(dim=-1, keepdim=True).clamp(min=1e-6)
            out.append(tf.cpu())
        return torch.cat(out, dim=0)

    fa = encode_list(prompts_a)
    fb = encode_list(prompts_b)
    combined = 0.65 * fa + 0.35 * fb
    combined /= combined.norm(dim=-1, keepdim=True).clamp(min=1e-6)

    del clip_model
    clear_cuda_memory()
    return combined


def align_beats_dp(beats, text_feats, frame_times, frame_feats, start_sec, end_sec, total_audio_dur):
    """
    Vectorized Global Dynamic Programming (DP) Timeline-Guided Visual Alignment.
    - Uses temporal smoothing over neighbor frames so blurry/transition frames don't distort matches.
    - Monotonic alignment with time and text/image similarity.
    - Respects optional [MM:SS] anchor tags if provided in script.txt.
    """
    M = len(beats)
    N = len(frame_times)
    if M == 0 or N == 0:
        raise RuntimeError("Alignment လုပ်ရန် Beat သို့မဟုတ် Movie Frame မရှိပါ။")

    sim = torch.matmul(text_feats, frame_feats.T).numpy()
    # Temporal smoothing across neighboring frames (0.2*prev + 0.6*curr + 0.2*next)
    if N >= 3:
        sim_smooth = sim.copy()
        sim_smooth[:, 1:-1] = 0.2 * sim[:, :-2] + 0.6 * sim[:, 1:-1] + 0.2 * sim[:, 2:]
    else:
        sim_smooth = sim

    range_dur = max(1e-3, end_sec - start_sec)
    frame_prog = (frame_times - start_sec) / range_dur

    anchor_points = [(0.0, start_sec)]
    for b in beats:
        if b["anchor_sec"] is not None:
            a_t = max(start_sec, min(end_sec, b["anchor_sec"]))
            if b["start"] > anchor_points[-1][0] + 0.01:
                anchor_points.append((b["start"], a_t))
            else:
                anchor_points[-1] = (b["start"], a_t)
    if anchor_points[-1][0] < total_audio_dur - 0.01:
        anchor_points.append((total_audio_dur, end_sec))

    expected_times = np.zeros(M, dtype=np.float64)
    a_x = np.array([p[0] for p in anchor_points], dtype=np.float64)
    a_y = np.array([p[1] for p in anchor_points], dtype=np.float64)
    for i, b in enumerate(beats):
        mid_t = 0.5 * (b["start"] + b["end"])
        expected_times[i] = float(np.interp(mid_t, a_x, a_y))
    expected_prog = (expected_times - start_sec) / range_dur

    score = sim_smooth - TIMELINE_PENALTY * np.abs(frame_prog[None, :] - expected_prog[:, None])

    has_user_anchors = any(b["anchor_sec"] is not None for b in beats)
    if has_user_anchors:
        for i in range(M):
            exp_t = expected_times[i]
            far_mask = np.abs(frame_times - exp_t) > 35.0
            score[i, far_mask] -= 0.15

    for i, b in enumerate(beats):
        if b["anchor_sec"] is not None:
            # Anchor marks the start of this beat, not a loose narrative hint.
            nearest = int(np.argmin(np.abs(frame_times - b["anchor_sec"])))
            score[i, :] -= 1e6
            score[i, nearest] += 1e6
    min_step = 0
    avg_step = max(2.0, N / max(1, M))
    max_step = max(12, min(N - 1, int(round(avg_step * 6.0))))

    dp = np.full((M, N), -1e9, dtype=np.float64)
    parent = np.full((M, N), -1, dtype=np.int32)
    dp[0, :] = score[0, :]

    # O(M*N) monotonic alignment with unrestricted forward jumps and repeat penalty.
    j_idx = np.arange(N, dtype=np.int32)
    for i in range(1, M):
        prev = dp[i-1]
        pref = np.maximum.accumulate(prev)
        arg = np.maximum.accumulate(np.where(prev == pref, j_idx, 0))
        best_val = prev - 0.035
        best_par = j_idx.copy()
        if N > 1:
            better = pref[:-1] > best_val[1:]
            best_val[1:] = np.where(better, pref[:-1], best_val[1:])
            best_par[1:] = np.where(better, arg[:-1], best_par[1:])
        dp[i] = best_val + score[i]
        parent[i] = best_par

    best_last = int(np.argmax(dp[M - 1]))
    chosen = [0] * M
    curr = best_last
    for i in range(M - 1, -1, -1):
        chosen[i] = curr
        curr = int(parent[i, curr]) if i > 0 and parent[i, curr] >= 0 else max(0, curr - min_step)

    if N > 1:
        consec_sim = (frame_feats[:-1] * frame_feats[1:]).sum(dim=-1).numpy()
    else:
        consec_sim = np.array([])

    aligned_plan = []
    for i, b in enumerate(beats):
        j = chosen[i]
        clip_start = float(frame_times[j])
        next_beat_start = float(frame_times[chosen[i + 1]]) if i + 1 < M else end_sec
        shot_end = min(end_sec, clip_start + b["duration"] * SPEED_FACTOR + 1.5)
        for k in range(j, min(N - 1, j + 8)):
            if consec_sim[k] < 0.72 and (frame_times[k + 1] - clip_start) >= 1.5:
                shot_end = float(frame_times[k + 1])
                break
        max_avail_end = min(end_sec, max(clip_start + 1.5, next_beat_start), max(clip_start + 1.5, shot_end))

        aligned_plan.append({
            **b,
            "movie_start": clip_start,
            "movie_max_end": max_avail_end,
            "clip_score": float(sim[i, j]),
            "needs_review": bool(sim[i,j] < FALLBACK_SCORE),
        })

    return aligned_plan


def source_filters(orig_w, orig_h):
    # Opaque replacement only in the lower source-caption strip selected by the user.
    # No watermark/brand detection or removal feature; source media must be authorized.
    if CONTENT_MODE!="original" and BURN_SUBTITLES and COVER_SOURCE_CAPTIONS:
        top=round(orig_h*SOURCE_CAPTION_TOP/100)//2*2
        h=max(2,min(orig_h-top,round(orig_h*SOURCE_CAPTION_HEIGHT/100))//2*2)
        return [f"[0:v]drawbox=x=0:y={top}:w=iw:h={h}:color=black:t=fill[v_source_caption]"],"[v_source_caption]"
    return [], "[0:v]"

def atomic_json(path, data):
    temp = str(path) + ".tmp"
    with open(temp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(temp, path)

def compute_clip_fingerprint(job):
    st = os.stat(job["movie_path"]) if job.get("visual","source")=="source" else None
    settings = {k:globals()[k] for k in ("VIDEO_QUALITY","FLIP_VIDEO","SPEED_FACTOR","ENABLE_COLOR_GRADE","ENABLE_ZOOM","ZOOM_MIN","ZOOM_MAX","OUTPUT_FORMAT","FIT_MODE","OUTPUT_FPS","OUTPUT_PROFILE","BURN_SUBTITLES","COVER_SOURCE_CAPTIONS","SOURCE_CAPTION_TOP","SOURCE_CAPTION_HEIGHT")}
    raw = {"version": 3, "source": os.path.abspath(job["movie_path"]), "mtime": st.st_mtime_ns if st else None, "size": st.st_size if st else None, "visual":job.get("visual","source"), "card":job.get("card_signature",""),
           "job": {k:job[k] for k in ("movie_start","movie_max_end","total_frames","motion_frames","fps","orig_w","orig_h","idx","encoder")}, "settings":settings}
    return hashlib.sha256(json.dumps(raw, sort_keys=True).encode()).hexdigest()

def clip_valid(path, frames, fps, width, height):
    try:
        res = run_ffmpeg(["ffprobe","-v","error","-select_streams","v:0","-show_entries","stream=nb_frames,width,height,duration","-of","json",path])
        v = json.loads(res.stdout)["streams"][0]
        return int(v["nb_frames"]) == frames and int(v["width"]) == width and int(v["height"]) == height and abs(float(v["duration"])-frames/fps) <= 2/fps
    except Exception:
        return False

def output_size(w,h):
    if PORTRAIT_WIDTH and OUTPUT_FORMAT=="9:16":return PORTRAIT_WIDTH,PORTRAIT_WIDTH*16//9
    sizes={"9:16":(1080,1920),"16:9":(1920,1080),"1:1":(1080,1080)} if OUTPUT_PROFILE!="custom" else {"9:16":(720,1280),"16:9":(1280,720),"1:1":(1080,1080)}
    return sizes.get(OUTPUT_FORMAT,(max(2,w//2*2),max(2,h//2*2)))

def resize_filter(w,h):
    if FIT_MODE == "cover":
        return f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1"
    return f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1"

def render_single_clip(job):
    """Render a frame-verified clip with optional creative effects and output sizing."""
    idx = job["idx"]
    out_path = job["out_path"]
    if job.get("skip_existing"):
        return idx, out_path, True

    if job.get("visual")=="card":
        from visuals import render_card
        w,h=output_size(job["orig_w"],job["orig_h"])
        card=render_card(out_path+".png",job["text"],CARD_TITLE,CARD_STYLE,w,h,job["idx"],job["total_scenes"])
        partial=out_path+".partial.mp4"
        fps=job["fps"]
        # Subtle motion via a deterministic pan-free fade in; text remains crisp and readable.
        dur=job["total_frames"]/fps
        fade=min(.20,dur/4)
        vf=f"fps={fps},fade=t=in:st=0:d={fade},setsar=1"
        run_ffmpeg(["ffmpeg","-y","-loop","1","-framerate",str(fps),"-i",str(card),"-vf",vf,"-frames:v",str(job["total_frames"]),"-an","-pix_fmt","yuv420p",*get_encoder_args(job["encoder"]),partial],desc="Original visual")
        if not clip_valid(partial,job["total_frames"],fps,w,h):raise RuntimeError("Original visual frame verification failed")
        os.replace(partial,out_path)
        return idx,out_path,False

    movie_path = job["movie_path"]
    orig_w = job["orig_w"]
    orig_h = job["orig_h"]
    fps = job["fps"]
    encoder = job["encoder"]
    clip_start = job["movie_start"]
    total_frames = job["total_frames"]
    motion_frames = job["motion_frames"]
    freeze_frames = total_frames - motion_frames
    zoom_in = (idx % 2 == 0)

    motion_dur = motion_frames / fps
    raw_read_dur = min(max(0.001, job["movie_max_end"] - clip_start), max(1/fps, motion_dur * SPEED_FACTOR))
    freeze_pad_sec = total_frames / fps + 1.0

    filter_parts, curr = source_filters(orig_w, orig_h)
    chain = [f"trim=duration={raw_read_dur:.4f}", "setpts=PTS-STARTPTS"]
    if FLIP_VIDEO:
        chain.append("hflip")
    if abs(SPEED_FACTOR - 1.0) > 1e-4:
        chain.append(f"setpts=PTS/{SPEED_FACTOR:.4f}")
    chain.append(f"fps={fps:.4f}")
    if ENABLE_COLOR_GRADE:
        chain.append("eq=contrast=1.04:saturation=1.06:brightness=0.01")

    if ENABLE_ZOOM:
        denom = max(1, motion_frames - 1)
        z_delta = ZOOM_MAX - ZOOM_MIN
        if zoom_in:
            z_expr = f"{ZOOM_MIN:.3f}+{z_delta:.3f}*min(1,on/{denom})"
        else:
            z_expr = f"{ZOOM_MAX:.3f}-{z_delta:.3f}*min(1,on/{denom})"
        chain.append(
            f"zoompan=z='{z_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={orig_w}x{orig_h}:fps={fps:.4f}"
        )

    out_w, out_h = output_size(orig_w, orig_h)
    chain.append(resize_filter(out_w,out_h))
    chain.append(f"tpad=stop_mode=clone:stop_duration={freeze_pad_sec:.3f}")

    filter_parts.append(f"{curr}{','.join(chain)}[v_clip]")
    filter_graph = ";".join(filter_parts)

    enc_args = get_encoder_args(encoder, is_final=False)
    partial = out_path + ".partial.mp4"
    cmd = [
        "ffmpeg", "-y", "-filter_complex_threads", "1",
        "-ss", f"{clip_start:.3f}",
        "-i", movie_path,
        "-filter_complex", filter_graph,
        "-map", "[v_clip]",
        "-frames:v", str(total_frames),
        "-an", "-pix_fmt", "yuv420p",
        *enc_args,
        partial
    ]
    run_ffmpeg(cmd, desc=f"Clip {idx + 1:04d}")
    if not clip_valid(partial, total_frames, fps, out_w, out_h):
        raise RuntimeError(f"Invalid or incomplete clip: {partial}")
    os.replace(partial, out_path)
    return idx, out_path, False


def caption_cfg():
    from common import DEFAULTS
    return {k:globals().get(k,v) for k,v in DEFAULTS.items()}

def logo_filter(idx,curr,w):
    width=max(16,min(LOGO_WIDTH,w//4))
    x=f"W-w-{LOGO_MARGIN_X}" if LOGO_POSITION=="top_right" else str(LOGO_MARGIN_X)
    return f"[{idx}:v]scale={width}:-1,format=rgba,colorchannelmixer=aa={LOGO_OPACITY/100:.2f}[logo];{curr}[logo]overlay={x}:{LOGO_MARGIN_Y}[v_logo]"

def append_caption_layer(parts,curr,cues,source_w,source_h,w,h,temp_dir,filename):
    from subtitles import panel_layout,copy_fonts,ass_file
    cfg=caption_cfg()
    y,ph=panel_layout(cfg,source_w,source_h,w,h)
    if SUBTITLE_PANEL:
        parts.append(f"{curr}drawbox=x=0:y={y}:w=iw:h={ph}:color=black:t=fill[v_caption_panel]")
        curr="[v_caption_panel]"
    ass=ass_file(os.path.join(temp_dir,filename),cues,cfg,w,h,(y,ph))
    fonts=copy_fonts(temp_dir)
    # Both are relative project-local paths with predictable filenames. Avoid drive-letter quoting.
    rel=os.path.relpath(ass,Path.cwd()).replace(os.sep,"/")
    parts.append(f"{curr}ass=filename='{rel}':fontsdir='{fonts}':shaping=complex[v_out]")
    return "[v_out]"

def render_layout_preview(movie_path, preview_time_str, temp_dir):
    """Render a fast 1-frame preview image showing Banner, Logo, and Sample Subtitle."""
    orig_w, orig_h, _, movie_dur = probe_video_info(movie_path)
    source_w,source_h=orig_w,orig_h
    t_sec = parse_time_str(preview_time_str)
    t_sec = 15.0 if t_sec is None else t_sec
    t_sec = max(0.0, min(t_sec, max(0.0, movie_dur - 1.0)))

    os.makedirs(temp_dir, exist_ok=True)
    from subtitles import SAMPLE_MY
    sample = SAMPLE_MY if SUBTITLE_MODE!="en" else "Sample subtitle preview"
    preview_cues=[{"start":0,"end":5000,"text":sample}]

    inputs = ["-ss", f"{t_sec:.3f}", "-i", movie_path]
    import caption_strip
    import portrait
    full=CONTENT_MODE!="original" and PORTRAIT_LAYOUT in portrait.FULL
    filter_parts, curr_v = ([], "[0:v]") if full else source_filters(orig_w, orig_h)
    pre_chain = []
    if FLIP_VIDEO:
        pre_chain.append("hflip")
    if ENABLE_COLOR_GRADE:
        pre_chain.append("eq=contrast=1.04:saturation=1.06:brightness=0.01")
    if ENABLE_ZOOM:
        z_mid = 0.5 * (ZOOM_MIN + ZOOM_MAX)
        zw = int(round(orig_w * z_mid))
        zh = int(round(orig_h * z_mid))
        pre_chain.append(f"scale={zw}:{zh},crop={orig_w}:{orig_h}:(iw-{orig_w})/2:(ih-{orig_h})/2")
    if pre_chain:
        filter_parts.append(f"{curr_v}{','.join(pre_chain)}[v_pre]")
        curr_v = "[v_pre]"

    orig_w, orig_h = output_size(orig_w, orig_h)
    if PORTRAIT_WIDTH:
        orig_w,orig_h=portrait.dimensions(PORTRAIT_WIDTH,PORTRAIT_LAYOUT)
    focus=None
    if full and PORTRAIT_LAYOUT=="speaker_9x16" and source_w/source_h>orig_w/orig_h:
        if os.environ.get("DN_QUICK_PREVIEW")=="1":
            from frame_preview import quick_focus
            try:
                focus=quick_focus(movie_path,t_sec,source_w,max(2,int(source_h*orig_w/orig_h)//2*2))
            except (ImportError,RuntimeError,OSError):
                focus=None
        else:
            import reframe
            data=reframe.landmarks(movie_path,t_sec,min(1.2,movie_dur-t_sec),Path(temp_dir)/"preview_faces.json")
            cw=max(2,int(source_h*orig_w/orig_h)//2*2)
            if data["samples"]:
                points=reframe.camera(data["samples"],source_w,cw,reframe.speech_windows("series",t_sec,1.2))
                focus=int(points[0][1])//2*2
    fit=caption_strip.fit(source_w,source_h,orig_w,orig_h,True,focus) if full else resize_filter(orig_w,orig_h)
    if PORTRAIT_WIDTH and PORTRAIT_LAYOUT in ("blur","contain","cover"):
        fit=portrait.fit(PORTRAIT_LAYOUT,orig_w,orig_h)
    filter_parts.append(f"{curr_v}{fit}[v_fit]")
    curr_v = "[v_fit]"
    input_idx = 1
    if os.path.isfile(BANNER_PATH):
        inputs.extend(["-i", BANNER_PATH])
        filter_parts.append(f"[{input_idx}:v]scale={orig_w}:{orig_h}[banner];{curr_v}[banner]overlay=0:0[v_banner]")
        curr_v = "[v_banner]"
        input_idx += 1

    if os.path.isfile(LOGO_PATH):
        inputs.extend(["-i", LOGO_PATH])
        filter_parts.append(logo_filter(input_idx,curr_v,orig_w))
        curr_v = "[v_logo]"
        input_idx += 1

    if BURN_SUBTITLES:
        if full:
            curr_v=caption_strip.layer(filter_parts,curr_v,preview_cues,source_w,source_h,orig_w,orig_h,temp_dir,caption_cfg())
        else:
            curr_v=append_caption_layer(filter_parts,curr_v,preview_cues,source_w,source_h,orig_w,orig_h,temp_dir,"preview_caption.ass")

    cmd = ["ffmpeg", "-y", "-filter_complex_threads", "1", *inputs]
    if filter_parts:
        cmd += ["-filter_complex", ";".join(filter_parts), "-map", curr_v]
    cmd += ["-frames:v", "1", "-q:v", "2", PREVIEW_IMAGE + ".partial.jpg"]
    run_ffmpeg(cmd, desc="Layout preview")
    os.replace(PREVIEW_IMAGE + ".partial.jpg", PREVIEW_IMAGE)

    print("=" * 64)
    print(f"Preview ပုံ ထုတ်ပြီးပါပြီ: {PREVIEW_IMAGE} (Movie @{format_elapsed(t_sec)})")
    print(f"- Output size: {orig_w}x{orig_h}")
    print(f"- Logo Pos  : {LOGO_POSITION} Margin X={LOGO_MARGIN_X}px, Y={LOGO_MARGIN_Y}px (Width={LOGO_WIDTH}px)")
    print(f"- Subtitles : FontSize={SUBTITLE_FONT_SIZE}, MarginV={SUBTITLE_MARGIN_V}")
    print("-> preview.jpg ကို ဖွင့်ကြည့်ပြီး စိတ်ကြိုက်ဖြစ်မှ ပုံမှန် Render ဆက်လုပ်နိုင်ပါသည်။")
    print("=" * 64)


def categorize_bgm_files(bgm_dir):
    """Organize BGM tracks into calm / sad / suspense buckets based on filename keywords."""
    if not bgm_dir or not os.path.isdir(bgm_dir):
        return {}, []
    all_bgm = sorted(
        glob.glob(os.path.join(bgm_dir, "*.wav")) + glob.glob(os.path.join(bgm_dir, "*.mp3"))
    )
    if not all_bgm:
        return {}, []

    if BGM_PREFER_LONG_TRACKS:
        long_bgm = [p for p in all_bgm if "2min" in os.path.basename(p).lower()]
        selected = long_bgm if long_bgm else all_bgm
    else:
        selected = all_bgm

    buckets = {"calm": [], "sad": [], "suspense": []}
    for p in selected:
        name = os.path.basename(p).lower()
        if any(k in name for k in ("sad", "erhu", "melancholy", "emotional", "cry")):
            buckets["sad"].append(p)
        elif any(k in name for k in ("suspense", "pipa", "tense", "action", "dark", "thriller")):
            buckets["suspense"].append(p)
        else:
            buckets["calm"].append(p)

    # Ensure every mood has a valid fallback
    fallback = buckets["calm"] or selected
    for mood in ("calm", "sad", "suspense"):
        if not buckets[mood]:
            buckets[mood] = fallback
    return buckets, selected


def classify_text_mood(text):
    words = re.findall(r"[a-z]+", text.lower())
    susp_hits = sum(1 for w in words if w in MOOD_KEYWORDS["suspense"])
    sad_hits = sum(1 for w in words if w in MOOD_KEYWORDS["sad"])
    if susp_hits >= 2 and susp_hits >= sad_hits:
        return "suspense"
    if sad_hits >= 2 and sad_hits > susp_hits:
        return "sad"
    return "calm"


def build_mood_bgm_timeline(aligned_segments, total_audio_dur):
    """Group narration into smooth mood blocks (>= BGM_MOOD_BLOCK_SEC) and merge identical adjacent moods."""
    blocks = []
    curr_start = 0.0
    curr_texts = []

    for seg in aligned_segments:
        curr_texts.append(seg["text"])
        if (seg["end"] - curr_start) >= BGM_MOOD_BLOCK_SEC:
            mood = classify_text_mood(" ".join(curr_texts))
            blocks.append({"mood": mood, "start": curr_start, "end": seg["end"]})
            curr_start = seg["end"]
            curr_texts = []

    if curr_texts or curr_start < total_audio_dur - 0.1:
        mood = classify_text_mood(" ".join(curr_texts)) if curr_texts else "calm"
        if blocks and (total_audio_dur - curr_start) < 12.0:
            blocks[-1]["end"] = total_audio_dur
        else:
            blocks.append({"mood": mood, "start": curr_start, "end": total_audio_dur})

    if not blocks:
        return [{"mood": "calm", "start": 0.0, "end": total_audio_dur}]

    # Merge adjacent blocks with identical mood for long smooth musical passages
    merged = [blocks[0]]
    for blk in blocks[1:]:
        if blk["mood"] == merged[-1]["mood"]:
            merged[-1]["end"] = blk["end"]
        else:
            merged.append(blk)
    merged[-1]["end"] = total_audio_dur
    return merged


def prepare_bgm_track(bgm_dir, temp_dir, aligned_segments, total_audio_dur):
    """
    Build either:
      1) Mood-matched BGM track (automatically switching calm / sad / suspense with smooth crossfades), OR
      2) Sequential crossfaded multi-BGM loop bed.
    Returns (bgm_path, needs_loop_bool).
    """
    buckets, selected = categorize_bgm_files(bgm_dir)
    if not selected:
        return None, False

    if BGM_MOOD_MATCHING and len(selected) >= 2:
        mood_blocks = build_mood_bgm_timeline(aligned_segments, total_audio_dur)
        mood_summary = " -> ".join(f"{b['mood']}({b['end'] - b['start']:.0f}s)" for b in mood_blocks[:8])
        if len(mood_blocks) > 8:
            mood_summary += f" ... (+{len(mood_blocks) - 8})"
        print(f"    -> ခံစားချက်အလိုက် BGM Mood ({len(mood_blocks)} ပိုင်း): {mood_summary}")

        bgm_out = os.path.join(temp_dir, "bgm_mood_track.wav")
        cf = BGM_CROSSFADE_SEC
        mood_counters = {"calm": 0, "sad": 0, "suspense": 0}
        inputs = []
        parts = []

        for i, blk in enumerate(mood_blocks):
            mood = blk["mood"]
            choices = buckets[mood]
            track = choices[mood_counters[mood] % len(choices)]
            mood_counters[mood] += 1

            seg_dur = max(cf + 1.0, blk["end"] - blk["start"])
            # Extend non-last segments by crossfade overlap so total duration remains exact
            extra = cf if i < len(mood_blocks) - 1 else 1.0
            inputs.extend(["-stream_loop", "-1", "-t", f"{seg_dur + extra:.3f}", "-i", track])
            parts.append(f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo[m{i}]")

        if len(mood_blocks) == 1:
            cmd = [
                "ffmpeg", "-y", *inputs,
                "-filter_complex", parts[0],
                "-map", "[m0]",
                "-c:a", "pcm_s16le",
                bgm_out
            ]
        else:
            curr = "[m0]"
            for i in range(1, len(mood_blocks)):
                nxt = f"[m{i}]"
                out = f"[m_cf_{i}]" if i < len(mood_blocks) - 1 else "[m_final]"
                parts.append(f"{curr}{nxt}acrossfade=d={cf}:c1=tri:c2=tri{out}")
                curr = out
            cmd = [
                "ffmpeg", "-y", *inputs,
                "-filter_complex", ";".join(parts),
                "-map", curr,
                "-c:a", "pcm_s16le",
                bgm_out
            ]
        run_ffmpeg(cmd, desc="Mood BGM generation")
        return bgm_out, False

    # Fallback: crossfade all selected BGM files sequentially & loop
    if len(selected) == 1:
        print(f"    -> BGM ဖိုင် ၁ ခု သုံးမည်: {os.path.basename(selected[0])}")
        return selected[0], True

    print(f"    -> BGM ဖိုင် {len(selected)} ခုကို Crossfade ဖြင့် ပေါင်းစပ်နေသည်...")
    bgm_bed_path = os.path.join(temp_dir, "bgm_bed_mixed.wav")
    inputs = []
    parts = []
    for i, p in enumerate(selected):
        inputs.extend(["-stream_loop", "-1", "-t", f"{max(8.0, total_audio_dur/len(selected)+BGM_CROSSFADE_SEC):.3f}", "-i", p])
        parts.append(f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo[bg{i}]")

    curr = "[bg0]"
    for i in range(1, len(selected)):
        nxt = f"[bg{i}]"
        out = f"[bgm_cf_{i}]" if i < len(selected) - 1 else "[bgm_final]"
        parts.append(f"{curr}{nxt}acrossfade=d={BGM_CROSSFADE_SEC}:c1=tri:c2=tri{out}")
        curr = out

    cmd = [
        "ffmpeg", "-y", *inputs,
        "-filter_complex", ";".join(parts),
        "-map", curr,
        "-c:a", "pcm_s16le",
        bgm_bed_path
    ]
    run_ffmpeg(cmd, desc="BGM crossfade bed")
    return bgm_bed_path, True


def cleanup_temp_files(temp_dir):
    """Remove bulky temporary render files after success while preserving lightweight movie_index_*.pt cache."""
    patterns = [
        "*_clip.mp4", "merged_silent.mp4", "bgm_mood_track.wav", "bgm_bed_mixed.wav",
        "voice_generated.wav", "voice_meta.json", "concat_list.txt",
        "render_manifest.json", "preview_sample.srt", "preview_caption.ass", "final_caption.ass"
    ]
    removed_bytes = 0
    removed_count = 0
    for pat in patterns:
        for fp in glob.glob(os.path.join(temp_dir, pat)):
            try:
                removed_bytes += os.path.getsize(fp)
                os.remove(fp)
                removed_count += 1
            except OSError:
                pass
    if removed_count > 0:
        print(f"    -> Temp ဖိုင် {removed_count} ခု ({removed_bytes / (1024 * 1024):.1f} MB) ရှင်းလင်းပြီး (Movie Index Cache ကို ချန်ထားသည်)")


def apply_config(path):
    from common import validated_settings
    # Each config starts with its own aspect ratio, even in a reused process.
    global PORTRAIT_WIDTH, PORTRAIT_LAYOUT
    PORTRAIT_WIDTH = PORTRAIT_LAYOUT = None
    settings = validated_settings(json.loads(Path(path).read_text(encoding="utf-8")), require_files=False)
    for k,v in settings.items():
        if k in globals():
            globals()[k] = v

def main():
    args = parse_cli_args()
    if args.config:
        apply_config(args.config)
    elif USE_BRAND_LOGO:
        from common import BRAND_LOGO
        globals()["LOGO_PATH"]=str(BRAND_LOGO)
    movie_path = args.movie or MOVIE_PATH
    script_path = args.script or SCRIPT_PATH
    final_video = args.output or FINAL_VIDEO
    start_str = args.start if args.start is not None else MOVIE_START_TIME
    end_str = args.end if args.end is not None else MOVIE_END_TIME
    allow_resume = AUTO_RESUME and (not args.no_resume)
    do_clean_temp = AUTO_CLEAN_TEMP and (not args.keep_temp)

    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise RuntimeError("FFmpeg and FFprobe are required on PATH.")
    if CONTENT_MODE!="original" and os.path.abspath(movie_path) == os.path.abspath(final_video):
        raise ValueError("Output cannot overwrite source video.")
    os.makedirs(TEMP_DIR, exist_ok=True)
    if CONTENT_MODE!="original" and not os.path.isfile(movie_path):
        print(f"Error: '{movie_path}' ဖိုင် မတွေ့ပါ!")
        sys.exit(1)

    # Fast 1-frame visual layout preview mode (Banner + Logo + Subtitle check)
    if args.preview is not None:
        if CONTENT_MODE=="original":
            from visuals import render_card
            text=Path(script_path).read_text(encoding="utf-8") if os.path.isfile(script_path) else "Your original review and commentary"
            w,h=output_size(1080,1920)
            preview_source=render_card(os.path.join(TEMP_DIR,"original_preview.png"),text,CARD_TITLE,CARD_STYLE,w,h)
            render_layout_preview(str(preview_source),"0",TEMP_DIR)
        else:
            render_layout_preview(movie_path, args.preview, TEMP_DIR)
        return

    if not os.path.exists(script_path):
        print(f"Error: '{script_path}' ဖိုင် မတွေ့ပါ!")
        sys.exit(1)

    load_ai()
    device = "cuda" if DEVICE_MODE != "cpu" and torch.cuda.is_available() else "cpu"
    encoder = "libx264" if ENCODER_MODE == "cpu" else probe_video_encoder()
    if CONTENT_MODE=="original":
        orig_w,orig_h=output_size(1080,1920);fps=OUTPUT_FPS;movie_dur=1.0
        start_str="0";end_str="1"
    else:
        orig_w, orig_h, fps, movie_dur = probe_video_info(movie_path)

    start_sec = parse_time_str(start_str) or 0.0
    end_sec = parse_time_str(end_str)
    if end_sec is None or end_sec > movie_dur:
        end_sec = movie_dur
    start_sec = max(0.0, start_sec)
    if not (start_sec < end_sec <= movie_dur):
        raise ValueError("Start/end range must lie within source duration and start before end.")
    fps = float(OUTPUT_FPS or fps)

    print("=" * 64)
    print(f"Device: {device} | Video Encoder: {encoder} | Workers: {RENDER_WORKERS} | Resume: {allow_resume}")
    print(f"Movie : {movie_path} ({orig_w}x{orig_h} @ {fps:.2f}fps, Total: {format_elapsed(movie_dur)})")
    print(f"Range : {format_elapsed(start_sec)} --> {format_elapsed(end_sec)}")
    print("=" * 64)

    # ----------------- STEP 1: GENERATE VOICEOVER & SRT -----------------
    t0 = time.time()
    print(f"\n[1/4] Kokoro AI ({VOICE_NAME}, {VOICE_SPEED}x) ဖြင့် Voiceover + SRT ဖန်တီးနေပါသည်...")
    with open(script_path, "r", encoding="utf-8") as f:
        raw_text = f.read()

    parsed_paragraphs = parse_script_with_anchors(raw_text)
    if not parsed_paragraphs:
        raise ValueError("Narration script is empty.")
    anchors = [x["anchor_sec"] for p in parsed_paragraphs for x in p if x["anchor_sec"] is not None]
    if CONTENT_MODE!="original" and (any(not start_sec <= t < end_sec for t in anchors) or anchors != sorted(anchors)):
        raise ValueError("Script anchors must be in ascending order within selected source range.")
    event("voice", 5, "Generating narration and subtitles")
    voice_path = os.path.join(TEMP_DIR, "voice_generated.wav")
    english_srt=os.path.join(TEMP_DIR,"subtitles_en.srt")
    aligned_segments, actual_audio_dur = generate_voiceover_and_srt(
        parsed_paragraphs, raw_text, voice_path, english_srt, TEMP_DIR, device, allow_resume=allow_resume
    )
    from subtitles import prepare
    cue_cfg=caption_cfg()
    subtitle_cues=prepare(cue_cfg,raw_text,aligned_segments,actual_audio_dur,english_srt,TEMP_DIR,
        use_reviewed=args.use_plan,force=args.no_resume,
        on_progress=lambda done,total:event("voice",10+12*done/max(1,total),f"Translating Myanmar subtitles {done}/{total}"))
    print(f"Subtitle mode: {SUBTITLE_MODE} — {len(subtitle_cues)} cues")
    beats = split_into_visual_beats(aligned_segments, MAX_VISUAL_BEAT_SEC)
    print(
        f"--> အဆင့် (1) ပြီးစီးပါပြီ | အသံကြာချိန်: {format_elapsed(actual_audio_dur)} "
        f"| စာကြောင်း: {len(aligned_segments)} ➔ Visual Beats: {len(beats)} "
        f"| ကြာချိန်: {format_elapsed(time.time() - t0)}"
    )

    # ----------------- STEP 2: FAST INDEXING & DP GLOBAL ALIGNMENT ------------
    t1 = time.time()
    print("\n[2/4] ဗီဒီယို Index စစ်ဆေးပြီး DP + CLIP ဖြင့် အသံနှင့်ရုပ် ကိုက်ညီအောင် တွဲစပ်နေပါသည်...")
    event("match",25,"Indexing and matching scenes")
    if CONTENT_MODE=="original":
        aligned_plan=[{**b,"visual":"card","movie_start":0.0,"movie_max_end":1.0,"clip_score":0.0,"needs_review":False} for b in beats]
        source_sig="original-only"
    else:
        frame_times, frame_feats, clip_model = build_or_load_movie_index(
            movie_path, start_sec, end_sec, TEMP_DIR, device, force_rebuild=args.no_cache
        )
        text_feats = encode_beat_texts(beats, device, clip_model=clip_model)
        aligned_plan = align_beats_dp(beats, text_feats, frame_times, frame_feats, start_sec, end_sec, actual_audio_dur)
        del clip_model
        clear_cuda_memory()
        st=os.stat(movie_path)
        source_sig=f"{os.path.abspath(movie_path)}|{st.st_size}|{st.st_mtime_ns}"
        for i,scene in enumerate(aligned_plan):
            scene["visual"]="card" if CONTENT_MODE=="mixed" and i%CARD_INTERVAL==0 else "source"
    plan_signature = hashlib.sha256(f"v2|{source_sig}|{CONTENT_MODE}|{CARD_INTERVAL}|{raw_text}|{start_sec}|{end_sec}|{VOICE_NAME}|{VOICE_SPEED}|{SENTENCE_PAUSE_SEC}|{PARAGRAPH_PAUSE_SEC}|{MAX_VISUAL_BEAT_SEC}|{INDEX_FPS}|{CLIP_MODEL_NAME}|{CLIP_PRETRAINED}|{TIMELINE_PENALTY}|{FALLBACK_SCORE}".encode()).hexdigest()
    if args.use_plan:
        reviewed = json.loads(Path(PLAN_PATH).read_text(encoding="utf-8"))
        if reviewed.get("signature") != plan_signature or len(reviewed["scenes"]) != len(aligned_plan):
            raise ValueError("Scene plan is outdated; generate a new plan and review again.")
        for i,(scene, edit) in enumerate(zip(aligned_plan, reviewed["scenes"])):
            if scene["text"]!=edit.get("text") or abs(float(scene["end"])-float(edit["end"]))>1/fps:
                raise ValueError("Narration timing changed; regenerate scene plan and sign off again.")
            visual=edit.get("visual",scene["visual"])
            if visual not in (("card",) if CONTENT_MODE=="original" else ("source",) if CONTENT_MODE=="source" else ("source","card")):
                raise ValueError(f"Scene {i+1}: invalid visual type.")
            scene["visual"]=visual
            if visual=="card":scene["movie_start"]=0.0;scene["movie_max_end"]=1.0
            else:
                t=float(edit["movie_start"])
                if not start_sec<=t<end_sec:raise ValueError(f"Scene {i+1} start is outside source range.")
                # Preserve the reviewed frame selection and bounds, not a new random match.
                scene.update(movie_start=t,movie_max_end=min(end_sec,max(t+.001,float(edit.get("movie_max_end",t+scene["duration"])))),needs_review=bool(edit.get("needs_review",False)))
    if not args.use_plan:
        from common import DEFAULTS,plan_basis
        basis_cfg={k:globals().get(k,v) for k,v in DEFAULTS.items()}
        basis_cfg["MOVIE_PATH"]=movie_path
        atomic_json(PLAN_PATH, {"signature":plan_signature,"basis":plan_basis(basis_cfg,raw_text),"scenes":aligned_plan})
    scores=[p["clip_score"] for p in aligned_plan if p["visual"]=="source"]
    avg_sim = float(np.mean(scores)) if scores else 0.0
    print(
        f"--> အဆင့် (2) ပြီးစီးပါပြီ | ပျမ်းမျှ CLIP Score: {avg_sim:.3f} "
        f"| ကြာချိန်: {format_elapsed(time.time() - t1)}"
    )

    if args.plan_only:
        event("planned",100,"Scene plan ready for review")
        return
    event("render",45,"Rendering individual scenes")
    # ----------------- STEP 3: PARALLEL FFMPEG CLIP RENDERING (WITH RESUME) ---
    t2 = time.time()
    manifest_path = os.path.join(TEMP_DIR, "render_manifest.json")
    prev_manifest = {}
    if allow_resume and os.path.exists(manifest_path):
        try:
            with open(manifest_path, "r", encoding="utf-8") as f:
                prev_manifest = json.load(f)
        except Exception:
            prev_manifest = {}

    jobs = []
    new_manifest = {}
    emitted_frames = 0
    accumulated_time = 0.0
    total_target_frames = max(1, int(round(actual_audio_dur * fps)))
    resumed_count = 0

    for idx, beat in enumerate(aligned_plan):
        if idx == len(aligned_plan) - 1:
            cum_target = total_target_frames
        else:
            cum_target = int(round(beat["end"] * fps))
        clip_frames = max(0, cum_target - emitted_frames)
        if clip_frames == 0:
            continue
        emitted_frames += clip_frames
        exact_dur = clip_frames / fps

        use_freeze = ENABLE_FREEZE_FRAME and (
            (exact_dur >= FREEZE_MIN_CLIP_DUR)
            or (accumulated_time >= FREEZE_INTERVAL_SEC and exact_dur >= 2.2)
        )
        freeze_frames = int(round(FREEZE_DURATION * fps)) if use_freeze else 0
        if freeze_frames > 0 and (clip_frames - freeze_frames) < int(round(1.0 * fps)):
            freeze_frames = 0
            use_freeze = False

        if use_freeze:
            accumulated_time = 0.0
        else:
            accumulated_time += exact_dur

        motion_frames = max(1, clip_frames - freeze_frames)
        idx = len(jobs)
        out_name = f"{idx + 1:04d}_clip.mp4"
        out_path = os.path.join(TEMP_DIR, out_name)

        job = {
            "idx": idx,
            "visual":beat.get("visual","source"),
            "text":beat["text"],"total_scenes":len(aligned_plan),
            "card_signature":hashlib.sha256(f"{beat['text']}|{CARD_TITLE}|{CARD_STYLE}|{len(aligned_plan)}|{idx}|{OUTPUT_PROFILE}".encode()).hexdigest(),
            "movie_path": movie_path,
            "out_path": out_path,
            "orig_w": orig_w,
            "orig_h": orig_h,
            "fps": fps,
            "encoder": encoder,
            "movie_start": beat["movie_start"],
            "movie_max_end": beat["movie_max_end"],
            "total_frames": clip_frames,
            "motion_frames": motion_frames,
            "freeze_sec": freeze_frames / fps,
            "clip_score": beat["clip_score"],
        }
        fp = compute_clip_fingerprint(job)
        job["fingerprint"] = fp
        new_manifest[out_name] = fp

        can_skip = (
            allow_resume
            and prev_manifest.get(out_name) == fp
            and os.path.exists(out_path)
            and clip_valid(out_path, clip_frames, fps, *output_size(orig_w, orig_h))
        )
        job["skip_existing"] = can_skip
        if can_skip:
            resumed_count += 1
        jobs.append(job)

    # Remove stale clip files from any longer previous run
    valid_names = set(new_manifest.keys())
    for stale in glob.glob(os.path.join(TEMP_DIR, "*_clip.mp4")):
        if os.path.basename(stale) not in valid_names:
            try:
                os.remove(stale)
            except OSError:
                pass

    completed_manifest = {j["out_path"].split(os.sep)[-1]:j["fingerprint"] for j in jobs if j["skip_existing"]}
    atomic_json(manifest_path, completed_manifest)

    print(
        f"\n[3/4] Clip {len(jobs)} ခု Render လုပ်နေပါသည် "
        f"(Resume ကျော်ပြီးသား: {resumed_count} | အသစ် Render: {len(jobs) - resumed_count})..."
    )

    rendered_paths = [None] * len(jobs)
    done_count = 0
    with ThreadPoolExecutor(max_workers=max(1, RENDER_WORKERS)) as ex:
        futures = {ex.submit(render_single_clip, job): job for job in jobs}
        for fut in as_completed(futures):
            job = futures[fut]
            idx, out_path, _ = fut.result()
            rendered_paths[idx] = out_path
            done_count += 1
            completed_manifest[os.path.basename(out_path)] = job["fingerprint"]
            atomic_json(manifest_path, completed_manifest)
            event("render",45+40*done_count/max(1,len(jobs)),f"Rendered {done_count}/{len(jobs)} scenes")
            if done_count % 10 == 0 or done_count == len(jobs):
                print(
                    f"    [{done_count:03d}/{len(jobs):03d}] Done "
                    f"(Last: @{job['movie_start']:.1f}s | Freeze:{job['freeze_sec']:.1f}s | Sim:{job['clip_score']:.2f})"
                )

    print(
        f"--> အဆင့် (3) ပြီးစီးပါပြီ | စုစုပေါင်း Frames: {emitted_frames} "
        f"({emitted_frames / fps:.2f}s) | ကြာချိန်: {format_elapsed(time.time() - t2)}"
    )

    # ----------------- STEP 4: COMPOSITING (BANNER + LOGO + SRT + MOOD BGM) ---
    t3 = time.time()
    event("compose",86,"Compositing subtitles, logo and narration")
    print("\n[4/4] Banner + Logo + Portrait Subtitles + Mood-Ducked BGM များ အချောသပ် ပေါင်းထည့်နေပါသည်...")

    concat_txt = os.path.join(TEMP_DIR, "concat_list.txt")
    with open(concat_txt, "w", encoding="utf-8") as f:
        for cp in rendered_paths:
            abs_p = os.path.basename(cp)
            f.write(f"file '{abs_p}'\n")

    merged_silent = os.path.join(TEMP_DIR, "merged_silent.mp4")
    run_ffmpeg(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", concat_txt, "-c", "copy", merged_silent],
        desc="Concat clips"
    )

    inputs = ["-i", merged_silent, "-i", voice_path]
    filter_parts = []
    source_w,source_h=orig_w,orig_h
    orig_w, orig_h = output_size(orig_w, orig_h)
    curr_v = "[0:v]"
    input_idx = 2

    if os.path.isfile(BANNER_PATH):
        inputs.extend(["-i", BANNER_PATH])
        filter_parts.append(
            f"[{input_idx}:v]scale={orig_w}:{orig_h}[banner];"
            f"{curr_v}[banner]overlay=0:0[v_banner]"
        )
        curr_v = "[v_banner]"
        input_idx += 1

    if os.path.isfile(LOGO_PATH):
        inputs.extend(["-i", LOGO_PATH])
        filter_parts.append(logo_filter(input_idx,curr_v,orig_w))
        curr_v = "[v_logo]"
        input_idx += 1

    if BURN_SUBTITLES:
        curr_v=append_caption_layer(filter_parts,curr_v,subtitle_cues,source_w,source_h,orig_w,orig_h,TEMP_DIR,"final_caption.ass")

    bgm_track, needs_loop = prepare_bgm_track(BGM_DIR, TEMP_DIR, aligned_segments, actual_audio_dur)
    # A very short (or silent test) input can make FFmpeg loudnorm emit non-finite
    # samples; use a bounded limiter instead of a three-second loudness estimate.
    voice_norm = ("aresample=48000,aformat=channel_layouts=stereo,loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000"
                  if actual_audio_dur >= 3.0 else "aresample=48000,aformat=channel_layouts=stereo,alimiter=limit=0.85:latency=1")
    if bgm_track:
        if needs_loop:
            inputs.extend(["-stream_loop", "-1", "-i", bgm_track])
        else:
            inputs.extend(["-i", bgm_track])

        if BGM_USE_DUCKING:
            filter_parts.append(
                f"[1:a]{voice_norm},asplit=2[v_main][v_sc];"
                f"[{input_idx}:a]aresample=48000,aformat=channel_layouts=stereo,"
                f"volume={BGM_VOLUME},highpass=f=80,lowpass=f=11000[bgm_eq];"
                f"[bgm_eq][v_sc]sidechaincompress=threshold=0.02:ratio=6:attack=40:release=300:makeup=1[bgm_duck];"
                f"[v_main][bgm_duck]amix=inputs=2:duration=first:dropout_transition=2:normalize=0,"
                f"alimiter=limit=0.95[a_out]"
            )
        else:
            filter_parts.append(
                f"[1:a]{voice_norm}[v_main];"
                f"[{input_idx}:a]aresample=48000,aformat=channel_layouts=stereo,volume={BGM_VOLUME * 0.45:.3f}[bgm_low];"
                f"[v_main][bgm_low]amix=inputs=2:duration=first:dropout_transition=2:normalize=0,"
                f"alimiter=limit=0.95[a_out]"
            )
        curr_a = "[a_out]"
    else:
        filter_parts.append(f"[1:a]{voice_norm}[a_out]")
        curr_a = "[a_out]"

    v_map = curr_v if curr_v != "[0:v]" else "0:v"
    final_enc = get_encoder_args(encoder, is_final=True)

    partial_video = str(final_video) + ".partial.mp4"
    cmd_final = ["ffmpeg", "-y", "-filter_complex_threads", "1", *inputs]
    if filter_parts:
        cmd_final += ["-filter_complex", ";".join(filter_parts)]
    cmd_final += [
        "-map", v_map, "-map", curr_a,
        *final_enc, "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart",
        "-shortest",
        partial_video
    ]
    run_ffmpeg(cmd_final, desc="Final compositing")
    _, _, _, out_dur = probe_video_info(partial_video)
    if abs(out_dur-actual_audio_dur) > max(0.25,3/fps):
        raise RuntimeError(f"Output duration mismatch: {out_dur:.2f}s vs narration {actual_audio_dur:.2f}s")
    os.replace(partial_video, final_video)
    out_mb = os.path.getsize(final_video) / (1024 * 1024)

    if do_clean_temp:
        cleanup_temp_files(TEMP_DIR)

    event("complete",100,"Video exported")
    print("\n" + "=" * 64)
    print(f"အားလုံး အချောသပ် ပြီးစီးပါပြီ: {final_video} ({out_mb:.1f} MB)")
    print(f"- Encoder                  : {encoder}")
    print(f"- Voiceover ကြာချိန်       : {format_elapsed(actual_audio_dur)}")
    print(f"- Final Video ကြာချိန်     : {format_elapsed(out_dur)}")
    print(f"- အဆင့် (4) FFmpeg ပေါင်းချိန် : {format_elapsed(time.time() - t3)}")
    print(f"- အစအဆုံး စုစုပေါင်း ကြာချိန်   : {format_elapsed(time.time() - total_start)}")
    print("=" * 64)


if __name__ == "__main__":
    main()
