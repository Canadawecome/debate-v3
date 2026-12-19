import cv2 as cv,numpy as np,subprocess as sp,json,sys
from pathlib import Path
cv.setNumThreads(3)
def encode(src,d,data,coords,footer=True):
 cap=cv.VideoCapture(str(src))
 fps=data['fps'];w,h=int(data['width']),int(data['height'])
 def pipe(size,out,audio):
  cmd=['ffmpeg','-loglevel','error','-n','-f','rawvideo','-pixel_format','bgr24','-video_size',size,'-framerate',str(fps),'-i','pipe:0']
  if audio:cmd+=['-i',str(src),'-map','0:v','-map','1:a:0','-c:a','aac','-b:a','192k','-af','apad','-shortest']
  return sp.Popen(cmd+['-r','30','-c:v','libx264','-crf','16','-preset','veryfast','-pix_fmt','yuv420p',str(d/out)],stdin=sp.PIPE)
 p=pipe('1080x1920','main.mp4',True);q=pipe('610x610','reaction.mp4',False)
 try:
  for i,boxes in enumerate(coords):
   ok,img=cap.read()
   if not ok:break
   if i%300==0:print('Bam mat',round(i/fps),'s',flush=True)
   for (x,y,a),stream,(ow,oh),ratio in zip(boxes,(p,q),((1080,1920),(610,610)),(.31,.49)):
    ch=min(h,w*oh/ow,a*(3.65 if stream is p else 1.68))
    cw=ch*ow/oh
    left=np.clip(x-cw*.5,0,w-cw);top=np.clip(y-ratio*ch,0,h-ch)
    m=np.array([[cw/ow,0,left],[0,ch/oh,top]],np.float32)
    crop=cv.warpAffine(img,m,(ow,oh),flags=cv.INTER_LINEAR|cv.WARP_INVERSE_MAP,borderMode=cv.BORDER_REPLICATE)
    if stream is p and footer:
     small=cv.resize(crop[:1390],(36,52))
     blur=cv.resize(cv.GaussianBlur(small,(0,0),3),(1080,650))
     alpha=np.clip(np.arange(650,dtype=np.float32)/180,0,1)[:,None,None]
     crop[1270:]=crop[1270:]*(1-alpha)+blur*alpha*.65
    stream.stdin.write(crop.tobytes())
 finally:
  cap.release()
  for proc in (p,q):proc.stdin.close()
  codes=[proc.wait() for proc in (p,q)]
 if any(codes):raise RuntimeError('Loi ma hoa. Kiem tra am thanh va dung luong.')
