"""Check the downloadable review without requiring a video encoder or camera."""
from base64 import b64decode
import json
from pathlib import Path
import unittest

from make_review import assemble
from practice_court import position, screen


ROOT = Path(__file__).resolve().parents[1]


class Review(unittest.TestCase):
    def test_synthetic_download_matches_the_current_editor(self):
        html = (ROOT / 'CourtEdge.html').read_text(encoding='utf-8')
        video = b64decode(html.split('src="data:video/mp4;base64,')[1].split('"')[0], validate=True)
        data = json.loads(html.split('const data=')[1].split(', $=')[0])
        self.assertIs(data['demo'], True)
        self.assertEqual(data['fps'], 30)
        self.assertEqual(len(data['rows']), 252)
        self.assertIsNone(data['rows'][91][0])
        self.assertEqual(data['rows'][92][0], list(screen(*position(92))))
        self.assertEqual(data['rows'][92][0], [711, 365])
        self.assertEqual(html, assemble(data, video),
                         "Regenerate CourtEdge.html from the synthetic example")

    def test_single_frame_local_review_has_no_external_script_or_reference(self):
        data = {'demo': False, 'fps': 29.97, 'rows': [[None, None, None, None]]}
        html = assemble(data, b'video')
        self.assertIn('data:video/mp4;base64,dmlkZW8=', html)
        self.assertIn('function createReviewEdits(', html)
        self.assertIn('function refreshEditor(', html)
        self.assertNotIn('<script src', html)
        self.assertNotIn('__', html)
        self.assertEqual(json.loads(html.split('const data=')[1].split(', $=')[0]), data)

    def test_invalid_floats_cannot_break_the_inline_payload(self):
        with self.assertRaises(ValueError):
            assemble({'fps': float('nan')}, b'video')
