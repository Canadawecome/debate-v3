from pathlib import Path
import json,os,subprocess as sp,sys,time
root=Path(__file__).resolve().parent
apps=Path(os.environ['LOCALAPPDATA'])/'Programs/Storytold'
def tool(a):return str(sorted(apps.glob(a+'-*-windows-x64-portable/'+a+'-cli.exe'))[-1])
e,f=tool('effectcraft'),tool('filmcraft')
def run(*cmd):sp.run(list(map(str,cmd)),check=True)
def duration(p):return float(sp.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','csv=p=0',p]))
def words(d,t):
 p=d/'words.tsv'
 if not p.exists():
  print('Whisper - nhan dang giong noi...',flush=True)
  from faster_whisper import WhisperModel
  m=WhisperModel('base',device='cpu',compute_type='int8',local_files_only=True)
  seg,_=m.transcribe(str(d/'main.mp4'),word_timestamps=True,beam_size=3)
  rows=[(w.start,w.end,w.word.strip()) for s in seg for w in s.words]
  p.write_text(''.join(f'{a:.3f}\t{b:.3f}\t{w}\n' for a,b,w in rows if w and a<b),encoding='utf8')
def build(d,frames=None):
 d=d.resolve();os.chdir(d)
 t=(frames if frames is not None else round(duration('main.mp4')*30))/30
 words(d,t)
 sys.path.insert(0,str(root/'V3'))
 from peggy_captions import render_band
 render_band(d,d/'Peggy.mp4',round(t*30),1)
 js=['var c=app.project.items.addComp("Debate",1080,1920,1,'+str(t)+',30);',
 'function media(p){return app.project.importFile(new ImportOptions(new File(p)));}',
 'function put(p,x,y){var l=c.layers.add(p);l.transform.position.setValue([x,y]);return l;}',
 'var main=put(media('+json.dumps((d/'main.mp4').as_posix())+'),540,960);',
 'var reaction=put(media('+json.dumps((d/'reaction.mp4').as_posix())+'),540,1580);writeLn(reaction.id);']
 js.insert(-1,'var captions=put(media('+json.dumps((d/'Peggy.mp4').as_posix())+'),540,1120);')
 Path('layers.jsx').write_text('\n'.join(js),encoding='utf8')
 run(e,'--empty','--save-as','Debate.ecproj','script','layers.jsx')
 def find(obj):
  if isinstance(obj,dict):
   if obj.get("name")=="reaction.mp4" and "in_point" in obj:yield obj["id"]
   for v in obj.values():yield from find(v)
  elif isinstance(obj,list):
   for v in obj:yield from find(v)
 rid=next(find(json.loads(Path("Debate.ecproj").read_text(encoding="utf8"))))
 run(e,'--project','Debate.ecproj','--save','exec','layer.addMask','--params',json.dumps(dict(layer=rid,shape='ellipse',rect=[0,0,610,610])))
def film():
 run(f,'--save-as','Debate.fcproj','import',Path('Debate.mp4').resolve(),Path('main.mp4').resolve(),Path('reaction.mp4').resolve())
 run(f,'--project','Debate.fcproj','--save','exec','file.newSequenceFromClip','items=[1]')
def prepare(d,main,reaction,side=''):
 t=min(duration(main),duration(reaction))
 def convert(src,name,w,h,half,sound):
  crop={'L':'crop=iw/2:ih:0:0,','R':'crop=iw/2:ih:iw/2:0,','':''}[half]
  vf=crop+f'scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1,fps=30'
  au=['-map','0:a:0','-c:a','aac','-b:a','192k','-ar','48000'] if sound else ['-an']
  run('ffmpeg','-v','error','-stats','-n','-i',src,'-t',str(t),'-map','0:v:0','-vf',vf,'-c:v','libx264','-crf','16','-pix_fmt','yuv420p','-preset','veryfast',*au,d/name)
 convert(main,'main.mp4',1080,1920,side,True)
 convert(reaction,'reaction.mp4',610,610,{'L':'R','R':'L','':''}[side],False)
def finish(d):
 build(d)
 run(e,'--project','Debate.ecproj','render','--out','Debate.mp4','--audio','on','--bitrate','8500')
 if abs(duration('Debate.mp4')-duration('main.mp4'))>0.2:raise ValueError('Sai thoi luong xuat')
 film()
def gui():
 import tkinter as tk
 from tkinter import filedialog as fd,messagebox as mb
 import shutil
 win=tk.Tk();win.withdraw()
 def choose(**args):
  name=fd.askopenfilename(**args)
  if not name:sys.exit()
  return Path(name)
 mode=mb.askyesnocancel('Debate  |  9:16','Dựng video mới?\n\nYes  ·  Chọn video mới\nNo  ·  Dựng lại từ words.tsv đã chỉnh\nCancel  ·  Thoát')
 if mode is None:return
 if mode:
  a=choose(title='Chọn video chính có tiếng hoặc video chia đôi trái–phải')
  two=mb.askyesnocancel('Góc phản ứng','Bạn có video góc thứ hai riêng không?\n\nYes  ·  Chọn tệp thứ hai đã đồng bộ\nNo  ·  Video chính chia đôi trái–phải')
  if two is None:return
  if two:b=choose(title='Chọn góc phản ứng đã đồng bộ');side=''
  else:
   b=a;side='L' if mb.askyesno('Bố cục','Người ở khung lớn nằm bên trái?\nYes  ·  Trái       No  ·  Phải') else 'R'
 else:
  table=choose(title='Chọn words.tsv trong thư mục đã dựng',filetypes=[('TSV','*.tsv')])
 d=root/time.strftime('Debate-%Y%m%d-%H%M%S');d.mkdir()
 try:
  if mode:prepare(d,a,b,side)
  else:
   for name in ['main.mp4','reaction.mp4']:shutil.copy2(table.parent/name,d/name)
   shutil.copy2(table,d/'words.tsv')
  finish(d)
  mb.showinfo('Đã dựng xong',str(d/'Debate.mp4'))
  os.startfile(str(d))
 except Exception as ex:
  mb.showerror('Chưa hoàn tất',str(ex)+'\nXem chi tiết trong cửa sổ lệnh.');raise
if __name__=='__main__':gui()
