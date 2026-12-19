"""Local two-person debate selector. All source times in seconds."""
import sys,os,re,json,time,hashlib,subprocess as sp,html,itertools,shutil,tempfile
from pathlib import Path
import numpy as np,cv2 as cv
from scipy.ndimage import gaussian_filter1d as smooth
ROOT=Path(__file__).resolve().parent
sys.path[:0]=[str(ROOT.parent),str(ROOT/'Peggy')]
from face_lock import FaceLock,LostPair
import select_live as live,debate,peggy_sync,speakers
def read(p):return json.loads(Path(p).read_text(encoding='utf8'))
def save(p,data):Path(p).write_text(json.dumps(data,ensure_ascii=False),encoding='utf8')
def cached(p,fn):
 if not p.exists():save(p,fn())
 return read(p)
def pcm(src,a,b):
 return np.frombuffer(sp.check_output(['ffmpeg','-v','error','-ss',str(a),'-i',str(src),'-t',str(b-a),'-ar','16000','-ac','1','-f','f32le','-']),np.float32).copy()
def cuefile(p):
 if not p.exists():return []
 def sec(x):
  h,m,s=x.replace(',','.').split(':');return int(h)*3600+int(m)*60+float(s)
 r=[]
 for block in re.split(r'\n\s*\n',p.read_text(encoding='utf-8-sig').strip()):
  match=re.search(r'(\d+:\d+:\d+[,.]\d+)\s*-->\s*(\d+:\d+:\d+[,.]\d+).*?\n(.+)',block,re.S)
  if match:r.append(dict(start=sec(match[1]),end=sec(match[2]),text=re.sub('<[^>]+>','',match[3]).replace('\n',' ')))
 return r
def transcript(src,a,b):
 from faster_whisper import WhisperModel
 if not hasattr(transcript,'engine'):transcript.engine=WhisperModel('base',device='cpu',compute_type='int8',local_files_only=True,cpu_threads=5)
 seg,_=transcript.engine.transcribe(pcm(src,a,b),beam_size=3,word_timestamps=True)
 return [[a+x.start,a+x.end,x.word.strip()] for s in seg for x in s.words]
def signal(src,a,b):
 det=cv.FaceDetectorYN.create(str(ROOT.parent/'yunet.onnx'),'',(640,360),.53,.3,100)
 prev=[None,None];obs=[]
 for f in live.sample(src,a,b-a,8,640,360):
  faces=det.detect(f)[1];g=cv.cvtColor(f,cv.COLOR_BGR2GRAY);v=[]
  for k in range(2):
   opts=[r for r in ([] if faces is None else faces) if (r[0]+r[2]/2>=320)==bool(k)]
   p=speakers.patch(g,max(opts,key=lambda r:r[3])) if opts else None
   v.append(speakers.movement(prev[k],p) or 0.);prev[k]=p
  obs.append(v)
 return obs
def wide(src,a,b):
 det=cv.FaceDetectorYN.create(str(ROOT.parent/'yunet.onnx'),'',(1280,720),.5,.35,100)
 out=[]
 for f in live.sample(src,a,b-a,3,1280,720):
  faces=det.detect(f)[1];pair=[]
  for k in range(2):
   vs=[r for r in ([] if faces is None else faces) if abs(r[0]+r[2]/2-320-640*k)<240 and r[3]>42]
   if vs:
    x,y,w,h=max(vs,key=lambda v:v[3])[:4];pair.append([float(x+w/2)/2,float(y+h/2)/2,float(h)/2])
  out.append(pair if len(pair)==2 else [])
 return out
def intervals(rows):
 i=0
 for ok,g in itertools.groupby(rows,bool):
  n=len(list(g))
  if ok and n>=36:
   chunks=int(np.ceil(n/176)) if n>=248 else 1
   if n>=248:chunks=min(chunks,n//124)
   for j in range(chunks):
    yield (i+round(n*j/chunks))/2,(i+round(n*(j+1)/chunks))/2
  i+=n
def angles(src,cache,a,b):
 res=[]
 for u,v,sign in [(max(0,a-14),a,-1),(b,b+11,1)]:
  x=cached(cache/f'wide{a}_{sign}.json',lambda:wide(src,u,v));seq=x[::-1] if sign<0 else x
  count=0
  for pair in seq:
   if not pair:break
   count+=1
  res.append([p for p in (seq[:count][::-1] if sign<0 else seq[:count])])
 return res
def evaluate(src,cache,a,b):
 rows=cached(cache/f'face{a}.json',lambda:live.fine(src,a,b))
 if not rows:return
 x=np.array([[r if r else [np.nan]*11 for r in row] for row in rows]);valid=np.isfinite(x[:,:,0])
 if min(valid.mean(0))<.80:return
 for k in range(2):
  for z in range(11):x[:,k,z]=np.interp(np.arange(len(x)),np.where(valid[:,k])[0],x[valid[:,k],k,z])
 _,p,m=live.analyze(x.tolist());n=len(x)
 if min(m.mean(0))<.045:return
 energy=np.sqrt(np.mean(np.resize(pcm(src,a,b),n*2000).reshape(n,-1)**2,axis=1))
 strength=np.clip(energy*1.6/(np.percentile(energy,70)+1e-6),0,1)
 extra=np.resize(cached(cache/f'mouth{a}.json',lambda:signal(src,a,b)),(n,2))
 p=smooth(p*strength[:,None],1,axis=0)
 delta=(p[:,1]-p[:,0])/(p.sum(1)+.05)
 who=int(delta[:5].mean()>0);turns=[];last=-20
 for i in range(n):
  j=slice(max(0,i-3),i+9)
  vote=speakers.decide(list(zip(strength[j]>.25,*extra[j].T)))
  z=delta[i:i+5].mean()
  if vote is not None:z=.72*z+.28*(2*vote-1)
  if i-last>=8 and z*(1-2*who)>.165 and strength[i:i+5].mean()>.25:
   who=1-who;last=i
  turns.append(who)
 pre,post=angles(src,cache,a,b)
 lo=a-max(0,len(pre)/3-.22);hi=b+max(0,len(post)/3-.22)
 if not pre:lo+=.17
 if not post:hi-=.17
 words=cached(cache/f'words{a}.json',lambda:transcript(src,max(0,lo-2),hi+2))
 cues=[c for c in cuefile(src.with_suffix('.srt')) if lo<=c['start'] and c['end']<=hi]
 if cues:
  aligned=peggy_sync.align(cues,[dict(start=u,end=v,text=w) for u,v,w in words])
  covered=lambda t:any(c['start']<=t<c['end'] for c in cues)
  words=sorted([r for r in words if not covered(r[0])]+[[c['start'],c['end'],c['text']] for c in aligned])
 words=[r for r in words if r[0]<hi and r[1]>lo-.05]
 if not words:return
 first=[u for i,(u,v,w) in enumerate(words) if lo-.15<=u<=lo+10 and (i==0 or words[i-1][2].endswith(('.','?','!')) or u-words[i-1][1]>.26)]
 lastwords=[v for u,v,w in words if hi-12<=v<=hi+.05 and w.endswith(('.','?','!'))]
 ns=np.count_nonzero(np.diff(turns));react=m[np.arange(n),1-np.array(turns)]
 points=[]
 for st in first[:10] or [lo]:
  for en in lastwords or [hi]:
   start=max(lo,st-.09);end=min(hi,en+.10)
   if end-start<17:continue
   part=[w for u,v,w in words if start<=u<end];op=' '.join(part[:11]);text=' '.join(part)
   if not part:continue
   tension=min(1,(text.count('?')+len(re.findall(r"\b(no|actually|wrong|not|disagree|never|why|but|hold on|how|what|where|đâu|không|sai)\b",text,re.I)))/max(4,(end-start)*.15))
   hook=.4+.3*bool(re.search(r"\?|\d|\b(why|wrong|not|never|how|what|don't|but|no)\b",op,re.I))+.3*(not re.match(r'^(and|it|that|or|so)\b',op,re.I))
   ending=.4+.6*part[-1].endswith(('.','?','!'))
   q=np.clip(valid.mean()*.5+np.median(x[:,:,2])/210,0,1)
   expr=min(1,react.mean()*2.4+np.percentile(react,90)*.7)*min(1,min(m.mean(0))/.12)
   score=float(np.dot([25,25,15,15,10,10],[tension,expr,min(1,ns/6),hook,ending,q]))
   points.append((score+45*(end-start>=61.1)+.12*(end-start),start,end,score))
 if not points:return
 _,start,end,score=max(points)
 return dict(a=a,b=b,start=start,end=end,score=score,words=words,tracks=x[:,:,:3].tolist(),turns=turns,pre=pre,post=post,expr=m.mean(0).tolist(),changes=int(ns))
def plan(src,cache):
 out=cached(cache/'rough.json',lambda:live.rough(src))
 for a,b in intervals(out):
  print('Analyzing',a,b,flush=True)
  v=evaluate(src,cache,a,b)
  if v:save(cache/f'plan{a}.json',v);print(a,v['start'],v['end'],v['score'],v['changes'],flush=True)
def group(plans,history=(),minimum=61):
 good=[v for v in plans if v['changes'] and not any(min(v['end'],b)-max(v['start'],a)>3 for a,b in history)]
 long=[];short=[]
 for v in good:
  (long if v['end']-v['start']>=minimum else short).append([v])
 short.sort(key=lambda g:g[0]['start'])
 while len(short)>1:
  v=short.pop(0)
  while short and sum(s['end']-s['start'] for s in v)<minimum:v+=short.pop(0)
  if sum(s['end']-s['start'] for s in v)>=minimum:long.append(v)
 return sorted(long,key=lambda g:-np.mean([v['score'] for v in g]))
def beat_zoom(v,t):
 beats=[u for u,e,w in v['words'] if '?' in w or w.lower().strip('.,') in ('why','never','wrong','actually','where','no','exactly','not','really')]
 zoom=np.ones(len(t))
 for u in beats:zoom=np.maximum(zoom,1+.055*np.exp(-((t-u-.1)/.48)**2))
 return zoom
def prepare(src,d,parts,span=False,inset_side=0,locked=None):
 if locked is None:
  locked=FaceLock(src,parts,inset_side).scan(parts)
 if len(locked)!=len(parts):raise ValueError("Missing face tracks")
 d.mkdir(exist_ok=True,parents=True)
 cap=cv.VideoCapture(str(src));fps=cap.get(5);w,h=int(cap.get(3)),int(cap.get(4))
 if abs(w/h-16/9)>.14:raise ValueError('Use a 16:9 video.')
 model=None
 if span:
  from peggy_span import Span2x
  model=Span2x(ROOT/'Peggy/span.onnx')
 with tempfile.TemporaryDirectory(dir=d) as tmp:
  tmp=Path(tmp);avi=tmp/'pair.avi'
  writer=cv.VideoWriter(str(avi),cv.VideoWriter_fourcc(*'MJPG'),fps,(960,1024))
  if not writer.isOpened():raise RuntimeError('VideoWriter failed')
  packed=np.zeros((1024,960,3),np.uint8);snd=[];offset=0;timeline=[];words=[];markers=[]
  alpha=np.clip(np.arange(1024)[:,None,None]/90-7.35,0,1).astype(np.float32)
  fade=np.broadcast_to(alpha[660:756],(96,576,1)).reshape(96,576).copy()
  keep=1-fade
  for v,(c,who,info) in zip(parts,locked):
   first=round(v['start']*fps);n=round(v['end']*fps)-first;start=first/fps;end=(first+n)/fps
   if offset:markers.append(offset)
   t=(first+np.arange(n))/fps
   if info['start_frame']!=first or len(c)!=n:raise ValueError('Face track mismatch')
   z=beat_zoom(v,t);cap.set(1,first)
   snd.append(pcm(src,start,end))
   for u,b,word in v['words']:
    if u>=start-.05 and u<end-.01 and word.strip():
     words.append([offset+max(0,u-start),offset+min(end-start,b-start),word.strip('.,').replace('’',"'")])
   for i,box in enumerate(c):
    ok,img=cap.read()
    if not ok:raise ValueError('Unexpected end of media')
    timeline.append((offset+i/fps,t[i],int(who[i]),z[i]))
    for k,(x,y,size) in enumerate(box):
     x*=w/640;y*=h/360;size*=h/360
     ow,oh=(384,384) if k else (576,1024)
     wide=size<h*.18
     crop_h=min(h,w*oh/ow,size*((2.02 if wide else 1.74) if k else (5.6 if wide else 3.65)/z[i]))
     crop_w=crop_h*ow/oh
     L=round(np.clip(x-crop_w*.5,0,w-crop_w));T=round(np.clip(y-crop_h*(.48 if k else .31),0,h-crop_h))
     cut=img[T:T+round(crop_h),L:L+round(crop_w)]
     if model and (span=='all' or wide):
      ycc=cv.cvtColor(cv.resize(cut,None,fx=2,fy=2,interpolation=cv.INTER_CUBIC),cv.COLOR_BGR2YCrCb)
      ycc[:,:,0]=model(cut);cut=cv.cvtColor(ycc,cv.COLOR_YCrCb2BGR)
     frame=cv.resize(cut,(ow,oh),interpolation=cv.INTER_LINEAR)
     if k:packed[:384,576:]=frame
     else:
      bg=cv.GaussianBlur(cv.resize(frame[:760],(24,36)),(0,0),2)
      bg=cv.resize(cv.convertScaleAbs(bg,alpha=.57),(576,1024))
      packed[:660,:576]=frame[:660]
      packed[660:756,:576]=cv.blendLinear(frame[660:756],bg[660:756],keep,fade)
      packed[756:,:576]=bg[756:]
    writer.write(packed)
   offset+=n/fps
  cap.release();writer.release()
  if offset<61:raise ValueError('Clip shorter than 61 seconds')
  np.concatenate(snd).tofile(tmp/'mix.f32')
  (d/'timeline.csv').write_text('clip_s,source_s,main_side,zoom\n'+''.join(f'{u:.3f},{b:.3f},{k},{z:.3f}\n' for u,b,k,z in timeline))
  line=[]
  for i,(u,b,word) in enumerate(words):
   stop=words[i+1][0] if i<len(words)-1 else offset
   b=min(max(b,u+.065),stop,u+1.2)
   if b-u>.024 and word:line.append(f'{u:.3f}\t{b:.3f}\t{word}\n')
  (d/'words.tsv').write_text(''.join(line),encoding='utf8')
  save(d/'chapters.json',markers)
  filters="[0:v]split=2[m][r];[m]crop=576:1024:0:0,scale=1080:1920:flags=lanczos,setsar=1,eq=contrast=1.035:saturation=1.055,unsharp=5:5:0.28,fps=30[m1];[r]crop=384:384:576:0,scale=610:610:flags=lanczos,setsar=1,eq=contrast=1.035:saturation=1.055,unsharp=5:5:0.32,fps=30[r1]"
  enc=['-c:v','h264_nvenc','-preset','p4','-rc','constqp','-qp','16','-pix_fmt','yuv420p']
  def convert(enc):
   sp.run(['ffmpeg','-y','-v','error','-i',str(avi),'-f','f32le','-ar','16000','-ac','1','-i',str(tmp/'mix.f32'),'-filter_complex_threads','3','-filter_complex',filters,'-map','[m1]','-map','1:a','-af','loudnorm=I=-16:TP=-2:LRA=10','-ar','48000','-c:a','aac','-b:a','160k',*enc,str(d/'main.mp4'),'-map','[r1]','-an',*enc,str(d/'reaction.mp4')],check=True)
  try:convert(enc)
  except sp.CalledProcessError:convert(['-c:v','libx264','-preset','veryfast','-crf','16','-pix_fmt','yuv420p'])
def correct(d,corrections):
 p=d/'words.tsv';raw=[ln.split('\t') for ln in p.read_text(encoding='utf8').splitlines() if ln.strip()]
 heard=[dict(start=float(a),end=float(b),text=w) for a,b,w in raw]
 words=[w for w in heard if not any(a<=(w['start']+w['end'])/2<b for a,b,_ in corrections)]
 for a,b,line in corrections:words+=peggy_sync.align([dict(start=a,end=b,text=line)],heard)
 words.sort(key=lambda w:w['start'])
 p.write_text(''.join(f"{w['start']:.3f}\t{w['end']:.3f}\t{w['text']}\n" for w in words),encoding='utf8')
def project(d):
 from PIL import Image,ImageDraw,ImageFont
 d=d.resolve()
 # Both crops are 30 fps. AAC padding can outlast the last video frame.
 frames=min(int(s['nb_frames']) for name in ('main.mp4','reaction.mp4')
            for s in readprobe(d/name) if s['codec_type']=='video')
 debate.build(d,frames=frames)
 markers=read(d/'chapters.json')
 if markers:
  js=(d/'layers.jsx').read_text(encoding='utf8')
  for i,a in enumerate([0]+markers,1):
   img=Image.new('RGBA',(510,84));pen=ImageDraw.Draw(img)
   pen.rounded_rectangle((0,0,509,83),radius=39,fill=(16,12,23,224))
   pen.text((255,40),f'EXCHANGE  {i} / {len(markers)+1}',anchor='mm',font=ImageFont.truetype('C:/Windows/Fonts/ariblk.ttf',42),fill='#ffdb61')
   path=d/f'part{i}.png';img.save(path)
   js+=f'\nvar label=put(media({json.dumps(path.as_posix())}),540,160);label.inPoint={a};label.outPoint={a+2.5};'
  (d/'layers.jsx').write_text(js,encoding='utf8')
  debate.run(debate.e,'--empty','--save-as','Debate.ecproj','script','layers.jsx')
  def find(o):
   if isinstance(o,dict):
    if o.get('name')=='reaction.mp4' and 'in_point' in o:yield o['id']
    for v in o.values():yield from find(v)
   if isinstance(o,list):
    for v in o:yield from find(v)
  rid=next(find(read(d/'Debate.ecproj')))
  debate.run(debate.e,'--project','Debate.ecproj','--save','exec','layer.addMask','--params',json.dumps(dict(layer=rid,shape='ellipse',rect=[0,0,610,610])))
def deliver(d):
 cwd=Path.cwd();d=d.resolve()
 try:
  project(d)
  debate.run(debate.e,'--project','Debate.ecproj','render','--out','Debate.mp4','--audio','on','--bitrate','8000')
  debate.film()
  return check(d)
 finally:os.chdir(cwd)
def check(d):
 path=d/'Debate.mp4'
 meta=readprobe(path)
 v=next(s for s in meta if s['codec_type']=='video');a=next(s for s in meta if s['codec_type']=='audio')
 assert (v['width'],v['height'])==(1080,1920) and float(v['duration'])>=61 and abs(float(a['duration'])-float(v['duration']))<.12
 prev=None;diffs=[]
 for frame in live.sample(path,fps=5,w=180,h=320):
  crop=frame[225:298,54:126]
  if prev is not None:diffs.append(float(cv.absdiff(prev,crop).mean()))
  prev=crop
 if len(diffs)<295:raise ValueError('Short decode')
 freeze=max([len(list(g)) for k,g in itertools.groupby(diffs,lambda x:x<.15) if k]+[0])/5
 if freeze>=1.6:raise ValueError('Check inset motion')
 result=dict(seconds=float(v['duration']),fps=v['r_frame_rate'],max_low_motion_s=freeze,delta=round(abs(float(a['duration'])-float(v['duration'])),4),frames=int(v['nb_frames']))
 save(d/'quality.json',result);return result
def readprobe(path):
 return json.loads(sp.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(path)]))['streams']
