"""Recreate the short cut-and-repeat test from the validation MP4s."""
from pathlib import Path
import cv2 as cv
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
DEMO=ROOT/'data/recordings/test-reel.mp4'
EXPECTED=[(45,252),(297,474),(519,721),(766,973)]


def build(path):
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():
        raise FileExistsError(path)
    writer=cv.VideoWriter(str(path),cv.VideoWriter_fourcc(*'avc1'),30,(1280,720))
    if not writer.isOpened():
        raise RuntimeError('No H.264 encoder')
    n=0
    try:
        for game,(start,stop) in zip((1,3,7,1),EXPECTED):
            blank=np.zeros((720,1280,3),np.uint8)
            for _ in range(45):
                writer.write(blank)
                n+=1
            cap=cv.VideoCapture(str(ROOT/f'data/validation/game{game}.mp4'))
            try:
                while True:
                    ok,frame=cap.read()
                    if not ok:break
                    if frame.shape!=blank.shape:raise ValueError('Expected 720p validation frames')
                    writer.write(frame)
                    n+=1
            finally:
                cap.release()
            if n!=stop:raise ValueError(f'Check validation game {game}, expected end at {stop}, got {n}')
            print(game,start,stop)
    finally:
        writer.release()


if __name__=='__main__':
    if not DEMO.exists():build(DEMO)
    print(DEMO)
