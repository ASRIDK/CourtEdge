"""Import the research archive separately from predictions and market observations."""
from collections import defaultdict
import csv
import json
import re
import unicodedata

from database import ROOT, session, put
from fetch_archive import entries, DATA


def name_key(name):
    return re.sub('[^a-z]','',unicodedata.normalize("NFKD",name.lower()))


def identify(source, rows):
    a,b=source.split('_')[-2:]
    matches=[]
    for row in rows:
        p,q=name_key(row['player1']),name_key(row['player2'])
        if (p.endswith(a) and q.endswith(b)) or (p.endswith(b) and q.endswith(a)):
            matches.append(row)
    if len(matches)!=1:
        raise ValueError(f'Cannot identify a unique player pair for {source}')
    return matches[0]


def integer(s):
    return int(s) if s and s.isdigit() else None


def load_research(db):
    catalog=list(entries())
    groups=defaultdict(set)
    for row in catalog:
        base=row['metadata']['base_video']
        slam,year=base.split('_')[:2]
        groups[year+'-'+slam].add(base)
    keys={}
    for slug,sources in sorted(groups.items()):
        with (DATA/'scores'/f'{slug}-matches.csv').open(encoding='utf-8-sig',errors='replace') as f:
            matches=list(csv.DictReader(f))
        wanted=set()
        for source in sorted(sources):
            item=identify(source,matches)
            key=keys[source]=item['match_id']
            wanted.add(key)
            put(db,'matches',[(key,source,item['player1'],item['player2'])])
        points=[]
        with (DATA/'scores'/f'{slug}-points.csv').open(encoding='utf-8-sig',errors='replace') as f:
            for r in csv.DictReader(f):
                key=r['match_id']
                if key not in wanted or r['PointWinner'] not in ('1','2'):
                    continue
                number=integer(r['PointNumber'])
                if number is None:
                    continue
                points.append((key+'-'+str(number),key,number,r['ElapsedTime'],integer(r['SetNo']),
                               integer(r['P1GamesWon']),integer(r['P2GamesWon']),r['P1Score'],r['P2Score'],
                               integer(r['PointServer']),int(r['PointWinner']),integer(r['SetWinner']),
                               integer(r.get('Speed_KMH')) or None,integer(r.get('RallyCount'))))
        if len(points)!=len(set(p[0] for p in points)):
            raise ValueError('Duplicate point IDs for '+slug)
        put(db,'points',points)
    clips,labels=[],[]
    for item in catalog:
        meta,video=item['metadata'],item['inputs'][0]
        key=item['id']
        clips.append((key,keys[meta['base_video']],video['path'],meta['segment_start'],meta['segment_end'],
                      video['fps'],int((DATA/video['path']).is_file())))
        for i,event in enumerate(item['events']):
            labels.append((key+'-'+str(i),key,int(event['position_ms']),event['label'],event.get('comment')))
    put(db,'clips',clips)
    put(db,'labels',labels)


def load_rally(db, path):
    d=json.loads(path.read_text())
    m=d['meta']
    key=m['sha256']
    replay=path.with_name('CourtEdge.html')
    link=str(replay.relative_to(ROOT/'output')) if replay.is_relative_to(ROOT/'output') else None
    put(db,'rallies',[(key,m['title'],m['far'],m['near'],len(d['frames']),d['fps'],int(d['calibration']['checkFit']),link)])
    put(db,'shots',[(key+'-'+str(s['frame']),key,s['frame'],s['side'],s['kind'],s.get('bounce'),
                     s.get('direction'),json.dumps(s)) for s in d['shots']])
    tracks=[]
    for i,frame in enumerate(d['frames']):
        pos=[json.dumps(p['ground']) if p and p.get('ground') else None for p in frame['players']]
        tracks.append((key+'-'+str(i),key,i,json.dumps(frame['ball']) if frame['ball'] else None,*pos))
    put(db,'tracks',tracks)
    return key


if __name__=='__main__':
    with session() as db:
        load_research(db)
        for analysis in sorted((ROOT/'output').rglob('analysis.json')):
            load_rally(db,analysis)
        for t in ('matches','clips','points','labels','rallies','shots','tracks'):
            print(t,db.execute(f'SELECT count(*) FROM {t}').fetchone()[0])
        print('Cached',db.execute('SELECT sum(cached) FROM clips').fetchone()[0])
