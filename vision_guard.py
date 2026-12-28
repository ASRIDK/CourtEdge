"""Use only decoded frames up to the sample time to measure on-court motion."""
from bisect import bisect_right
from collections import defaultdict, deque
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
import math
import cv2 as cv
import numpy as np

from database import ROOT, session
from ingest import fit

OUT=ROOT/'output/vision-study.json'
ARCHIVE=ROOT/'data/archive'
RECORDINGS=ROOT/'data/recordings'


def speeds(start,end,corners,seconds):
    """Top five point speeds per court half, in pixels/s at 256 × 144."""
    if len(start)<18:return None
    change=end-start
    camera=np.median(change,axis=0)
    if np.linalg.norm(camera)>6:return None
    motion=np.linalg.norm(change-camera,axis=1)/seconds
    if not np.isfinite(corners).all():return None
    far_left,far_right,near_right,near_left=corners
    top=(far_left[1]+far_right[1])/2
    bottom=(near_left[1]+near_right[1])/2
    if bottom<=top or far_right[0]<=far_left[0] or near_right[0]<=near_left[0]:return None
    middle=top+(bottom-top)*.39
    x,y=start.T
    # Follow the sidelines in image space. Allow lateral movement beyond the
    # doubles lines, but keep the far-end spectator rows out of the speed sample.
    t=np.clip((y-top)/(bottom-top),0,1)
    left=far_left[0]+t*(near_left[0]-far_left[0])
    right=far_right[0]+t*(near_right[0]-far_right[0])
    margin=.15*(right-left)
    players=(x>left-margin)&(x<right+margin)&(y>top-20)&(y<bottom+20)&~((y>111)&(x<84))
    result=[]
    for zone in (y<middle,y>=middle):
        hits=motion[players&zone]
        if len(hits)<5:return None
        result.append(round(float(np.mean(np.sort(hits)[-5:])),2))
    return tuple(result)


def optical(previous,gray,corners,seconds):
    p=cv.goodFeaturesToTrack(previous,250,.006,3)
    if p is None:return None
    args=dict(winSize=(11,11),maxLevel=2)
    q,found,error=cv.calcOpticalFlowPyrLK(previous,gray,p,None,**args)
    if q is None:return None
    back,valid,_=cv.calcOpticalFlowPyrLK(gray,previous,q,None,**args)
    good=(found.ravel()>0)&(valid.ravel()>0)&(error.ravel()<22)&(np.linalg.norm((p-back)[:,0],axis=1)<1.2)
    return speeds(p[good,0],q[good,0],corners,seconds)


class MotionTracker:
    """Incremental version of the same trailing window used for the archive."""
    def __init__(self,fps):
        self.fps=fps
        self.step=round(fps/5)
        self.recent=deque(maxlen=3)
        self.previous=self.corners=None

    def push(self,idx,image):
        gray=cv.cvtColor(cv.resize(image,(256,144),interpolation=cv.INTER_AREA),cv.COLOR_BGR2GRAY)
        cut=self.previous is not None and cv.absdiff(self.previous,gray).mean()>22
        if cut:self.corners=None
        if idx%(10*self.step)==0 or cut:
            fine=cv.cvtColor(cv.resize(image,(960,540)),cv.COLOR_BGR2GRAY)
            self.corners=fit(fine,self.corners)
        value=None
        if self.previous is not None and self.corners is not None and not cut:
            value=optical(self.previous,gray,self.corners*(256/960),self.step/self.fps)
        self.recent.append(value)
        self.previous=gray
        if idx<self.step*3:return None
        if None in self.recent:return (None,None)
        return tuple(np.median(self.recent,axis=0).round(2).tolist())


def measure(path,verify_clock=False):
    """Three trailing displacements. Skip weak geometry, cuts and missing observations."""
    cv.setNumThreads(1)
    cap=cv.VideoCapture(str(path))
    fps=cap.get(cv.CAP_PROP_FPS)
    if not cap.isOpened() or not 5<=fps<=240:
        cap.release()
        raise ValueError(f'Cannot decode {path}')
    tracker=MotionTracker(fps)
    rows=[]
    i=0
    first_pts=last_pts=None
    try:
        while cap.grab():
            idx=i
            i+=1
            ms=idx*1000/fps
            if verify_clock:
                # Check even skipped frames. A gap can otherwise pass unnoticed
                # between two motion samples. Normalize to the first decoded frame.
                pts=cap.get(cv.CAP_PROP_POS_MSEC)
                if first_pts is None:first_pts=pts
                if (not math.isfinite(pts) or (last_pts is not None and pts<=last_pts)
                        or abs((pts-first_pts)-ms)>2):
                    raise ValueError(f'Unreliable frame timestamp at frame {idx} in {path}')
                last_pts=pts
                ms=pts-first_pts
            if idx%tracker.step:continue
            ok,image=cap.retrieve()
            if not ok:raise ValueError('Video decode failed')
            pair=tracker.push(idx,image)
            if pair is not None:rows.append((math.ceil(ms),*pair))
    finally:
        cap.release()
    return rows,int(i*1000/fps)


def sample_seconds(features):
    next_ms=0
    for row in features:
        if row[0]>=next_ms:
            yield row
            next_ms=row[0]+1000


def labeled(features,events,duration):
    # Non-overlapping evaluation horizons. Event labels are never inputs to motion.
    rows=[]
    for ms,far,near in sample_seconds(features):
        if ms+1000>duration or far is None or near is None:continue
        rows.append((ms,max(far,near),any(ms<t<=ms+1000 for t in events)))
    return rows


def classify(rows,threshold):
    out=dict(tp=0,fp=0,tn=0,fn=0)
    for _,score,target in rows:
        out[('tp' if target else 'fp') if score>=threshold else ('fn' if target else 'tn')]+=1
    return out


def preview(rows,threshold):
    return [[ms,score,score>=threshold,target] for ms,score,target in rows]


def fit_threshold(rows):
    def quality(t):
        m=classify(rows,t)
        return m['tp']/(m['tp']+m['fn'])-m['fp']/(m['fp']+m['tn'])
    return max(sorted(set(s for _,s,_ in rows)),key=quality)


def align(windows,ticker,features,threshold,origin_ms,delay_ms,uncertainty_ms):
    if min(delay_ms,uncertainty_ms)<0:raise ValueError('Negative video delay or uncertainty')
    times=[origin_ms+ms+delay_ms+uncertainty_ms for ms,_,_ in features]
    if any(b<=a for a,b in zip(times,times[1:])):
        raise ValueError('Non-increasing video timestamps')
    def at(instant):
        i=bisect_right(times,instant)-1
        if i<0:return None
        ms,far,near=features[i]
        frame=origin_ms+ms
        if instant-frame+uncertainty_ms>2000 or far is None or near is None:return None
        return dict(state='active' if max(far,near)>=threshold else 'quiet',
                    frameMs=frame,availableMs=times[i],far=far,near=near)
    for w in windows:
        if w['ticker']!=ticker:continue
        for field,dt in [('motion',0),('exitMotion',60)]:
            sample=at((w['time']+dt)*1000)
            if sample:w[field]=sample
            else:w.pop(field,None)


def attach(data):
    """Only accept local, explicitly timed recordings. Never align the research clips."""
    study=json.loads(OUT.read_text()) if OUT.exists() else None
    data['vision']=study
    candidates=data['windows']+data.get('unresolved',[])
    for w in candidates:
        w.pop('motion',None)
        w.pop('exitMotion',None)
    manifest=RECORDINGS/'alignment.json'
    if not study or not manifest.is_file():return
    labels={w['ticker']:w['label'] for w in candidates}
    seen=set()
    for item in json.loads(manifest.read_text()):
        key=item['ticker']
        path=(RECORDINGS/item['file']).resolve()
        if (key in seen or key not in labels or item['label']!=labels[key]
                or item['verifiedContinuous'] is not True or not path.is_relative_to(RECORDINGS.resolve())):
            raise ValueError('Check video identity and continuous UTC alignment')
        seen.add(key)
        with path.open('rb') as src:digest=hashlib.file_digest(src,'sha256').hexdigest()
        if digest!=item['sha256']:raise ValueError('Unexpected recording digest')
        timing=[item[k] for k in ('firstFrameUtcMs','availabilityDelayMs','clockErrorMs')]
        if not all(type(v) is int and v>=0 for v in timing):raise ValueError('Expected millisecond integers')
        features,_=measure(path,verify_clock=True)
        align(candidates,key,features,study['threshold'],*timing)


def audit_clip(job):
    path,match,events=job
    features,duration=measure(ARCHIVE/path)
    return path,match,labeled(features,events,duration),sum(ms+1000<=duration for ms,_,_ in sample_seconds(features))


def audit():
    with session() as db:
        jobs=[]
        for r in db.execute('SELECT * FROM clips WHERE cached=1 ORDER BY source_path'):
            events=[e[0] for e in db.execute("SELECT ms FROM labels WHERE clip_id=? AND action NOT LIKE '%bounce'",(r['id'],))]
            jobs.append((r['source_path'],r['match_id'],events))
    parts=defaultdict(list)
    counts=defaultdict(int)
    ids=defaultdict(set)
    samples={}
    with ProcessPoolExecutor(max_workers=3) as pool:
        for i,(path,match,rows,total) in enumerate(pool.map(audit_clip,jobs)):
            part=path.split('/')[0]
            parts[part].extend(rows)
            samples[path]=rows
            counts[part]+=total
            ids[part].add(match)
            if (i+1)%100==0:print(i+1,'clips checked',flush=True)
    if ids['train']&ids['test']:raise ValueError('Training and test matches overlap')
    threshold=fit_threshold(parts['train'])
    result=dict(clips=len(jobs),threshold=threshold)
    for part,rows in parts.items():
        result[part]=dict(**classify(rows,threshold),matches=sorted(ids[part]),
                          usable=len(rows),total=counts[part])
    OUT.write_text(json.dumps(result,indent=2))
    examples={path:preview(rows,threshold) for path,rows in samples.items()}
    (OUT.parent/'vision-samples.json').write_text(json.dumps(examples,separators=(',',':')))
    print(result)


if __name__=='__main__':audit()
