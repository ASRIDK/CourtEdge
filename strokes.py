"""Interpretable stroke cues and straight-line ground speed estimates."""
import numpy as np

from players import project


def classify(shot, frames, hand):
    """Orient the ball relative to the hitter, reversing lateral axes across the net."""
    t, side = shot['frame'], shot['side']
    row = frames[t]
    p = frames[shot['poseFrame']]['players'][side]
    if shot['evidence']=='overhead':
        return 'Serve', 'Overhead contact at the start of the clip'
    if hand not in ('R','L'):
        return 'Unresolved', 'Playing hand not supplied'
    if t!=shot['poseFrame'] or not p or not row['ball'] or row['ball'][2]!='observed':
        return 'Unresolved', 'Missing pose or ball at contact'
    torso = [p['pose'][i][0] for i in (5,6,11,12) if p['pose'][i][2]>.45]
    if len(torso)<3:
        return 'Unresolved', 'Insufficient shoulder and hip evidence'
    dx = (row['ball'][0]-np.median(torso))/p['box'][3]
    if abs(dx)<.20 or abs(dx)>1.25:
        return 'Unresolved', 'Ambiguous contact side'
    orientation = (1 if side else -1)*(1 if hand=='R' else -1)
    stroke = 'Forehand' if dx*orientation>0 else 'Backhand'
    rel = 'right' if (dx>0)==bool(side) else 'left'
    arm = 'right' if hand=='R' else 'left'
    return stroke, f"Contact on the player’s {rel} · {arm}-handed"


def target(origin, landing):
    if abs(landing[0])<=1.37:
        return 'Middle'
    if abs(origin[0])<.9:
        return 'Wide placement'
    return 'Crosscourt' if origin[0]*landing[0]<0 else 'Same side'


def speed_range(distance, ticks, fps):
    """Show sensitivity to +/- 1 frame per endpoint and +/- 1.5 m displacement.
    The band is a scenario range. It has no statistical coverage guarantee.
    """
    if ticks <= 4 or distance <= 1.5 or fps <= 0:
        return None
    low = (distance-1.5)*fps*3.6/(ticks+2)
    high = (distance+1.5)*fps*3.6/(ticks-2)
    return [int(np.floor(low)), int(np.ceil(high))]


def enrich(report, transform, hands, calibration):
    """Attach estimates only where there is sufficient tracking evidence."""
    frames, fps = report['frames'], report['fps']
    inverse = np.linalg.inv(transform)
    usable = calibration.get('support',1)>=.90 and calibration.get('minFrameSupport',1)>=.75
    calibration['checkFit']=not usable
    summary = []
    for shot in report['shots']:
        side,t = shot['side'],shot['frame']
        kind, reason = classify(shot, frames, hands[side])
        shot.update(kind=kind, cue=reason)
        player = frames[t]['players'][side]
        if not player or not player['ground'] or not frames[t]['ball']:
            continue
        x,y = player['ground'][:2]
        # Assume the impact occurs at the player's depth. Use the court width
        # at that depth to convert the lateral offset. Never project the ball's
        # image y coordinate onto the floor while it is airborne.
        a,b = project([[-5.485,y],[5.485,y]],inverse)
        if b[0]-a[0]<1:
            continue
        contact_x = (frames[t]['ball'][0]-a[0])*10.97/(b[0]-a[0])-5.485
        origin = [round(float(contact_x),2), y]
        if not usable or abs(contact_x-x)>2.0:
            continue
        shot['origin']=origin
        if 'landing' not in shot:
            continue
        shot['direction']=target(origin,shot['landing'])
        dt=shot['bounce']-t
        shot['flightMs']=round(dt*1000/fps)
        distance=float(np.linalg.norm(np.subtract(shot['landing'],origin)))
        if dt/fps<.27 or dt/fps>1.55 or distance<6 or abs(y)<3:
            continue
        if frames[t]['ball'][2]!='observed' or abs(y)>=16:
            continue
        flight=frames[t:shot['bounce']+1]
        if sum(bool(r['ball']) and r['ball'][2]=='observed' for r in flight)<.75*len(flight):
            continue
        bounds=speed_range(distance,dt,fps)
        if bounds and bounds[1]<265:
            shot['groundKmhRange']=bounds
    for side in (0,1):
        shots=[s for s in report['shots'] if s['side']==side]
        mapped=[s for s in shots if 'direction' in s]
        zones=[int(abs(s['landing'][0])>1.37)*int(np.sign(s['landing'][0])) for s in mapped]
        summary.append(dict(side=side,shots=len(shots),mapped=len(mapped),
                            left=zones.count(-1),center=zones.count(0),right=zones.count(1),
                            crosscourt=sum(s['direction']=='Crosscourt' for s in mapped)))
    report['placements']=summary
    return report
