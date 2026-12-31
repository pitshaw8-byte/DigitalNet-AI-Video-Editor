from pathlib import Path
import subprocess,json,argparse
import win_runtime
import numpy as np
import subtitles


def verify(video,voice,srt):
    def decode(path):
        return np.frombuffer(subprocess.check_output(["ffmpeg","-v","error","-xerror","-i",str(path),"-vn","-ac","1","-ar","16000","-f","f32le","-"]),dtype="<f4")
    for path in (video,voice):
        length=float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",str(path)]))
        if not 0<length<=30:raise ValueError("Use clips of up to 30 seconds for this diagnostic.")
    subprocess.run(["ffmpeg","-v","error","-xerror","-i",str(video),"-f","null","-"],check=True)
    data=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_entries","stream=codec_name,width,height,duration:format=duration","-of","json",str(video)]))
    print(data)
    if [s["codec_name"] for s in data["streams"]]!=["h264","aac"]:raise ValueError("Expected H.264 and AAC.")
    src,dst=decode(voice),decode(video)
    if not np.any(src) or not np.any(dst):raise ValueError("No signal to compare.")
    # Test recording is short. Use FFT to measure relative offset after AAC encoding.
    n=1<<(len(src)+len(dst)-1).bit_length()
    corr=np.fft.irfft(np.fft.rfft(dst,n)*np.conj(np.fft.rfft(src,n)),n)
    shift=int(corr.argmax())
    if shift>n//2:shift-=n
    score=float(corr.max()/(np.linalg.norm(src)*np.linalg.norm(dst)))
    print("Correlation %.4f, MP3 to MP4 delay %.2f ms"%(score,shift/16))
    if not (abs(shift)<640 and score>.94):raise ValueError("Audio delay or correlation outside test limits.")
    active=np.flatnonzero(abs(dst)>10**(-42/20))
    if not active.size:raise ValueError("No signal above -42 dBFS.")
    cues=subtitles.parse_srt(srt.read_text(encoding="utf8"),True,len(dst)/16000)
    errors=(cues[0]["start"]-active[0]/16,cues[-1]["end"]-active[-1]/16)
    print("Subtitle offset relative to -42 dB: %.2f ms, %.2f ms"%errors)
    if max(map(abs,errors))>80:raise ValueError("Caption edges outside 80 ms tolerance.")
    print("PASS")

if __name__=="__main__":
    parser=argparse.ArgumentParser(description="Check a short H.264/AAC sample against its isolated narration and Myanmar SRT (up to 30 seconds).")
    for field in ("video","voice","srt"):parser.add_argument(field,type=Path)
    args=parser.parse_args()
    verify(args.video,args.voice,args.srt)
