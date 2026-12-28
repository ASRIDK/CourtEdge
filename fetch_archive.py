"""Cache selected public tennis research data. All network calls are GET requests."""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parent
DATA = ROOT/'data/archive'
VIDEO = 'https://huggingface.co/datasets/OpenSportsLab/soccernetpro-localization-tennis/resolve/98b9eb70b0dfc60c7ae342309b466ba05d68765d/'
SCORES = 'https://huggingface.co/datasets/Aneeshers/tennis-sackmann-archive/resolve/main/slam_pointbypoint/'
HASHES = {'test':'4c6c88216f3526b365c094e5c38066564a05032db825017bcd59a2ce62bba303',
          'train':'75c327a0c328253bab558832fb20ceac229436e3f44e1689a8021fa868cecdae',
          'valid':'914ebef61908e229a1524df14debf5f30ed0e45698d57a9fd06159e2bd99cd53'}


def get(job):
    url, dest, digest = job
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size and (not digest or hashlib.sha256(dest.read_bytes()).hexdigest()==digest):
        return True
    tmp = dest.with_suffix(dest.suffix+'.part')
    status = subprocess.run(['curl','-fsSL','--retry','2','--max-time','90',url,'-o',str(tmp)])
    if status.returncode or not tmp.stat().st_size:
        print('Unavailable',dest.name,flush=True)
        return False
    if digest and hashlib.sha256(tmp.read_bytes()).hexdigest()!=digest:
        raise ValueError(f'Unexpected checksum for {dest.name}')
    if dest.suffix=='.mp4':
        with tmp.open('rb') as f:
            if f.read(8)[4:]!=b'ftyp':
                raise ValueError(f'Unexpected video format for {dest.name}')
    tmp.replace(dest)
    return True


def entries():
    for split,digest in HASHES.items():
        payload=(DATA/f'{split}.json').read_bytes()
        if hashlib.sha256(payload).hexdigest()!=digest:
            raise ValueError(f'Unexpected annotation checksum for {split}')
        for item in json.loads(payload)['data']:
            rel=item['inputs'][0]['path']
            if not re.fullmatch(split+r'/[A-Za-z0-9_]+\.mp4',rel):
                raise ValueError(f'Invalid path {rel}')
            yield item


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scores',action='store_true',help='Also fetch separate noncommercial research point logs')
    parser.add_argument('--videos',type=int,default=0,help='Cache available clips from N matches, shortest collections first')
    args=parser.parse_args()
    groups=defaultdict(list)
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs=[(VIDEO+'annotations-localization-'+s+'.json',DATA/(s+'.json'),d) for s,d in HASHES.items()]
        if not all(pool.map(get,jobs)):
            raise RuntimeError('Missing annotations')
        for item in entries():
            groups[item['metadata']['base_video']].append(item['inputs'][0]['path'])
        jobs=[]
        if args.scores:
            slams={(x.split('_')[1],x.split('_')[0]) for x in groups}
            for year,slam in sorted(slams):
                for part in ('matches','points'):
                    name=f'{year}-{slam}-{part}.csv'
                    jobs.append((SCORES+name,DATA/'scores'/name,None))
        for key in sorted(groups,key=lambda k:(len(groups[k]),k))[:max(0,args.videos)]:
            jobs.extend((VIDEO+rel,DATA/rel,None) for rel in sorted(groups[key]))
        print(len(groups),'matches.',len(jobs),'requested assets',flush=True)
        failures=0
        for n,success in enumerate(pool.map(get,jobs),1):
            failures+=not success
            if n%50==0:
                print(n,'checked,',failures,'missing',flush=True)
        print(len(jobs)-failures,'available.',failures,'missing.')


if __name__=='__main__':
    main()
