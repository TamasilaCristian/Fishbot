"""Verzum Live Vision - screen-only experimental bot with local diagnostics.

No process access, injection, DLLs, drivers, or client modification.
Dry-run is the default. Live SPACE input requires explicit opt-in.
All diagnostics stay on the user's PC until the ZIP is manually uploaded.
"""
import csv
import json
import os
import threading
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

import cv2
import mss
import numpy as np
import pyautogui

APP_TITLE = "Verzum Live Vision — TEST"
FPS = 12.0
ROI = (0.365, 0.515, 0.645, 0.725)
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
        count = cv2.countNonZero(yellow)
        arc_visible = count > max(45, int(crop.shape[0]*crop.shape[1]*0.0015))

        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
        marker_x = None
        confidence = 0.0
        if self.last_gray is not None and self.last_gray.shape == gray.shape:
            diff = cv2.absdiff(gray, self.last_gray)
            motion = cv2.threshold(diff, 24, 255, cv2.THRESH_BINARY)[1]
            motion = cv2.morphologyEx(motion, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
            corridor = motion[:max(1, int(motion.shape[0]*0.65)), :]
            n, labels, stats, cents = cv2.connectedComponentsWithStats(corridor)
            candidates = []
            for i in range(1, n):
                xx, yy, ww, hh, area = stats[i]
                if 2 <= area <= 95 and 2 <= ww <= 22 and 2 <= hh <= 18:
                    candidates.append((area, cents[i][0], cents[i][1]))
            if candidates:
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
            "direction": self.direction, "speed_px_s": self.speed,
        }


class App:
    def __init__(self, root):
        self.root = root
        root.title(APP_TITLE)
        root.geometry("560x440")
        root.minsize(520, 420)
        self.running = False
        self.worker = None
        self.vision = Vision()
        self.live_var = tk.BooleanVar(value=False)
        self.save_video_var = tk.BooleanVar(value=True)
        self.status = tk.StringVar(value="Oprit — modul de test")
        self.detail = tk.StringVar(value="Aștept detectarea arcului Verzum.")
        self.session_dir = None
        self.started_wall = None
        self.started_mono = None
        self.events = []
        self.detections = []
        self.frame_count = 0
        self.video_writer = None
        self.video_path = None
        self.last_diag_second = -1

        ttk.Label(root, text="VERZUM LIVE VISION", font=("Segoe UI", 16, "bold")).pack(pady=(12, 3))
        ttk.Label(root, text="Analiză vizuală + jurnal local de diagnostic").pack()
        ttk.Label(root, textvariable=self.status, font=("Segoe UI", 11, "bold")).pack(pady=9)
        ttk.Label(root, textvariable=self.detail, wraplength=510, justify="center").pack(pady=5)

        ttk.Checkbutton(root, text="Activează apăsările reale SPACE (risc propriu)",
                        variable=self.live_var).pack(pady=4)
        ttk.Checkbutton(root, text="Salvează și înregistrarea video a ecranului",
                        variable=self.save_video_var).pack(pady=2)

        row = ttk.Frame(root)
        row.pack(pady=8)
        self.start_btn = ttk.Button(row, text="START TEST", command=self.start)
        self.start_btn.pack(side="left", padx=5)
        self.stop_btn = ttk.Button(row, text="STOP", command=self.stop, state="disabled")
        self.stop_btn.pack(side="left", padx=5)
        self.export_btn = ttk.Button(row, text="EXPORTĂ RAPORT ZIP", command=self.export_report)
        self.export_btn.pack(side="left", padx=5)

        ttk.Label(root, text="ESC = oprire de urgență\n"
                             "Raportul include events.csv, detections.csv, sesiune și capturi/video opționale.\n"
                             "Datele rămân pe PC; arhiva o încarci manual aici.",
                  foreground="#555", justify="center").pack(pady=10)
        self.counter = ttk.Label(root, text="Cadre: 0 | Evenimente: 0")
        self.counter.pack()
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Escape>", lambda e: self.stop())

    def prepare_session(self):
        base = Path.home() / "Documents" / "FishBot_Data"
        base.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.session_dir = base / f"session_{stamp}"
        self.session_dir.mkdir()
        (self.session_dir / "diagnostics").mkdir()
        self.started_wall = datetime.now(timezone.utc)
        self.started_mono = time.monotonic()
        self.events = []
        self.detections = []
        self.frame_count = 0
        self.last_diag_second = -1
        self.video_path = self.session_dir / "screen_recording.mp4"
        self.log_event("session_started", "live_input=" + str(self.live_var.get()))
        self.write_logs()

    def elapsed(self):
        return round(time.monotonic() - self.started_mono, 4) if self.started_mono else 0.0

    def log_event(self, name, details=""):
        self.events.append({
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "elapsed_seconds": self.elapsed(),
            "event": name,
            "details": details,
        })

    def write_logs(self):
        if not self.session_dir:
            return
        with (self.session_dir / "events.csv").open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=["timestamp_utc", "elapsed_seconds", "event", "details"])
            writer.writeheader()
            writer.writerows(self.events)
        with (self.session_dir / "detections.csv").open("w", newline="", encoding="utf-8-sig") as f:
            fields = ["timestamp_utc", "elapsed_seconds", "frame", "arc_visible",
                      "yellow_pixels", "target_x", "indicator_x", "direction",
                      "speed_px_s", "confidence", "action"]
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()
            writer.writerows(self.detections)

    def start(self):
        if self.running:
            return
        try:
            self.prepare_session()
        except Exception as exc:
            messagebox.showerror("FishBot", f"Nu pot crea folderul de date: {exc}")
            return
        self.running = True
        self.vision = Vision()
        self.start_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self.status.set("Rulează — " + ("LIVE SPACE activ" if self.live_var.get() else "DRY-RUN"))
        self.worker = threading.Thread(target=self.loop, daemon=True)
        self.worker.start()

    def save_diagnostic_frame(self, frame, label):
        if not self.session_dir:
            return
        name = f"frame_{self.frame_count:07d}_{label}.jpg"
        cv2.imwrite(str(self.session_dir / "diagnostics" / name), frame)

    def loop(self):
        try:
            with mss.mss() as sct:
                monitor = sct.monitors[1]
                width, height = monitor["width"], monitor["height"]
                if self.save_video_var.get():
                    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
                    self.video_writer = cv2.VideoWriter(str(self.video_path), fourcc, FPS, (width, height))
                    if not self.video_writer.isOpened():
                        self.video_writer = None
                        self.log_event("video_error", "Nu s-a putut inițializa MP4")
                interval = 1.0 / FPS
                while self.running:
                    tick = time.perf_counter()
                    shot = np.array(sct.grab(monitor))
                    frame = cv2.cvtColor(shot, cv2.COLOR_BGRA2BGR)
                    self.frame_count += 1
                    if self.video_writer is not None:
                        self.video_writer.write(frame)
                    data = self.vision.analyze(frame)
                    action = "none"

                    if data["arc"]:
                        self.vision.arc_frames += 1
                        if self.vision.arc_frames == 1:
                            self.log_event("arc_first_seen", f"yellow_pixels={data['yellow_count']}")
                            self.save_diagnostic_frame(frame, "arc_seen")
                        detail = (f"Arc detectat • galben={data['yellow_count']} px • "
                                  f"indicator candidat={data['marker_x']} • "
                                  f"încredere={data['confidence']:.2f}")
                        if self.vision.arc_frames >= 8 and not self.vision.started:
                            if self.live_var.get():
                                pyautogui.press("space")
                                action = "SPACE_start_sent"
                                self.log_event(action, "declanșat după 8 cadre cu arc")
                            else:
                                action = "DRY_RUN_start_candidate"
                                self.log_event(action, "SPACE nu a fost trimis")
                            self.vision.started = True
                            self.vision.last_press = time.monotonic()

                        overlap = (self.vision.started and data["target_x"] is not None
                                   and data["marker_x"] is not None
                                   and data["confidence"] >= 0.60
                                   and abs(data["marker_x"]-data["target_x"]) <= 5
                                   and time.monotonic()-self.vision.last_press > 1.5)
                        if overlap:
                            if self.live_var.get():
                                pyautogui.press("space")
                                action = "SPACE_finish_sent"
                                self.log_event(action, f"target={data['target_x']}, indicator={data['marker_x']}")
                            else:
                                action = "DRY_RUN_finish_candidate"
                                self.log_event(action, f"target={data['target_x']}, indicator={data['marker_x']}")
                            self.save_diagnostic_frame(frame, "target_overlap")
                            self.vision.last_press = time.monotonic()
                        self.root.after(0, lambda t=detail: self.detail.set(t))
                    else:
                        if self.vision.arc_frames > 0:
                            self.log_event("arc_lost", "Arcul nu mai este vizibil")
                        self.vision.arc_frames = 0
                        self.vision.started = False
                        self.root.after(0, lambda: self.detail.set("Nu detectez arcul în zona configurată."))

                    self.detections.append({
                        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                        "elapsed_seconds": self.elapsed(),
                        "frame": self.frame_count,
                        "arc_visible": data["arc"],
                        "yellow_pixels": data["yellow_count"],
                        "target_x": data["target_x"],
                        "indicator_x": data["marker_x"],
                        "direction": data["direction"],
                        "speed_px_s": round(data["speed_px_s"], 3),
                        "confidence": round(data["confidence"], 3),
                        "action": action,
                    })
                    # Persist continuously so a crash does not lose the entire session.
                    if self.frame_count % 12 == 0:
                        self.write_logs()
                        self.root.after(0, lambda: self.counter.configure(
                            text=f"Cadre: {self.frame_count} | Evenimente: {len(self.events)}"))
                    remaining = interval - (time.perf_counter() - tick)
                    if remaining > 0:
                        time.sleep(remaining)
        except Exception as exc:
            self.log_event("fatal_error", str(exc))
            self.root.after(0, lambda e=str(exc): self.fail(e))
        finally:
            if self.video_writer is not None:
                self.video_writer.release()
                self.video_writer = None
            self.log_event("session_stopped")
            self.write_logs()
            self.write_metadata()
            self.root.after(0, self.finished)

    def write_metadata(self):
        if not self.session_dir:
            return
        metadata = {
            "application": APP_TITLE,
            "version": "0.2.0-diagnostics",
            "started_at_utc": self.started_wall.isoformat() if self.started_wall else None,
            "ended_at_utc": datetime.now(timezone.utc).isoformat(),
            "duration_seconds": self.elapsed(),
            "fps_target": FPS,
            "frames_recorded": self.frame_count,
            "live_space_enabled": bool(self.live_var.get()),
            "video_saved": bool(self.video_path and self.video_path.exists()),
            "automatic_detection": "experimental, not validated",
            "screen_capture": "primary monitor pixels only",
            "data_location": str(self.session_dir),
            "privacy": "All data stays local until the user manually uploads the report ZIP.",
        }
        (self.session_dir / "session_info.json").write_text(
            json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
        (self.session_dir / "README.txt").write_text(
            "Verzum Live Vision - diagnostic export\\n"
            "events.csv: timestamped detector and input events\\n"
            "detections.csv: per-frame target/indicator estimates and confidence\\n"
            "session_info.json: session settings and metadata\\n"
            "screen_recording.mp4: optional primary-monitor recording\\n"
            "diagnostics/: selected JPG frames around detector events\\n"
            "Upload this ZIP into the ChatGPT conversation for analysis.\\n"
            "Important: detector values are experimental estimates, not ground truth.\\n",
            encoding="utf-8")

    def finished(self):
        self.running = False
        self.start_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")
        self.status.set(f"Sesiune salvată local: {self.session_dir}")
        self.counter.configure(text=f"Cadre: {self.frame_count} | Evenimente: {len(self.events)}")

    def stop(self):
        if self.running:
            self.running = False
            self.status.set("Se oprește și se salvează sesiunea…")
            self.stop_btn.configure(state="disabled")

    def fail(self, error):
        self.status.set("Eroare — sesiunea a fost salvată parțial")
        messagebox.showerror("Eroare captură/analiză", error)

    def export_report(self):
        if self.running:
            messagebox.showwarning("Sesiune activă", "Oprește testul înainte de export.")
            return
        if not self.session_dir or not self.session_dir.exists():
            messagebox.showinfo("Nicio sesiune", "Pornește și oprește un test înainte de export.")
            return
        self.write_logs()
        self.write_metadata()
        initial = self.session_dir.name + "_ChatGPT_Report.zip"
        path = filedialog.asksaveasfilename(
            title="Salvează raportul pentru ChatGPT",
            initialdir=str(self.session_dir.parent), initialfile=initial,
            defaultextension=".zip", filetypes=[("Arhivă ZIP", "*.zip")])
        if not path:
            return
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
            for file in self.session_dir.rglob("*"):
                if file.is_file():
                    zf.write(file, arcname=str(file.relative_to(self.session_dir)))
        messagebox.showinfo("Raport creat", f"Arhiva a fost creată:\n{path}\n\nÎncarc-o în conversația ChatGPT.")
        self.status.set(f"Raport exportat: {path}")

    def close(self):
        self.stop()
        self.root.after(250, self.root.destroy)


def main():
    pyautogui.FAILSAFE = True
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
