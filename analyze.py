"""Generate a local, self-contained film review from a single fixed-view rally."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import cv2 as cv
import numpy as np

from players import track, homography, project, MODEL
from ball import extract, trace
from metrics import analyze
from court import calibrate, LINES
from strokes import enrich

ROOT=Path(__file__).parent
DEMO=ROOT/'data/rally.mp4'
BONES=[(5,6),(5,7),(7,9),(6,8),(8,10),(5,11),(6,12),(11,12),
       (11,13),(13,15),(12,14),(14,16)]
COLORS=[(99,160,255),(215,246,70)]


def annotate(image, result, index):
    frame=result['frames'][index]
    out=image.copy()
    scale=out.shape[1]/1920
    stroke=max(2,round(scale*3))
    def xy(p):
        return tuple(round(t) for t in p[:2])
    for player,color in zip(frame['players'],COLORS):
        if not player:
            continue
        pose=player['pose']
        for j,k in BONES:
            if min(pose[j][2],pose[k][2])>=.35:
                cv.line(out,xy(pose[j]),xy(pose[k]),color,stroke,cv.LINE_AA)
        for pt in pose[5:]:
            if pt[2]>=.35:
                cv.circle(out,xy(pt),stroke+1,(254,254,254),-1,cv.LINE_AA)
    last=None
    for i in range(max(0,index-round(result['fps']*.36)),index+1):
        p=result['frames'][i]['ball']
        if last and p and p[2]==last[2]=='observed':
            cv.line(out,xy(last),xy(p),(80,253,241),stroke,cv.LINE_AA)
        last=p
    if last:
        color=(68,252,238) if last[2]=='observed' else (200,200,200)
        cv.circle(out,xy(last),round(scale*19),color,stroke,cv.LINE_AA)
    active=next((shot for shot in reversed(result['shots']) if shot['frame']<=index),None)
    if active and (index-active['frame'])/result['fps']<.62:
        text=f"Shot {result['shots'].index(active)+1}  /  {active['kind']} ?"
        size=max(.45,.86*scale)
        (w,h),base=cv.getTextSize(text,cv.FONT_HERSHEY_SIMPLEX,size,stroke)
        x,y=out.shape[1]-w-26,24+h
        cv.rectangle(out,(x-12,12),(x+w+12,y+base+6),(56,36,16),-1)
        cv.putText(out,text,(x,y),cv.FONT_HERSHEY_SIMPLEX,size,COLORS[active['side']],stroke,cv.LINE_AA)
    return out


def render(result,video,outdir,write_video=True):
    cap=cv.VideoCapture(str(video))
    writer=None
    if write_video:
        writer=cv.VideoWriter(str(outdir/'overlay.mp4'),cv.VideoWriter_fourcc(*'avc1'),result['fps'],
                              (result['width'],result['height']))
        if not writer.isOpened():
            raise RuntimeError('No local H.264 encoder. Use --no-mp4 to create the interactive replay alone.')
    thumbnails=[]
    shots={shot['frame']:shot for shot in result['shots']}
    try:
        for i,row in enumerate(result['frames']):
            ok,frame=cap.read()
            if not ok:
                raise ValueError(f'Clip ended early at frame {i}')
            if i in shots:
                shot=shots[i]
                person=result['frames'][shot['poseFrame']]['players'][shot['side']]
                x,y,w,h=person['box']
                x=.67*x+.33*row['ball'][0]
                ch=int(min(frame.shape[0],frame.shape[1]/1.8,h*1.65))
                cw=round(ch*1.8)
                u=int(np.clip(x-cw/2,0,frame.shape[1]-cw))
                v=int(np.clip(y-ch/2,0,frame.shape[0]-ch))
                crop=cv.resize(frame[v:v+ch,u:u+cw],(360,200))
                _,jpg=cv.imencode('.jpg',crop,[cv.IMWRITE_JPEG_QUALITY,90])
                thumbnails.append(base64.b64encode(jpg).decode())
            if writer:
                writer.write(annotate(frame,result,i))
    finally:
        if writer:
            writer.release()
        cap.release()
    payload=json.dumps(result,separators=(',',':'),allow_nan=False)
    (outdir/'analysis.json').write_text(payload)
    html=(ROOT/'replay.html').read_text()
    html=html.replace('@@SCRIPT@@',(ROOT/'replay.js').read_text())
    html=html.replace('@@VIDEO@@',base64.b64encode(video.read_bytes()).decode())
    html=html.replace('@@CROPS@@',json.dumps(thumbnails))
    html=html.replace('@@RESULT@@',payload.replace('<',r'\u003c'))
    (outdir/'CourtEdge.html').write_text(html)


def load_config(video, path=None, manual=False):
    if path is None and video.resolve()==DEMO.resolve():
        path=ROOT/'data/vienna.json'
    config=dict(title=video.stem,stage='Singles',far='Far player',near='Near player',hands=[None,None])
    if path:
        config.update(json.loads(path.read_text()))
    sha=hashlib.sha256(video.read_bytes()).hexdigest()
    if config.get('sha256',sha)!=sha:
        raise ValueError('This configuration is tied to a different video. Supply your own --config.')
    config['sha256']=sha
    hands=config['hands']
    if not isinstance(hands,list) or len(hands)!=2 or any(hand not in ('L','R',None) for hand in hands):
        raise ValueError('Supply hands as [far, near] using "L", "R" or null.')
    if manual and 'corners' not in config:
        raise ValueError('--manual needs a config with normalized doubles corners.')
    if not manual:
        config.pop('corners',None)
    return config


def summarize(config,calibration,poses,ball,width,height,fps):
    corners=calibration['corners']
    H=homography(corners,width,height)
    lines=project(LINES.reshape(-1,2),np.linalg.inv(H)).reshape(-1,2,2)
    result=analyze(poses,ball,width,height,fps,H)
    result['meta']={**config,'corners':corners}
    result['calibration']={**calibration,'lines':lines.astype(float).round(1).tolist()}
    return enrich(result,H,config['hands'],result['calibration'])


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--video',type=Path,default=DEMO)
    parser.add_argument('--config',type=Path,help='Optional player metadata and camera settings')
    parser.add_argument('--manual',action='store_true',help='Use configured court corners instead of automatic fitting')
    parser.add_argument('--out',type=Path)
    parser.add_argument('--no-mp4',action='store_true',help='Skip writing the extra annotated silent MP4')
    parser.add_argument('--render-only',action='store_true',help='Rebuild the viewer from analysis.json for the same source')
    args=parser.parse_args()
    if args.out is None:
        args.out=ROOT/'output'
        if args.video.resolve()!=DEMO.resolve():
            args.out=args.out/args.video.stem
    args.out.mkdir(exist_ok=True,parents=True)
    cv.setNumThreads(4)
    try:
        config=load_config(args.video,args.config,args.manual)
    except (ValueError,OSError) as exc:
        parser.error(str(exc))
    if args.render_only:
        result=json.loads((args.out/'analysis.json').read_text())
        stored=result['meta'].copy()
        if not args.manual:
            stored.pop('corners',None)
        if config!=stored or result.get('calibration',{}).get('method')!=('manual' if args.manual else 'auto'):
            parser.error('Video, metadata or calibration changed. Run again without --render-only.')
    else:
        if not MODEL.exists() or hashlib.sha256(MODEL.read_bytes()).hexdigest()!='04f6d2416266f2aba6c5ba8b26de33ed9eba3279f972ac02e33f9f1366547586':
            parser.error('Missing or unexpected pose model. See README.md.')
        cap=cv.VideoCapture(str(args.video))
        width,height,fps=int(cap.get(3)),int(cap.get(4)),cap.get(5)
        if not cap.isOpened() or min(width,height,fps)<=0 or cap.get(7)<6:
            parser.error('Supply a decodable, constant-frame-rate rally of at least six frames.')
        cap.release()
        try:
            print('Fitting court…',flush=True)
            fit=dict(corners=config['corners'],method='manual') if args.manual else calibrate(args.video)
            homography(fit['corners'],width,height)
        except ValueError as exc:
            parser.error(f'{exc} Check the view or use --config and --manual.')
        print('Finding players and joints…',flush=True)
        poses=track(args.video,fit)
        print('Tracing ball and estimating contacts…',flush=True)
        ball=trace(extract(args.video),poses,width,height,fps)
        result=summarize(config,fit,poses,ball,width,height,fps)
        if result['calibration']['checkFit']:
            print('Check court alignment. Direction and pace estimates withheld.')
    print('Writing local replay…',flush=True)
    render(result,args.video,args.out,not args.no_mp4)
    print(f"{len(result['frames'])} frames, {len(result['shots'])} estimated contacts. Open {args.out/'CourtEdge.html'}")


if __name__=='__main__':
    main()
