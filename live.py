"""Track a ball in a local file, generated example or explicitly requested camera."""
import argparse
from collections import deque
from dataclasses import asdict
import json
from pathlib import Path
import time

import cv2 as cv
import numpy as np

from live_track import LiveTracker
from practice_court import sample


def draw(image, fix, trail):
    out = image.copy()
    scale = out.shape[1]/1280
    trail.append((round(fix.x),round(fix.y)) if fix else None)
    for n,(a,b) in enumerate(zip(trail,list(trail)[1:])):
        if a and b and np.hypot(a[0]-b[0],a[1]-b[1]) < 88*scale:
            cv.line(out,a,b,(244,160+4*n,66),max(1,round(scale*2)),cv.LINE_AA)
    color = (255,219,129) if fix and fix.status=="observed" else (87,168,250)
    if fix:
        cv.circle(out,trail[-1],max(7,round(15*scale)),color,max(1,round(2*scale)),cv.LINE_AA)
    label = fix.status.upper() if fix else "SEARCHING"
    cv.rectangle(out,(14,14),(315,54),(27,22,17),-1)
    cv.putText(out,"COURTEDGE   /   "+label,(24,40),cv.FONT_HERSHEY_DUPLEX,.58,color,1,cv.LINE_AA)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--video",type=Path,help="Local video file, ideally 30 fps")
    source.add_argument("--camera",type=int,help="Optional camera index, opened only with this flag")
    parser.add_argument("--mode",choices=("peak","beam","kalman"),default="kalman")
    parser.add_argument("--show",action="store_true",help="Display a preview, Q to close")
    parser.add_argument("--save",type=Path,help="New annotated MP4 file")
    parser.add_argument("--log",type=Path,help="New JSON Lines file with pixel coordinates")
    parser.add_argument("--frames",type=int,help="Stop after this many frames")
    args = parser.parse_args()
    if args.video and not args.video.is_file():
        parser.error("Choose an existing local file")
    if args.frames is not None and args.frames<=0:
        parser.error("Frame count must be positive")
    if args.camera is not None and args.frames is None and not args.show:
        parser.error("Use --frames or --show to provide a stop condition for a camera")
    if args.save and args.save.suffix.lower()!=".mp4":
        parser.error("Choose an .mp4 filename")
    if args.save and args.log and args.save.resolve()==args.log.resolve():
        parser.error("Video and log paths must differ")
    for path in [args.log,args.save]:
        if path:
            if path.exists() or path.is_symlink():
                parser.error("Output already exists. Choose a new path.")
            path.parent.mkdir(parents=True,exist_ok=True)
    cv.setNumThreads(2)
    demo = args.video is None and args.camera is None
    fps = 30.
    writer = cap = log = None
    frames = observed = coast = count = accurate = 0
    tracker = LiveTracker(args.mode)
    trail = deque(maxlen=13)
    times = deque(maxlen=5000)
    try:
        if not demo:
            cap = cv.VideoCapture(str(args.video) if args.video else args.camera)
            if not cap.isOpened():
                parser.error("Unable to open the video source")
            measured = cap.get(cv.CAP_PROP_FPS)
            if 1 <= measured <= 240:
                fps = measured
        if args.log:
            log = args.log.open('x',encoding='utf-8')
        while args.frames is None or frames<args.frames:
            tick = time.monotonic()
            if demo:
                if frames>=252:
                    break
                frame,truth = sample(frames)
            else:
                valid,frame = cap.read()
                if not valid:
                    break
            before = time.perf_counter_ns()
            fix = tracker.push(frame)
            times.append((time.perf_counter_ns()-before)/1e6)
            if demo and truth is not None:
                count += 1
                accurate += int(fix is not None and np.hypot(fix.x-truth[0],fix.y-truth[1])<=8)
            observed += int(fix is not None and fix.status=="observed")
            coast += int(fix is not None and fix.status=="coast")
            if log:
                row = {"frame":frames,"ball":asdict(fix) if fix else None}
                log.write(json.dumps(row,separators=(',',':'))+'\n')
            frames += 1
            if args.save or args.show:
                overlay = draw(frame,fix,trail)
                if args.save:
                    if writer is None:
                        writer = cv.VideoWriter(str(args.save),cv.VideoWriter_fourcc(*'avc1'),fps,
                                                (frame.shape[1],frame.shape[0]))
                        if not writer.isOpened():
                            parser.error("No H.264 encoder. Use --log or --show instead")
                    writer.write(overlay)
                if args.show:
                    cv.imshow("CourtEdge",overlay)
                    wait = 1 if args.camera is not None else max(1,round(1000*(1/fps-time.monotonic()+tick)))
                    if cv.waitKey(wait) & 255 in (27,ord("q")):
                        break
    finally:
        if writer is not None:
            writer.release()
        if cap is not None:
            cap.release()
        if log is not None:
            log.close()
        if args.show:
            cv.destroyAllWindows()
    if not frames:
        parser.error("No frames decoded")
    result = dict(mode=args.mode,frames=frames,observed=observed,coast=coast,
                  missing=frames-observed-coast,p95_tracking_ms_last_5000=round(float(np.percentile(times,95)),3))
    if demo:
        result.update(synthetic_visible=count,synthetic_within8=accurate)
    print(json.dumps(result,indent=2))


if __name__ == "__main__":
    main()
