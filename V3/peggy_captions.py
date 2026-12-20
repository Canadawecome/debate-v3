"""Peggy split-frame captions adapted from peggy-portrait/portrait.py."""
from pathlib import Path
import bisect,json,sys,subprocess as sp
import cv2 as cv
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parent/'Peggy'))
from peggy_plan import plan
from peggy_titles import PeggyTitles

def timed_cues(words, seconds, splits):
    # Only post-edit, censored words come in. Start a fresh phrase at each splice.
    from itertools import groupby
    result = []
    for _, section in groupby(words, key=lambda w: w.get('section',0)):
        tokens = [dict(text=w['word'].strip(), start=w['start'], end=w['end']) for w in section]
        cues = plan(tokens, .69)
        if not cues:
            continue
        if result:
            boundary = max(result[-1]['words'][-1]['end'], cues[0]['start'])
            cues[0]['start'] = boundary
            for c in result[-2:]:
                c['end'] = min(c['end'], boundary)
        result.extend(cues)
    for i,c in enumerate(result):
        c['end'] = min(seconds,c['end'])
        # On split shots, keep consecutive lines on the seam between the panels.
        if any(a < c['end'] and b > c['start'] for a,b in splits):
            c['y'] = .50
            if c['slot']=='upper' and i+1<len(result):result[i+1]['y']=.50
            if c['slot']=='lower' and i:result[i-1]['y']=.50
    return [c for c in result if c['end'] > c['start']]



def cues_for(d,n):
    markers=d/'chapters.json'
    cuts=json.loads(markers.read_text()) if markers.exists() else []
    words=[]
    for line in (d/'words.tsv').read_text(encoding='utf-8-sig').splitlines():
        if not line.strip():continue
        a,b,w=line.split('\t',2)
        a=max(0,float(a)); b=min(n/30,float(b))
        if a<b and w.strip():
            words.append(dict(start=a,end=b,word=w,section=bisect.bisect_right(cuts,a)))
    words.sort(key=lambda w:w['start'])
    cues=timed_cues(words,n/30,[])
    for cue in cues:cue["y"]=.58
    if not cues:raise ValueError('No usable speech timings in words.tsv')
    return cues

def render_band(d,target,n,scale):
    """Render the original Peggy compositor over the area between the two faces."""
    cues=cues_for(d,n)
    width,height=1080*scale,1920*scale
    painter=PeggyTitles(width,height,cues)
    top,bottom=896*scale,1344*scale
    canvas=np.zeros((height,width,3),np.uint8)
    cap=cv.VideoCapture(str(d/'main.mp4'))
    if not cap.isOpened():raise ValueError('Cannot open main.mp4')
    cmd=['ffmpeg','-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s',f'{width}x{bottom-top}',
         '-r','30','-i','-','-an','-c:v','libx264','-preset','veryfast','-crf','12',
         '-threads','4','-pix_fmt','yuv420p',str(target)]
    if scale==2:
        cmd[cmd.index('-c:v')+1:cmd.index('-pix_fmt',cmd.index('-c:v'))]=['h264_nvenc','-preset','p3','-rc','constqp','-qp','13']
    try:
        with sp.Popen(cmd,stdin=sp.PIPE) as child:
            for i in range(n):
                ok,frame=cap.read()
                if not ok and (not i or n-i>4):raise ValueError('Video ended before the caption track')
                if ok:
                    strip=frame[896:1344]
                    if scale!=1:strip=cv.resize(strip,(width,bottom-top),interpolation=cv.INTER_CUBIC)
                canvas[top:bottom]=strip
                t=i/30
                # Same active lines as PeggyTitles.draw, without a full-frame copy.
                for j in range(bisect.bisect_right(painter.ends,t),bisect.bisect_right(painter.starts,t)):
                    if t<painter.cues[j]['end']:
                        painter._line(j).draw(canvas,t)
                child.stdin.write(memoryview(canvas[top:bottom]))
                if i%300==0:print('Peggy',i,n,flush=True)
            child.stdin.close()
            if child.wait():raise RuntimeError('Peggy video encode failed')
    finally:
        cap.release()
    if scale==1 or not (d/'captions.peggy.json').exists():
        (d/'captions.peggy.json').write_text(json.dumps(cues,ensure_ascii=False,indent=2),encoding='utf8')
