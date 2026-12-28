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


def nearby_pose(poses, i, side, radius):
    """Use neighboring body evidence across a brief dropout, without inventing joints."""
    for offset in range(radius+1):
        for k in (i-offset, i+offset):
            if 0 <= k < len(poses) and poses[k][side]:
                return k
    return None


def contacts(ball, poses, width, height, fps):
    """Use trajectory turns, head-height tosses and proximity to the hitter."""
    if len(ball)<5:
        return []
    points=np.array([p[:2] if p else [np.nan,np.nan] for p in ball])
    y=points[:,1]
    radius=max(3,round(fps*.16))
    hits=[]
    for i in range(2,len(ball)-radius):
        if not ball[i]:
            continue
        start=max(0,i-radius)
        window=y[start:i+radius+1]
        left=next((k for k in range(start,i) if ball[k] and ball[k][2]=='observed'),None)
        if not np.isfinite(y[i:i+radius+1]).all() or not any(
                ball[k][2]=='observed' for k in range(i+1,i+radius+1)):
            continue
        for side,sign in enumerate((-1,1)):
            pose_index=nearby_pose(poses,i,side,max(1,round(.09*fps)))
            if pose_index is None:
                continue
            player=poses[pose_index][side]
            x0,y0,_,h=player['box']
            x,z=points[i]
            dx,dy=(x-x0)/h,(z-y0)/h
            if abs(dx)>1.28 or dy<-.98 or dy>.55:
                continue
            incoming=(points[i]-points[left])/(i-left) if left is not None else np.zeros(2)
            outgoing=(points[i+radius]-points[i])/radius
            kink=abs(incoming[0]-outgoing[0])*fps/width
            turn=np.nanargmax(sign*window)==i-start
            # A ball going over a player's head at the start of a serve can
            # accelerate without reversing its vertical direction.
            overhead=(not hits and i<=1.4*fps and dy<-.46 and abs(dx)<.63)
            serve=overhead and (
                (side==1 and incoming[1]*fps>.24*height and kink>.18 and
                 abs(points[i+1,0]-x)>1.6*abs(x-points[i-1,0])) or
                (side==0 and outgoing[1]*fps>.55*height and
                 (y[i+1]-z-incoming[1])*fps>.21*height and
                 any(j[2]>.32 and j[1]<y0-.3*h for j in player['pose'][9:11])))
            if not serve and ball[i][2]!='observed':
                continue
            stroke=turn and -sign*outgoing[1]*radius>.007*height and (
                sign*incoming[1]*radius>.005*height or kink>.14)
            if side==1 and kink<.12 and -outgoing[1]*fps<.54*height:
                stroke=False
            pickup=(side==1 and kink>.18 and abs(incoming[1])*fps<.45*height
                    and outgoing[1]*fps<-.55*height and incoming[0]*outgoing[0]<0
                    and np.argmax(y[i:i+radius+1])==0)
            # At the far end, the apex may be flat or partly hidden by a player.
            # Require the outgoing track to move away after the turn.
            later=min(i+2*radius,len(y)-1)
            leaving=np.nanmax(y[i+1:later+1])-z>.043*height
            return_turn=(side==0 and turn and abs(dx)<1.2 and abs(dy)<.34 and
                         outgoing[1]>0 and leaving and abs(dx)>.19)
            # A wrist near a low, rising ball can indicate a pickup or volley.
            # At the net a redirection can be almost entirely horizontal.
            wrists=[np.hypot(j[0]-x,j[1]-z)/h for j in player['pose'][9:11] if j[2]>.4]
            near_hand=bool(wrists) and min(wrists)<.57
            if side==0 and not serve and ((not leaving and abs(points[later,0]-x)<.65*h) or (abs(dx)<.33 and dy>.23)):
                stroke=False
            volley=(side==0 and near_hand and (
                (kink>.23 and np.argmin(y[i-2:i+3])==2 and abs(dy)<.46) or
                (np.nanargmax(window)==i-start and dy>.1 and 0<incoming[1]
                 and outgoing[1]*fps<-.08*height and abs(points[later,0]-x)>.40*h)))
            if not (stroke or pickup or serve or return_turn or volley):
                continue
            if left is None and not return_turn:
                continue
            if hits and (i-hits[-1]['frame']<.31*fps or
                         (hits[-1]['side']==side and i-hits[-1]['frame']<.85*fps)):
                continue
            hits.append(dict(frame=i,side=side,poseFrame=pose_index,
                             evidence='overhead' if serve or (overhead and stroke) else 'turn'))
            break
    return hits


def landings(ball, hits, fps, H, height):
    """Search the whole track for vertical velocity breaks, including before a missed hit."""
    if len(ball)<5:
        return []
    pts=np.array([p[:2] if p else [np.nan,np.nan] for p in ball])
    y=pts[:,1]
    span=max(2,round(fps*.10))
    candidates=[]
    for i in range(span,len(ball)-span):
        if not ball[i] or ball[i][2]!='observed':
            continue
        # Evidence must bracket the kink. A long interpolation can itself
        # create a false change of velocity at either end of the gap.
        if not (ball[i+1] and ball[i+1][2]=='observed') or not any(
                p and p[2]=='observed' for p in ball[i-span:i]):
            continue
        if any(abs(s['frame']-i)<fps*.185 for s in hits):
            continue
        change=2*y[i]-y[i-span]-y[i+span]
        if not np.isfinite(change):
            continue
        lateral,depth=project([pts[i]],H)[0]
        if not 1.6<abs(depth)<13 or abs(lateral)>5.8:
            continue
        # The far end projects to fewer pixels. A near-end bounce must
        # arrive moving down the screen, a far-end one must exit upward.
        if depth>0:
            if change<.036*height or y[i]-y[i-span]<.035*height:
                continue
        elif change<.022*height or y[i]-y[i+span]<.012*height:
            continue
        if abs(2*pts[i,0]-pts[i-span,0]-pts[i+span,0])>max(.04*height,1.35*change):
            continue
        candidates.append((change,i,[round(float(lateral),2),round(float(depth),2)]))
    picked=[]
    for change,i,point in sorted(candidates,reverse=True):
        if any(abs(r['frame']-i)<fps*.35 for r in picked):
            continue
        picked.append(dict(frame=i,landing=point))
    return sorted(picked,key=lambda r:r['frame'])


def attach(hits, bounces, fps):
    for k,hit in enumerate(hits):
        start=hit['frame']
        end=hits[k+1]['frame'] if k+1<len(hits) else np.inf
        for b in bounces:
            elapsed=(b['frame']-start)/fps
            if .19<=elapsed<=1.75 and b['frame']<end and (b['landing'][1]<0)==bool(hit['side']):
                hit.update(bounce=b['frame'],landing=b['landing'])
                break
    return hits


def events(ball, poses, width, height, fps, H):
    hits=contacts(ball,poses,width,height,fps)
    return attach(hits,landings(ball,hits,fps,H,height),fps)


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
    hits=contacts(ball,poses,width,height,fps)
    bounces=landings(ball,hits,fps,H,height)
    return dict(width=width,height=height,fps=fps,frames=frames,
                shots=attach(hits,bounces,fps),bounces=bounces)
