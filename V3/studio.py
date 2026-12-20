from engine import *
from urllib.parse import urlparse,parse_qs
import datetime
def stamp(t):
 m,s=divmod(round(t),60);return f'{m:02}:{s:02}'
def key(src):
 h=hashlib.sha256()
 with src.open('rb') as f:
  while buf:=f.read(2**20):h.update(buf)
 return h.hexdigest()
def report(dst,rows,title='Debate V3',link=None):
 safe=html.escape
 cards=[]
 for i,row in enumerate(rows,1):
  rel=row['folder'];p=dst/rel;meta=read(p/'quality.json')
  uhd=(p/'Debate-4K.mp4').exists()
  media=rel+('/Debate-4K.mp4' if uhd else '/Debate.mp4')
  label='4K' if uhd else 'MP4'
  other=f'<a href="{rel}/Debate.mp4">HD</a>' if uhd else ''
  poster=p/'poster.jpg'
  if not poster.exists():
   sp.run(['ffmpeg','-v','error','-ss',str(row.get('poster',6)),'-i',str(p/'Debate.mp4'),'-vf','scale=396:704','-frames:v','1','-q:v','3',str(poster)],check=True)
  parts=row['parts'];timecode=' + '.join(stamp(a)+'–'+stamp(b) for a,b in parts)
  ref=f'<a href="{safe(link)}&amp;t={int(parts[0][0])}s">Nguồn ↗</a>' if link else ''
  cards.append(f"""<article><div class="index">#{i:02} <span>{meta['seconds']:.1f} s</span></div>
  <video controls playsinline preload="none" poster="{rel}/poster.jpg" src="{media}"></video>
  <h2>{safe(row['title'])}</h2><p>{safe(row.get('note',''))}</p>
  <div class="data">Điểm chọn đoạn &nbsp; <b>{row['score']:.1f}/100</b><br>{timecode}</div>
  <footer><a href="{media}">Mở {label}</a> {other} {ref} <a href="{rel}/words.tsv">Lời thoại</a></footer></article>""")
 page="""<!doctype html><html lang="vi"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Debate V3</title><style>
 *{box-sizing:border-box}body{background:#101116;color:#f8f6ef;font:16px/1.5 'Segoe UI',sans-serif;margin:auto;max-width:1590px;padding:3vw}header{display:flex;align-items:center;gap:18px;font-size:13px;letter-spacing:2px;color:#ff8ebd;font-weight:bold}header:after{content:'';width:60px;height:3px;background:#ffd84b}h1{font-size:clamp(32px,4vw,62px);line-height:1.1;letter-spacing:-.04em;margin:16px 0}p{color:#c7c8d3;margin:6px 0 18px}main{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(235px,100%),1fr));gap:18px;margin:30px 0}article{display:flex;flex-direction:column;background:#1c1d25;padding:14px;border-radius:16px;max-width:440px}video{width:100%;aspect-ratio:9/16;background:black;border-radius:9px}.index,footer{display:flex;justify-content:space-between;align-items:center}.index{font:bold 17px Consolas;color:#ffda61;margin:0 0 12px}.index span{font:14px 'Segoe UI';color:#eee}h2{font-size:19px;line-height:1.2;margin:16px 0 4px}article p{font-size:14px}.data{color:#b0b2bf;font-size:13px;margin-top:auto}b{color:#fff}footer{border-top:1px solid #383941;padding-top:12px;margin-top:14px}a{color:#ffda61;font-size:13px;text-decoration:none}a:hover{text-decoration:underline}</style>
 <header>DEBATE / V3</header>"""
 page+=f"<h1>{safe(title)}</h1><p>{len(rows)} clip · 1080 × 1920 · 30 fps · Hai góc video đồng bộ</p><main>"+''.join(cards)+"""</main><p>Điểm dùng để so sánh các ứng viên trong nguồn. Mỗi dòng thời gian chỉ mốc trong video gốc. Dấu + phân cách hai phần ghép.</p>
 <script>document.querySelectorAll('video').forEach(v=>v.onplay=()=>document.querySelectorAll('video').forEach(w=>{if(v!==w)w.pause()}))</script></html>"""
 if rows and all((dst/r['folder']/'Debate-4K.mp4').exists() for r in rows):
  page=page.replace("1080 × 1920","4K · 2160 × 3840")
 (dst/'Xem-clip.html').write_text(page,encoding='utf8')
 save(dst/'report.json',rows)
def fingerprint(g):
 return set(' '.join(re.findall(r'\w+',w.lower())) for s in g for a,b,w in s['words'] if s['start']<=a<s['end'] and len(w)>4)
def separate(g):
 for i,s in enumerate(g):
  for q in g[i+1:]:
   if min(q['end'],s['end'])>max(s['start'],q['start']):return False
 return True
def batch(src,dst,count=5,span=False,remember=True,preview=False,uhd=False,inset_side=0):
 src=src.resolve();dst=dst.resolve();dst.mkdir(parents=True,exist_ok=True)
 ident=key(src);histdir=ROOT/'History';histdir.mkdir(exist_ok=True)
 ledger=histdir/(ident+'.json');history=read(ledger) if ledger.exists() else []
 if not remember:history=[]
 def entries():return [part for row in history for part in row['parts']]
 cache=dst/'analysis';cache.mkdir(exist_ok=True)
 cached(cache/'rough.json',lambda:live.rough(src))
 plan(src,cache)
 pool=group([read(p) for p in cache.glob('plan*.json')],entries())
 rows=[];ranks=[];skipped=[]
 lock=FaceLock(src,[v for g in pool for v in g],inset_side) if pool and not preview else None
 for g in pool:
  if len(rows)>=count:break
  sig=fingerprint(g)
  if not separate(g) or any(min(s['end'],b)-max(s['start'],a)>0 for a,b in entries() for s in g):continue
  if any(len(sig&set(r['terms']))/max(1,len(sig|set(r['terms'])))>.7 for r in history):continue
  if lock:
   try:locked=lock.scan(g)
   except LostPair as err:
    skipped.append(dict(start=g[0]['start'],reason=str(err)))
    save(cache/'skipped.json',skipped)
    continue
  i=len(rows)+1;d=dst/f'Clip-{i:02}'
  times=[(s['start'],s['end']) for s in g];score=float(np.mean([s['score'] for s in g]))
  desc=' '.join(w for s in g for a,b,w in s['words'] if s['start']<=a<s['end'])
  row=dict(folder=d.name,parts=times,score=score,title=' '.join(desc.split()[:9])+'…',note='Hai lượt trao đổi' if len(g)>1 else 'Đoạn liên tục')
  row['inset_side']='left' if inset_side==0 else 'right'
  if lock:
   row['face_lock']=dict(anchor=lock.anchor,parts=[item[2] for item in locked])
   row['note']+=' · Khóa khuôn mặt từ '+stamp(lock.anchor)+' của nguồn'
  else:row['note']+=' · Chưa kiểm tra khóa mặt' 
  ranks.append(row)
  if not preview:
   prepare(src,d,g,span and not uhd,inset_side=inset_side,locked=locked);deliver(d)
   if uhd:
    sp.run([sys.executable,'-B',str(ROOT/'uhd.py'),'--folder',str(d)],check=True)
  rows.append(row);history.append(dict(parts=times,terms=sorted(sig)))
  if remember and not preview:save(ledger,history)
  if not preview:report(dst,rows)
 save(dst/'selection.json',ranks)
 if not rows and skipped:raise LostPair("Không giữ được đúng hai khuôn mặt suốt đoạn. Xem analysis/skipped.json để biết mốc mất dấu.")
 if not rows:raise ValueError('Không đủ đoạn mới dài 61 giây có hai người cùng khung. Thử nguồn khác hoặc bỏ chọn lịch sử.')
 return len(rows)
def obtain(value,dst):
 if Path(value).is_file():return Path(value)
 u=urlparse(value)
 if u.scheme!='https' or u.hostname not in ['youtube.com','youtu.be','www.youtube.com','m.youtube.com']:raise ValueError('Chọn tệp video hoặc link YouTube HTTPS.')
 sp.run([sys.executable,'-B','-m','yt_dlp','--ignore-config','--no-playlist','--js-runtimes','deno','-f','bv[height<=1080][vcodec^=avc]+ba/b[height<=1080]','--merge-output-format','mp4','-o',str(dst/'input.%(ext)s'),'--',value],cwd=ROOT,check=True)
 return next(p for p in dst.glob('input.*') if p.suffix in ('.mp4','.webm','.mkv'))
def main():
 import tkinter as tk
 from tkinter import ttk,filedialog,messagebox
 import threading,queue
 win=tk.Tk();win.title('Debate V3');win.configure(bg='#161720')
 pad=tk.Frame(win,bg='#161720',padx=28,pady=24);pad.pack(fill='both',expand=True)
 def label(text,sz=11,c='#e8e9ef'):
  tk.Label(pad,text=text,font=('Segoe UI',sz),fg=c,bg='#161720',anchor='w').pack(fill='x',pady=4)
 label('DEBATE   /   V3',20,'#ffda61');label('MP4 hoặc YouTube · Hai người cùng khung · Phụ đề động Peggy')
 source=tk.StringVar(value=sys.argv[1] if len(sys.argv)>1 else '')
 line=tk.Frame(pad,bg='#161720');line.pack(fill='x',pady=6)
 ttk.Entry(line,width=58,textvariable=source,font=('Segoe UI',10)).pack(side='left',fill='x',expand=True)
 ttk.Button(line,text='Chọn video',command=lambda:source.set(filedialog.askopenfilename() or source.get())).pack(side='left',padx=6)
 label('Khóa khuôn mặt trong vòng tròn',12,'#ffda61')
 side=tk.IntVar(value=0)
 for k,txt in enumerate(('Người bên trái lúc lấy mẫu','Người bên phải lúc lấy mẫu')):
  tk.Radiobutton(pad,text=txt,variable=side,value=k,bg='#161720',fg='#f6f6f6',selectcolor='#222535',activebackground='#161720',activeforeground='white',font=('Segoe UI',10)).pack(anchor='w')
 label('Tự bám cùng một người khi đổi góc máy hoặc đảo bên.',10,'#c7c9d3')
 label('Số clip tối đa  •  mỗi clip từ 61 giây')
 count=tk.IntVar(value=5);ttk.Spinbox(pad,from_=1,to=10,textvariable=count,width=6).pack(anchor='w',pady=6)
 def flag(t,v):
  b=tk.BooleanVar(value=v);tk.Checkbutton(pad,text=t,variable=b,bg='#161720',fg='#f6f6f6',selectcolor='#222535',activebackground='#161720',activeforeground='white',font=('Segoe UI',10)).pack(anchor='w');return b
 remember=flag('Tránh những đoạn đã xuất từ tệp này',True)
 ultra=flag('4K dọc 2160 × 3840 · SPAN trên GPU + bản Full HD',True)
 span=flag('Chỉ khi xuất Full HD · SPAN cho góc rộng trên CPU',False)
 preview=flag('Chỉ lập kế hoạch, chưa dựng',False)
 status=tk.StringVar(value='Không dùng ảnh tĩnh. Khi thiếu cảnh phù hợp, số clip sẽ ít hơn.')
 q=queue.Queue()
 def start():
  if not source.get().strip():return
  data=(source.get().strip().strip('"'),max(1,min(10,count.get())),span.get(),remember.get(),preview.get(),ultra.get(),side.get())
  button.config(state='disabled');status.set('Đang phân tích, khóa mặt và dựng. Xem tiến độ trong cửa sổ lệnh.')
  def work():
   try:
    inp,n,s,h,p,u,k=data;dst=ROOT/time.strftime('Batch-%Y%m%d-%H%M%S');dst.mkdir()
    made=batch(obtain(inp,dst),dst,n,s,h,p,u,k);q.put((dst,made,p))
   except Exception as err:
    import traceback;traceback.print_exc();q.put((None,str(err),False))
  threading.Thread(target=work).start();win.after(500,poll)
 def poll():
  if q.empty():win.after(500,poll);return
  dst,info,p=q.get();button.config(state='normal')
  if not dst:status.set('Chưa hoàn tất');messagebox.showerror('Debate V3',info)
  else:
   status.set(('Đã chọn ' if p else 'Đã dựng ')+str(info)+' clip.');os.startfile(str(dst if p else dst/'Xem-clip.html'))
 button=tk.Button(pad,text='Bắt đầu',font=('Segoe UI',12,'bold'),fg='#14151e',bg='#ffda61',relief='flat',pady=7,command=start);button.pack(fill='x',pady=16)
 tk.Label(pad,textvariable=status,bg='#161720',fg='#c7c9d3',font=('Segoe UI',10)).pack(anchor='w')
 win.mainloop()
if __name__=='__main__':main()
