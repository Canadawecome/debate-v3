"""Anchor two identities once per batch. Reject footage without a verified pair."""
from pathlib import Path
import cv2 as cv
import numpy as np
from scipy.ndimage import gaussian_filter1d

ROOT = Path(__file__).resolve().parent

class LostPair(ValueError):
    pass

def patch(im, box):
    x,y,h = box
    roi = cv.getRectSubPix(im,(max(4,int(.71*h)),max(4,int(.88*h))),(float(x),float(y)))
    return cv.resize(roi,(24,28),interpolation=cv.INTER_AREA)

def boxes(rows):
    return np.array([(x+w/2,y+h/2,h) for x,y,w,h in rows[:,:4]],float)

class FaceModels:
    def __init__(self):
        self.net = cv.FaceRecognizerSF.create(str(ROOT/'sface.onnx'),'')
        self.det = cv.FaceDetectorYN.create(str(ROOT.parent/'yunet.onnx'),'',(640,360),.5,.3,100)

    def detect(self,small,large=False):
        self.det.setInputSize((small.shape[1],small.shape[0]))
        rows = self.det.detect(small)[1]
        if rows is None:
            return np.empty((0,15),np.float32)
        if large:
            rows[:,:14] *= .5
        rows = rows[(rows[:,3]>=22) & (rows[:,14]>.58)]
        rows = rows[np.argsort(-rows[:,3])[:5]]
        return rows[np.argsort(rows[:,0]+rows[:,2]*.5)]

    def features(self,img,rows):
        feats=[]
        for face in rows.copy():
            face[:14:2]*=img.shape[1]/640
            face[1:14:2]*=img.shape[0]/360
            aligned=self.net.alignCrop(img,face)
            a=self.net.feature(aligned).flatten()
            feats.append(a/max(np.linalg.norm(a),1e-8))
        return np.array(feats)


class FaceLock(FaceModels):
    def __init__(self,src,plans,side=0):
        if side not in (0,1):
            raise ValueError('Chọn vị trí ban đầu của người trong vòng tròn.')
        self.side = side
        self.src = str(src)
        super().__init__()
        cap = cv.VideoCapture(self.src)
        self.fps = cap.get(5)
        try:
            self.seed(cap,sorted(plans,key=lambda p:p['start']))
        finally:
            cap.release()

    def seed(self,cap,plans):
        for p in plans:
            refs=[]
            a=max(p['start'],p.get('a',p['start']))
            for dt in (.1,.5,1,1.6,2.3,3.2):
                if a+dt>=p['end']:break
                cap.set(1,round((a+dt)*self.fps))
                ok,img=cap.read()
                if not ok:continue
                rows=self.detect(cv.resize(img,(640,360)))
                if len(rows)!=2 or min(rows[:,3])<38 or min(rows[:,14])<.75:continue
                if not boxes(rows)[0,0]<320<boxes(rows)[1,0]:continue
                f=self.features(img,rows)
                if f[0]@f[1]>.36:continue
                if not refs:
                    self.anchor=a+dt
                else:
                    s=f@refs[0].T
                    if s.trace()<np.fliplr(s).trace():f=f[::-1];s=s[::-1]
                    if min(s.diagonal())<.38:continue
                refs.append(f)
                if len(refs)==3:break
            if len(refs)>=2:
                self.refs=np.stack(refs)
                return
        raise LostPair('Không tìm được cặp khuôn mặt đủ rõ để khóa.')

    def match(self,img,rows):
        if len(rows)<2:return None
        score=(self.features(img,rows)@self.refs.transpose(0,2,1)).max(axis=0)
        ids=score.argmax(axis=0)
        if ids[0]==ids[1]:return None
        for k,i in enumerate(ids):
            if score[i,k]<.36 or score[i,k]-score[i,1-k]<.105:return None
            if score[i,k]-np.delete(score[:,k],i).max()<.08:return None
        return boxes(rows[ids])

    def track(self,cap,first,n):
        cap.set(1,first)
        prev=None
        coords=[]
        cuts=[0]
        last=-100
        checks=0
        for i in range(n):
            ok,img=cap.read()
            if not ok:raise LostPair('Không đọc được hình nguồn.')
            small=cv.resize(img,(640,360),interpolation=cv.INTER_AREA)
            gray=cv.cvtColor(small,cv.COLOR_BGR2GRAY)
            # Compare both faces at their previous locations on EVERY frame.
            diff=999 if prev is None else max(cv.absdiff(patch(gray,b),q).mean() for b,q in zip(prev,patches))
            cut=diff>23
            if cut or diff>13 or i-last>=max(2,round(.32*self.fps)) or i==n-1:
                rows=self.detect(small)
                pair=self.match(img,rows)
                checks+=1
                if pair is None and (diff>12 or i-last>self.fps*.55):
                    rows=self.detect(cv.resize(img,(1280,720)),True)
                    pair=self.match(img,rows)
                if pair is None:
                    if diff>12 or i-last>self.fps*.55:
                        raise LostPair(f'Mất dấu khuôn mặt ở giây {(first+i)/self.fps:.2f}')
                else:
                    if prev is not None and (cut or np.any(np.abs(pair-prev)>.48*prev[:,2:])):
                        cuts.append(i)
                    prev=pair
                    last=i
                    patches=[patch(gray,b) for b in pair]
            coords.append(prev)
        arr=np.array(coords)
        order=[1-self.side,self.side]
        sides=(arr[:,order[0],0]>arr[:,order[1],0]).astype(int)
        for a,b in zip(cuts,cuts[1:]+[n]):
            arr[a:b]=gaussian_filter1d(arr[a:b],max(1,self.fps*.13),axis=0,mode='nearest')
        info=dict(start_frame=first,frames=n,checks=checks,swaps=int(np.count_nonzero(np.diff(sides))))
        return arr[:,order],sides,info

    def scan(self,parts):
        cap=cv.VideoCapture(self.src)
        try:
            result=[]
            for p in parts:
                first=round(p['start']*self.fps)
                result.append(self.track(cap,first,round(p['end']*self.fps)-first))
            return result
        finally:
            cap.release()
