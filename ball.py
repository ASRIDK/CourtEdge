"""Find small moving objects with positive green/yellow contrast on a fixed court."""
import cv2 as cv
import numpy as np
from collections import deque


def intensity(frame):
    # Work in opponent color space. Keep some luminance to resolve motion blur.
    return cv.transform(frame.astype(np.float32),np.float32([[-.85,1.30,.3]]))


def candidates(before,frame,after):
    delta = cv.GaussianBlur(frame-(before+after)*.5,(5,5),1)
    n, labels, stats, centers = cv.connectedComponentsWithStats((delta>18).astype('uint8'))
    result = []
    for i, (x,y,w,h,area) in enumerate(stats[1:],1):
        if not (8 <= area < 430 and min(w,h) >= 3 and max(w,h) < 52):
            continue
        if not (x>14 and x<1906 and y>8 and y<1072):
            continue
        cut = np.s_[y:y+h,x:x+w]
        mask = labels[cut]==i
        peak = delta[cut][mask].max()
        value = frame[cut][mask].mean()
        ys, xs = np.nonzero(mask)
        cx,cy = np.average([xs,ys],axis=1,weights=delta[cut][mask]) + [x,y]
        result.append([float(cx),float(cy),int(peak),int(value),int(area),int(w),int(h)])
    return sorted(result,key=lambda p:-p[2]*np.sqrt(p[4]))


def extract(video):
    cap = cv.VideoCapture(str(video))
    buf=deque(maxlen=5)
    results=[]
    while True:
        ok,im=cap.read()
        if not ok:
            break
        if im.shape[:2] != (1080,1920):
            im=cv.resize(im,(1920,1080))
        buf.append(intensity(im))
        if len(buf)==5:
            if not results:
                results.extend(candidates(buf[i+2],buf[i],buf[i+2]) for i in (0,1))
            results.append(candidates(buf[0],buf[2],buf[4]))
    if len(buf)==5:
        results.extend(candidates(buf[i-2],buf[i],buf[i-2]) for i in (3,4))
    cap.release()
    return results


def trace(candidates_by_frame, players, width, height, fps):
    """Dynamic programming over candidate locations, with a penalty for changing direction.
    Moving clothes/rackets commonly pass the small-blob test. Penalize these hypotheses
    instead of forcing a ball detection through the player during occlusions.
    """
    from math import hypot, log
    sx, sy = width/1920, height/1080
    history = []
    limit = max(3,round(fps*.36))
    for index, (items, pair) in enumerate(zip(candidates_by_frame, players, strict=True)):
        paths = []
        for x,y,peak,value,area,w,h in items:
            if value < 21 or peak < 20 or area < 8:
                continue
            inside=False
            edge=False
            for player in pair:
                if not player:
                    continue
                a,b,c,d=player['box']
                if abs(a-x*sx)<=c*.51+.03*d and abs(b-y*sy)<=d*.56:
                    inside=True
                if abs(a-x*sx)<=c*.51+.1*d and abs(b-y*sy)<=d*.56:
                    edge=True
            if inside and peak < 125:
                continue
            size_penalty=abs(log(area / (20+.0002*y*y)))
            # High-contrast service tosses can appear well above the back wall.
            # Size is a soft cue because depth and image height are not equivalent.
            size_penalty *= .28 if peak>140 else .88
            quality = 1.65 + min(peak/88,2.1) + min((value-50)/110,.42) - size_penalty - 3.6*inside - (1.3 if edge and peak < 95 else 0)
            # Every path keeps its incoming velocity and a pointer to its predecessor.
            best = (0.,0.,0.,None)
            for prev in history[-limit:]:
                for node in prev:
                    score,t,u,v,dx,dy,parent=node
                    dt = index-t
                    vx,vy = (x-u)/dt,(y-v)/dt
                    speed = hypot(vx,vy)*fps/30
                    if speed>116:
                        continue
                    # Avoid latching onto blinking signage and stationary spectators.
                    penalty = .75*(dt-1) + max(0,1.45-.29*speed) + max(0,speed-66)*.12
                    if parent is not None:
                        penalty+=min(3.2, hypot(vx-dx,vy-dy)*fps/30*.072)
                    total=score-penalty
                    if total>best[0]:
                        best=(total,vx,vy,node)
            score,vx,vy,parent=best
            paths.append((score+quality,index,x,y,vx,vy,parent))
        history.append(paths)
    node = max((n for p in history for n in p),key=lambda n:n[0],default=None)
    out=[None]*len(history)
    if node is None or node[0]<10:
        return out
    while node:
        _,index,x,y,_,_,node=node
        out[index]=[round(x*sx,1),round(y*sy,1),'observed']
    # Preserve missing observations. Only bridge short gaps and label them explicitly.
    seen=[i for i,p in enumerate(out) if p]
    for i,j in zip(seen,seen[1:]):
        if 1<j-i<=round(.2*fps):
            for k in range(i+1,j):
                xy=[round((out[i][a]*(j-k)+out[j][a]*(k-i))/(j-i),1) for a in range(2)]
                out[k]=[*xy,'interpolated']
    return out
