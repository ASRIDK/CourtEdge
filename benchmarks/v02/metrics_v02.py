"""Offline geometry and event estimation for a fixed, end-on singles broadcast."""
import numpy as np
from scipy.ndimage import gaussian_filter1d, median_filter
from players import project


def motion(rows, side, H, fps):
    # Approximate ground reference underneath the pelvis at shoe height.
    # This avoids counting alternating feet as separate lateral sprints.
    raw = []
    for row in rows:
        player = row[side]
        if not player:
            raw.append([np.nan, np.nan])
            continue
        x,y,w,h = player['box']
        hips = np.array(player['pose'][11:13])
        if np.min(hips[:,2])>.4:
            x = hips[:,0].mean()
        raw.append([x,y+h*.5])
    points=project(raw,H)
    # OpenCV may turn NaN input into (0, 0), which would fabricate a trip to the net.
    ok=np.isfinite(raw).all(axis=1) & np.isfinite(points).all(axis=1)
    points[~ok]=np.nan
    distance=0.
    out=[None]*len(points)
    # Never carry travel through a missing player interval.
    for idx in np.split(np.flatnonzero(ok),np.flatnonzero(np.diff(np.flatnonzero(ok))>1)+1):
        if not len(idx):
            continue
        xy=median_filter(points[idx],size=(3,1),mode='nearest')
        xy=gaussian_filter1d(xy,max(1,.12*fps),axis=0,mode='nearest')
        increments=np.linalg.norm(np.diff(xy,axis=0,prepend=xy[:1]),axis=1)
        for i,pt,change in zip(idx,xy,increments):
            distance+=float(change)
            out[i]=[round(float(a),2) for a in (*pt,distance)]
    return out


def events(ball, poses, width, height, fps, H):
    """Test local direction reversals next to a player, then search each flight for a bounce.
    These are broadcast-view heuristics, not measurements of racket contact or line calls.
    """
    points=np.array([p[:2] if p else [np.nan,np.nan] for p in ball])
    y=points[:,1]
    radius=max(3,round(fps*.16))
    hits=[]
    for i in range(radius,len(ball)-radius):
        if not ball[i] or ball[i][2]!='observed':
            continue
        # A clipped incoming path is common immediately after an occlusion.
        # Require actual observations on both sides, with an outgoing flight.
        window = y[i-radius:i+radius+1]
        left = next((k for k in range(i-radius, i)
                     if ball[k] and ball[k][2] == 'observed'), None)
        if left is None or not np.isfinite(window[radius:]).all():
            continue
        if not any(ball[k][2] == 'observed' for k in range(i+1, i+radius+1)):
            continue
        for side,sign in enumerate((-1,1)):
            player=poses[i][side]
            if not player:
                continue
            x0,y0,_,h=player['box']
            x,z=points[i]
            if abs(x-x0)>1.42*h or z<y0-.84*h or z>y0+.55*h:
                continue
            incoming = (points[i] - points[left]) / (i-left)
            outgoing = (points[i+radius] - points[i]) / radius
            kink = abs(incoming[0]-outgoing[0])*fps/width
            turn = np.nanargmax(sign*window)==radius
            # A ground bounce can reverse vertical image travel, usually
            # without a lateral redirection. Also allow a low, flat pickup.
            stroke = turn and -sign*outgoing[1]*radius > .007*height and (
                sign*incoming[1]*radius > .005*height or kink > .14)
            if side==1 and kink < .12 and -outgoing[1]*fps < .74*height:
                stroke=False
            pickup = (side==1 and kink>.18 and abs(incoming[1])*fps<.45*height
                      and outgoing[1]*fps<-.55*height
                      and incoming[0]*outgoing[0]<0
                      and np.nanargmax(sign*window[radius:])==0)
            # Ball toss followed by sudden redirection above the near player's head.
            serve = (side==1 and not hits and z<y0-.50*h and incoming[1]*fps>.24*height
                     and kink>.18 and (x-points[i-1,0])*(points[i+1,0]-x)>=0
                     and abs(points[i+1,0]-x) > abs(x-points[i-1,0])*1.6)
            if not (stroke or pickup or serve):
                continue
            if hits and (i-hits[-1]['frame']<.34*fps or (hits[-1]['side']==side and i-hits[-1]['frame']<.85*fps)):
                continue
            hits.append(dict(frame=i,side=side))
    # A bounce creates an upward kink in the image. Never infer one across an occlusion.
    span=max(2,round(fps*.1))
    for k,hit in enumerate(hits):
        start=hit['frame']
        end=hits[k+1]['frame'] if k+1<len(hits) else len(ball)
        candidates=[]
        for i in range(start+max(span,int(.22*fps)),end-span):
            if any(not p or p[2]!='observed' for p in ball[i-1:i+2]):
                continue
            change=2*y[i]-y[i-span]-y[i+span]
            if not np.isfinite(change) or change < height*.030:
                continue
            # Ignore random kinks in midair at the net or on the hitter's half.
            lateral,depth = project([points[i]],H)[0]
            if (depth if hit['side']==1 else -depth)>-3 or abs(depth)>13 or abs(lateral)>5.8:
                continue
            candidates.append((change,i))
        if candidates:
            _,i=max(candidates)
            hit['bounce']=i
            hit['landing']=[round(float(v),2) for v in project([points[i]],H)[0]]
    return hits


def analyze(poses,ball,width,height,fps,H):
    tracks=[motion(poses,k,H,fps) for k in (0,1)]
    frames=[]
    for i,(pair,p) in enumerate(zip(poses,ball,strict=True)):
        people=[]
        for k,player in enumerate(pair):
            if player is None:
                people.append(None)
            else:
                people.append(dict(score=player['score'],box=[round(v,1) for v in player['box']],
                                   pose=[[round(x,1),round(y,1),round(c,2)] for x,y,c in player['pose']],
                                   ground=tracks[k][i]))
        frames.append(dict(players=people,ball=p))
    return dict(width=width,height=height,fps=fps,frames=frames,
                shots=events(ball,poses,width,height,fps,H))
