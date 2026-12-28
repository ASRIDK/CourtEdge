"""Replay labeled local 720p TrackNet clips without giving the model label access."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import platform
from time import perf_counter_ns

import cv2 as cv
import numpy as np
from live_track import LiveTracker

SPLIT = {"development":[1,3,4,9], "evaluation":[2,5,7]}
MODES = ("peak","beam","kalman")


def predictions(video, mode, limit=None):
    cap = cv.VideoCapture(str(video))
    if not cap.isOpened():
        raise ValueError(f"Cannot open {video.name}")
    tracker, sequence, costs = LiveTracker(mode), [], []
    try:
        if abs(cap.get(cv.CAP_PROP_FPS)-30) > .2:
            raise ValueError("This benchmark requires 30 fps clips")
        while limit is None or len(sequence)<limit:
            ok, frame = cap.read()
            if not ok:
                break
            if frame.shape[:2] != (720,1280):
                raise ValueError("Use 1280 × 720 video matching the annotations")
            start = perf_counter_ns()
            sequence.append(tracker.push(frame))
            costs.append((perf_counter_ns()-start)/1e6)
    finally:
        cap.release()
    if not sequence:
        raise ValueError("Empty clip")
    return sequence, costs


def references(path):
    with path.open(encoding="utf-8-sig",newline="") as f:
        reader = csv.reader(f)
        next(reader)
        out = []
        for i,row in enumerate(reader):
            if row[0].strip()!=f"{i:04d}.jpg" or row[1].strip() not in ("0","1","2","3"):
                raise ValueError(f"Invalid frame label in {path.name}")
            out.append((int(row[2]),int(row[3])) if int(row[1]) in (1,2) else None)
        return out


def evaluate(pred, truth):
    errors = []
    rejected = 0
    good = 0
    hidden = 0
    for v,xy in zip(pred,truth,strict=True):
        if xy is None:
            hidden += v is not None
        elif v is None:
            rejected += 1
        else:
            e = float(np.hypot(v.x-xy[0],v.y-xy[1]))
            good += e <= 8
            errors.append(e)
    visible = len(errors)+rejected
    return {"within8":good,"visible":visible,"misses":rejected,
            "accuracy":round(good/visible,5) if visible else None,
            "median_px_if_located":round(float(np.median(errors)),2) if errors else None,
            "p95_px_if_located":round(float(np.percentile(errors,95)),2) if errors else None,
            "hidden_with_estimate":hidden,"hidden":len(pred)-visible}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data",type=Path,default=Path("data/validation"))
    parser.add_argument("--out",type=Path,default=Path("output/live.json"))
    parser.add_argument("--split",choices=SPLIT,default="development")
    parser.add_argument("--prefix-check",action="store_true")
    args = parser.parse_args()
    cv.setNumThreads(2)
    result = {"split":args.split,"python":platform.python_version(),"machine":platform.machine(),
              "opencv":cv.__version__, "numpy":np.__version__, "cv_threads":cv.getNumThreads(),
              "timing":"push only, milliseconds per frame, excludes file decoding and drawing",
              "implementation":{p:sha256(Path(__file__).with_name(p).read_bytes()).hexdigest()
                                 for p in ("live_candidates.py","live_track.py","live_motion.py")},
              "clips":{},"overall":{}}
    group = {m:([],[],[]) for m in MODES}
    for g in SPLIT[args.split]:
        key = f"game{g}"
        video = args.data/(key+".mp4")
        clip = {"sha256":sha256(video.read_bytes()).hexdigest()}
        runs = {m:predictions(video,m) for m in MODES}
        if args.prefix_check:
            limits = sorted({int(len(runs["kalman"][0])*k) for k in (.23,.61,.90)})
            for t in limits:
                seen,_ = predictions(video,"kalman",limit=t)
                if seen != runs["kalman"][0][:t]:
                    raise RuntimeError(f"Prefix mismatch at {t}")
            clip["prefix_lengths_verified"] = limits
        labels = references(args.data/(key+".csv"))
        for mode,(pred,times) in runs.items():
            clip[mode]=evaluate(pred,labels)
            for dst,src in zip(group[mode],(pred,labels,times)):
                dst.extend(src)
        result["clips"][key]=clip
        print(key,clip["kalman"],flush=True)
    for mode,(pred,truth,cost) in group.items():
        result["overall"][mode] = dict(evaluate(pred,truth),frames=len(pred),
                    p50_ms=round(float(np.median(cost)),3),
                    p95_ms=round(float(np.percentile(cost,95)),3),
                    over_33ms=sum(x>1000/30 for x in cost))
    print(result["overall"])
    args.out.parent.mkdir(exist_ok=True,parents=True)
    args.out.write_text(json.dumps(result,indent=2)+"\n")


if __name__ == "__main__":
    main()
