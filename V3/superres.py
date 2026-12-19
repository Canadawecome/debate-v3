from pathlib import Path
import cv2 as cv, numpy as np,sys,os,time,subprocess as sp,json
HOME=Path(__file__).resolve().parent
sys.path[:0]=[str(HOME/'directml'),str(HOME/'Peggy')]
cv.setNumThreads(2)
def probe(p):
 return json.loads(sp.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(p)]))['streams']
def load_ai():
 from peggy_span import Span2x
 return Span2x(HOME/'Peggy/span.onnx',provider='dml',tile=512)
def enhance(d,target,m,limit=None):
 a=cv.VideoCapture(str(d/'main.mp4'));b=cv.VideoCapture(str(d/'reaction.mp4'))
 assert a.isOpened() and b.isOpened()
 n=int(a.get(7))
 if limit:n=min(n,limit)
 buf=np.empty((400,192,3),np.uint8)
 edge=np.minimum(1,np.minimum(np.arange(384),383-np.arange(384))/38)
 fade=np.minimum.outer(edge,edge).astype('float32')
 t=time.perf_counter()
 with target.open('wb') as out:
  for i in range(n):
   ok,f=a.read();ok2,g=b.read()
   if not ok or not ok2:raise ValueError('Cannot decode synchronized angles')
   # Restore the luminance detail lost at the source scale. Keep the HD layer intact.
   buf[:192]=cv.resize(f[84:1044,60:1020],(192,192),interpolation=cv.INTER_LINEAR)
   buf[208:]=cv.resize(g,(192,192),interpolation=cv.INTER_LINEAR)
   buf[192:200]=buf[191];buf[200:208]=buf[208]
   pred=m(buf)
   base=cv.resize(cv.cvtColor(buf,cv.COLOR_BGR2GRAY),(384,800),interpolation=cv.INTER_CUBIC)
   detail=cv.subtract(pred,base,dtype=cv.CV_32F)
   for z in (0,416):
    band=detail[z:z+384]
    out.write(np.clip(128+np.clip(band,-17,17)*fade*.60,0,255).astype(np.uint8).tobytes())
   if i%240==0:print(d.name,i,n,round((i+1)/(time.perf_counter()-t),1),'fps',flush=True)
 a.release();b.release()
 print('COMPLETE',d.name,n,round(time.perf_counter()-t,1),flush=True)
if __name__=='__main__':
 m=load_ai()
 print(m.provider,flush=True)
 for arg in sys.argv[1:]:
  d=HOME/'Preview'/arg
  file=Path('work/4k')/(arg+'.raw')
  if not file.exists():
   p=file.with_suffix('.part');enhance(d,p,m);p.rename(file)
