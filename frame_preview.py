"""Read-only layout previews. Never start a project job or write into its working directory."""
import json
import subprocess
import sys
import tempfile
import threading
from functools import lru_cache
from pathlib import Path

from common import parse_time, validated_settings

ROOT = Path(__file__).resolve().parent
_slots = threading.BoundedSemaphore(2)


def _stamp(path):
    stat = path.stat()
    return str(path), stat.st_size, stat.st_mtime_ns


def _final_at(project, cfg, seconds):
    """Use the actual rendered pixels only when the saved layout still matches."""
    root = project / "series"
    manifest = root / "series.json"
    if not manifest.is_file() or cfg["CONTENT_MODE"] != "source":
        return None
    try:
        m = json.loads(manifest.read_text("utf8"))
        saved = validated_settings(m["settings"])
        if saved != cfg:
            return None
        source = m["source"]
        if _stamp(Path(cfg["MOVIE_PATH"])) != (source["path"],source["size"],source["mtime_ns"]):
            return None
        for p in m["parts"]:
            if p["start"] <= seconds < p["end"] and p.get("output"):
                n = int(p["number"])
                video = root / f"Part_{n:02d}" / f"Movie_Recap_Part_{n:02d}.mp4"
                fp = p["output_fingerprint"]
                if (p.get("output_layout") == cfg.get("PORTRAIT_LAYOUT")
                        and _stamp(video) == (fp["path"],fp["size"],fp["mtime_ns"])):
                    return video, seconds - p["start"]
    except (ValueError, TypeError, KeyError, OSError):
        pass
    return None


@lru_cache(maxsize=12)
def _image(key, config, seconds, script, files, final):
    if final:
        try:
            result = subprocess.run(["ffmpeg","-v","error","-threads","2","-ss",str(seconds),
                "-i",final,"-frames:v","1","-q:v","2","-f","image2pipe","-vcodec","mjpeg","-"],
                capture_output=True, check=True, timeout=12)
            if result.stdout.startswith(b"\xff\xd8"):
                return result.stdout
        except (OSError, subprocess.SubprocessError):
            pass
        raise ValueError("Could not read the exported frame.")
    with tempfile.TemporaryDirectory(prefix="dn-frame-") as tmp:
        folder = Path(tmp)
        (folder/"layout.json").write_text(config, encoding="utf8")
        if script:
            (folder/"narration.txt").write_text(script, encoding="utf8")
        import os
        subprocess.run([sys.executable,str(ROOT/"engine.py"),"--config","layout.json","--preview",str(seconds)],
                       cwd=folder, env=dict(os.environ,DN_QUICK_PREVIEW="1",PYTHONUTF8="1"),
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, check=True, timeout=35)
        return (folder/"preview.jpg").read_bytes()


def frame(project, body):
    seconds = parse_time(body.get("preview_time")) or 0
    cfg = validated_settings(body["settings"])
    script = ""
    if cfg["CONTENT_MODE"] == "original":
        script = str(body.get("script", ""))[:500000]
    elif not cfg["MOVIE_PATH"] or not Path(cfg["MOVIE_PATH"]).is_file():
        raise ValueError("Choose an existing video file.")
    files = tuple(_stamp(Path(cfg[k])) for k in ("MOVIE_PATH","LOGO_PATH","BANNER_PATH")
                  if cfg[k] and Path(cfg[k]).is_file() and (k != "MOVIE_PATH" or cfg["CONTENT_MODE"] != "original"))
    config = json.dumps(cfg,sort_keys=True,ensure_ascii=False)
    with _slots:
        ready = _final_at(project,cfg,seconds)
        if ready:
            video, local = ready
            try:
                return _image(project.name,config,local,"",files+(_stamp(video),),str(video))
            except (OSError, ValueError, subprocess.SubprocessError):
                pass
        return _image(project.name,config,seconds,script,files,None)


def quick_focus(source, seconds, width, crop):
    """Use one local YuNet detection for an unsaved layout. Full exports use speaker tracking."""
    import reframe
    import cv2
    cv2.setNumThreads(1)
    cap = cv2.VideoCapture(str(source))
    try:
        if seconds:
            cap.set(cv2.CAP_PROP_POS_MSEC, seconds * 1000)
        ok, img = cap.read()
        if not ok:
            return None
        detector = cv2.FaceDetectorYN.create(str(ROOT/"assets/yunet.onnx"),"", (512,288), .66)
        _, faces = detector.detect(cv2.resize(img,(512,288)))
        if faces is None:
            return None
        x, _, w, _ = max(faces, key=lambda face: face[2]*face[3]*face[-1])[:4]
        return int(min(width-crop,max(0,(x+w/2)*width/512-crop/2)))//2*2
    except cv2.error:
        return None
    finally:
        cap.release()

