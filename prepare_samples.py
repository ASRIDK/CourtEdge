"""Re-encode only the selected TrackNet sequences, without any graphic overlays."""
import argparse
from pathlib import Path
import cv2 as cv
import numpy as np
from zipfile import ZipFile

HOLDOUT = {2: 2, 5: 1, 7: 2}
SAMPLES = {1: 1, 4: 3, 9: 2, 3: 1, **HOLDOUT}
DATA = Path(__file__).parent / 'data/validation'


def prepare(archive, game, clip):
    stem = DATA / f'game{game}'
    prefix = f'tennis/Dataset/game{game}/Clip{clip}/'
    entries = sorted(e for e in archive.namelist() if e.startswith(prefix) and e.endswith('.jpg'))
    if len(entries) < 6:
        raise ValueError(f'No sequence at {prefix}')
    writer = cv.VideoWriter(str(stem.with_suffix('.mp4')), cv.VideoWriter_fourcc(*'avc1'),
                            30, (1280,720))
    if not writer.isOpened():
        raise RuntimeError("H.264 encoding unavailable")
    try:
        for i, entry in enumerate(entries):
            if entry != f'{prefix}{i:04}.jpg':
                raise ValueError(f'Unexpected image order near {entry}')
            im = cv.imdecode(np.frombuffer(archive.read(entry), np.uint8), cv.IMREAD_COLOR)
            if im is None or im.shape[:2] != (720,1280):
                raise ValueError(f'Bad image at {entry}')
            writer.write(im)
    finally:
        writer.release()
    stem.with_suffix('.csv').write_bytes(archive.read(prefix+'Label.csv'))
    print(prefix, len(entries))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    args = parser.parse_args()
    DATA.mkdir(parents=True,exist_ok=True)
    with ZipFile(args.archive) as source:
        for g, c in SAMPLES.items():
            prepare(source, g, c)
