"""Find court-view segments in a constant-frame-rate broadcast and analyze each locally."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import re
import cv2 as cv
import numpy as np

from court import paint, initial, refine, support
from database import ROOT, session, put
from library import load_rally


def fit(frame, previous):
    if previous is not None and support(frame,previous).mean()>=.72:
        return previous
    signal=paint(frame)
    try:
        corners=refine(initial(frame,signal),signal)
        scores=support(frame,corners)
        if scores.mean()>=.64 and np.count_nonzero(scores>.55)>=6:
            return corners
    except (ValueError,cv.error):
        pass
    return None


def windows(samples,fps,total):
    """Samples contain frame index, visible court, camera cut, and moving pixel fraction."""
    runs=[]
    start=idle=None
    for i,visible,cut,motion in samples+[(total,False,False,0)]:
        if start is not None and (not visible or cut):
            runs.append((start,i))
            start=idle=None
        if not visible:
            continue
        if motion<.001:
            if idle is None:idle=i
            if i-idle>=2.5*fps and start is not None:
                runs.append((start,min(i,idle+round(fps))))
                start=None
        else:
            if start is None:start=max(i-round(fps),idle) if idle is not None else i
            idle=None
        if start is None and idle==i:start=i
        if start is not None and i-start>=90*fps:
            runs.append((start,i))
            start=i
    return [(a,b) for a,b in runs if b-a>=fps*2]


def scan(video):
    cap=cv.VideoCapture(str(video))
    fps=cap.get(5)
    if not cap.isOpened() or not 1<=fps<=240:
        raise ValueError('Provide a decodable, constant-frame-rate match recording.')
    stride=max(1,round(fps/2))
    prev=geometry=None
    i=0
    samples=[]
    try:
        while cap.grab():
            if i%stride==0:
                ok,frame=cap.retrieve()
                if not ok:raise ValueError(f'Cannot decode frame {i}')
                gray=cv.cvtColor(cv.resize(frame,(960,540)),cv.COLOR_BGR2GRAY)
                cut=False
                motion=1.
                if prev is not None:
                    delta=cv.absdiff(gray,prev)
                    cut=delta.mean()>26
                    motion=float((delta[40:510,110:850]>27).mean())
                geometry=fit(gray,None if cut else geometry)
                samples.append((i,geometry is not None,cut,motion))
                prev=gray
            i+=1
    finally:
        cap.release()
    ranges=windows(samples,fps,i)
    # Refine the change from an off-court frame to a stable court (and back)
    # within each half-second sample interval. Keep gradual transitions approximate.
    cap=cv.VideoCapture(str(video))
    def small(index):
        cap.set(cv.CAP_PROP_POS_FRAMES,index)
        ok,fr=cap.read()
        if not ok:raise ValueError(f'Cannot inspect boundary at {index}')
        return cv.cvtColor(cv.resize(fr,(480,270)),cv.COLOR_BGR2GRAY)
    def boundary(index):
        if index<=0 or index>=i:return index
        lo=max(0,index-stride)
        left,right=small(lo),small(index)
        if cv.absdiff(left,right).mean()<22:return index
        hi=index
        while hi-lo>1:
            mid=(lo+hi)//2
            frame=small(mid)
            if cv.absdiff(frame,left).mean()<cv.absdiff(frame,right).mean():lo=mid
            else:hi=mid
        return hi
    try:
        return fps,[(boundary(a),boundary(b)) for a,b in ranges]
    finally:
        cap.release()


def extract(video,folder,start,stop,fps,roi):
    cap=cv.VideoCapture(str(video))
    cap.set(cv.CAP_PROP_POS_FRAMES,start)
    size=tuple(int(cap.get(k)) for k in (3,4))
    writer=cv.VideoWriter(str(folder/'rally.mp4'),cv.VideoWriter_fourcc(*'avc1'),fps,size)
    if not writer.isOpened():raise RuntimeError('No H.264 encoder')
    captures=set(np.linspace(start,stop-1,5,dtype=int))
    prints=[]
    try:
        for i in range(start,stop):
            ok,image=cap.read()
            if not ok:raise ValueError(f'Cannot decode frame {i}')
            writer.write(image)
            if i in captures:
                thumb=cv.resize(image,(128,72),interpolation=cv.INTER_AREA)
                prints.append(cv.cvtColor(thumb,cv.COLOR_BGR2GRAY))
            if i==(start+stop)//2:
                x,y,u,v=(np.array(roi)*[size[0],size[1],size[0],size[1]]).astype(int)
                crop=image[y:v,x:u]
                crop=cv.resize(crop,(1000,max(1,round(1000*crop.shape[0]/crop.shape[1]))),interpolation=cv.INTER_CUBIC)
                cv.imwrite(str(folder/'score.png'),crop)
    finally:
        writer.release()
        cap.release()
    return np.float32(prints)


def read_score(folder):
    ocr=ROOT/'.build/scoreboard'
    if not ocr.exists():return None
    run=subprocess.run([str(ocr),str(folder/'score.png')],capture_output=True,text=True,timeout=30)
    tokens=json.loads(run.stdout or '[]')
    tokens=[t for t in tokens if t['confidence']>=.55 and re.search(r'[a-zA-Z0-9]',t['text'])]
    rows=[]
    for token in sorted(tokens,key=lambda x:x['y']):
        if not rows or token['y']-rows[-1][0]['y']>.085:rows.append([])
        rows[-1].append(token)
    lines=[' '.join(t['text'] for t in sorted(row,key=lambda t:t['x'])) for row in rows]
    return ' / '.join(s for s in lines if re.search(r'[a-zA-Z]{3}',s)) or None


def replay(sig,duration,seen):
    for length,prior in seen:
        if abs(length-duration)<=1 and np.mean(np.abs(sig-prior))<1.6:
            return True
    return False


def ingest(video,roi,scan_only=False,limit=None):
    if len(roi)!=4 or not (0<=roi[0]<roi[2]<=1 and 0<=roi[1]<roi[3]<=1):
        raise ValueError('Score region must be normalized left, top, right, bottom')
    cv.setNumThreads(3)
    with video.open('rb') as f:source=hashlib.file_digest(f,'sha256').hexdigest()
    directory=ROOT/'output/broadcast'/source[:16]
    directory.mkdir(parents=True,exist_ok=True)
    fps,ranges=scan(video)
    print(f'{len(ranges)} court windows',ranges[:12],flush=True)
    seen=[]
    with session() as db:
        for start,stop in ranges[:limit]:
            key=f'{source}-{start}-{stop}'
            folder=directory/str(start)
            folder.mkdir(exist_ok=True)
            result=folder/'analysis.json'
            signature=extract(video,folder,start,stop,fps,roi)
            duplicate=replay(signature,stop-start,seen)
            score=server=rally=None
            state='repeat' if duplicate else 'unverified'
            if not duplicate:
                seen.append((stop-start,signature))
                score=read_score(folder)
                if not scan_only:
                    path=folder/'rally.mp4'
                    digest=hashlib.sha256(path.read_bytes()).hexdigest()
                    if not result.exists() or json.loads(result.read_text())['meta']['sha256']!=digest:
                        run=subprocess.run([sys.executable,str(ROOT/'analyze.py'),'--video',str(path),
                                            '--out',str(folder),'--no-mp4'],capture_output=True,text=True)
                        if run.returncode:
                            state='needs review'
                            (folder/'error.txt').write_text(run.stderr)
                        else:
                            state='analyzed'
                    else:state='analyzed'
                    if state=='analyzed':
                        doc=json.loads(result.read_text())
                        shots=doc['shots']
                        if not shots:state='no contacts'
                        if shots and shots[0]['kind']=='Serve':
                            server=['far','near'][shots[0]['side']]
                        if any((b['frame']-a['frame'])/fps>4 for a,b in zip(shots,shots[1:])):
                            state='possible multiple points'
                        rally=load_rally(db,result)
            if not scan_only or not db.execute('SELECT 1 FROM segments WHERE id=?',(key,)).fetchone():
                put(db,'segments',[(key,source,start,stop,fps,state,score,server,rally)])
                db.commit()
            print(start,stop,state,score,server,flush=True)
    print('Inspection folder',directory)


if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('video',type=Path)
    a.add_argument('--score-region',type=float,nargs=4,default=[.02,.795,.32,1])
    a.add_argument('--scan-only',action='store_true')
    a.add_argument('--limit',type=int)
    args=a.parse_args()
    ingest(args.video,args.score_region,args.scan_only,args.limit)
