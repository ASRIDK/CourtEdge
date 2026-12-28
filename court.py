"""Fit a court to an end-on fixed broadcast without looking at ball or event labels."""
from pathlib import Path
import cv2 as cv
import numpy as np
from players import COURT, project, homography

# Court markings in metres. Only paint on the ground is used.
LINES = np.float32([
    [[x, -11.885], [x, 11.885]] for x in (-5.485, 5.485, -4.115, 4.115)
] + [
    [[-s, y], [s, y]] for s, y in ((5.485,-11.885), (5.485,11.885), (4.115,-6.4), (4.115,6.4))
] + [[[0,-6.4],[0,6.4]]])
SIZE = np.float32([960, 540])


def paint(gray):
    # A thin bright marking should be brighter than the background on both sides.
    g = gray.astype(np.float32)
    scores = []
    for axis in (0,1):
        scores.append(g - np.maximum(np.roll(g, 6, axis), np.roll(g, -6, axis)))
    return np.clip(np.maximum(*scores)-8, 0, 60) / 60


def initial(gray, signal):
    segments = cv.createLineSegmentDetector().detect(gray)[0]
    if segments is None:
        raise ValueError('No court lines detected.')
    sides = [[], []]
    ends = [[], []]
    for x, y, u, v in segments.reshape(-1,4):
        dx, dy = u-x, v-y
        if abs(dy) > 40 and .14 < abs(dx/dy) < 1.8:
            slope = dx/dy
            mid = x + (270-y)*slope
            if (mid-480)*slope>0 and 80 < abs(mid-480) < 415:
                sides[int(slope>0)].append((abs(dy),mid,slope))
        if abs(dx)>53 and abs(dy/dx)<.05:
            mid = y+(480-x)*dy/dx
            if 65 < mid < 196 or 293 < mid < 490:
                ends[int(mid>250)].append((abs(dx),mid))
    # Cluster the two edges of a painted stripe as one line.
    def merge(items, tolerance, maximum):
        groups = []
        for rec in sorted(items,reverse=True):
            for group in groups:
                if abs(group[0][1] - rec[1]) < tolerance:
                    group.append(rec)
                    break
            else:
                groups.append([rec])
        return [np.average(np.array(g)[:,1:],weights=np.array(g)[:,0],axis=0)
                for g in groups[:maximum]]
    left, right = [merge(side,10,5) for side in sides]
    far, near = [merge(end,7,9) for end in ends]
    # The longest sidelines usually terminate at the baselines. This also supplies
    # a proposal when lens distortion makes the baseline appear curved.
    base = []
    for x,y,u,v in segments.reshape(-1,4):
        if abs(y-v)>80 and .18<abs((u-x)/(v-y))<1.8:
            base.extend([y,v])
    for low, high, options in [(70,185,far),(305,480,near)]:
        cluster = [b for b in base if low<b<high]
        if cluster:
            options.append([np.median(cluster)])
    proposals=[]
    for l,m in left:
        for r,n in right:
            if abs(l+r-960)>120 or abs(m+n)>.23:
                continue
            for top, in far:
                for bot, in near:
                    def row(y):
                        return [[l+(y-270)*m,y], [r+(y-270)*n,y]]
                    corners=np.float32(row(top)+row(bot)[::-1])
                    a,b=(corners[1]-corners[0])[0],(corners[2]-corners[3])[0]
                    if not (175<a<530 and 455<b<950 and .24<a/b<.86 and bot-top>181):
                        continue
                    proposals.append(corners)
    if not proposals:
        raise ValueError('No full court found. Check camera angle or supply manual corners.')
    expanded = cv.dilate(signal, np.ones((7,7), np.uint8))
    def score(p):
        sample = sample_lines(p, 40)[1].round().astype(int)
        x,y = np.clip(sample,[0,0],[959,539]).T
        return float(expanded[y,x].mean())
    best = max(proposals, key=score)
    if score(best) < .83:
        # Clay paint can be faint at the far baseline. Search along the side
        # rails and let both service boxes vote on the baseline position.
        delta = (best[:2]-best[3:1:-1]) / (best[0,1]-best[3,1])
        start = best.copy()
        for y in range(75,190,2):
            for shift in range(-10,11,4):
                p = start.copy()
                p[:2] += delta*(y-start[0,1])
                p[3:1:-1] += delta*shift
                if score(p) > score(best):
                    best=p
    return best


def sample_lines(corners, count):
    world = np.linspace(LINES[:,0], LINES[:,1], count, axis=1, dtype=np.float32).reshape(-1,2)
    uv=project(world,cv.getPerspectiveTransform(COURT,np.float32(corners)))
    return world,uv


def refine(corners, signal):
    for radius in (9,6,4,3,3):
        world,points=sample_lines(corners,64)
        direction=points.reshape(-1,64,2)[:, -1]-points.reshape(-1,64,2)[:,0]
        normal=np.stack([-direction[:,1],direction[:,0]],axis=1)
        normal=np.repeat(normal/np.linalg.norm(normal,axis=1,keepdims=True),64,axis=0)
        offsets=np.arange(-radius,radius+1,dtype=np.float32)
        grid=points[:,None,:]+offsets[None,:,None]*normal[:,None,:]
        weights=cv.remap(signal,grid,None,cv.INTER_LINEAR)
        weights*=np.exp(-.6*(offsets/radius)**2)
        visible=weights.max(axis=1)>.20
        if visible.sum()<160:
            raise ValueError('Too few visible court markings.')
        centers=(weights*offsets).sum(axis=1)/np.maximum(weights.sum(axis=1),.01)
        adjusted=points+normal*centers[:,None]
        fit,_=cv.findHomography(world[visible],adjusted[visible],0)
        if fit is None:
            raise ValueError('Unstable court geometry.')
        corners=project(COURT,fit)
    return corners


def support(frame,corners):
    _,pts=sample_lines(corners,64)
    response=cv.dilate(paint(frame),np.ones((7,7),np.uint8))
    x,y=np.clip(pts.round().astype(int),[0,0],[959,539]).T
    return (response[y,x]>.20).reshape(-1,64).mean(axis=1)


def calibrate(video):
    cap=cv.VideoCapture(str(video))
    try:
        images=[]
        for frac in np.linspace(.03,.97,7):
            cap.set(cv.CAP_PROP_POS_FRAMES,int(cap.get(7)*frac))
            ok,image=cap.read()
            if ok:
                images.append(cv.cvtColor(cv.resize(image,(960,540)),cv.COLOR_BGR2GRAY))
    finally:
        cap.release()
    if len(images)<3:
        raise ValueError('Not enough frames for calibration.')
    median=np.median(images,axis=0).astype(np.uint8)
    signal=paint(median)
    corners=refine(initial(median,signal),signal)
    scores=support(median,corners)
    stability=[support(im,corners).mean() for im in images]
    if scores.mean()<.64 or np.count_nonzero(scores>.55)<6 or min(stability)<.48:
        raise ValueError('Court fit too weak or unstable. Supply corners or choose a steady end view.')
    xy=(corners/SIZE).tolist()
    homography(xy,960,540)
    return dict(corners=xy,method='auto',support=round(float(scores.mean()),3),
                minFrameSupport=round(float(min(stability)),3))


if __name__=='__main__':
    import sys,json
    for name in sys.argv[1:]:
        print(name,json.dumps(calibrate(Path(name))))
