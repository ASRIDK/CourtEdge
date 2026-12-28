"""Compare event logic on the same saved detections. Run python3 -m benchmarks.compare."""
import json
from pathlib import Path

from benchmarks.v02 import metrics_v02
from metrics import analyze
from players import homography
from prepare_samples import HOLDOUT
from validate import OUT, DATA, evaluate, get_labels


def compare():
    reports={}
    for version, estimator in [('v02', metrics_v02.analyze), ('v03', analyze)]:
        games={}
        for g in HOLDOUT:
            name=f'game{g}'
            doc=json.loads((OUT/name/'analysis.json').read_text())
            width,height=doc['width'],doc['height']
            H=homography(doc['meta']['corners'],width,height)
            # Use only the exported poses and ball positions, before any scoring.
            rows=[f['players'] for f in doc['frames']]
            ball=[f['ball'] for f in doc['frames']]
            predicted=estimator(rows,ball,width,height,doc['fps'],H)
            score=evaluate(predicted,get_labels(DATA/f'{name}.csv'))
            games[name]={key:score[key] for key in ('contacts','bounces')}
        totals={}
        for key in ('contacts','bounces'):
            counts={field:sum(game[key][field] for game in games.values())
                    for field in ('correct','detected','labeled')}
            counts['extra']=counts['detected']-counts['correct']
            counts['precision']=round(counts['correct']/counts['detected'],4) if counts['detected'] else None
            counts['recall']=round(counts['correct']/counts['labeled'],4) if counts['labeled'] else None
            totals[key]=counts
        reports[version]=dict(totals=totals,clips=games)
    return reports


if __name__=='__main__':
    result=compare()
    destination=Path(__file__).parent/'v03/comparison.json'
    destination.write_text(json.dumps(result,indent=2)+'\n')
    for version,report in result.items():
        print(version,report['totals'])
