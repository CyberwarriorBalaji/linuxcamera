#!/usr/bin/env python3
"""
SnapFrame – Camera App for Linux
Photo & Video capture using GTK4 + OpenCV
"""

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GLib, GdkPixbuf, Gdk

import cv2
import numpy as np
import threading
import os
import time
import datetime

APP_NAME    = "SnapFrame"
SAVE_DIR    = os.path.expanduser("~/Pictures/SnapFrame")
VIDEO_DIR   = os.path.expanduser("~/Videos/SnapFrame")
ICON_PATH   = "/usr/share/icons/hicolor/256x256/apps/snapframe.png"
CSS = b"""
window {
    background-color: #0c0e16;
}
#toolbar {
    background-color: #12151f;
    border-bottom: 1px solid #1e2535;
    padding: 6px 12px;
}
#statusbar {
    background-color: #0e1019;
    border-top: 1px solid #1a2030;
    padding: 4px 14px;
    color: #4ecdc4;
    font-family: monospace;
    font-size: 11px;
}
#cam_frame {
    background-color: #060810;
}
button {
    background-color: #1a2035;
    color: #c8d8e8;
    border: 1px solid #2a3550;
    border-radius: 8px;
    padding: 6px 14px;
    font-size: 13px;
}
button:hover {
    background-color: #223045;
    border-color: #00dcc4;
    color: #00dcc4;
}
button#shutter_btn {
    background-color: #00c8b0;
    color: #0a0c14;
    font-weight: bold;
    border: none;
    border-radius: 50px;
    padding: 10px 28px;
    font-size: 14px;
}
button#shutter_btn:hover {
    background-color: #00e8cc;
}
button#record_btn {
    background-color: #c0392b;
    color: #fff;
    font-weight: bold;
    border: none;
    border-radius: 50px;
    padding: 10px 22px;
}
button#record_btn.recording {
    background-color: #e74c3c;
    animation: pulse 1s infinite;
}
button#record_btn:hover {
    background-color: #e84a3a;
}
label {
    color: #8899aa;
}
#title_label {
    color: #00dcc4;
    font-size: 18px;
    font-weight: bold;
    font-family: monospace;
    letter-spacing: 2px;
}
combobox {
    background-color: #1a2035;
    color: #c8d8e8;
    border: 1px solid #2a3550;
    border-radius: 6px;
}
"""

os.makedirs(SAVE_DIR, exist_ok=True)
os.makedirs(VIDEO_DIR, exist_ok=True)


class SnapFrame(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title=APP_NAME)
        self.set_default_size(900, 640)
        self.set_resizable(True)

        # Set window icon
        if os.path.exists(ICON_PATH):
            self.set_icon_from_file(ICON_PATH)

        # Apply CSS
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(),
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

        # Camera state
        self.cap = None
        self.running = False
        self.recording = False
        self.video_writer = None
        self.frame_lock = threading.Lock()
        self.latest_frame = None
        self.camera_index = 0
        self.timer_seconds = 0
        self.photo_count = 0
        self.video_count = 0
        self.rec_start_time = None
        self.flash_overlay = 0

        self._build_ui()
        self._start_camera(0)

    # ─── UI Construction ──────────────────────────────────────────────────────

    def _build_ui(self):
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.add(vbox)

        # ── Toolbar ──
        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        toolbar.set_name("toolbar")
        toolbar.set_margin_top(0)
        vbox.pack_start(toolbar, False, False, 0)

        title = Gtk.Label(label="◉ SNAPFRAME")
        title.set_name("title_label")
        toolbar.pack_start(title, False, False, 4)

        sep = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
        toolbar.pack_start(sep, False, False, 6)

        # Camera selector
        cam_lbl = Gtk.Label(label="Camera:")
        toolbar.pack_start(cam_lbl, False, False, 0)
        self.cam_combo = Gtk.ComboBoxText()
        for i in range(4):
            cap_test = cv2.VideoCapture(i)
            if cap_test.isOpened():
                self.cam_combo.append_text(f"Camera {i}")
                cap_test.release()
        self.cam_combo.set_active(0)
        self.cam_combo.connect("changed", self._on_cam_changed)
        toolbar.pack_start(self.cam_combo, False, False, 0)

        sep2 = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
        toolbar.pack_start(sep2, False, False, 6)

        # Resolution selector
        res_lbl = Gtk.Label(label="Res:")
        toolbar.pack_start(res_lbl, False, False, 0)
        self.res_combo = Gtk.ComboBoxText()
        for res in ["640×480", "1280×720", "1920×1080"]:
            self.res_combo.append_text(res)
        self.res_combo.set_active(1)
        self.res_combo.connect("changed", self._on_res_changed)
        toolbar.pack_start(self.res_combo, False, False, 0)

        sep3 = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
        toolbar.pack_start(sep3, False, False, 6)

        # Timer selector
        timer_lbl = Gtk.Label(label="Timer:")
        toolbar.pack_start(timer_lbl, False, False, 0)
        self.timer_combo = Gtk.ComboBoxText()
        for t in ["Off", "3s", "5s", "10s"]:
            self.timer_combo.append_text(t)
        self.timer_combo.set_active(0)
        toolbar.pack_start(self.timer_combo, False, False, 0)

        # Mirror toggle
        self.mirror_btn = Gtk.ToggleButton(label="⇄ Mirror")
        self.mirror_btn.set_active(True)
        toolbar.pack_start(self.mirror_btn, False, False, 4)

        # About button (right-aligned)
        spacer = Gtk.Box()
        toolbar.pack_start(spacer, True, True, 0)
        about_btn = Gtk.Button(label="ℹ About")
        about_btn.connect("clicked", self._show_about)
        toolbar.pack_end(about_btn, False, False, 0)

        # ── Camera View ──
        cam_frame = Gtk.AspectFrame(ratio=16/9, obey_child=False)
        cam_frame.set_name("cam_frame")
        cam_frame.set_shadow_type(Gtk.ShadowType.NONE)
        vbox.pack_start(cam_frame, True, True, 0)

        self.image_widget = Gtk.Image()
        cam_frame.add(self.image_widget)

        # ── Control Bar ──
        ctrl_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        ctrl_bar.set_margin_top(10)
        ctrl_bar.set_margin_bottom(10)
        ctrl_bar.set_halign(Gtk.Align.CENTER)
        vbox.pack_start(ctrl_bar, False, False, 0)

        # Snapshot
        self.shutter_btn = Gtk.Button(label="📷  Take Photo")
        self.shutter_btn.set_name("shutter_btn")
        self.shutter_btn.connect("clicked", self._take_photo)
        ctrl_bar.pack_start(self.shutter_btn, False, False, 0)

        # Record
        self.record_btn = Gtk.Button(label="⏺  Record Video")
        self.record_btn.set_name("record_btn")
        self.record_btn.connect("clicked", self._toggle_record)
        ctrl_bar.pack_start(self.record_btn, False, False, 0)

        # Open folder
        folder_btn = Gtk.Button(label="📁  Open Folder")
        folder_btn.connect("clicked", self._open_folder)
        ctrl_bar.pack_start(folder_btn, False, False, 0)

        # ── Status Bar ──
        self.status_label = Gtk.Label(label="Ready")
        self.status_label.set_name("statusbar")
        self.status_label.set_halign(Gtk.Align.START)
        self.status_label.set_margin_start(10)
        vbox.pack_start(self.status_label, False, False, 0)

        self.show_all()

    # ─── Camera Control ───────────────────────────────────────────────────────

    def _start_camera(self, index):
        if self.cap:
            self.running = False
            time.sleep(0.15)
            self.cap.release()

        self.cap = cv2.VideoCapture(index)
        if not self.cap.isOpened():
            self._set_status(f"⚠ Camera {index} not available")
            return

        res_map = {0: (640,480), 1: (1280,720), 2: (1920,1080)}
        w, h = res_map.get(self.res_combo.get_active(), (1280,720))
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, w)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, h)

        self.running = True
        t = threading.Thread(target=self._capture_loop, daemon=True)
        t.start()
        GLib.timeout_add(33, self._update_frame)   # ~30 fps UI update
        self._set_status(f"✓ Camera {index} active  ({w}×{h})")

    def _capture_loop(self):
        while self.running:
            ret, frame = self.cap.read()
            if ret:
                with self.frame_lock:
                    self.latest_frame = frame
            else:
                time.sleep(0.05)

    def _update_frame(self):
        if not self.running:
            return False

        with self.frame_lock:
            frame = self.latest_frame.copy() if self.latest_frame is not None else None

        if frame is None:
            return True

        if self.mirror_btn.get_active():
            frame = cv2.flip(frame, 1)

        # Draw REC indicator
        if self.recording:
            elapsed = int(time.time() - self.rec_start_time)
            mm, ss = divmod(elapsed, 60)
            rec_txt = f" ⏺ REC  {mm:02d}:{ss:02d}"
            cv2.circle(frame, (28, 28), 10, (0, 30, 220), -1)
            cv2.putText(frame, rec_txt, (42, 36),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255,255,255), 2)
            # Write frame
            if self.video_writer:
                self.video_writer.write(frame)

        # Flash overlay
        if self.flash_overlay > 0:
            overlay = np.full_like(frame, 255)
            alpha = min(self.flash_overlay / 8, 1.0)
            frame = cv2.addWeighted(overlay, alpha, frame, 1-alpha, 0)
            self.flash_overlay -= 1

        # Convert BGR→RGB for GTK
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        h, w, ch = rgb.shape
        pixbuf = GdkPixbuf.Pixbuf.new_from_data(
            rgb.tobytes(), GdkPixbuf.Colorspace.RGB,
            False, 8, w, h, w * ch
        )

        # Scale to widget size
        alloc = self.image_widget.get_allocation()
        if alloc.width > 1 and alloc.height > 1:
            scale = min(alloc.width / w, alloc.height / h)
            nw, nh = int(w * scale), int(h * scale)
            pixbuf = pixbuf.scale_simple(nw, nh, GdkPixbuf.InterpType.BILINEAR)

        self.image_widget.set_from_pixbuf(pixbuf)
        return True

    # ─── Photo ────────────────────────────────────────────────────────────────

    def _take_photo(self, *_):
        timer_map = {"Off": 0, "3s": 3, "5s": 5, "10s": 10}
        delay = timer_map.get(self.timer_combo.get_active_text(), 0)
        if delay:
            self._set_status(f"⏱ Timer: {delay}s …")
            GLib.timeout_add(delay * 1000, self._capture_photo)
        else:
            self._capture_photo()

    def _capture_photo(self, *_):
        with self.frame_lock:
            frame = self.latest_frame.copy() if self.latest_frame is not None else None
        if frame is None:
            self._set_status("⚠ No frame available")
            return False

        if self.mirror_btn.get_active():
            frame = cv2.flip(frame, 1)

        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        path = os.path.join(SAVE_DIR, f"snap_{ts}.jpg")
        cv2.imwrite(path, frame, [cv2.IMWRITE_JPEG_QUALITY, 95])
        self.photo_count += 1
        self.flash_overlay = 8
        self._set_status(f"✓ Photo saved → {path}   (total: {self.photo_count})")
        return False

    # ─── Video ────────────────────────────────────────────────────────────────

    def _toggle_record(self, *_):
        if not self.recording:
            self._start_recording()
        else:
            self._stop_recording()

    def _start_recording(self):
        with self.frame_lock:
            frame = self.latest_frame
        if frame is None:
            self._set_status("⚠ No frame to record")
            return

        h, w = frame.shape[:2]
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        path = os.path.join(VIDEO_DIR, f"video_{ts}.avi")
        fourcc = cv2.VideoWriter_fourcc(*"MJPG")
        self.video_writer = cv2.VideoWriter(path, fourcc, 25.0, (w, h))
        self.recording = True
        self.rec_start_time = time.time()
        self.record_btn.set_label("⏹  Stop Recording")
        self._set_status(f"⏺ Recording → {path}")

    def _stop_recording(self):
        self.recording = False
        if self.video_writer:
            self.video_writer.release()
            self.video_writer = None
        self.video_count += 1
        self.record_btn.set_label("⏺  Record Video")
        elapsed = int(time.time() - self.rec_start_time) if self.rec_start_time else 0
        mm, ss = divmod(elapsed, 60)
        self._set_status(f"✓ Video saved ({mm:02d}:{ss:02d})  (total: {self.video_count})")

    # ─── Helpers ──────────────────────────────────────────────────────────────

    def _on_cam_changed(self, combo):
        idx = combo.get_active()
        self._start_camera(idx)

    def _on_res_changed(self, combo):
        idx = self.cam_combo.get_active()
        self._start_camera(idx)

    def _open_folder(self, *_):
        os.system(f'xdg-open "{SAVE_DIR}" &')
        os.system(f'xdg-open "{VIDEO_DIR}" &')

    def _set_status(self, msg):
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        GLib.idle_add(self.status_label.set_text, f"[{ts}]  {msg}")

    def _show_about(self, *_):
        dialog = Gtk.AboutDialog(transient_for=self, modal=True)
        dialog.set_program_name("SnapFrame")
        dialog.set_version("1.0.0")
        dialog.set_comments("A sleek camera app for Linux.\nCapture photos and videos with ease.")
        dialog.set_license_type(Gtk.License.MIT_X11)
        dialog.set_authors(["SnapFrame Team"])
        if os.path.exists(ICON_PATH):
            pb = GdkPixbuf.Pixbuf.new_from_file_at_size(ICON_PATH, 64, 64)
            dialog.set_logo(pb)
        dialog.run()
        dialog.destroy()

    def do_destroy(self):
        self.running = False
        if self.recording:
            self._stop_recording()
        if self.cap:
            self.cap.release()
        Gtk.ApplicationWindow.do_destroy(self)


class SnapFrameApp(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="io.snapframe.app")

    def do_activate(self):
        win = SnapFrame(self)
        win.present()


if __name__ == "__main__":
    import sys
    app = SnapFrameApp()
    sys.exit(app.run(sys.argv))
