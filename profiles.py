"""Build an offline, player-centered index of completed CourtEdge analyses."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
from urllib.parse import quote

import cv2 as cv

ROOT = Path(__file__).resolve().parent


def orient(point, side):
    """Put the hitter at the near end, with positive x on the hitter's right."""
    if point is None:
        return None
    sign = 1 if side else -1
    return [sign * point[0], sign * point[1]]


def recovery(doc, index):
    """Measure movement until the next opposing contact on a continuous track."""
    shots = doc['shots']
    if doc['calibration']['checkFit'] or index + 1 >= len(shots):
        return None
    hit, reply = shots[index:index+2]
    side, start, end = hit['side'], hit['frame'], reply['frame']
    elapsed = (end - start) / doc['fps']
    if reply['side'] == side or not .30 <= elapsed <= 2.0:
        return None
    if not doc['frames'][end]['players'][reply['side']]:
        return None
    track = []
    for frame in doc['frames'][start:end+1]:
        player = frame['players'][side]
        if not player or not player['ground']:
            return None
        track.append(orient(player['ground'], side))
    change = abs(track[0][0]) - abs(track[-1][0])
    return dict(start=track[0], end=track[-1], replyFrame=end,
                elapsedMs=round(1000*elapsed), towardCenter=round(change, 2),
                path=track)


def collect(reports):
    """Aggregate predictions without using validation annotations."""
    people, seen = {}, set()
    for source, doc in reports:
        meta = doc['meta']
        if meta['sha256'] in seen:
            continue
        seen.add(meta['sha256'])
        names = [meta['far'].strip(), meta['near'].strip()]
        weak = doc['calibration']['checkFit']
        for i, shot in enumerate(doc['shots']):
            side = shot['side']
            name = names[side]
            if not name or name in ('Near player', 'Far player') or names[0] == names[1]:
                continue
            mapped = not weak and 'origin' in shot and 'landing' in shot
            record = dict(clip=source, title=meta['title'], opponent=names[1-side],
                          side=side, number=i+1, frame=shot['frame'], kind=shot['kind'],
                          checkFit=weak, direction=shot.get('direction') if mapped else None,
                          origin=orient(shot['origin'], side) if mapped else None,
                          landing=orient(shot['landing'], side) if mapped else None,
                          recovery=recovery(doc, i))
            people.setdefault(name, []).append(record)
    return dict(sorted(people.items(), key=lambda p: (-len({s['clip'] for s in p[1]}), -len(p[1]), p[0])))


def stills(doc, video):
    """Produce previews from the matching source in one sequential decode."""
    targets = {s['frame'] for s in doc['shots']}
    if not targets:
        return {}
    cap = cv.VideoCapture(str(video))
    photos = {}
    try:
        for i in range(max(targets)+1):
            if not cap.grab():
                raise ValueError(f'Cannot decode {video} at frame {i}')
            if i not in targets:
                continue
            ok, image = cap.retrieve()
            if not ok:
                raise ValueError(f'Cannot read {video} at frame {i}')
            image = cv.resize(image, (768, round(768*doc['height']/doc['width'])), interpolation=cv.INTER_AREA)
            ball = doc['frames'][i]['ball']
            if ball:
                center = (round(ball[0]*768/doc['width']), round(ball[1]*image.shape[0]/doc['height']))
                cv.circle(image, center, 10, (45,26,10), 3, cv.LINE_AA)
                cv.circle(image, center, 10, (95,255,242) if ball[2]=='observed' else (255,255,255), 2, cv.LINE_AA)
            ok, jpeg = cv.imencode('.jpg', image, [cv.IMWRITE_JPEG_QUALITY, 87])
            if not ok:
                raise ValueError(f'Cannot encode preview {i}')
            photos[i] = base64.b64encode(jpeg).decode('ascii')
    finally:
        cap.release()
    return photos


def build(root, media):
    reports = []
    for path in sorted(root.rglob('analysis.json')):
        replay = path.with_name('CourtEdge.html')
        if not replay.exists():
            continue
        doc = json.loads(path.read_text())
        if 'calibration' not in doc or 'placements' not in doc:
            print(f'Skipping older analysis {path}. Run analyze.py again to include it.')
            continue
        reports.append((quote(replay.relative_to(root).as_posix()), doc))
    people = collect(reports)
    if not people:
        raise ValueError('No named players with contacts. Analyze a clip with player names first.')
    sources = {}
    for video in sorted(media.rglob('*.mp4')):
        with video.open('rb') as f:
            sources[hashlib.file_digest(f, 'sha256').hexdigest()] = video
    photos = {}
    used = {s['clip'] for records in people.values() for s in records}
    for key, doc in reports:
        if key in used and doc['meta']['sha256'] in sources:
            photos[key] = stills(doc, sources[doc['meta']['sha256']])
    payload = json.dumps(people, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
    html = (ROOT/'profiles.html').read_text()
    html = html.replace('@@SCRIPT@@', (ROOT/'profiles.js').read_text())
    html = html.replace('@@PHOTOS@@', json.dumps(photos)).replace('@@PROFILES@@', payload.replace('<', r'\u003c'))
    (root/'players.json').write_text(payload+'\n')
    (root/'Players.html').write_text(html)
    print(f'{len(people)} players from {len(used)} rallies. Open {root/"Players.html"}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT/'output', help='Folder of completed analyses')
    parser.add_argument('--media', type=Path, default=ROOT/'data', help='Source video folder for contact previews')
    args = parser.parse_args()
    build(args.root, args.media)
