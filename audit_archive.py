"""Decode the local broadcast segments and independently check the mid-frame court fit."""
from collections import Counter
import json
import cv2 as cv
from database import ROOT
from fetch_archive import entries, DATA
from ingest import fit


def audit(item):
    path=item['inputs'][0]['path']
    cap=cv.VideoCapture(str(DATA/path))
    center=int(cap.get(7)//2)
    observed=0
    corners=None
    try:
        while cap.grab():
            if observed==center:
                ok,frame=cap.retrieve()
                if not ok:raise ValueError(f'Cannot decode {path}')
                gray=cv.cvtColor(cv.resize(frame,(960,540)),cv.COLOR_BGR2GRAY)
                corners=fit(gray,None)
            observed+=1
        if not observed:
            raise ValueError(f'Empty video {path}')
        return dict(frames=observed,extra=observed-item['metadata']['num_frames'],
                    width=round(cap.get(3)),height=round(cap.get(4)),
                    courtFound=corners is not None,midpoint=center)
    finally:
        cap.release()


if __name__=='__main__':
    cv.setNumThreads(3)
    result={}
    for item in entries():
        path=item['inputs'][0]['path']
        if (DATA/path).is_file():
            result[path]=audit(item)
    print(len(result),'segments,',sum(x['frames'] for x in result.values()),'frames,',
          sum(x['courtFound'] for x in result.values()),'court fits. Frame deltas',Counter(x['extra'] for x in result.values()))
    (ROOT/'output/archive_audit.json').write_text(json.dumps(result,indent=2))
