from pathlib import Path
import sys,os,time,json,subprocess as sp,tempfile,hashlib
from PIL import Image,ImageDraw,ImageFont,ImageFilter
from superres import probe,enhance,load_ai,HOME
def title(word,path):
 mask=Image.new('L',(2160,520))
 if word:
  fontfile='C:/Windows/Fonts/ROCKEB.TTF' if word.isascii() else 'C:/Windows/Fonts/ariblk.ttf'
  font=ImageFont.truetype(fontfile,236)
  font=ImageFont.truetype(fontfile,max(12,min(236,int(236*1870/max(1,font.getlength(word))))))
  draw=ImageDraw.Draw(mask)
  x,y,r,b=font.getbbox(word)
  draw.text((1080-(x+r)/2,260-(y+b)/2),word,font=font,fill=255)
 glow=mask.resize((540,130),Image.Resampling.LANCZOS)
 alpha=Image.new('L',glow.size)
 for blur,gain in [(13.5,3),(7,3),(3,1)]:
  m=glow.filter(ImageFilter.GaussianBlur(blur)).point(lambda i:min(255,i*gain))
  alpha.paste(255,(0,0,*alpha.size),m)
 out=Image.new('RGBA',mask.size,'#ff217e')
 out.putalpha(alpha.resize(mask.size,Image.Resampling.BICUBIC))
 out.paste('#ffd448',(0,0,*mask.size),mask)
 out.save(path,compress_level=1)
def captions(d,tmp,n):
 words={}
 blank='blank.png'
 if not (tmp/blank).exists():title('',tmp/blank)
 for line in (d/'words.tsv').read_text(encoding='utf-8-sig').splitlines():
  if not line.strip():continue
  a,b,w=line.split('\t',2)
  a=max(0,round(float(a)*30));b=min(n,round(float(b)*30))
  if a>=b:continue
  name=hashlib.sha256(w.encode()).hexdigest()[:20]+'.png'
  if not (tmp/name).exists():title(w,tmp/name)
  words[a]=name;words[b]=blank
 words.setdefault(0,blank);words[n]=blank
 seq=sorted(words);txt=['ffconcat version 1.0']
 for a,b in zip(seq,seq[1:]):
  txt.extend(['file '+words[a],'option framerate 30','duration %.9f'%((b-a)/30)])
 txt+=['file '+blank,'option framerate 30']
 (tmp/'captions.txt').write_text('\n'.join(txt)+'\n',encoding='ascii')
 mask=Image.new('L',(2440,2440));ImageDraw.Draw(mask).ellipse((1,1,2438,2438),fill=255)
 mask.resize((1220,1220),Image.Resampling.LANCZOS).save(tmp/'circle.png')
def render(d,target,res,tmp,limit=0,reference=None):
 tmp=tmp.resolve();d=d.resolve();res=res.resolve();target=target.resolve()
 reference=reference or (d/'Debate.mp4')
 n=int(probe(reference)[0]['nb_frames'])
 captions(d,tmp,n)
 if limit:n=min(n,limit)
 args=['ffmpeg','-y','-hide_banner','-loglevel','error','-filter_complex_threads','5','-i',str(d/'main.mp4'),'-i',str(d/'reaction.mp4'),'-f','rawvideo','-pix_fmt','gray','-s','384x768','-r','30','-i',str(res),'-i','circle.png','-f','concat','-safe','0','-i','captions.txt','-i',str(reference)]
 g=['[2:v]split[am][ar]']
 for key,idx,yy,wh in [('m',0,0,960),('r',1,384,610)]:
  pad=',pad=1080:1920:60:84:color=0x828282' if idx==0 else ''
  g.append(f'[a{key}]crop=384:384:0:{yy},scale={wh}:{wh}:flags=bicubic:in_range=full:out_range=full,format=yuv420p{pad},setsar=1[det{key}]')
  g.append(f'[{idx}:v]scale=iw:ih:in_range=full:out_range=tv:in_color_matrix=bt601:out_color_matrix=bt709,format=yuv420p[base{key}]')
  size='2160:3840' if idx==0 else '1220:1220'
  g.append(f'[base{key}][det{key}]blend=c0_mode=grainmerge:c1_opacity=1:c2_opacity=1,scale={size}:flags=lanczos,setsar=1[{key}]')
 g+=['[r][3:v]alphamerge[cut]','[m][cut]overlay=470:2550[base]','[4:v]format=yuva420p[words]','[base][words]overlay=0:2000[sub]']
 last='sub'
 markers=json.loads((d/'chapters.json').read_text())
 if markers:
  for i,a in enumerate([0]+markers):
   img=Image.new('RGBA',(1020,168));pen=ImageDraw.Draw(img)
   pen.rounded_rectangle((0,0,1018,166),radius=78,fill=(16,12,23,224))
   pen.text((510,80),f'EXCHANGE  {i+1} / {len(markers)+1}',anchor='mm',font=ImageFont.truetype('C:/Windows/Fonts/ariblk.ttf',84),fill='#ffdb61')
   img.save(tmp/f'label{i}.png')
   args+=['-i',f'label{i}.png']
   g.append(f"[{last}][{6+i}:v]overlay=570:236:enable='between(t,{a},{a+2.5})'[l{i}]")
   last=f'l{i}'
 g.append(f'[{last}]fps=30,tpad=stop_mode=clone:stop=12,trim=end_frame={n},setparams=range=tv:color_primaries=bt709:color_trc=bt709:colorspace=bt709[out]')
 args+=['-filter_complex',';'.join(g),'-map','[out]','-map','5:a:0','-c:a','copy','-c:v','h264_nvenc','-profile:v','high','-level','5.1','-preset','p5','-rc','vbr','-cq','17','-b:v','24M','-maxrate','42M','-bufsize','60M','-g','60','-pix_fmt','yuv420p','-movflags','+faststart','-progress','status.txt','-t',str(n/30),str(target)]
 sp.run(args,cwd=tmp,check=True)
 v,a=probe(target)[:2]
 if (v['width'],v['height'],int(v['nb_frames'])) != (2160,3840,n):raise ValueError('Check 4K dimensions and frame count')
 if not limit:assert abs(float(v['duration'])-float(a['duration']))<.1
 print(target.name,v['duration'],v['nb_frames'],flush=True)
def upscale(d,out):
 with tempfile.TemporaryDirectory(dir=d) as folder:
  tmp=Path(folder);raw=tmp/'ai.raw';enhance(d,raw,load_ai());render(d,out,raw,tmp)
def export_folder(d):
 d=d.resolve()
 for name in ['main.mp4','reaction.mp4','Debate.mp4','chapters.json','words.tsv']:
  if not (d/name).is_file():raise ValueError('Missing V3 asset '+name)
 out=d/'Debate-4K.mp4'
 if out.exists():raise FileExistsError(out)
 with tempfile.TemporaryDirectory(dir=d) as tmp:
  dest=Path(tmp)/out.name
  upscale(d,dest)
  dest.rename(out)
 return out
if __name__=='__main__':
 if len(sys.argv)==3 and sys.argv[1]=='--folder':
  print(export_folder(Path(sys.argv[2])))
 else:
  from tkinter import Tk,filedialog,messagebox
  window=Tk();window.withdraw()
  selected=filedialog.askdirectory(title='Chọn thư mục clip V3 có main.mp4 và reaction.mp4')
  if selected:
   try:messagebox.showinfo('4K',str(export_folder(Path(selected))))
   except Exception as exc:messagebox.showerror('4K',str(exc));raise

