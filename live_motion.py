"""Independent constant-velocity Kalman updates on the two image axes."""
import numpy as np
from live_track import Fix


class Motion:
    """One shared 2×2 covariance works because the two axes use identical noise."""
    def __init__(self):
        self.x = None
        self.age = 0

    def update(self, fix):
        observed = fix is not None and fix.status == "observed"
        if observed:
            measurement = np.array([fix.x,fix.y])
        # Do not feed an extrapolated position back as a new measurement.
        if self.x is not None:
            transition = np.array([[1.,1.],[0.,1.]])
            self.x = transition @ self.x
            process_noise = 36*np.array([[.25,.5],[.5,1.]])
            self.p = transition @ self.p @ transition.T + process_noise
            self.age += 1
        if observed:
            if self.x is None or np.linalg.norm(measurement-self.x[0]) > 50:
                self.x = np.array([measurement,np.zeros(2)])
                self.p = np.diag([4.,625.])
            else:
                gain = self.p[:,0]/(self.p[0,0]+4.)
                self.x += np.outer(gain,measurement-self.x[0])
                self.p -= np.outer(gain,self.p[0])
            self.age = 0
        if self.x is None or self.age > 2:
            self.x = None
            return None
        px,py = map(float,self.x[0])
        if not (0 <= px < 1280 and 0 <= py < 720):
            return None
        return Fix(px,py,"observed" if observed else "coast",fix.score if observed else 0.)
