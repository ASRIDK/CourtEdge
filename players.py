"""Estimate player pose in two independently tracked half-court regions."""
from pathlib import Path
import cv2 as cv
import numpy as np

MODEL = Path(__file__).parent / 'models/pose.onnx'
COURT = np.float32([[-5.485, -11.885], [5.485, -11.885], [5.485, 11.885], [-5.485, 11.885]])


def homography(corners, width, height):
    xy = np.float32(corners)
    if xy.shape != (4, 2) or not np.isfinite(xy).all() or xy.min() < 0 or xy.max() > 1:
        raise ValueError('Enter four normalized doubles corners in clockwise order from top left')
    if not cv.isContourConvex(xy) or cv.contourArea(xy, oriented=True) < .02 or xy[0,1] >= xy[3,1] or xy[0,0] >= xy[1,0]:
        raise ValueError('Invalid court geometry')
    return cv.getPerspectiveTransform(xy * np.float32([width, height]), COURT)


def project(xy, transform):
    return cv.perspectiveTransform(np.float32(xy).reshape(-1, 1, 2), transform)[:,0]


class HalfCourt:
    def __init__(self, transform, near):
        self.near = near
        self.H = transform
        sign = 1 if near else -1
        self.baseline, edge, self.net = project([[0,sign*11.885],[5.485,sign*11.885],[0,0]], np.linalg.inv(transform))
        self.base_width = 2 * abs(edge[0] - self.baseline[0])
        self.previous = None
        self.lost = 0

    def detect(self, net, frame):
        # Follow a player in a tight crop so the distant player remains resolvable.
        if self.previous is not None and self.lost < 4:
            center = self.previous[:2]
            size = max(self.previous[3]*3.35, self.base_width*.42)
        else:
            center = (self.baseline+self.net)/2
            size = self.base_width*1.30
        choices = self._find(net, frame, center, size)
        # When perspective makes the far player tiny, try overlapping crops
        # along the baseline before giving up or switching targets.
        if not choices and not self.near and (self.previous is None or self.lost>=2):
            for offset in (-.32, .32, 0):
                origin = self.baseline + self.base_width*np.array([offset, -.07])
                choices.extend(self._find(net, frame, origin, self.base_width*.68))
        if not choices:
            self.lost += 1
            return None
        _,box,d,joints = max(choices,key=lambda a:a[0])
        self.previous = box
        self.lost = 0
        return dict(box=box.tolist(),score=round(float(d[4]),3),
                    pose=joints.tolist())

    def _find(self, net, frame, center, size):
        h, w = frame.shape[:2]
        size = min(int(size), w, h)
        x,y = np.clip(np.round(center-size/2).astype(int), [0,0], [w-size,h-size])
        patch = frame[y:y+size,x:x+size]
        net.setInput(cv.dnn.blobFromImage(patch, 1/255, (640,640), swapRB=True))
        detections = net.forward()[0].T
        choices = []
        for d in detections[detections[:,4] > .20]:
            box = d[:4] * (size/640)
            box[:2] += [x,y]
            cx,cy,bw,bh = box
            feet = [cx, cy+bh*.5]
            u,v = project([feet],self.H)[0]
            if abs(u)>8.2 or not -.45 < (v if self.near else -v) < 17.6:
                continue
            if not self.base_width*.062 < bh < self.base_width*.29:
                continue
            # Penalize ball kids at the perimeter and switches to other people.
            cost = .1*abs(u)/6 + max(0,abs(v)-14.7)*.18
            if self.previous is not None and self.lost < 4:
                dist = np.linalg.norm(self.previous[:2]-box[:2])/self.previous[3]
                if dist > 1.1 + .4*self.lost:
                    continue
                cost += .25*dist
            joints = d[5:].reshape(-1,3).copy()
            joints[:,:2] = joints[:,:2]*(size/640)+[x,y]
            choices.append((d[4]-cost, box, d, joints))
        return choices


def track(video, config):
    cap = cv.VideoCapture(str(video))
    if not cap.isOpened():
        raise ValueError(f'Cannot decode {video}')
    w,h,fps = (cap.get(i) for i in (3,4,5))
    H = homography(config['corners'],w,h)
    trackers = [HalfCourt(H,near) for near in (False,True)]
    net = cv.dnn.readNetFromONNX(str(MODEL))
    rows = []
    while True:
        ok,frame = cap.read()
        if not ok:
            break
        rows.append([t.detect(net,frame) for t in trackers])
    cap.release()
    return rows
