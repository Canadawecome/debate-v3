"""Local two-person camera selection. Keep the split unless voice and motion agree."""
import cv2
import numpy as np

def patch(gray,face):
    # YuNet five landmarks. Normalize to eye spacing and roll, measure mouth
    # changes relative to nearby rigid facial features to suppress head motion.
    x,y,w,h=face[:4]
    if min(w,h)<39:return None
    left,right,nose,m1,m2=face[4:14].reshape(5,2)
    mouth=(m1+m2)/2
    size=float(np.linalg.norm(right-left))
    if size<13 or np.linalg.norm(m1-m2)<.36*size:return None
    dx,dy=(right-left)/size
    transform=np.float32([[dx,-dy],[dy,dx]])*(size/22)
    mat=np.column_stack((transform,mouth-transform@np.float32([16,22])))
    sample=cv2.warpAffine(gray,mat,(32,30),flags=cv2.WARP_INVERSE_MAP|cv2.INTER_LINEAR,
                          borderMode=cv2.BORDER_REPLICATE)
    return cv2.GaussianBlur(sample,(3,3),.7).astype(np.float32)

def movement(prev,now):
    if prev is None or now is None:return None
    change=np.abs(now-prev)
    return max(0.,float(change[17:28,5:27].mean()-.85*change[2:14,5:27].mean()))

def decide(samples):
    if len(samples)<10:return None
    values=np.array(samples,float)
    live=values[:,0]>0
    if live.sum()<8:return None
    motion=np.minimum(values[:,1:],35)
    # Strong independent evidence over several voiced frames, not a single smile.
    voiced=motion[live]
    means=np.mean(voiced,axis=0)
    who=int(np.argmax(means))
    other=1-who
    if means[who]<3.1 or means[who]<1.75*means[other]+.6:return None
    if np.mean(voiced[:,who]>voiced[:,other]+1)<.60:return None
    if (~live).sum()>=4 and np.mean(motion[~live,who])>means[who]*.85:return None
    return who

class Track:
    def __init__(self,audio,start):
        self.audio=audio
        self.start=start
        self.by_scene={}
        self.last=None
    def see(self,scene,i,frame,faces):
        if len(faces)!=2:
            self.last=None
            return
        gray=cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY)
        parts=[patch(gray,f) for f in faces]
        if self.last and self.last[0]==scene and i-self.last[1]<=4:
            m=[movement(a,b) for a,b in zip(self.last[2],parts)]
            if None not in m:
                t=self.start+i/30
                db=self.audio.strength(t-.09,t+.05)
                self.by_scene.setdefault(scene,[]).append((i,db>self.audio.floor+4,*m))
        self.last=(scene,i,parts)
    def apply(self,result,frames):
        changes={}
        keys=sorted(result)
        for k,end in zip(keys,keys[1:]+[frames]):
            pair=result[k]
            if len(pair)!=2 or end-k<54:continue
            samples=self.by_scene.get(k,[])
            marks=[]
            for a in range(k,end,30):
                scores=[row[1:] for row in samples if a-6<=row[0]<a+36]
                choice=decide(scores)
                if choice is not None and not 45<=pair[choice][2]<=135:choice=None
                marks.append((a,choice))
            # Two successive decisions before a punch-in. Never tighten on a
            # very short reaction, rapid back-and-forth or uncertain speaker.
            current=None
            for idx,(a,c) in enumerate(marks):
                sustained=idx+1<len(marks) and marks[idx+1][1]==c
                if c!=current and sustained and end-a>=50:
                    changes[a]=[pair[c]] if c is not None else pair
                    current=c
                elif current is not None and c!=current and end-a>=24:
                    changes[a]=pair
                    current=None
        result.update(changes)
        return sorted(i for i,v in changes.items() if len(v)==1)
