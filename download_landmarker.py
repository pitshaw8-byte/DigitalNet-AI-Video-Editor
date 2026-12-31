"""Fetch the MediaPipe model used by the optional speaker tracker."""
import hashlib
from pathlib import Path
from urllib.request import urlopen

URL = "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task"
EXPECTED = "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff"
target = Path(__file__).resolve().parent / "assets" / "face_landmarker.task"

if __name__ == "__main__":
    if target.exists():
        data = target.read_bytes()
    else:
        with urlopen(URL, timeout=60) as response:
            data = response.read(5_000_000)
    if hashlib.sha256(data).hexdigest() != EXPECTED:
        raise SystemExit("Unexpected face model. Check the file and download source.")
    if not target.exists():
        with target.open("xb") as output:
            output.write(data)
    print("Face Landmarker model verified.")
