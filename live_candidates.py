"""Small, bright moving points from the current image and earlier images only."""
from collections import deque
from dataclasses import dataclass
import math
import cv2 as cv
import numpy as np


@dataclass(frozen=True)
class Spot:
    x: float
    y: float
    strength: float
    brightness: float
    area: int
    width: int
    height: int
    yellow: float
    clutter: float


class SpotDetector:
    """Locations are in a fixed 1280 × 720 coordinate system."""
    def __init__(self):
        self.past = deque(maxlen=4)

    def push(self, frame):
        if frame is None or frame.ndim != 3 or frame.shape[2] != 3 or frame.dtype != np.uint8:
            raise ValueError("Expected an 8-bit BGR image")
        if frame.shape[:2] != (720,1280):
            frame = cv.resize(frame, (1280,720), interpolation=cv.INTER_LINEAR)
        # BGR weights reward a bright yellow-green ball against blue or brown courts.
        signal = cv.transform(frame, np.float32([[-.85, 1.3, .3]]))
        if not self.past:
            self.past.append(signal)
            return []
        base = cv.addWeighted(self.past[-min(2,len(self.past))], .65, self.past[0], .35, 0)
        self.past.append(signal)
        delta = cv.GaussianBlur(cv.subtract(signal,base),(3,3),0)
        count, labels, stats, centers = cv.connectedComponentsWithStats(cv.compare(delta, 17, cv.CMP_GT))
        if count <= 1:
            return []
        x,y,w,h,area = stats.T
        mask = ((area >= 4) & (area < 200) & (x > 6) & (x+w < 1274)
                & (y > 3) & (y+h < 717) & (w < 31) & (h < 31))
        result = []
        footprint = cv.integral(cv.compare(cv.absdiff(signal, base), 22, cv.CMP_GT),sdepth=cv.CV_32S)
        # Keep the work bounded even during camera cuts.
        ids = np.flatnonzero(mask)
        if len(ids)>220:
            return []
        for j in ids:
            a,b,ww,hh,size = map(int,stats[j])
            box = np.s_[b:b+hh,a:a+ww]
            valid = labels[box] == j
            peak = int(delta[box][valid].max())
            if peak < 24:
                continue
            value = float(signal[box][valid].mean())
            if value < 32:
                continue
            bx,by = map(float,centers[j])
            blue,green,red = map(float,frame[round(by),round(bx)])
            left,right = max(0,a-33),min(1280,a+ww+33)
            top,bottom = max(0,b-38),min(720,b+hh+38)
            total = (int(footprint[bottom,right])-int(footprint[top,right])
                     - int(footprint[bottom,left])+int(footprint[top,left]))/255
            result.append(Spot(bx,by,peak,value,size,ww,hh,green-blue,max(0,total-size)))
        return sorted(result,key=lambda p:p.strength*math.sqrt(p.area),reverse=True)[:65]
