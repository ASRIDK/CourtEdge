"""Produce a local, self-contained tracker review. The built-in example needs no data."""
import argparse
from base64 import b64encode
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import cv2 as cv
import numpy as np
from live_track import LiveTracker
from practice_court import sample


def assemble(payload, video):
    """Keep local reviews self-contained, including the offline editor."""
    root = Path(__file__).parent
    html = (root / "review.html").read_text(encoding="utf-8")
    html = html.replace("__EDIT_MODEL__", (root / "review_edits.js").read_text(encoding="utf-8"))
    html = html.replace("__REVIEW_FLAGS__", (root / "review_flags.js").read_text(encoding="utf-8"))
    html = html.replace("__REPAIR_CONTROLS__", (root / "review_controls.js").read_text(encoding="utf-8"))
    html = html.replace("__PAYLOAD__", json.dumps(payload, separators=(',', ':'), allow_nan=False))
    return html.replace("__VIDEO__", b64encode(video).decode("ascii"))


def render(destination, source=None, limit=900):
    if source and not source.is_file():
        raise ValueError("Select an existing, local video")
    if destination.exists() or destination.is_symlink() or destination.suffix.lower()!=".html":
        raise ValueError("Choose a new .html file")
    if not 1<=limit<=900:
        raise ValueError("Select between one and 900 frames")
    cv.setNumThreads(2)
    modes = ["kalman","beam","peak"]
    trackers = [LiveTracker(name) for name in modes]
    rows = []
    with TemporaryDirectory() as folder:
        clip = Path(folder)/'court.mp4'
        cap = cv.VideoCapture(str(source)) if source else None
        writer = None
        try:
            if cap and not cap.isOpened():
                raise ValueError("Video cannot be decoded")
            fps = cap.get(cv.CAP_PROP_FPS) if cap else 30.
            if not np.isfinite(fps) or not 1<=fps<=240:
                raise ValueError("Video frame rate is unavailable")
            writer = cv.VideoWriter(str(clip),cv.VideoWriter_fourcc(*'avc1'),fps,(1280,720))
            if not writer.isOpened():
                raise RuntimeError("The review needs OpenCV with H.264 support")
            for n in range(limit if cap else min(252,limit)):
                if cap:
                    ok,frame = cap.read()
                    if not ok:
                        break
                    h,w = frame.shape[:2]
                    if abs(w/h-16/9)>.035:
                        raise ValueError("Choose landscape 16:9 footage for CourtEdge Review")
                    frame = cv.resize(frame,(1280,720))
                    target = None
                else:
                    frame,target = sample(n)
                writer.write(frame)
                row = [target]
                for tracker in trackers:
                    fix = tracker.push(frame)
                    row.append([round(fix.x,2),round(fix.y,2),fix.status] if fix else None)
                rows.append(row)
        finally:
            if cap:
                cap.release()
            if writer:
                writer.release()
        if not rows:
            raise ValueError("No readable frames")
        payload = dict(demo=not bool(source),fps=fps,rows=rows)
        html = assemble(payload, clip.read_bytes())
    destination.parent.mkdir(exist_ok=True,parents=True)
    with destination.open("x",encoding="utf-8") as file:
        file.write(html)
    print(f"Review ready. {len(rows)} frames, {len(html)//1024} KiB.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--video",type=Path,help="Local 16:9 clip. Output contains re-encoded footage.")
    p.add_argument("--out",type=Path,default=Path("output/Review.html"))
    p.add_argument("--frames",type=int,default=900,help="Up to 900 frames")
    args = p.parse_args()
    render(args.out,args.video,args.frames)
