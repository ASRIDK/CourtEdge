"""Forward-only tennis tracking. Each competing path stores its last measurement only."""
from dataclasses import dataclass
from math import hypot, log
from live_candidates import Spot, SpotDetector


@dataclass(frozen=True)
class Path:
    x: float
    y: float
    vx: float
    vy: float
    score: float
    hits: int
    age: int = 0


@dataclass(frozen=True)
class Fix:
    x: float
    y: float
    status: str
    score: float


def evidence(p: Spot) -> float:
    # Faster near-camera balls leave larger spots. Use this as a soft preference.
    expected = 9 + .00025*p.y*p.y
    return (.8 + min(2.4, p.strength/48) - .45*abs(log(p.area / expected))
            - .4*abs(log(p.width/p.height)) - log(1+p.clutter/45))


class Association:
    """A small beam of recent routes. No rewinding or interpolation of past outputs."""
    def __init__(self):
        self.routes = []

    def step(self, spots):
        routes = []
        for p in spots:
            best, hits, vx, vy = 0, 1, 0., 0.
            for path in self.routes:
                dt = path.age + 1
                dx,dy = (p.x-path.x)/dt,(p.y-path.y)/dt
                speed = hypot(dx,dy)
                if speed > 72:
                    continue
                bonus = 0.
                if path.hits > 1:
                    change = hypot(dx-path.vx,dy-path.vy)
                    bonus = 2.4 - min(6., change*.30)
                candidate = path.score*.88 + bonus - max(0,4-speed)*.60
                if candidate>best:
                    best, hits = candidate, path.hits+1
                    gain = .88 if hits>2 else 1.
                    vx,vy = dx*gain+path.vx*(1-gain),dy*gain+path.vy*(1-gain)
            score = min(17.,best+evidence(p))
            if score>0:
                routes.append(Path(p.x,p.y,vx,vy,score,hits))
        for r in self.routes:
            if r.age < 3 and r.score > 3:
                routes.append(Path(r.x,r.y,r.vx,r.vy,r.score-2.8,r.hits,r.age+1))
        self.routes = sorted(routes,key=lambda a:a.score,reverse=True)[:28]
        if not self.routes:
            return None
        best = self.routes[0]
        if best.hits < 2 or best.score < 3:
            return None
        x,y = best.x+best.vx*best.age,best.y+best.vy*best.age
        if not (0<=x<1280 and 0<=y<720):
            return None
        return Fix(x,y,'coast' if best.age else 'observed',best.score)


class LiveTracker:
    """One tracker per continuous 30 fps view. Start a new instance after a camera cut."""
    def __init__(self, mode="kalman"):
        if mode not in ("kalman","beam","peak"):
            raise ValueError("Choose kalman, beam or peak")
        self.mode = mode
        self.detector = SpotDetector()
        self.association = Association()
        if mode == "kalman":
            from live_motion import Motion
            self.motion = Motion()

    def push(self, frame):
        spots = self.detector.push(frame)
        if self.mode == "peak":
            fix = Fix(spots[0].x,spots[0].y,"observed",spots[0].strength) if spots else None
        else:
            fix = self.association.step(spots)
            if self.mode == "kalman":
                fix = self.motion.update(fix)
        if fix is None:
            return None
        height,width = frame.shape[:2]
        return Fix(fix.x*width/1280,fix.y*height/720,fix.status,fix.score)
