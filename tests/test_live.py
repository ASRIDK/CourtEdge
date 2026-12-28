"""No recordings, camera, label downloads or credentials are required."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest
import numpy as np
import cv2 as cv

from live_benchmark import evaluate
from live_candidates import SpotDetector
from live_motion import Motion
from live_track import Fix, LiveTracker
from practice_court import sample


ROOT = Path(__file__).resolve().parents[1]


def run(n,mode="kalman"):
    tracker = LiveTracker(mode)
    return [tracker.push(sample(i)[0]) for i in range(n)]


class Tracking(unittest.TestCase):
    def test_prefix_independence_for_every_method(self):
        for mode in ("peak","beam","kalman"):
            results = run(47,mode)
            self.assertEqual(results[:35],run(35,mode))
            self.assertEqual(results[:39],run(39,mode))

    def test_new_tracker_has_no_state(self):
        first = sample(10)[0]
        self.assertIsNone(LiveTracker().push(first))

    def test_invalid_images(self):
        detector = SpotDetector()
        for bad in (None,np.zeros((4,4)),np.zeros((4,4,3)),np.zeros((4,4,4),dtype=np.uint8)):
            with self.assertRaises(ValueError):
                detector.push(bad)

    def test_static_scene(self):
        tracker = LiveTracker()
        frame = sample(12)[0]
        for _ in range(10):
            self.assertIsNone(tracker.push(frame))

    def test_synthetic_tracking_floor(self):
        results = run(126)
        labels = [sample(i)[1] for i in range(126)]
        scores = evaluate(results,labels)
        self.assertEqual(scores["visible"],121)
        self.assertGreater(scores["accuracy"],.80)

    def test_reject_unknown_method(self):
        with self.assertRaises(ValueError):
            LiveTracker("offline")

    def test_resized_frame_returns_original_coordinates(self):
        tr = LiveTracker()
        ok = 0
        for i in range(35):
            frame,xy = sample(i)
            f = tr.push(cv.resize(frame,(640,360)))
            if f and np.hypot(f.x-xy[0]/2,f.y-xy[1]/2)<6:
                ok += 1
        self.assertGreater(ok,24)

    def test_kalman_stops_coasting_and_resets(self):
        m = Motion()
        self.assertIsNone(m.update(None))
        m.update(Fix(30,40,"observed",9))
        m.update(Fix(40,40,"observed",9))
        self.assertAlmostEqual(m.update(None).x,50,delta=1)
        self.assertEqual(m.update(Fix(500,500,"coast",6)).status,"coast")
        self.assertIsNone(m.update(None))
        self.assertEqual(m.update(Fix(810,99,"observed",9)).x,810)

    def test_misses_count_against_accuracy(self):
        fix = Fix(10,11,"observed",4)
        scores = evaluate([fix,None,fix],[(18,11),(20,21),None])
        self.assertEqual(scores["accuracy"],.5)
        self.assertEqual(scores["hidden_with_estimate"],1)
        self.assertEqual(scores["misses"],1)
        with self.assertRaises(ValueError):
            evaluate([fix],[])

    def test_cli_writes_one_record_per_frame_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)/'saved.jsonl'
            cmd = [sys.executable,'-B',str(ROOT/'live.py'),'--frames','12','--log',str(out)]
            subprocess.run(cmd,check=True,capture_output=True,timeout=30)
            lines = out.read_text().splitlines()
            self.assertEqual([json.loads(l)["frame"] for l in lines],list(range(12)))
            self.assertNotEqual(subprocess.run(cmd,capture_output=True,timeout=30).returncode,0)
            self.assertEqual(out.read_text().splitlines(),lines)

    def test_all_prefix_reports_match_checked_in_source(self):
        import hashlib
        for branch in ("dev","eval"):
            data = json.loads((ROOT/f"benchmarks/live-{branch}.json").read_text())
            self.assertEqual(data["split"],"development" if branch=="dev" else "evaluation")
            for file,digest in data["implementation"].items():
                self.assertEqual(hashlib.sha256((ROOT/file).read_bytes()).hexdigest(),digest)
            for clip in data["clips"].values():
                self.assertEqual(len(clip["prefix_lengths_verified"]),3)


if __name__ == "__main__":
    unittest.main()
