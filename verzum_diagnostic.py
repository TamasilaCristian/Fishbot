"""Visual diagnostic v0.4. No automatic external-window input.
Automatic SPACE tests run only in the application's original local exercise.
"""
import collections
import os
import queue
import sys
import threading
import time
from pathlib import Path

import numpy as np
from verzum_live_bot import Vision, RoundController, Journal, windows_api

VERSION = '0.4.0'


class StableVote:
    """Reject transient result labels; report uncertainty instead of guessing."""
    def __init__(self):
        self.votes = collections.Counter()

    def add(self, label):
        if label in ('Success', 'Perfect', 'Fail'):
            self.votes[label] += 1

    def result(self):
        if not self.votes:
            return 'Unknown'
        label, count = self.votes.most_common(1)[0]
        return label if count >= 5 and count / sum(self.votes.values()) >= .75 else 'Unknown'


class LocalTrial:
    """Original linear timing test; accepts actual key events, never assumes receipt."""
    duration = 1.6
    low, high = .60, .80

    def __init__(self, now):
        self.state = 'ready'
        self.since = now
        self.sent = set()
        self.received = 0
        self.error = ''

    def position(self, now):
        return min(1., max(0., (now - self.since) / self.duration)) if self.state == 'running' else 0.

    def next_request(self, now):
        if self.state == 'ready' and now - self.since >= .35 and 'start' not in self.sent:
            self.sent.add('start')
            return 'start'
        if self.state == 'ready' and now - self.since > 1.5:
            self.fail('SPACE de pornire nerecepționat')
        if self.state == 'running':
            p = self.position(now)
            if self.low + .035 <= p <= self.high - .035 and 'finish' not in self.sent:
                self.sent.add('finish')
                return 'finish'
            if p >= 1.:
                self.fail('SPACE de finalizare nerecepționat în interval')
        return None

    def key(self, now):
        if self.state == 'ready':
            if 'start' not in self.sent:
                self.fail('SPACE înainte de solicitare'); return
            self.received += 1
            self.state, self.since = 'running', now
        elif self.state == 'running':
            if 'finish' not in self.sent:
                self.fail('SPACE înainte de solicitarea de finalizare'); return
            self.received += 1
            self.state = 'passed' if self.low <= self.position(now) <= self.high else 'failed'
            if self.state == 'failed':
                self.error = 'SPACE recepționat în afara zonei'

    def fail(self, reason):
        self.state, self.error = 'failed', reason


def self_test():
    v = StableVote()
    for x in ['Perfect'] * 12 + ['Fail'] * 2:
        v.add(x)
    assert v.result() == 'Perfect'
    v = StableVote()
    for x in ['Perfect'] * 4 + ['Fail'] * 4:
        v.add(x)
    assert v.result() == 'Unknown'
    t = LocalTrial(0.)
    assert t.next_request(.4) == 'start'
    assert t.next_request(.41) is None
    t.key(.42)
    assert t.next_request(.42+1.6*.70) == 'finish'
    assert t.next_request(.42+1.6*.71) is None
    t.key(.42+1.6*.72)
    assert t.state == 'passed' and t.received == 2
    t = LocalTrial(0.)
    t.next_request(.4); t.next_request(2.)
    assert t.state == 'failed' and t.received == 0
    t = LocalTrial(0.)
    t.next_request(.4); t.key(.4); t.key(.55)
    assert t.state == 'failed'
    t = LocalTrial(0.)
    t.key(.1)
    assert t.state == 'failed' and t.received == 0
    print('PASS: stable labels, two SPACE requests, receipt checks, missed input and mistiming')


def run_gui(smoke=False):
    import tkinter as tk
    from tkinter import ttk
    from ctypes import wintypes
    u, windows, rect = windows_api()
    u.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    u.GetAncestor.restype = wintypes.HWND
    root = tk.Tk()
    root.title('Verzum Live Vision - Diagnostic v' + VERSION)
    root.geometry('640x485'); root.minsize(580,450)
    root.configure(padx=16,pady=12)
    root.update_idletasks()
    own = u.GetAncestor(root.winfo_id(),2)
    notebook = ttk.Notebook(root); notebook.pack(fill='both',expand=True)
    diag = ttk.Frame(notebook,padding=16); local = ttk.Frame(notebook,padding=16)
    notebook.add(diag,text='Diagnostic vizual'); notebook.add(local,text='Test SPACE offline')
    ttk.Label(diag,text='Diagnostic vizual',font=('Segoe UI',18,'bold')).pack(anchor='w')
    ttk.Label(diag,text='Monitorizare fără comenzi către fereastra selectată.',wraplength=550).pack(anchor='w',pady=(4,14))
    opts = []; stop = threading.Event(); msgs = queue.Queue(); worker = None
    report = None; trial = None; trial_log = None; close_pending = False
    state = tk.StringVar(value='Alege fereastra și apasă START.')
    sound = tk.BooleanVar(value=False); images = tk.BooleanVar(value=True)
    row = ttk.Frame(diag); row.pack(fill='x')
    combo = ttk.Combobox(row,state='readonly'); combo.pack(side='left',fill='x',expand=True)
    def refresh():
        opts[:] = [(h,t) for h,t in windows() if h != own]
        combo['values'] = [t+f' [{h}]' for h,t in opts]
        if opts:
            combo.current(next((i for i,(_,t) in enumerate(opts) if 'verzum' in t.lower() or 'metin' in t.lower()),0))
    refresh_btn = ttk.Button(row,text='Actualizează',command=refresh); refresh_btn.pack(side='left',padx=(8,0))
    ttk.Checkbutton(diag,text='Semnal sonor (doar unde este permis)',variable=sound).pack(anchor='w',pady=(12,3))
    ttk.Checkbutton(diag,text='Include imagini din zona monitorizată în raport',variable=images).pack(anchor='w')
    ttk.Label(diag,textvariable=state,wraplength=545,justify='left').pack(anchor='w',pady=16)
    buttons=ttk.Frame(diag); buttons.pack(anchor='w')
    def show_folder():
        if report: os.startfile(str(report.parent))
    def busy(active):
        for b in (combo,refresh_btn,start_btn,local_btn):
            b.configure(state='disabled' if active else ('readonly' if b==combo else 'normal'))
        stop_btn.configure(state='normal' if active else 'disabled')
    def work(hwnd,with_images,with_sound):
        j = None; error = ''; path=None
        try:
            import mss
            import winsound
            j = Journal(Path.home()/'Documents'/'FishBot_Data',dict(auto=False,repeat=True,save_images=with_images,diagnostic_version=VERSION,mode='visual_only'))
            j.event('session_start'); v=None; size=None; c=RoundController(False,True); vote=StableVote()
            focus=None; waiting=time.monotonic(); last_update=0.;last_image=0.;last_round=0
            with mss.mss() as sct:
                while not stop.is_set():
                    now=time.monotonic()
                    if u.GetAsyncKeyState(0x77)&0x8000:
                        j.event('emergency_stop',c.round);break
                    if u.GetForegroundWindow()!=hwnd:
                        if focus is not None:
                            j.event('focus_lost',c.round);break
                        if now-waiting>30:
                            j.event('focus_timeout');break
                        stop.wait(.05);continue
                    if focus is None:
                        focus=now;j.event('focus_acquired')
                    if now-focus<.75:
                        stop.wait(.03);continue
                    ox,oy,w,h=rect(hwnd)
                    if w<800 or h<450: raise RuntimeError('Fereastra trebuie să aibă minimum 800 × 450.')
                    if size!=(w,h):
                        if size is not None: raise RuntimeError('Dimensiunea ferestrei s-a schimbat.')
                        size=(w,h);v=Vision(w,h);j.event('capture_region',c.round,str(v.roi)+' client='+str(size))
                    x,y,r,b=v.roi; region=dict(left=ox+x,top=oy+y,width=r-x,height=b-y)
                    shot=sct.grab(region); img=np.frombuffer(shot.rgb,np.uint8).reshape(b-y,r-x,3)
                    d=v.analyze(img,now);act=c.step(d,now)
                    if c.round!=last_round:
                        vote=StableVote();last_round=c.round
                    vote.add(d['result_candidate'])
                    if act:
                        j.event(act,c.round)
                    if act=='dry_run_finish_candidate' and with_sound:
                        winsound.MessageBeep(winsound.MB_OK)
                    if act=='round_finished':
                        j.rounds.writerow([c.round,vote.result(),j.elapsed(),act]);j.event('stable_result',c.round,str(dict(vote.votes)))
                    if act or (d['arc'] and now-last_image>=.12):
                        j.image(img,act or 'arc');last_image=now
                    j.detection(d,c,act)
                    if now-last_update>=.25:
                        msgs.put(('status',f'Fereastră activă • Cadre: {j.frames}\nRunda {c.round} • {c.state} • încredere {d["confidence"]:.2f}'))
                        last_update=now
                    if c.state=='done':break
                    stop.wait(max(0,1/30-(time.monotonic()-now)))
            j.event('session_end',c.round)
        except Exception as exc:
            error=str(exc)
            if j: j.event('error',detail=error)
        finally:
            if j:
                try:path=j.finish(error)
                except Exception as exc:error=(error+'; '+str(exc)).strip('; ')
            msgs.put(('done',(path,error)))
    def start():
        nonlocal worker
        idx=combo.current()
        if idx<0 or (worker and worker.is_alive()) or trial is not None:return
        stop.clear();busy(True);state.set('Comută pe fereastra selectată. F8 oprește sesiunea.')
        worker=threading.Thread(target=work,args=(opts[idx][0],images.get(),sound.get()),daemon=False);worker.start()
    start_btn=ttk.Button(buttons,text='START',command=start);start_btn.pack(side='left')
    stop_btn=ttk.Button(buttons,text='STOP (F8)',command=stop.set,state='disabled');stop_btn.pack(side='left',padx=8)
    export=ttk.Button(buttons,text='Deschide rapoarte',command=show_folder,state='disabled');export.pack(side='left')
    ttk.Label(diag,text='Raportul rămâne local. Oprește cu F8 sau schimbă fereastra.',wraplength=550).pack(anchor='w',pady=16)
    ttk.Label(local,text='Exercițiu local',font=('Segoe UI',18,'bold')).pack(anchor='w')
    ttk.Label(local,text='Test independent: două apăsări SPACE în această fereastră. Nu controlează jocul.',wraplength=545).pack(anchor='w',pady=(4,12))
    canvas=tk.Canvas(local,height=110,bg='#202c3b',highlightthickness=0,takefocus=1);canvas.pack(fill='x',pady=8)
    local_state=tk.StringVar(value='Apasă START TEST. Nu atinge tastatura în timpul testului.')
    ttk.Label(local,textvariable=local_state,wraplength=545,justify='left').pack(anchor='w',pady=12)
    def paint(p):
        canvas.delete('all'); width=max(100,canvas.winfo_width()); left=20; span=width-40
        canvas.create_rectangle(left,48,left+span,62,fill='#536378',outline='')
        canvas.create_rectangle(left+span*LocalTrial.low,40,left+span*LocalTrial.high,70,fill='#5cc98d',outline='')
        x=left+span*p;canvas.create_oval(x-6,43,x+6,67,fill='white',outline='')
    canvas.bind('<Configure>',lambda _:paint(trial.position(time.monotonic()) if trial else 0.))
    def finish_local():
        nonlocal trial,trial_log,report
        if not trial:return
        local_state.set(('REUȘIT: ' if trial.state=='passed' else 'EȘUAT: ')+f'{trial.received}/2 evenimente SPACE recepționate. '+trial.error)
        if trial_log:
            trial_log.event('offline_result',detail=trial.state+'; received='+str(trial.received)+'; '+trial.error)
            try:
                report=trial_log.finish(trial.error);export.configure(state='normal')
            except Exception as exc:
                local_state.set(local_state.get()+' | Raport indisponibil: '+str(exc))
            trial_log=None
        trial=None;local_btn.configure(state='normal');start_btn.configure(state='normal')
    def key(_):
        if trial:
            trial.key(time.monotonic())
            if trial_log:trial_log.event('offline_space_received',detail=str(trial.received))
        return 'break'
    canvas.bind('<space>',key)
    def local_tick():
        if not trial:return
        if u.GetForegroundWindow()!=own or root.focus_get()!=canvas or u.GetAsyncKeyState(0x77)&0x8000:
            trial.fail('Fereastra testului a pierdut focusul sau F8 a fost apăsat.');finish_local();return
        now=time.monotonic();paint(trial.position(now))
        act=trial.next_request(now)
        if act:
            try:
                import pyautogui
                pyautogui.PAUSE=0;pyautogui.FAILSAFE=True
                if u.GetForegroundWindow()!=own or root.focus_get()!=canvas:
                    raise RuntimeError('Focus pierdut înainte de SPACE')
                trial_log.event('offline_space_requested',detail=act)
                pyautogui.press('space')
                trial_log.event('offline_space_api_returned',detail=act)
            except Exception as exc:trial.fail(str(exc))
        if trial.state in ('passed','failed'):finish_local();return
        root.after(16,local_tick)
    def local_start():
        nonlocal trial,trial_log
        if trial or (worker and worker.is_alive()):return
        try:
            trial_log=Journal(Path.home()/'Documents'/'FishBot_Data',dict(auto=False,repeat=False,save_images=False,diagnostic_version=VERSION,mode='offline_own_window'))
        except Exception as exc:local_state.set(str(exc));return
        trial=LocalTrial(time.monotonic());canvas.focus_set();local_btn.configure(state='disabled');start_btn.configure(state='disabled')
        local_state.set('Test automat în această fereastră…');root.after(50,local_tick)
    local_btn=ttk.Button(local,text='START TEST AUTOMAT',command=local_start);local_btn.pack(anchor='w')
    ttk.Button(local,text='Deschide rapoarte',command=show_folder).pack(anchor='w',pady=8)
    def poll():
        nonlocal worker,report
        try:
            while True:
                k,data=msgs.get_nowait()
                if k=='status': state.set(data)
                else:
                    report,err=data;worker=None;busy(False)
                    state.set(('Eroare: '+err+'\n' if err else 'Sesiune terminată.\n')+(report.name if report else 'Raport indisponibil'))
                    export.configure(state='normal' if report else 'disabled')
                    if close_pending: root.destroy();return
        except queue.Empty:pass
        root.after(100,poll)
    def close():
        nonlocal close_pending
        if worker and worker.is_alive():close_pending=True;stop.set();return
        if trial:trial.fail('Închis de utilizator');finish_local()
        root.destroy()
    root.protocol('WM_DELETE_WINDOW',close);refresh();root.after(100,poll)
    if smoke:root.after(800,root.destroy)
    root.mainloop()


if __name__=='__main__':
    if '--self-test' in sys.argv:self_test()
    else:run_gui('--gui-smoke-test' in sys.argv)
