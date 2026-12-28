"""Verzum Live Vision v0.3 — screen-only, experimental Windows prototype.
No injection, drivers, game-file changes or game-memory access.
"""
import csv
import json
import os
import queue
import sys
import threading
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PIL import Image

VERSION = "0.3.0"
REF = (1488, 796)
ROI = (535, 404, 950, 558)
ANGLES = np.linspace(-63, 63, 253)
RADIUS = np.arange(187, 211)
THETA = np.deg2rad(ANGLES)
X = 742 + np.sin(THETA)[None, :] * RADIUS[:, None]
Y = 632 - np.cos(THETA)[None, :] * RADIUS[:, None]
FPS = 30
MAX_IMAGES = 450


def utc():
    return datetime.now(timezone.utc).isoformat()


def runs(mask, gap=3):
    points = np.flatnonzero(mask)
    if not len(points):
        return None
    groups = np.split(points, np.where(np.diff(points) > gap + 1)[0] + 1)
    g = max(groups, key=len)
    if len(g) < 4:
        return None
    return (int(g[0]), int(g[-1]))


class Vision:
    """Track only a narrow arc corridor, derived from the supplied video."""
    def __init__(self, width, height):
        self.w, self.h = width, height
        self.roi = tuple(round(v * (width / REF[0] if i % 2 == 0 else height / REF[1]))
                         for i, v in enumerate(ROI))
        x0, y0, x1, y1 = self.roi
        self.xx = np.clip(np.rint(X * width / REF[0]).astype(int) - x0, 0, x1-x0-1)
        self.yy = np.clip(np.rint(Y * height / REF[1]).astype(int) - y0, 0, y1-y0-1)
        self.reset()

    def reset(self):
        self.last = self.marker = self.t = None
        self.velocity = 0.
        self.track_count = 0
        self.last_small = None

    def patch(self, img, box):
        x0, y0, x1, y1 = self.roi
        l, t, r, b = box
        return img[max(0, round(t*self.h/REF[1])-y0):min(y1-y0, round(b*self.h/REF[1])-y0),
                   max(0, round(l*self.w/REF[0])-x0):min(x1-x0, round(r*self.w/REF[0])-x0)]

    def analyze(self, img, now):
        strip = img[self.yy, self.xx].astype(np.int16)
        r, g, b = np.median(strip[8:15], axis=0).T
        dark = (r > 20)&(r < 105)&(g >= r-5)&(g < 120)&(b >= g+3)&(b < 140)&(b-r < 60)
        yellow = (r > 120)&(g > 95)&(r-b > 35)&(g-b > 30)&(abs(r-g) < 75)
        red = (r > 95)&(r-g > 50)&(r-b > 30)
        bright = yellow&(r > 208)&(g > 193)&(b < 140)
        arc_score = float(np.mean(dark|yellow|red))
        wide, small = runs(yellow|red), runs(bright)
        if wide and not (10 <= wide[1]-wide[0] <= 105):
            wide = None
        if small and (not wide or small[1]-small[0] > 28 or not
                      (wide[0]-3 <= small[0] <= small[1] <= wide[1]+3)):
            small = None
        arc = arc_score >= .78 and wide is not None
        p = self.patch(img, (760,515,827,538)).astype(np.int16)
        if p.size:
            pr, pg, pb = p.transpose(2,0,1)
            prompt_score = float(((pb-pr>18)&(pb-pg>7)&(pg>30)&(pg<140)&(pr<110)).mean())
        else:
            prompt_score = 0.
        prompt = bool(arc and prompt_score > .32)
        result = ""
        if arc and not prompt:
            p = self.patch(img, (620,484,865,533)).astype(np.int16)
            if p.size:
                pr, pg, pb = p.transpose(2,0,1)
                m = (pr>175)&(pg>120)&(pb<190)&(pr-pb>45)&(pg-pb>20)
                # Ignore isolated particles; estimate text width from occupied columns.
                active = np.flatnonzero(m.sum(axis=0) >= max(2, round(3*self.h/REF[1])))
                active = active[(active >= int(p.shape[1]*.08))&(active <= int(p.shape[1]*.92))]
                if len(active) >= 25*self.w/REF[0] and m.sum() >= 230*self.w*self.h/(REF[0]*REF[1]):
                    span = (active[-1]-active[0])*REF[0]/self.w
                    result = "Fail" if span < 95 else ("Perfect" if span < 155 else "Success")
        marker, confidence, velocity = None, 0., 0.
        if prompt:
            inner = strip[6:18].astype(np.float32)
            left, right = np.roll(inner,8,axis=1), np.roll(inner,-8,axis=1)
            contrast = np.mean(abs(inner-(left+right)*.5), axis=(0,2))
            transition = np.mean(abs(left-right), axis=(0,2))
            score = contrast-.55*transition
            if self.last is not None:
                motion = np.mean(abs(inner-self.last), axis=(0,2))
                score += .50*motion
                # A moving narrow feature must follow a plausible trajectory.
                if self.marker is not None and self.t is not None and now-self.t <= .25:
                    dt = max(.001,now-self.t)
                    pred = self.marker + self.velocity*dt
                    if pred < 0: pred=-pred
                    if pred > 252: pred=504-pred
                    dist = abs(np.arange(253)-pred)
                    score -= .9*dist
                    score[dist > max(17, 290*dt)] = -1000
                else:
                    # In this recording the first moving indicator appears at left;
                    # favor actual movement, not an already-present target boundary.
                    score += .55*motion
                score[:2] = score[-2:] = -1000
                i = int(np.argmax(score)); strength=float(score[i])
                if strength > 20 and motion[i] > 5:
                    marker = float(i)
                    if self.marker is not None and self.t is not None:
                        dt = max(.001,now-self.t)
                        dx = marker-self.marker
                        if dt <= .25 and abs(dx) <= 320*dt+7:
                            inst=dx/dt
                            self.velocity = (.65*self.velocity+.35*inst if self.track_count>1 else inst)
                            self.track_count += 1
                        else:
                            self.track_count=1; self.velocity=0.
                    else:
                        self.track_count=1; self.velocity=0.
                    self.marker, self.t = marker, now
                    velocity=self.velocity
                    confidence=min(.95,.40+.09*self.track_count+min(strength/250,.25))
                elif self.t is not None and now-self.t > .18:
                    self.marker=self.t=None; self.velocity=0.; self.track_count=0
            self.last=inner
            if small: self.last_small=small
            elif self.last_small and wide and wide[0]-3<=self.last_small[0]<=self.last_small[1]<=wide[1]+3:
                small=self.last_small
        else:
            self.reset()
        return dict(arc=arc, arc_score=round(arc_score,3), prompt=prompt,
                    prompt_score=round(prompt_score,3), wide=wide, small=small,
                    marker=marker, velocity=round(velocity,2), confidence=round(confidence,3),
                    result_candidate=result, tracked=self.track_count)


def finish_candidate(d, latency=.025):
    """Return a predicted in-zone crossing, never a guess without a tracked marker."""
    if not d["prompt"] or d["marker"] is None or d["tracked"] < 3 or d["confidence"] < .68:
        return False
    if not 30 <= abs(d["velocity"]) <= 310:
        return False
    target = d["small"] or d["wide"]
    if not target:
        return False
    predicted = d["marker"]+d["velocity"]*latency
    if target[1]-target[0] < 4:
        return False
    # Prefer the narrow segment; use the larger one only when the narrow one is not detected.
    margin = min(2, (target[1]-target[0])/4)
    return target[0]+margin <= predicted <= target[1]-margin


class RoundController:
    """One initial SPACE, one finish SPACE at most; no repeated pressing on a timeout."""
    def __init__(self, auto, repeat=False):
        self.auto=auto; self.repeat=repeat
        self.state="ready"; self.since=0.; self.round=0; self.seen=0; self.absent=0
        self.result=""; self.result_votes={}; self.sent=False

    def step(self, d, t):
        action=""
        self.seen = self.seen+1 if d["prompt"] else 0
        self.absent = self.absent+1 if not d["arc"] else 0
        if self.state=="ready":
            if self.seen>=2:
                self.round+=1;self.state="track";self.since=t
                action="round_already_visible"
            elif self.auto and self.absent>=4:
                self.round+=1; self.state="wait_arc"; self.since=t
                action="space_start"
            elif not self.auto:
                self.state="wait_arc"; self.since=t
        elif self.state=="wait_arc":
            if self.seen>=2:
                if not self.auto:self.round+=1
                self.state="track";self.since=t;action="arc_active"
            elif self.auto and t-self.since>35:
                self.state="done";action="start_timeout"
        elif self.state=="track":
            if d["arc"] and not d["prompt"]:
                self.state="wait_result";self.since=t;action="round_ended_without_trigger"
            elif self.absent>=4:
                self.state="wait_result";self.since=t;action="arc_disappeared"
            elif finish_candidate(d) and not self.sent:
                self.sent=True; self.state="wait_result";self.since=t
                action="space_finish" if self.auto else "dry_run_finish_candidate"
            elif t-self.since>15:
                self.state="done";action="tracking_timeout"
        if self.state=="wait_result":
            candidate=d["result_candidate"]
            if candidate:
                self.result_votes[candidate]=self.result_votes.get(candidate,0)+1
                self.result=max(self.result_votes,key=self.result_votes.get)
            if self.absent>=8 or t-self.since>8:
                self.state="cooldown" if self.repeat else "done";self.since=t
                return action or "round_finished"
        elif self.state=="cooldown" and t-self.since>=2.5 and self.absent>=8:
            self.state="ready";self.sent=False;self.result="";self.result_votes={}
            self.seen=0
        return action


FIELDS=["utc","elapsed_s","frame","round","state","arc","arc_score","prompt",
        "prompt_score","wide_left","wide_right","small_left","small_right","marker",
        "velocity_bins_s","confidence","tracked","result_candidate","action"]


class Journal:
    def __init__(self, base, settings):
        self.path=Path(base)/("session_"+datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
        self.path.mkdir(parents=True)
        self.start=time.monotonic();self.settings=settings;self.frames=0;self.images=0
        self.files=[];self.events=self.csv("events.csv",["utc","elapsed_s","event","round","details"])
        self.detections=self.csv("detections.csv",FIELDS)
        self.rounds=self.csv("sessions.csv",["round","result_estimate","end_elapsed_s","reason"])
        (self.path/"session_info.json").write_text(json.dumps(
            dict(version=VERSION,started_utc=utc(),**settings),ensure_ascii=False,indent=2),encoding="utf-8")
        (self.path/"README.txt").write_text(
            "Verzum diagnostic report. Position values are arc-sample indices 0..252, not screen pixels.\n"
            "Results and confidence are unvalidated estimates. SPACE_sent means the keyboard API returned, not that the game accepted it.\n"
            "Images are only the configured game crop; no full desktop or audio.\n"
            "Review the ZIP before uploading it in ChatGPT.\n",encoding="utf-8")
    def csv(self,name,fields):
        f=(self.path/name).open("w",encoding="utf-8-sig",newline="",buffering=1)
        self.files.append(f)
        w=csv.writer(f);w.writerow(fields);return w
    def elapsed(self):
        return round(time.monotonic()-self.start,4)
    def event(self,name,r=0,detail=""):
        self.events.writerow([utc(),self.elapsed(),name,r,detail])
    def detection(self,d,c,action):
        self.frames+=1
        self.detections.writerow([utc(),self.elapsed(),self.frames,c.round,c.state,
            d["arc"],d["arc_score"],d["prompt"],d["prompt_score"],
            *(d["wide"] or ("","")),*(d["small"] or ("","")),
            d["marker"],d["velocity"],d["confidence"],d["tracked"],d["result_candidate"],action])
    def image(self,img,label):
        if not self.settings["save_images"] or self.images>=MAX_IMAGES:return
        folder=self.path/"diagnostics";folder.mkdir(exist_ok=True)
        self.images+=1
        Image.fromarray(img).save(folder/f"{self.frames:06d}_{self.images:03d}_{label}.jpg",quality=82)
    def finish(self,error=""):
        for f in self.files:f.close()
        (self.path/"summary.json").write_text(json.dumps(dict(
            ended_utc=utc(),duration_s=self.elapsed(),frames=self.frames,images=self.images,error=error),
            ensure_ascii=False,indent=2),encoding="utf-8")
        return archive(self.path)


def archive(folder):
    folder=Path(folder)
    path=folder.parent/(folder.name+"_ChatGPT_Report.zip")
    tmp=path.with_suffix(".tmp")
    with zipfile.ZipFile(tmp,"w",zipfile.ZIP_DEFLATED) as z:
        for f in sorted(folder.rglob("*")):
            if f.is_file(): z.write(f,f.relative_to(folder).as_posix())
    tmp.replace(path)
    return path


def self_test():
    from tempfile import TemporaryDirectory
    empty=dict(arc=False,prompt=False,marker=None,wide=None,small=None,tracked=0,
               confidence=0,velocity=0,result_candidate="",arc_score=0,prompt_score=0)
    active=dict(empty,arc=True,prompt=True,marker=100,wide=(80,120),small=(95,112),
                tracked=5,confidence=.85,velocity=150,arc_score=.95,prompt_score=.6)
    c=RoundController(True)
    assert [c.step(empty,i*.04) for i in range(4)][-1]=="space_start"
    assert c.step(active,.2)==""
    assert c.step(active,.24)=="arc_active"
    assert c.step(active,.28)=="space_finish"
    assert c.step(active,.32)==""
    c=RoundController(False)
    assert "space" not in c.step(empty,0)
    assert c.step(active,.1)==""
    assert c.step(active,.2)=="arc_active"
    assert c.step(active,.24)=="dry_run_finish_candidate"
    assert not finish_candidate(dict(active,confidence=.2))
    assert not finish_candidate(dict(active,marker=20))
    with TemporaryDirectory() as t:
        j=Journal(t,{"save_images":True});j.event("test");j.detection(active,c,"test")
        j.image(np.zeros((12,12,3),dtype=np.uint8),"test")
        path=j.finish()
        with zipfile.ZipFile(path) as z:
            assert z.testzip() is None
            assert {"events.csv","detections.csv","sessions.csv","session_info.json","summary.json"} <= set(z.namelist())
            assert any(n.endswith(".jpg") for n in z.namelist())
    print("PASS: round control, dry-run, confidence gate, diagnostic export")


def windows_api():
    import ctypes as C
    from ctypes import wintypes as W
    u=C.windll.user32
    u.SetProcessDPIAware()
    u.GetForegroundWindow.restype=W.HWND
    u.GetClientRect.argtypes=[W.HWND,C.POINTER(W.RECT)]
    u.ClientToScreen.argtypes=[W.HWND,C.POINTER(W.POINT)]
    u.GetWindowTextLengthW.argtypes=[W.HWND]
    u.GetWindowTextW.argtypes=[W.HWND,W.LPWSTR,C.c_int]
    u.IsWindowVisible.argtypes=[W.HWND]
    u.IsIconic.argtypes=[W.HWND]
    u.GetAsyncKeyState.argtypes=[C.c_int]
    u.GetAsyncKeyState.restype=C.c_short
    def windows():
        out=[]
        @C.WINFUNCTYPE(W.BOOL,W.HWND,W.LPARAM)
        def each(hwnd,_):
            if u.IsWindowVisible(hwnd):
                n=u.GetWindowTextLengthW(hwnd)
                if n:
                    b=C.create_unicode_buffer(n+1);u.GetWindowTextW(hwnd,b,n+1)
                    if b.value and "Verzum Live Vision" not in b.value:
                        out.append((hwnd,b.value))
            return True
        u.EnumWindows(each,0)
        return out
    def rect(hwnd):
        r=W.RECT();p=W.POINT(0,0)
        if u.IsIconic(hwnd) or not u.GetClientRect(hwnd,C.byref(r)) or not u.ClientToScreen(hwnd,C.byref(p)):
            raise RuntimeError("Fereastra jocului nu mai este disponibilă.")
        return p.x,p.y,r.right,r.bottom
    return u,windows,rect


def run_gui(smoke=False):
    import tkinter as tk
    from tkinter import ttk,messagebox
    import mss
    import pyautogui
    u,windows,rect=windows_api()
    pyautogui.PAUSE=0
    pyautogui.FAILSAFE=True
    root=tk.Tk();root.title("Verzum Live Vision "+VERSION)
    root.geometry("580x410");root.minsize(550,390)
    opts=[];status=tk.StringVar(value="Selectează fereastra jocului.")
    mode=tk.StringVar(value="auto");repeat=tk.BooleanVar(value=False);images=tk.BooleanVar(value=True)
    choice=tk.StringVar();stop=threading.Event();msgs=queue.Queue();worker=None;last_report=None;closing=False
    ttk.Label(root,text="Verzum Live Vision",font=("Segoe UI",18,"bold")).pack(pady=(13,2))
    ttk.Label(root,text="Prototip "+VERSION+" · analiză vizuală și raport local").pack()
    choose=ttk.Frame(root);choose.pack(fill="x",padx=20,pady=9)
    combo=ttk.Combobox(choose,textvariable=choice,state="readonly");combo.pack(side="left",fill="x",expand=True)
    def refresh():
        nonlocal opts
        opts=windows()
        combo["values"]=[f"{title} [{hwnd}]" for hwnd,title in opts]
        matches=[i for i,(_,t) in enumerate(opts) if "verzum" in t.lower() or "metin" in t.lower()]
        if opts:combo.current(matches[0] if matches else 0)
    refresh_btn=ttk.Button(choose,text="Actualizează",command=refresh);refresh_btn.pack(side="left",padx=5)
    controls=ttk.LabelFrame(root,text="Mod de test");controls.pack(fill="x",padx=20,pady=5)
    auto_btn=ttk.Radiobutton(controls,text="Automat — trimite SPACE",variable=mode,value="auto");auto_btn.pack(anchor="w",padx=9)
    dry_btn=ttk.Radiobutton(controls,text="Simulare — fără apăsări",variable=mode,value="dry");dry_btn.pack(anchor="w",padx=9)
    repeat_btn=ttk.Checkbutton(controls,text="Repetă după o rundă (dacă jocul permite)",variable=repeat);repeat_btn.pack(anchor="w",padx=9)
    img_btn=ttk.Checkbutton(controls,text="Include imagini din zona minijocului în raport",variable=images);img_btn.pack(anchor="w",padx=9)
    for w in (auto_btn,dry_btn,repeat_btn,img_btn):w.configure(takefocus=True)
    ttk.Label(root,textvariable=status,wraplength=535,justify="center",font=("Segoe UI",10)).pack(pady=12)
    buttons=ttk.Frame(root);buttons.pack()
    start_btn=ttk.Button(buttons,text="START",command=lambda: start());start_btn.pack(side="left",padx=4)
    stop_btn=ttk.Button(buttons,text="STOP (F8)",command=lambda: stop.set(),state="disabled");stop_btn.pack(side="left",padx=4)
    export_btn=ttk.Button(buttons,text="Deschide folderul raportului",command=lambda: open_report(),state="disabled");export_btn.pack(side="left",padx=4)
    ttk.Label(root,text="Pregătește undița și momeala. După START, adu jocul în prim-plan.\nF8 oprește testul de oriunde. Datele nu se trimit automat.",justify="center",foreground="#555").pack(pady=10)
    refresh()
    def set_running(r):
        for w in (refresh_btn,auto_btn,dry_btn,repeat_btn,img_btn,start_btn):
            w.configure(state="disabled" if r else "normal")
        combo.configure(state="disabled" if r else "readonly")
        stop_btn.configure(state="normal" if r else "disabled")
        export_btn.configure(state="normal" if not r and last_report else "disabled")

    def start():
        nonlocal worker
        if worker and worker.is_alive():return
        idx=combo.current()
        if idx<0:
            messagebox.showwarning("Fereastră","Alege fereastra Verzum și actualizează lista.");return
        hwnd,title=opts[idx]
        automatic=mode.get()=="auto"
        if automatic and not messagebox.askokcancel("Confirmă SPACE automat",
            "Aplicatia va trimite SPACE numai ferestrei selectate când este în prim-plan. "
            "Pregătește jocul și comută pe el după OK. Poți opri cu F8. "
            "Verifică regulile serverului înainte de folosire."):
            return
        stop.clear();set_running(True);status.set("Comută acum pe joc. Aștept fereastra în prim-plan…")
        worker=threading.Thread(target=work,args=(hwnd,title,automatic,repeat.get(),images.get()),daemon=False)
        worker.start()

    def work(hwnd,title,auto,rep,save_images):
        j=None; report=None; err="";c=RoundController(auto,rep)
        try:
            base=Path.home()/"Documents"/"FishBot_Data"
            j=Journal(base,dict(auto=auto,repeat=rep,save_images=save_images))
            j.event("session_start")
            vision=None;size=None;last_img=-1.;last_status=-1.;focus_since=None;lost_since=time.monotonic()
            written=set()
            with mss.mss() as sct:
                while not stop.is_set():
                    now=time.monotonic()
                    if u.GetAsyncKeyState(0x77)&0x8000: # F8, no keyboard hook
                        j.event("emergency_stop",c.round);break
                    foreground=u.GetForegroundWindow()==hwnd
                    if not foreground:
                        if focus_since is not None:
                            j.event("focus_lost",c.round);focus_since=None
                            if vision:vision.reset()
                            if c.state not in ("ready","cooldown"):
                                j.event("stopped_focus_loss",c.round);break
                        if now-lost_since>30:
                            j.event("focus_timeout",c.round);break
                        if now-last_status>.5:
                            msgs.put(("status","Aștept jocul în prim-plan…"));last_status=now
                        stop.wait(.05);continue
                    if focus_since is None:
                        focus_since=now;j.event("focus_acquired",c.round)
                    lost_since=now
                    if now-focus_since<.75:
                        stop.wait(.03);continue
                    ox,oy,w,h=rect(hwnd)
                    if w<800 or h<450:
                        raise RuntimeError("Fereastra este prea mică. Folosește rezoluția apropiată de 1482×792.")
                    if size!=(w,h):
                        if size is not None:raise RuntimeError("Rezoluția s-a schimbat; repornește testul.")
                        size=(w,h);vision=Vision(w,h);j.event("capture_region",c.round,str(vision.roi)+" client="+str(size))
                    x0,y0,x1,y1=vision.roi
                    region={"left":ox+x0,"top":oy+y0,"width":x1-x0,"height":y1-y0}
                    shot=sct.grab(region)
                    img=np.frombuffer(shot.rgb,dtype=np.uint8).reshape(region["height"],region["width"],3)
                    d=vision.analyze(img,now)
                    act=c.step(d,now)
                    if act.startswith("space_"):
                        if stop.is_set() or u.GetForegroundWindow()!=hwnd or u.GetAsyncKeyState(0x77)&0x8000:
                            j.event("input_blocked",c.round,act);break
                        j.event(act+"_requested",c.round)
                        pyautogui.press("space")
                        j.event(act+"_sent",c.round)
                        act+="_sent"
                    elif act:
                        j.event(act,c.round)
                    j.detection(d,c,act)
                    if act or (d["arc"] and now-last_img>=.10):
                        j.image(img,act or "arc");last_img=now
                    if act=="round_finished" and c.round not in written:
                        j.rounds.writerow([c.round,c.result or "Unknown",j.elapsed(),act]);written.add(c.round)
                    if now-last_status>.2:
                        label=f"Runda {c.round} | {c.state} | arc {d['arc_score']:.2f} | indicator {d['marker']} | țintă {d['small'] or d['wide']} | {d['confidence']:.2f}"
                        msgs.put(("status",label));last_status=now
                    if c.state=="done":
                        break
                    stop.wait(max(0,1/FPS-(time.monotonic()-now)))
            if c.round and c.round not in written:
                j.rounds.writerow([c.round,c.result or "Unknown",j.elapsed(),"stopped"])
            j.event("session_end",c.round)
        except Exception as exc:
            err=str(exc)
            if j:j.event("error",c.round,err)
        finally:
            if j:
                try:report=j.finish(err)
                except Exception as exc:err=(err+"; "+str(exc)).strip("; ")
            msgs.put(("done",(report,err)))

    def open_report():
        if last_report and last_report.exists():
            os.startfile(str(last_report.parent))
    def poll():
        nonlocal last_report,worker
        try:
            while True:
                k,v=msgs.get_nowait()
                if k=="status":status.set(v)
                else:
                    last_report,err=v;worker=None;set_running(False)
                    status.set(("Eroare: "+err+"\n" if err else "Sesiune terminată.\n")+
                               (f"Raport ZIP: {last_report.name}" if last_report else "Raport indisponibil."))
                    if closing:root.destroy();return
        except queue.Empty:pass
        root.after(100,poll)
    def close():
        nonlocal closing
        if worker and worker.is_alive():
            closing=True;stop.set();status.set("Se finalizează raportul…")
        else:root.destroy()
    root.protocol("WM_DELETE_WINDOW",close)
    root.after(100,poll)
    if smoke:root.after(1200,root.destroy)
    root.mainloop()


if __name__=="__main__":
    if "--self-test" in sys.argv:
        self_test()
    else:
        run_gui("--gui-smoke-test" in sys.argv)
