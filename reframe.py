"""Active speaker crop. All measurements are local, without identifying faces."""
from pathlib import Path
import sys,os,math,json,hashlib
BASE=Path(__file__).resolve().parent
LIB=BASE/'runtime-local'/'reframe'
if str(LIB) not in sys.path:sys.path.insert(0,str(LIB))
import numpy as np

def key(source,start,duration):
    st=Path(source).stat()
    return [str(source),st.st_size,st.st_mtime_ns,start,duration,1]

def landmarks(source,start,duration,cache,notify=None):
    signature=key(source,start,duration)
    if cache.exists():
        data=json.loads(cache.read_text('utf8'))
        if data['key']==signature:return data
    import cv2,mediapipe as mp
    cv2.setNumThreads(1)
    yun=cv2.FaceDetectorYN.create(str(BASE/'assets/yunet.onnx'),'',(512,288),.66)
    v=mp.tasks.vision
    opt=v.FaceLandmarkerOptions(base_options=mp.tasks.BaseOptions(model_asset_path=str(BASE/'assets/face_landmarker.task')),num_faces=1,min_face_detection_confidence=.37,min_face_presence_confidence=.42)
    cap=cv2.VideoCapture(str(source))
    if not cap.isOpened():raise ValueError("Cannot decode video for Auto Reframe.")
    rate=cap.get(cv2.CAP_PROP_FPS) or 30
    if start:cap.set(cv2.CAP_PROP_POS_MSEC,start*1000)
    prev=None; samples=[];prevdiff=0;last=-1;lastnotify=-1
    try:
        with v.FaceLandmarker.create_from_options(opt) as det:
            for i in range(math.ceil(duration*rate)):
                ok,img=cap.read()
                if not ok:break
                t=cap.get(cv2.CAP_PROP_POS_MSEC)/1000-start
                if t<0 or (samples and t<last):t=i/rate
                if t>=duration:break
                thumb=cv2.resize(img,(48,27))
                diff=0 if prev is None else cv2.mean(cv2.absdiff(thumb,prev))
                if prev is not None:diff=sum(diff[:3])/3
                cut=i==0 or diff>49 or (diff>21 and diff>prevdiff*2.9)
                prev=thumb;prevdiff=diff
                if not cut and t-last<.15:continue
                last=t
                if notify and int(t/10)>lastnotify:
                    lastnotify=int(t/10);notify(t/duration)
                small=cv2.resize(img,(512,288))
                rows=yun.detect(small)[1]
                faces=[]
                if rows is not None:
                    rows=sorted(rows,key=lambda a:a[3]*a[-1],reverse=True)
                    for r in rows[:4]:
                        x,y,b,h=map(float,r[:4])
                        if h<19 or h<rows[0][3]*.36:continue
                        cx=x+b/2;cy=y+h/2;gap=None
                        # Per-face ROI keeps the mouth measurable in wide two-shots.
                        if len(rows)>1:
                            side=2.08*max(b,h)
                            scale=192/side
                            crop=cv2.warpAffine(small,np.float32([[scale,0,96-cx*scale],[0,scale,96-cy*scale]]),(192,192),borderMode=cv2.BORDER_REPLICATE)
                            res=det.detect(mp.Image(image_format=mp.ImageFormat.SRGB,data=cv2.cvtColor(crop,cv2.COLOR_BGR2RGB))).face_landmarks
                            if res:
                                f=res[0]
                                def dist(a,b):return math.hypot(f[a].x-f[b].x,f[a].y-f[b].y)
                                if abs(f[1].x-.5)<.24:
                                    gap=round(min(.9,dist(13,14)/max(.05,dist(61,291))),4)
                        faces.append([round(cx/512,5),round(cy/288,5),round(b/512,5),round(h/288,5),gap,round(float(r[-1]),3)])
                samples.append([round(t,5),bool(cut),faces])
    finally:cap.release()
    if last<duration-.65 or not samples:raise ValueError(f"Auto Reframe analysis stopped at {last:.1f}s of {duration:.1f}s")
    data=dict(key=signature,samples=samples)
    cache.parent.mkdir(exist_ok=True,parents=True)
    tmp=cache.with_suffix('.tmp');tmp.write_text(json.dumps(data,separators=(',',':')),'utf8');tmp.replace(cache)
    return data



def speech_windows(root,start,duration):
    from bisect import bisect_right
    import re
    f=Path(root)/'transcript_auto.srt'
    if not f.is_file():return lambda t:True
    def secs(s):
        a,b,c,d=map(int,re.split('[:,.]',s))
        return 3600*a+60*b+c+d/1000-start
    pairs=sorted((secs(a)-.12,secs(b)+.12) for a,b in re.findall(r'(\d+:\d\d:\d\d[,.]\d{3}) --> (\d+:\d\d:\d\d[,.]\d{3})',f.read_text('utf-8-sig')))
    starts=[a for a,b in pairs]
    def speaking(t):
        i=bisect_right(starts,t)-1
        return not pairs or i>=0 and t<=pairs[i][1]
    return speaking

def shot_path(shot,span,speaking):
    """Associate short tracks within one shot and score speech over a sliding window."""
    tracks=[];frames=[]
    for t,_,faces in shot:
        current={}
        for f in faces:
            x,y,w,h,gap,conf=f
            candidates=[]
            for i,track in enumerate(tracks):
                last,old=track[-1]
                if i in current or t-last>.63:continue
                cost=math.hypot((x-old[0])/max(.065,w),(y-old[1])/max(.12,h))+.65*abs(math.log(h/old[3]))
                if cost<1.2:candidates.append((cost,i))
            if candidates:k=min(candidates)[1]
            else:k=len(tracks);tracks.append([])
            tracks[k].append((t,f));current[k]=f
        frames.append(current)
    path=[];lock=None;changed=-10
    for (t,_,_),current in zip(shot,frames):
        best=-1;target=None
        for i,f in current.items():
            x,y,w,h,gap,conf=f
            nearby=[a[4] for when,a in tracks[i] if t-.4<=when<=t+.42 and a[4] is not None]
            motion=0.
            if len(nearby)>=2:
                motion=min(1,(max(nearby)-min(nearby))*4.8)*.68+min(1,max(nearby)*3)*.32
            score=.85*math.sqrt(h)+.13*conf-.1*abs(x-.5)+motion*(1 if speaking(t) else .19)
            if len(tracks[i])==1:score-=.26
            if i==lock:score+=.23+(.66 if t-changed<.67 else 0)
            if score>best:target=i;best=score
        if target is None:
            path.append(None);continue
        if target!=lock:lock=target;changed=t
        f=current[lock];x=f[0]
        # Keep both speakers when they fit with room for the sides of the head.
        if len(current)==2:
            left=min(a[0]-.65*a[2] for a in current.values())
            right=max(a[0]+.65*a[2] for a in current.values())
            if right-left<span*.95:x=(left+right)/2
        path.append(x)
    known=[i for i,x in enumerate(path) if x is not None]
    if not known:return [.5]*len(shot)
    # Hold during occlusions. Never blend moves across an edit.
    x=path[known[0]]
    for i,p in enumerate(path):
        if p is not None:x=p
        path[i]=x
    stable=[]
    for i,p in enumerate(path):
        median=float(np.median(path[max(i-1,0):i+2]))
        if stable and abs(median-stable[-1])<span*.042:median=stable[-1]
        stable.append(median)
    return stable

def camera(samples,sw,cw,speaking):
    span=cw/sw;starts=[0]+[i for i in range(1,len(samples)) if samples[i][1]]+[len(samples)]
    points=[]
    for a,b in zip(starts,starts[1:]):
        shot=samples[a:b];xs=shot_path(shot,span,speaking)
        for j,((t,cut,_),x) in enumerate(zip(shot,xs)):
            x=min(sw-cw,max(0,sw*x-cw/2))
            if j:
                t0,x0=points[-1]
                if abs(x-x0)>3:
                    steps=max(1,round((t-t0)*30))
                    for k in range(1,steps):
                        r=k/steps
                        points.append((t0+(t-t0)*r,x0+(x-x0)*r*r*(3-2*r)))
            points.append((t,x))
    return points

def filter_prefix(source,start,duration,root,sw,sh,w,h,cache_dir,notify):
    if sw/sh<=w/h:return '',None
    data=landmarks(source,start,duration,Path("cache/faces_v1.json"),notify)
    cw=max(2,int(sh*w/h)//2*2)
    points=camera(data['samples'],sw,cw,speech_windows(root,start,duration))
    commands=[];last=None
    for t,x in points:
        val=int(x)//2*2
        if last==val:continue
        commands.append(f'{max(0,t-.001):.6f} crop@focus x {val};')
        last=val
    file=Path(cache_dir)/'speaker.cmd'
    file.write_text('\n'.join(commands)+'\n','ascii')
    return f"sendcmd=f='{file.as_posix()}',",int(points[0][1])//2*2

