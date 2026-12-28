""""Verzum visual-analysis prototype (offline, no game input or automation).

Opens a recorded video, lets you inspect frames and manually mark visual features.
Marks are saved to CSV so the detector can be calibrated from real examples.

Keys: Space pause/play | Left/Right step 1 frame | A/D step 10 frames
      S save marks | C clear marks | Q/Esc quit
Mouse: click to mark the current frame. Select mark type in the small control window.
"""
import argparse
import csv
import os
import sys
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

    def save(self):
        out = os.path.splitext(self.path)[0] + '_marks.csv'
        with open(out, 'w', newline='', encoding='utf-8') as f:
            w = csv.writer(f)
            w.writerow(['frame', 'time_seconds', 'type', 'x', 'y'])
            for fr, typ, x, y in self.marks:
                w.writerow([fr, round(fr/self.fps, 3), typ, x, y])
        print(f'Marcaje salvate: {out}')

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
