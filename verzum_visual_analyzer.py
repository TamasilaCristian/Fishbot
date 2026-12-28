"""Verzum visual-analysis prototype (offline, no game input or automation).

Opens a recorded video, lets you inspect frames and manually mark visual features.
Marks are saved to CSV so the detector can be calibrated from real examples.

Keys: Space pause/play | Left/Right step 1 frame | A/D step 10 frames
      S save marks CSV | E export ZIP for ChatGPT | C clear marks | Q/Esc quit
Mouse: click to mark the current frame. Select mark type in the small control window.
"""
import argparse
import csv
import json
import os
import platform
import sys
import zipfile
from datetime import datetime, timezone
import tkinter as tk
from tkinter import filedialog, messagebox

import cv2

TYPES = ['arc_left', 'arc_right', 'target_small', 'target_large', 'indicator']


class Analyzer:
    def __init__(self, path, expected_w=1482, expected_h=792):
        self.path = path
        self.cap = cv2.VideoCapture(path)
        if not self.cap.isOpened():
            raise RuntimeError(f'Nu pot deschide videoclipul: {path}')
        self.fps = self.cap.get(cv2.CAP_PROP_FPS) or 30
        self.total = int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if self.total <= 0:
            self.cap.release()
            raise RuntimeError('Videoclipul nu conține cadre care pot fi citite.')
        self.frame_no = 0
        self.playing = False
        self.kind = 0
        self.marks = []
        self.expected = (expected_w, expected_h)
        self.win = 'Verzum Visual Analyzer'
        self.ctrl = 'Controls'
        cv2.namedWindow(self.win, cv2.WINDOW_NORMAL)
        cv2.namedWindow(self.ctrl, cv2.WINDOW_NORMAL)
        cv2.resizeWindow(self.ctrl, 440, 100)
        cv2.createTrackbar('Mark type 0-4', self.ctrl, 0, len(TYPES)-1, self.set_kind)
        cv2.setMouseCallback(self.win, self.mouse)
        self.display_scale = 1.0
        self.display_origin = (0, 0)

    def set_kind(self, v):
        self.kind = v

    def mouse(self, event, x, y, flags, param):
        if event == cv2.EVENT_LBUTTONDOWN:
            ox, oy = self.display_origin
            sx = max(self.display_scale, 1e-6)
            fx, fy = int((x-ox)/sx), int((y-oy)/sx)
            if fx >= 0 and fy >= 0:
                self.marks.append((self.frame_no, TYPES[self.kind], fx, fy))
                print(f'Marcat: frame={self.frame_no}, tip={TYPES[self.kind]}, x={fx}, y={fy}')

    def save(self, out=None):
        out = out or (os.path.splitext(self.path)[0] + '_marks.csv')
        with open(out, 'w', newline='', encoding='utf-8') as f:
            w = csv.writer(f)
            w.writerow(['frame', 'time_seconds', 'type', 'x', 'y'])
            for fr, typ, x, y in self.marks:
                w.writerow([fr, round(fr/self.fps, 3), typ, x, y])
        print(f'Marcaje salvate: {out}')
        return out

    def export_for_chatgpt(self):
        base = os.path.splitext(self.path)[0]
        archive_path = base + '_chatgpt_export.zip'
        csv_path = base + '_marks.csv'
        self.save(csv_path)

        first = self.get_frame(0)
        height, width = first.shape[:2] if first is not None else (None, None)
        info = {
            'application': 'Verzum Visual Analyzer',
            'exported_at_utc': datetime.now(timezone.utc).isoformat(),
            'source_video_name': os.path.basename(self.path),
            'video_resolution': {'width': width, 'height': height},
            'expected_game_resolution': {
                'width': self.expected[0], 'height': self.expected[1]
            },
            'fps': self.fps,
            'total_frames': self.total,
            'duration_seconds': round(self.total / self.fps, 3),
            'mark_count': len(self.marks),
            'mark_types': TYPES,
            'included_video': False,
            'notes': 'Exportul contine marcaje manuale si cadre de referinta; videoclipul original nu este inclus.'
        }

        with zipfile.ZipFile(archive_path, 'w', zipfile.ZIP_DEFLATED) as zf:
            zf.write(csv_path, arcname='marks.csv')
            zf.writestr('session_info.json', json.dumps(info, ensure_ascii=False, indent=2))
            zf.writestr('README.txt',
                'Verzum Visual Analyzer - export pentru analiza in ChatGPT\\n'
                '1. marks.csv: punctele marcate manual (cadru, timp, tip, coordonate).\\n'
                '2. session_info.json: informatii despre inregistrare si sesiune.\\n'
                '3. marked_frames/: cadrele pe care au fost facute marcaje.\\n'
                'Videoclipul original nu este inclus. Daca este necesar, trimite-l separat.\\n'
            )
            for frame_no in sorted({m[0] for m in self.marks}):
                frame = self.get_frame(frame_no)
                if frame is None:
                    continue
                frame_marks = [m for m in self.marks if m[0] == frame_no]
                for _, typ, x, y in frame_marks:
                    cv2.circle(frame, (x, y), 8, (0, 255, 255), 2)
                    cv2.putText(frame, typ, (x + 10, max(20, y - 10)),
                                cv2.FONT_HERSHEY_SIMPLEX, .55, (0, 255, 255), 2)
                ok, encoded = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
                if ok:
                    zf.writestr(f'marked_frames/frame_{frame_no:06d}.jpg', encoded.tobytes())

        root = tk.Tk()
        root.withdraw()
        messagebox.showinfo(
            'Export terminat',
            f'Arhiva pentru ChatGPT a fost creată:\\n{archive_path}\\n\\n'
            'Încarcă acest fișier ZIP în conversația ChatGPT.'
        )
        root.destroy()
        print(f'Export ChatGPT creat: {archive_path}')
        return archive_path

    def get_frame(self, n):
        self.cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, min(self.total-1, n)))
        ok, frame = self.cap.read()
        return frame if ok else None

    def run(self):
        delay = max(1, int(1000/self.fps))
        try:
            while True:
                frame = self.get_frame(self.frame_no)
                if frame is None:
                    break
                h, w = frame.shape[:2]
                maxw, maxh = 1200, 760
                scale = min(maxw/w, maxh/h, 1.0)
                shown = cv2.resize(frame, (int(w*scale), int(h*scale))) if scale != 1 else frame.copy()
                self.display_scale = scale
                self.display_origin = (0, 0)
                for fr, typ, x, y in self.marks:
                    if fr == self.frame_no:
                        cv2.circle(shown, (int(x*scale), int(y*scale)), 7, (0, 255, 255), 2)
                        cv2.putText(shown, typ, (int(x*scale)+8, int(y*scale)-8),
                                    cv2.FONT_HERSHEY_SIMPLEX, .45, (0, 255, 255), 1)
                info = f'Frame {self.frame_no+1}/{self.total} | video {w}x{h} | target {self.expected[0]}x{self.expected[1]} | marks {len(self.marks)}'
                cv2.putText(shown, info, (10, 24), cv2.FONT_HERSHEY_SIMPLEX, .55, (255, 255, 255), 2)
                cv2.imshow(self.win, shown)
                cv2.setWindowTitle(self.ctrl, f'Controls — selected: {TYPES[self.kind]}')
                key = cv2.waitKey(delay if self.playing else 30) & 0xFF
                if key in (27, ord('q')):
                    break
                elif key == 32:
                    self.playing = not self.playing
                elif key in (81, ord('j')):
                    self.playing = False
                    self.frame_no = max(0, self.frame_no-1)
                elif key in (83, ord('l')):
                    self.playing = False
                    self.frame_no = min(self.total-1, self.frame_no+1)
                elif key == ord('a'):
                    self.playing = False
                    self.frame_no = max(0, self.frame_no-10)
                elif key == ord('d'):
                    self.playing = False
                    self.frame_no = min(self.total-1, self.frame_no+10)
                elif key == ord('s'):
                    self.save()
                elif key == ord('e'):
                    self.export_for_chatgpt()
                elif key == ord('c'):
                    self.marks.clear()
                    print('Marcaje șterse.')
                if self.playing:
                    self.frame_no += 1
                    if self.frame_no >= self.total:
                        self.frame_no = 0
                        self.playing = False
        finally:
            self.cap.release()
            cv2.destroyAllWindows()


def choose_video():
    root = tk.Tk()
    root.withdraw()
    root.update()
    path = filedialog.askopenfilename(
        title='Alege înregistrarea minijocului Verzum',
        filetypes=[
            ('Videoclipuri', '*.mp4 *.avi *.mkv *.mov *.wmv'),
            ('Toate fișierele', '*.*')
        ]
    )
    root.destroy()
    return path


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Analizor vizual offline pentru înregistrări Metin2')
    parser.add_argument('video', nargs='?', help='Calea către videoclip (opțional)')
    parser.add_argument('--width', type=int, default=1482)
    parser.add_argument('--height', type=int, default=792)
    args = parser.parse_args()

    video_path = args.video or choose_video()
    if not video_path:
        sys.exit(0)

    try:
        Analyzer(video_path, args.width, args.height).run()
    except Exception as exc:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror('Verzum Visual Analyzer', str(exc))
        root.destroy()
        sys.exit(1)
