"""Score finished replays against independent TrackNet labels, then add a review layer.

Run *after* inference. The tracking and contact code never receive reference coordinates.
"""
import csv
import hashlib
import json
from pathlib import Path
from math import hypot

import numpy as np

from analyze import render, ROOT
from prepare_samples import DATA, SAMPLES, HOLDOUT

OUT = ROOT / 'output/validation'
RADIUS = 8
TOLERANCE = 2


def get_labels(path):
    rows = []
    with path.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.reader(f)
        next(reader)
        for i, row in enumerate(reader):
            name, visibility, x, y, status = (cell.strip() for cell in row[:5])
            if name != f'{i:04d}.jpg' or visibility not in {'0', '1', '2', '3'}:
                raise ValueError(f'Unexpected frame or visibility label in {path} at row {i+2}')
            pt = [int(x), int(y)] if x and y else None
            if visibility in {'1','2'} and pt is None:
                raise ValueError(f'No coordinates for labeled visible ball at frame {i}')
            rows.append({'visibility': int(visibility), 'xy': pt, 'event': int(status or 0)})
    return rows


def event_score(labels, predicted, event, tolerance=TOLERANCE):
    # A hit can be marked on adjacent frames. Treat a run as one reference interval.
    intervals = []
    for i, row in enumerate(labels):
        if row['event'] != event:
            continue
        if intervals and intervals[-1][1] == i-1:
            intervals[-1][1] = i
        else:
            intervals.append([i, i])
    unmatched = intervals.copy()
    misses = []
    for t in sorted(predicted):
        idx = next((i for i, (a, b) in enumerate(unmatched)
                    if a-tolerance <= t <= b+tolerance), None)
        if idx is not None:
            unmatched.pop(idx)
        else:
            misses.append(t)
    return dict(correct=len(intervals)-len(unmatched), labeled=len(intervals),
                detected=len(predicted), missedIntervals=unmatched, extra=misses)


def evaluate(result, labels):
    if (result['width'], result['height']) != (1280, 720):
        raise ValueError('TrackNet annotations here use 1280 × 720 pixels.')
    if len(labels) != len(result['frames']):
        raise ValueError('Mismatch in video and annotation lengths.')
    errors = []
    good, observed, direct, visible, hidden, hidden_points, hidden_observations = (0,)*7
    review = []
    for j, (row, label) in enumerate(zip(result['frames'],labels)):
        p = row['ball']
        err = None
        if label['visibility'] in (1, 2):
            visible += 1
            if p:
                err = hypot(p[0]-label['xy'][0], p[1]-label['xy'][1])
                errors.append(err)
                observed += p[2]=='observed'
                if err <= RADIUS:
                    good += 1
                    direct += p[2]=='observed'
            if err is None or err > RADIUS:
                review.append(j)
        else:
            hidden += 1
            if p:
                hidden_points += 1
                hidden_observations += p[2]=='observed'
                review.append(j)
    shots = result['shots']
    bounce_frames = ([b['frame'] for b in result['bounces']] if 'bounces' in result
                     else [s['bounce'] for s in shots if 'bounce' in s])
    return dict(radius=RADIUS, tolerance=TOLERANCE, visible=visible, predicted=len(errors),
                correct=good, observed=observed, directCorrect=direct, hidden=hidden,
                hiddenPredictions=hidden_points, hiddenDirect=hidden_observations,
                medianPx=round(float(np.median(errors)), 2) if errors else None,
                p95Px=round(float(np.percentile(errors, 95)), 2) if errors else None,
                contacts=event_score(labels,[s['frame'] for s in shots],1),
                bounces=event_score(labels,bounce_frames,2),
                review=review)


def main():
    report = {}
    clips = [[f'game{g}', json.loads((DATA/f'game{g}.json').read_text())['title']] for g in SAMPLES]
    for g, clip in SAMPLES.items():
        name = f'game{g}'
        folder = OUT / name
        result = json.loads((folder/'analysis.json').read_text())
        video = DATA/f'{name}.mp4'
        if hashlib.sha256(video.read_bytes()).hexdigest() != result['meta']['sha256']:
            raise ValueError(f'Video changed after inference. Re-run analyze.py for {name}.')
        labels = get_labels(DATA/f'{name}.csv')
        metrics = evaluate(result, labels)
        title = result['meta']['title']
        report[name] = dict(role='Holdout' if g in HOLDOUT else 'Development', title=title,
                            clip=clip, frames=len(labels), **metrics)
        result['validation'] = {**report[name], 'labels':labels, 'clips':clips, 'key':name}
        render(result, DATA/f'{name}.mp4', folder, write_video=False)
        print(name, {k:v for k,v in metrics.items() if k!='review'})
    (OUT/'results.json').write_text(json.dumps(report,indent=2)+'\n')


if __name__ == '__main__':
    main()
