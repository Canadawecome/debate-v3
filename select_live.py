from pathlib import Path
import subprocess as sp,sys,json
import numpy as np,cv2 as cv
cv.setNumThreads(2)
base=Path(__file__).resolve().parent
def sample(src,start=0,length=None,fps=2,w=480,h=270):
 cmd=['ffmpeg','-v','error','-ss',str(start),'-i',str(src)]
 if length:cmd+=['-t',str(length)]
 cmd+=['-vf',f'fps={fps},scale={w}:{h}:flags=fast_bilinear','-pix_fmt','bgr24','-f','rawvideo','-']
 with sp.Popen(cmd,stdout=sp.PIPE) as p:
  while True:
   b=p.stdout.read(w*h*3)
   if not b:break
   yield np.frombuffer(b,np.uint8).reshape(h,w,3)
def rough(src):
 det=cv.FaceDetectorYN.create(str(base/'yunet.onnx'),'',(480,270),.64,.3,100)
 prev=[None,None];out=[]
 for i,img in enumerate(sample(src)):
  faces=det.detect(img)[1];s=[]
  for k in range(2):
   opts=[v for v in ([] if faces is None else faces) if v[3]>36 and k*240+15<v[0]+v[2]/2<k*240+225]
   if not opts:break
   v=max(opts,key=lambda v:v[3]*v[-1])
   x,y,w,h=v[:4]
   patch=cv.getRectSubPix(img,(int(w),int(h)),(x+w/2,y+h/2))
   p=cv.resize(cv.cvtColor(patch,cv.COLOR_BGR2GRAY),(40,48))
   change=0 if prev[k] is None else cv.absdiff(prev[k],p).mean()
   s.append([float(x+w/2),float(y+h/2),float(h),float(change)])
   prev[k]=p
  out.append(s if len(s)==2 else [])
  if i%240==0:print(i//2,flush=True)
 return out
if __name__=='__main__':Path(sys.argv[2]).write_text(json.dumps(rough(sys.argv[1])))
def windows(out):
 spans=[];start=None
 for i,row in enumerate(out+[[]]):
  if row and start is None:start=i
  if not row and start is not None:
   if i-start>=12:
    for j in range(start,max(start+1,i-75),24):
     end=min(i,j+100)
     s=np.array(out[j+1:end])
     m=np.minimum(s[:,:,3],26)
     score=m.mean(0).min()+.25*m.std(0).mean()+min(3,(end-j)/18)
     spans.append((round(score,3),j/2,end/2))
   start=None
 return sorted(spans,reverse=True)
def fine(src,a,b):
 lib=base/'landmark_lib'
 sys.path.insert(0,str(lib))
 import mediapipe as mp
 v=mp.tasks.vision
 model=base/'face_landmarker.task'
 opts=v.FaceLandmarkerOptions(base_options=mp.tasks.BaseOptions(model_asset_buffer=model.read_bytes()),num_faces=2,output_face_blendshapes=True,min_face_detection_confidence=.45,min_face_presence_confidence=.45)
 rows=[]
 with v.FaceLandmarker.create_from_options(opts) as net:
  for img in sample(src,a,b-a,8,640,360):
   r=net.detect(mp.Image(image_format=mp.ImageFormat.SRGB,data=cv.cvtColor(img,cv.COLOR_BGR2RGB)))
   row=[None,None]
   for pts,bs in zip(r.face_landmarks,r.face_blendshapes):
    p=np.array([(t.x*640,t.y*360) for t in pts])
    x,y=p[1];dist=lambda i,j:np.linalg.norm(p[i]-p[j])
    width=dist(33,263);h=dist(10,152)
    if width<22:continue
    vals={q.category_name:q.score for q in bs}
    row[int(x>320)]=[(p[234,0]+p[454,0])/2,(p[10,1]+p[152,1])/2,h,dist(13,14)/width,vals['jawOpen'],vals['mouthSmileLeft']+vals['mouthSmileRight'],vals['browInnerUp'],vals['eyeWideLeft']+vals['eyeWideRight'],(y-p[33,1])/width,(x-p[33,0])/width,vals['mouthPucker']]
   rows.append(row)
 return rows
def analyze(rows):
 from scipy.ndimage import gaussian_filter1d as smooth
 x=np.array([[v if v else [np.nan]*11 for v in row] for row in rows])
 valid=np.isfinite(x[:,:,0])
 if valid.mean()<.95 or not valid.any(0).all():return None
 for k in range(2):
  for j in range(x.shape[2]):
   x[:,k,j]=np.interp(np.arange(len(x)),np.where(valid[:,k])[0],x[valid[:,k],k,j])
 diff=abs(np.diff(x,axis=0,prepend=x[:1]))
 power=x[:,:,3]*3+x[:,:,4]*.6+diff[:,:,3]*6+diff[:,:,4]*2+diff[:,:,10]*.45
 power=smooth(power,1.55,axis=0)
 # Listener changes in smile, brows, eye opening, head turn and nod
 motion=(diff[:,:,5:10]*[1,1.3,.5,3,2]).sum(2)+np.linalg.norm(diff[:,:,:2],axis=2)/x[:,:,2]*2
 return x,power,smooth(motion,1.2,axis=0)
def measure(src,a,b,rows):
 from scipy.ndimage import gaussian_filter1d as blur
 info=analyze(rows)
 if info is None:return None
 x,p,m=info
 if np.min(np.median(x[:,:,2],0))<48:return None
 n=len(x)
 pcm=sp.check_output(['ffmpeg','-v','error','-ss',str(a),'-i',str(src),'-t',str(b-a),'-vn','-ac','1','-ar','16000','-f','f32le','-'])
 rms=np.sqrt(np.mean(np.resize(np.frombuffer(pcm,np.float32),n*2000).reshape(n,-1)**2,1))
 voice=np.clip(rms/(np.percentile(rms,70)+1e-6)*1.6,0,1)
 p=blur(p*voice[:,None],1,axis=0)
 # Require sustained evidence to change the framing during overlapping speech.
 delta=(p[:,1]-p[:,0])/(p.sum(1)+.05)
 speaker=np.zeros(n,int);s=int(delta[:5].mean()>0);last=-10
 for i in range(n):
  z=delta[i:i+5].mean()
  if i-last>=8 and z*(1-2*s)>.16 and voice[i:i+5].mean()>.25:
   s=1-s;last=i
  speaker[i]=s
 react=m[np.arange(n),1-speaker]
 scores=[]
 for t in range(0,max(1,n-200),8):
  j=min(n,t+304)
  if j-t<48:continue
  missing=np.array([int(not all(row)) for row in rows[t:j]])
  if missing.mean()>.04 or max(np.convolve(missing,np.ones(3),'valid'))>=3:continue
  section=speaker[t:j];turns=np.count_nonzero(np.diff(section))
  if turns<1 or min(section.mean(),1-section.mean())<.09:continue
  if np.min(np.mean(m[t:j],0))<.045:continue
  score=react[t:j].mean()*16+np.quantile(react[t:j],.91)*5+min(turns,6)*.43+np.mean(voice[t:j])+min(section.mean(),1-section.mean())*3+min((j-t)/220,1)
  scores.append((float(score),t,j))
 if not scores:return None
 score,t,j=max(scores)
 return dict(score=score,a=a,b=b,t=t/8,j=j/8,coords=x[:,:,:3],speaker=speaker,rms=rms)
def choose(src,d,rough_rows=None,cache=None):
 out=rough_rows if rough_rows is not None else rough(src)
 wins=windows(out);best=[];seen=[]
 for _,a,b in sorted(wins,key=lambda w:w[0]+min(32,w[2]-w[1])*.24,reverse=True):
  if any(abs(a-i)<22 for i in seen):continue
  seen.append(a);print('Check',a,b,flush=True)
  rows=cache.get(a) if cache else None
  item=measure(src,a,b,rows or fine(src,a,b))
  if item:best.append(item)
  if len(seen)>=5 and best:break
 if not best:raise ValueError('Không tìm thấy đoạn có hai mặt cùng xuất hiện, chuyển động và đổi lượt rõ. Không dùng ảnh tĩnh.')
 best.sort(key=lambda v:-v['score'])
 (d/'ranking.tsv').write_text('score\tstart_s\tend_s\n'+''.join(f"{v['score']:.2f}\t{v['a']+v['t']}\t{v['a']+v['j']}\n" for v in best))
 return best[0]
def render(src,d,v,limits=None,edits=None):
 from scipy.ndimage import gaussian_filter1d as blur
 from tracker import encode
 a=v['a'];t,j=limits or (v['t'],v['j'])
 if not limits:
  rms=v['rms']
  def quiet(i):
   lo=max(int(8*t),i-14);hi=min(int(8*j),i+15)
   return (lo+np.argmin(rms[lo:hi]))/8
  if j-t>15 and not (t==0 and j==len(rms)/8 and a==0):t,j=quiet(int(8*t)),quiet(int(8*j))
 clip=d/'source.mp4'
 sp.run(['ffmpeg','-v','error','-n','-ss',str(a+t),'-i',str(src),'-t',str(j-t),'-vf','fps=30','-c:v','libx264','-preset','veryfast','-crf','15','-c:a','aac','-b:a','192k',str(clip)],check=True)
 cap=cv.VideoCapture(str(clip));w,h,n=[int(cap.get(i)) for i in (3,4,7)];cap.release()
 if abs(w/h-16/9)>.14:raise ValueError('Cần video ngang 16:9 để căn khuôn mặt.')
 times=t+np.arange(n)/30
 spk=v['speaker'][np.minimum((times*8).astype(int),len(v['speaker'])-1)]
 if edits:
  for u,end,k in edits:spk[(times>=u)&(times<end)]=k
 data=v['coords'];axis=(np.arange(len(data))+.5)/8
 c=np.empty((n,2,3))
 for k in range(2):
  for z in range(3):
   vals=blur(data[:,k,z],1.05 if z<2 else 3)
   c[:,k,z]=np.interp(times,axis,vals)*(w/640 if z==0 else h/360)
 c=c[np.arange(n)[:,None],np.stack((spk,1-spk),1)]
 np.savetxt(d/'tracking.csv',np.column_stack((times+a,spk,c.reshape(n,6))),delimiter=',',fmt='%.3f',header='source_seconds,speaker_0_left_1_right,main_x,main_y,main_h,inset_x,inset_y,inset_h')
 encode(clip,d,dict(fps=30,width=w,height=h),c)
def auto(src,d):render(src,d,choose(src,d))

