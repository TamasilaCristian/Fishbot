"""Verzum live visual prototype. Screen-only capture; no injection or process access.
Test build: visible status/overlay, dry-run by default, SPACE automation opt-in.
"""
import time, threading, tkinter as tk
from tkinter import ttk, messagebox
import cv2
import numpy as np
import mss
import pyautogui

pyautogui.PAUSE = 0.02
pyautogui.FAILSAFE = True

class VerzumTest:
    def __init__(self, root):
        self.root=root
        root.title("Verzum FishBot - test vizual")
        root.geometry("480x300")
        root.resizable(False,False)
        self.running=False
        self.allow_keys=tk.BooleanVar(value=False)
        self.state="Aștept jocul"
        self.last_frame=None
        self.last_start=0
        self.last_finish=0
        self.arc_seen=0
        self.target=None
        self.prev_marker=None
        self.last_marker_time=0
        self.monitor=mss.mss()
        self.mon=self.monitor.monitors[1]
        ttk.Label(root,text="VERZUM FISHBOT — PROTOTIP LIVE",font=("Segoe UI",13,"bold")).pack(pady=(14,4))
        ttk.Label(root,text="Analiză vizuală a ecranului • fără injectare / modificarea clientului").pack()
        self.status=ttk.Label(root,text=self.state,font=("Segoe UI",12))
        self.status.pack(pady=18)
        self.detail=ttk.Label(root,text="Apasă «Pornește monitorizarea» când jocul este deschis.",wraplength=430)
        self.detail.pack(pady=4)
        ttk.Checkbutton(root,text="Activează apăsările SPACE automate (test)",variable=self.allow_keys).pack(pady=12)
        row=ttk.Frame(root); row.pack(pady=8)
        ttk.Button(row,text="Pornește monitorizarea",command=self.start).pack(side="left",padx=5)
        ttk.Button(row,text="STOP",command=self.stop).pack(side="left",padx=5)
        ttk.Label(root,text="ESC = oprire de urgență • Mută cursorul într-un colț pentru failsafe",foreground="#666").pack(pady=10)
        root.protocol("WM_DELETE_WINDOW",self.close)
        root.bind("<Escape>",lambda e:self.stop())

    def set_status(self,s,d=None):
        self.state=s
        self.root.after(0,lambda:self.status.config(text=s))
        if d:
            self.root.after(0,lambda:self.detail.config(text=d))

    def start(self):
        if self.running: return
        self.running=True
        threading.Thread(target=self.loop,daemon=True).start()
        self.set_status("Monitorizare activă","Caut fereastra minijocului în zona centrală a ecranului.")

    def stop(self):
        self.running=False
        self.set_status("OPRIT","Monitorizarea și apăsările automate sunt dezactivate.")

    def press_space(self,kind):
        now=time.time()
        if kind=="start":
            if now-self.last_start<8.0: return
            self.last_start=now
        else:
            if now-self.last_finish<2.0: return
            self.last_finish=now
        if not self.allow_keys.get():
            self.set_status("Detectat: "+kind,"Mod simulare — nu am apăsat SPACE. Activează opțiunea de test pentru input.")
            return
        pyautogui.press("space")
        self.set_status("SPACE trimis: "+kind,"Apăsare de tastă standard Windows; verific rezultatul vizual.")

    def detect(self,frame):
        h,w=frame.shape[:2]
        # Arcul din înregistrare este centrat aproximativ în zona x=50%, y=62%.
        x1,x2=int(w*.34),int(w*.66)
        y1,y2=int(h*.48),int(h*.76)
        roi=frame[y1:y2,x1:x2]
        hsv=cv2.cvtColor(roi,cv2.COLOR_BGR2HSV)
        # Segmentele țintă sunt galben-aurii. Limităm căutarea la banda superioară a arcului.
        yellow=cv2.inRange(hsv,np.array([15,75,90]),np.array([42,255,255]))
        yy,xx=np.where(yellow>0)
        target=None
        if len(xx)>18:
            # centrul segmentului galben este reperul țintei.
            target=(float(np.mean(xx)),float(np.mean(yy)))
        # Arc presence: dark curved stroke around expected arc area + yellow target.
        gray=cv2.cvtColor(roi,cv2.COLOR_BGR2GRAY)
        edges=cv2.Canny(gray,45,115)
        arc_score=int(np.count_nonzero(edges[int(roi.shape[0]*.15):int(roi.shape[0]*.78),:]))
        present=(target is not None and arc_score>150)
        # Motion candidate: frame-to-frame changes restricted to the upper arc band.
        marker=None
        if self.last_frame is not None:
            prev=self.last_frame[y1:y2,x1:x2]
            diff=cv2.absdiff(cv2.cvtColor(frame[y1:y2,x1:x2],cv2.COLOR_BGR2GRAY),
                             cv2.cvtColor(prev,cv2.COLOR_BGR2GRAY))
            band=np.zeros_like(diff)
            cv2.ellipse(band,(roi.shape[1]//2,int(roi.shape[0]*.72)),
                        (int(roi.shape[1]*.46),int(roi.shape[0]*.68)),0,195,345,255,9)
            # Ignore broad changes and retain compact moving highlights.
            motion=cv2.bitwise_and(cv2.threshold(diff,22,255,cv2.THRESH_BINARY)[1],band)
            motion=cv2.morphologyEx(motion,cv2.MORPH_OPEN,np.ones((3,3),np.uint8))
            n,labels,stats,cents=cv2.connectedComponentsWithStats(motion)
            candidates=[]
            for i in range(1,n):
                area=stats[i,cv2.CC_STAT_AREA]
                cx,cy=cents[i]
                if 3<=area<=100:
                    candidates.append((area,float(cx),float(cy)))
            if candidates:
                # The smallest compact bright moving component is a provisional marker.
                _,mx,my=min(candidates,key=lambda z:abs(z[2]-roi.shape[0]*.25)+abs(z[0]-18))
                marker=(mx,my)
        self.last_frame=frame.copy()
        return present,target,marker,(x1,y1,x2,y2),arc_score

    def loop(self):
        while self.running:
            try:
                shot=np.array(self.monitor.grab(self.mon))
                frame=cv2.cvtColor(shot,cv2.COLOR_BGRA2BGR)
                present,target,marker,box,score=self.detect(frame)
                now=time.time()
                if present:
                    self.arc_seen+=1
                    self.target=target
                    if self.arc_seen>=4 and now-self.last_start>2 and now-self.last_finish>2:
                        # Initial prompt is the game's pre-start state; send SPACE once.
                        if marker is None and now-self.last_start>3:
                            self.press_space("start")
                    if marker is not None:
                        self.prev_marker=marker
                        self.last_marker_time=now
                        # A provisional hit only fires when moving highlight enters the yellow target.
                        if target is not None and np.hypot(marker[0]-target[0],marker[1]-target[1])<17:
                            self.press_space("finalizare")
                            self.arc_seen=0
                            time.sleep(.7)
                    self.root.after(0,lambda:self.detail.config(
                        text=f"Arc detectat • scor vizual {score} • țintă galbenă: {'da' if target else 'nu'} • indicator în mișcare: {'da' if marker else 'în căutare'}"))
                else:
                    self.arc_seen=0
                    self.root.after(0,lambda:self.detail.config(text="Nu detectez arcul minijocului. Aștept apariția lui."))
                time.sleep(.045)
            except Exception as e:
                self.set_status("Eroare captură / analiză",str(e))
                self.running=False
        self.last_frame=None

    def close(self):
        self.stop()
        try: self.monitor.close()
        except: pass
        self.root.destroy()

if __name__=="__main__":
    root=tk.Tk()
    app=VerzumTest(root)
    root.mainloop()
