"""Verzum Live Vision - experimental screen-only prototype.

No process access, injection, DLLs, drivers, or client modification.
Default is DRY RUN. Live SPACE input requires explicit checkbox + Start.
"""
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox

import cv2
import mss
import numpy as np
import pyautogui

APP_TITLE = "Verzum Live Vision — TEST"
# ROI proportions based on the supplied 1488x796 recording. The detector
# scales this region with the current desktop size.
ROI = (0.365, 0.515, 0.645, 0.725)  # left, top, right, bottom
TARGET_HSV_LOW = np.array([14, 75, 100], dtype=np.uint8)
TARGET_HSV_HIGH = np.array([42, 255, 255], dtype=np.uint8)


class Vision:
    def __init__(self):
        self.last_gray = None
        self.last_marker_x = None
        self.last_marker_t = None
        self.direction = 0
        self.speed = 0.0
        self.last_press = 0.0
        self.arc_frames = 0
        self.started = False

    def analyze(self, bgr):
        h, w = bgr.shape[:2]
        x1, y1, x2, y2 = int(w*ROI[0]), int(h*ROI[1]), int(w*ROI[2]), int(h*ROI[3])
        crop = bgr[y1:y2, x1:x2]
        hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
        yellow = cv2.inRange(hsv, TARGET_HSV_LOW, TARGET_HSV_HIGH)
        # A visible arc/target is a prerequisite. Exclude isolated UI specks.
        count = cv2.countNonZero(yellow)
        arc_visible = count > max(45, int(crop.shape[0]*crop.shape[1]*0.0015))

        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
        marker_x = None
        confidence = 0.0
        if self.last_gray is not None and self.last_gray.shape == gray.shape:
            diff = cv2.absdiff(gray, self.last_gray)
            # Moving highlight candidates must lie close to the curved track.
            motion = cv2.threshold(diff, 24, 255, cv2.THRESH_BINARY)[1]
            motion = cv2.morphologyEx(motion, cv2.MORPH_OPEN,
                                      np.ones((2, 2), np.uint8))
            # Track corridor is the upper half of the minigame crop.
            corridor = motion[:max(1, int(motion.shape[0]*0.65)), :]
            n, labels, stats, cents = cv2.connectedComponentsWithStats(corridor)
            candidates = []
            for i in range(1, n):
                xx, yy, ww, hh, area = stats[i]
                if 2 <= area <= 95 and 2 <= ww <= 22 and 2 <= hh <= 18:
                    candidates.append((area, cents[i][0], cents[i][1]))
            if candidates:
                # Favor a compact moving feature; position continuity is a
                # soft preference, not a fixed color assumption.
                candidates.sort(key=lambda c: c[0], reverse=True)
                _, cx, cy = candidates[0]
                marker_x = float(cx)
                confidence = 0.35
                now = time.monotonic()
                if self.last_marker_x is not None and self.last_marker_t is not None:
                    dt = max(0.001, now-self.last_marker_t)
                    dx = marker_x-self.last_marker_x
                    if abs(dx) > 1.0:
                        self.direction = 1 if dx > 0 else -1
                        self.speed = abs(dx)/dt
                        confidence = min(0.65, 0.35 + min(abs(dx)/12, 0.3))
                self.last_marker_x, self.last_marker_t = marker_x, now
        self.last_gray = gray
        # Target pixels are broad; marker must be localized independently.
        target_x = None
        contours, _ = cv2.findContours(yellow, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        broad = [c for c in contours if cv2.contourArea(c) >= 30]
        if broad:
            c = max(broad, key=cv2.contourArea)
            xx, yy, ww, hh = cv2.boundingRect(c)
            if ww >= 12:
                target_x = xx + ww/2
        return {
            "roi": (x1, y1, x2, y2), "crop": crop, "arc": arc_visible,
            "yellow_count": count, "target_x": target_x,
            "marker_x": marker_x, "confidence": confidence,
        }


class App:
    def __init__(self, root):
        self.root = root
        root.title(APP_TITLE)
        root.geometry("480x330")
        root.resizable(False, False)
        self.running = False
        self.worker = None
        self.vision = Vision()
        self.sct = None
        self.live_var = tk.BooleanVar(value=False)
        self.status = tk.StringVar(value="Oprit — modul de test")
        self.detail = tk.StringVar(value="Aștept detectarea arcului Verzum.")
        self.countdown = 0
        ttk.Label(root, text="VERZUM LIVE VISION", font=("Segoe UI", 16, "bold")).pack(pady=(14, 4))
        ttk.Label(root, text="Prototip experimental • analiză vizuală a ecranului").pack()
        ttk.Label(root, textvariable=self.status, font=("Segoe UI", 11, "bold")).pack(pady=12)
        ttk.Label(root, textvariable=self.detail, wraplength=430, justify="center").pack(pady=6)
        ttk.Checkbutton(root, text="Activează apăsările reale SPACE (risc propriu)", variable=self.live_var).pack(pady=8)
        row = ttk.Frame(root); row.pack(pady=8)
        self.start_btn = ttk.Button(row, text="START TEST", command=self.start); self.start_btn.pack(side="left", padx=6)
        self.stop_btn = ttk.Button(row, text="STOP", command=self.stop, state="disabled"); self.stop_btn.pack(side="left", padx=6)
        ttk.Label(root, text="ESC = oprire de urgență • SPACE trimis numai dacă este bifată opțiunea\n"
                             "Detectorul este experimental; verifică overlay-ul înainte de modul live.",
                  foreground="#555", justify="center").pack(pady=12)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Escape>", lambda e: self.stop())

    def start(self):
        if self.running: return
        self.running = True
        self.vision = Vision()
        self.start_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self.status.set("Rulează — dry-run" if not self.live_var.get() else "Rulează — SPACE activ")
        self.worker = threading.Thread(target=self.loop, daemon=True)
        self.worker.start()

    def stop(self):
        self.running = False
        self.status.set("Oprit")
        self.detail.set("Monitorizarea a fost oprită. Apasă START TEST pentru o nouă sesiune.")
        self.root.after(0, lambda: self.start_btn.configure(state="normal"))
        self.root.after(0, lambda: self.stop_btn.configure(state="disabled"))

    def loop(self):
        try:
            with mss.mss() as sct:
                monitor = sct.monitors[1]
                while self.running:
                    shot = np.array(sct.grab(monitor))
                    frame = cv2.cvtColor(shot, cv2.COLOR_BGRA2BGR)
                    data = self.vision.analyze(frame)
                    if data["arc"]:
                        self.vision.arc_frames += 1
                        text = (f"Arc detectat • galben={data['yellow_count']} px • "
                                f"indicator candidat={data['marker_x']} • "
                                f"încredere={data['confidence']:.2f}")
                        # The visible PRESS SPACE prompt is the pre-start state.
                        # Start only after the arc has been stable across frames.
                        if self.vision.arc_frames >= 8 and not self.vision.started:
                            if self.live_var.get():
                                pyautogui.press("space")
                                text += " • SPACE start"
                            else:
                                text += " • start detectat (dry-run)"
                            self.vision.started = True
                            self.vision.last_press = time.monotonic()
                        # Finish only after the moving highlight has been
                        # localized and overlaps the target with confidence.
                        if (self.vision.started and data["target_x"] is not None
                                and data["marker_x"] is not None
                                and data["confidence"] >= 0.60
                                and abs(data["marker_x"]-data["target_x"]) <= 5
                                and time.monotonic()-self.vision.last_press > 1.5):
                            pyautogui.press("space")
                            self.vision.last_press = time.monotonic()
                            text += " • SPACE trimis"
                        self.root.after(0, lambda t=text: self.detail.set(t))
                    else:
                        self.vision.arc_frames = 0
                        self.vision.started = False
                        self.root.after(0, lambda: self.detail.set("Nu detectez arcul. Încearcă să aduci minijocul în zona vizibilă."))
                    time.sleep(0.04)
        except Exception as exc:
            self.root.after(0, lambda e=str(exc): self.fail(e))

    def fail(self, error):
        self.stop()
        messagebox.showerror("Eroare captură ecran", error)

    def close(self):
        self.stop()
        self.root.after(100, self.root.destroy)


if __name__ == "__main__":
    pyautogui.FAILSAFE = True
    root = tk.Tk()
    App(root)
    root.mainloop()
