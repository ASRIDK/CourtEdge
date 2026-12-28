"""Geometry and tracking invariants plus a regression check on the reviewed clip."""
import json
from pathlib import Path
import unittest

import numpy as np

from ball import trace
from metrics import motion, events
from players import COURT, homography, project

ROOT = Path(__file__).resolve().parents[1]
CORNERS = json.loads((ROOT / "data/vienna.json").read_text())["corners"]
H = homography(CORNERS, 1920, 1080)


class Geometry(unittest.TestCase):
    def test_metric_projection(self):
        points = np.float32(CORNERS) * [1920, 1080]
        np.testing.assert_allclose(project(points, H), COURT, atol=.001)
        # Net center at the ground, separate from the calibration corners.
        self.assertLess(float(np.linalg.norm(project([[958, 516]], H))), .15)

    def test_reject_crossed_or_degenerate_court(self):
        for corners in ([CORNERS[0]]*4, CORNERS[:2] + CORNERS[2:][::-1]):
            with self.assertRaises(ValueError):
                homography(corners, 1920, 1080)

    def test_distance_does_not_span_tracking_loss(self):
        def player(x):
            return {"box": [x, 600, 80, 160], "pose": [[0, 0, 0]]*17}
        rows = [[player(500)]]*5 + [[None]] + [[player(1000)]]*7
        positions = motion(rows, 0, H, 30)
        self.assertEqual(positions[-1][-1], 0.)
        self.assertIsNone(positions[5])


class Ball(unittest.TestCase):
    def test_gap_is_flagged_and_ends_are_not_extrapolated(self):
        frames = [[[450+i*8, 320, 130, 120, 45, 7, 7]] for i in range(20)]
        for i in (0, 9, 10, 19):
            frames[i] = []
        track = trace(frames, [[None, None]]*20, 1920, 1080, 30)
        self.assertEqual(track[9], [522., 320., 'interpolated'])
        self.assertEqual(track[11][2], 'observed')
        self.assertIsNone(track[0])
        self.assertIsNone(track[-1])

    def test_empty_frame_sequence(self):
        poses = [[None, None]]*30
        track = trace([[]]*30, poses, 1920, 1080, 30)
        self.assertEqual(track, [None]*30)
        self.assertEqual(events(track, poses, 1920, 1080, 30, H), [])


@unittest.skipUnless((ROOT/'output/analysis.json').is_file(), 'Generate the optional Vienna analysis first')
class ViennaRegression(unittest.TestCase):
    """These checks are against the development clip, not held-out validation."""
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads((ROOT/'output/analysis.json').read_text())

    def test_coverage(self):
        rows = self.report['frames']
        self.assertEqual(len(rows), 214)
        self.assertTrue(all(all(f['players']) for f in rows))
        self.assertGreaterEqual(sum(1 for f in rows if f['ball'] and f['ball'][2]=='observed'), 200)
        self.assertEqual(rows[170]['ball'][2], 'interpolated')

    def test_visible_contacts_and_missing_bounce(self):
        shots = self.report['shots']
        # Approximate racket contact frames reviewed on the video. Allow motion blur.
        self.assertEqual([s['side'] for s in shots], [1, 0, 1, 0, 1])
        np.testing.assert_allclose([s['frame'] for s in shots], [10, 56, 95, 129, 182], atol=2)
        self.assertNotIn('landing', shots[3])
        self.assertEqual([s['bounce'] for s in shots if 'bounce' in s], [47, 81, 118, 203])

    def test_viewer_built(self):
        html = (ROOT/'output/CourtEdge.html').read_text()
        self.assertNotIn('@@', html)
        self.assertIn('data:video/mp4;base64,', html)
        self.assertIn('Shot sequence', html)
