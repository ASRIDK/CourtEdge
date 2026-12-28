"""Checks on scoring and the data underlying the review controls."""
import json
import unittest

from validate import evaluate, event_score, get_labels, DATA, OUT, SAMPLES


class ScoringTests(unittest.TestCase):
    def test_duplicates_and_tolerance(self):
        labels = [dict(event=e) for e in [0, 0, 1, 1, 0, 0, 0, 2, 0, 1]]
        counts = event_score(labels, [0, 3, 6], event=1)
        self.assertEqual(counts['correct'], 1)
        self.assertEqual(counts['missedIntervals'], [[9, 9]])
        self.assertEqual(counts['extra'], [3, 6])
        self.assertEqual(event_score(labels, [9], event=2)['correct'], 1)

    def test_missing_positions_count_against_score(self):
        labels = [dict(visibility=v, xy=[200, 300], event=0) for v in [1, 1, 2, 2, 0, 3]]
        positions = [[200, 308, 'observed'], None, [200, 309, 'observed'],
                     [201, 300, 'interpolated'], [199, 300, 'observed'], None]
        data = dict(width=1280, height=720, frames=[dict(ball=x) for x in positions], shots=[])
        result = evaluate(data, labels)
        self.assertEqual(result['visible'], 4)
        self.assertEqual(result['correct'], 2)
        self.assertEqual(result['directCorrect'], 1)
        self.assertEqual(result['hiddenDirect'], 1)
        self.assertEqual(result['review'], [1, 2, 4])
        self.assertEqual(result['medianPx'], 8.0)
        with self.assertRaises(ValueError):
            evaluate(data, labels[:-1])

    def test_replays_have_matching_video_labels_and_scores(self):
        if not (OUT / 'results.json').exists():
            self.skipTest("Generate the optional TrackNet replays first.")
        reports = json.loads((OUT / 'results.json').read_text())
        self.assertEqual([k for k, v in reports.items() if v['role']=='Holdout'], ['game2','game5','game7'])
        for g in SAMPLES:
            with self.subTest(game=g):
                name = f'game{g}'
                folder = OUT / name
                labels = get_labels(DATA / f'{name}.csv')
                data = json.loads((folder / 'analysis.json').read_text())
                self.assertEqual(data['validation']['labels'], labels)
                self.assertEqual(data['calibration']['method'],'auto')
                self.assertEqual(len(data['calibration']['lines']),9)
                self.assertEqual(len(data['validation']['clips']),len(SAMPLES))
                for shot in data['shots']:
                    self.assertIn(shot['kind'], {'Serve','Forehand','Backhand','Unresolved'})
                    if data['calibration']['checkFit']:
                        self.assertNotIn('direction',shot)
                        self.assertNotIn('groundKmhRange',shot)
                    if 'groundKmhRange' in shot:
                        self.assertGreater(shot['bounce'],shot['frame'])
                        self.assertEqual(data['frames'][shot['frame']]['ball'][2],'observed')
                for key, value in evaluate(data, labels).items():
                    self.assertEqual(value, reports[name][key])
                html = (folder / 'CourtEdge.html').read_text()
                self.assertIn('Next mismatch', html)
                self.assertNotIn('@@', html)
                self.assertTrue(all(0 <= i < len(labels) for i in reports[name]['review']))


if __name__ == '__main__':
    unittest.main()
