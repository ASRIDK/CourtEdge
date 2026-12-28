"""Frame receipt and motion timestamps for a single CourtEdge capture."""
import hashlib
import json
import math
import time
from urllib.parse import urlsplit

import cv2 as cv

from markets import now
from vision_guard import MotionTracker,OUT,RECORDINGS


def feed_clock(pair,config):
    """Only manually identified direct streams can accompany public books."""
    for field in ('ticker','slug','gameId' if pair.get('gameId') else 'condition'):
        if not pair.get(field) or config.get(field)!=pair[field]:
            raise ValueError('Feed identity mismatch for '+field)
    url=urlsplit(config['source'])
    if url.scheme!='https' or not url.hostname or url.username or url.password:
        raise ValueError('Expected a direct HTTPS video stream')
    if config.get('verifiedContinuous') is not True:return None
    clock=config.get('firstFrameUtcMs'),config.get('clockErrorMs')
    if not all(type(v) is int and v>=0 for v in clock):
        raise ValueError('Expected UTC frame origin and uncertainty in milliseconds')
    return clock


def motion_at(f,instant):
    """Most recent processed sample must also represent sufficiently recent play."""
    if not f or f.get('state') not in ('Active','Quiet') or f.get('frameMs') is None:return None
    frame=f['frameMs']
    if not frame<=f['receivedMs']<=f['availableMs']<=instant:return None
    if instant-frame+f['clockErrorMs']>2000:return None
    return f


def digest(path):
    with path.open('rb') as src:return hashlib.file_digest(src,'sha256').hexdigest()


def record_video(folder,stop,anchor,clock,source=None,pace=True):
    """Record all frames in sequence. Video has no audio. Never persist the input URL."""
    demo=source is None
    output=folder/'court.mp4'
    start,t0=anchor
    cap=writer=None
    info=dict(frames=0,sessionId=folder.name,mode='demo' if demo else 'public',clock='source' if clock else 'receipt only')
    try:
        cv.setNumThreads(1)
        info['threshold']=json.loads(OUT.read_text())['threshold']
        if demo:
            path=RECORDINGS/'test-reel.mp4'
            info['sourceHash']=digest(path)
            cap=cv.VideoCapture(str(path))
        else:
            cap=cv.VideoCapture(source,cv.CAP_FFMPEG,[cv.CAP_PROP_OPEN_TIMEOUT_MSEC,8000,
                                                     cv.CAP_PROP_READ_TIMEOUT_MSEC,5000])
        fps=cap.get(cv.CAP_PROP_FPS)
        if not cap.isOpened() or not 5<=fps<=240:raise ValueError('Cannot open video')
        info['fps']=fps
        tracker=MotionTracker(fps)
        first_pts=prev=None
        with (folder/'frames.jsonl').open('x') as out:
            while not stop.is_set():
                ok,image=cap.read()
                if not ok:
                    if not demo and not stop.is_set():info['error']='Feed ended'
                    break
                i=info['frames']
                pts=cap.get(cv.CAP_PROP_POS_MSEC)
                if first_pts is None:first_pts=pts
                if (not math.isfinite(pts) or (prev is not None and pts<=prev)
                        or abs(pts-first_pts-i*1000/fps)>2):
                    raise ValueError('Non-continuous video clock')
                prev=pts
                ms=math.ceil(pts-first_pts)
                if demo and pace:stop.wait(max(0,t0+ms/1000-time.monotonic()))
                received=now() if pace else start+ms
                if pace and abs(received-start-round((time.monotonic()-t0)*1000))>250:
                    raise ValueError('Local clock changed')
                size=image.shape[1],image.shape[0]
                if writer is None:
                    info['size']=size
                    writer=cv.VideoWriter(str(output),cv.VideoWriter_fourcc(*'avc1'),fps,size)
                    if not writer.isOpened():raise ValueError('Cannot encode video')
                if size!=info['size']:raise ValueError('Frame dimensions changed')
                writer.write(image)
                frame=clock[0]+ms if clock else None
                error=clock[1] if clock else 0
                row=dict(frame=i,ptsMs=ms,frameMs=frame,receivedMs=received,clockErrorMs=error)
                if i%tracker.step==0:
                    pair=tracker.push(i,image)
                    far,near=pair if pair else (None,None)
                    state=None
                    if far is not None and near is not None:
                        state='Active' if max(far,near)>=info['threshold'] else 'Quiet'
                    done=now() if pace else received+20
                    row.update(state=state,far=far,near=near,processedMs=done,
                               availableMs=max(done,frame+error if clock else done))
                out.write(json.dumps(row,separators=(',',':'),allow_nan=False)+'\n')
                if 'availableMs' in row:out.flush()
                info['frames']+=1
                info['lastReceivedMs']=received
        if not info['frames']:raise ValueError('No frames decoded')
    except (OSError,ValueError,KeyError,cv.error) as exc:
        info['error']=str(exc) if type(exc) is ValueError else type(exc).__name__
    finally:
        if cap is not None:cap.release()
        if writer is not None:writer.release()
        if output.exists():info['sha256']=digest(output)
        if (folder/'frames.jsonl').exists():info['frameHash']=digest(folder/'frames.jsonl')
        (folder/'video.json').write_text(json.dumps(info,indent=2))
    return info
