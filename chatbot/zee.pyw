"""Zee — a little desktop assistant that floats around your screen.

Start:  double-click zee.pyw   (or run:  pythonw zee.pyw)
  • Left-click Zee  -> open / close the chat
  • Drag Zee        -> move her
  • Right-click Zee -> movement options, themes, quit
In the chat:
  • Enter sends · Up/Down recalls what you typed · Esc closes
  • Tap a suggestion chip to ask quickly
  • Double-click any bubble to copy its text
  • ⚙ opens "Customize Zee": pick a theme, change colours, glass, see-through and text size
Your choices are saved in settings.json next to this file.
"""

import base64
import ctypes
import json
import math
import os
import queue
import random
import re
import shutil
import subprocess
import sys
import threading
import time
import unicodedata
import tkinter as tk
from collections import OrderedDict
from datetime import datetime
from pathlib import Path
from tkinter import colorchooser, filedialog, messagebox
from tkinter import font as tkfont

try:  # Pillow draws everything smoothly (anti-aliased) and opens JPG photos; without it Zee still works
    from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps, ImageTk
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
from bot import Chatbot  # noqa: E402

# Sharp drawing on high-DPI screens (must run before Tk starts).
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

SETTINGS_FILE = HERE / "settings.json"
TRANSPARENT = "#010203"  # this exact colour becomes see-through (around Zee's round body)
FRAME_MS = 33            # ~30 frames per second
ORBIT_SECONDS = 70       # time for one full lap around the screen
CHIPS = [("👋 Hi", "Hello!"), ("⏰ Time", "What time is it?"), ("📅 Date", "What day is it?"),
         ("😂 Joke", "Tell me a joke"), ("❓ Help", "Help")]

# ---------------------------------------------------------------- themes
# bg1/bg2: background gradient (top/bottom) · blob1/blob2: soft glowing lights behind the glass
# me/zee: bubble tint colours · accent: buttons · body: Zee's own colour
THEMES = {
    "Aurora Glass": dict(bg1="#1b1240", bg2="#0b2a4a", blob1="#7c5cff", blob2="#19c3d6", me="#8b6bff",
                         zee="#ffffff", accent="#8b6bff", ink="#f4f2ff", muted="#b5b0d6", body="#7c5cff"),
    "Ocean Glass": dict(bg1="#04283a", bg2="#03201f", blob1="#1fb6ff", blob2="#13e0b0", me="#169cc4",
                        zee="#ffffff", accent="#22c3e6", ink="#effbff", muted="#a6c9d3", body="#1fb6ff"),
    "Sunset Glass": dict(bg1="#3a0d2e", bg2="#4a1f0a", blob1="#ff5e8a", blob2="#ffa149", me="#ff5e8a",
                         zee="#ffffff", accent="#ff7a6b", ink="#fff4f1", muted="#e2b9b3", body="#ff6f91"),
    "Forest Glass": dict(bg1="#0a2a1a", bg2="#0f2420", blob1="#34d27b", blob2="#b6e35b", me="#2fb36d",
                         zee="#ffffff", accent="#34d27b", ink="#f0fff5", muted="#a9cdb7", body="#34c77b"),
    "Frost (light)": dict(bg1="#dfe7fb", bg2="#f3e3f1", blob1="#a8c0ff", blob2="#ffc3e1", me="#6a5cff",
                          zee="#ffffff", accent="#6a5cff", ink="#1d1b2e", muted="#6c6886", body="#7c5cff",
                          light=True),
    "Midnight (solid)": dict(bg1="#15131d", bg2="#15131d", blob1="", blob2="", me="#7c5cff", zee="#2b2740",
                             accent="#7c5cff", ink="#f1effa", muted="#8f8aa6", body="#7c5cff", solid=True),
}
COLOR_KEYS = [("accent", "Accent (buttons)"), ("me", "My bubbles"), ("zee", "Zee's bubbles"),
              ("bg1", "Background top"), ("bg2", "Background bottom"), ("blob1", "Glow light 1"),
              ("blob2", "Glow light 2"), ("body", "Zee's body")]
ICON_STYLES = ["Classic", "Kitty", "Bear", "Robot", "Ghost"]
DEFAULTS = {"theme": "Aurora Glass", "overrides": {}, "glass": 0.7, "see_through": 0.0, "font_size": 10,
            "icon_style": "Classic", "zee_photo": "", "my_photo": "", "font_family": "Segoe UI",
            "recent_emoji": [], "my_emoji": "", "voice_name": "", "voice_rate": 0, "speak_mode": "voice",
            "wallpaper": "", "wallpaper_dim": 0.3, "wallpaper_blur": 0,
            "text_zee": "", "text_me": "", "text_weight": "regular"}
# Text colour choices ("" = the theme's own colour)
TEXT_COLORS = [("", "Auto"), ("#ffffff", "White"), ("#f3eee2", "Cream"), ("#fff2a8", "Lemon"),
               ("#ffd27a", "Gold"), ("#ffc2dc", "Pink"), ("#c9f7e3", "Mint"), ("#bfe3ff", "Sky"),
               ("#d9ccff", "Lilac"), ("#1d1b2e", "Ink"), ("#000000", "Black")]
TEXT_WEIGHTS = [("regular", "Regular"), ("semibold", "Semibold"), ("bold", "Bold")]
WALLPAPER_PRESETS = [("bokeh", "Bokeh lights"), ("waves", "Soft waves"), ("stars", "Starry night")]
SPEAK_MODES = [("voice", "When I talk to her with the mic 🎤"), ("always", "Always read her replies aloud 🔊"),
               ("never", "Never (text only) 🔇")]
# Nice fonts to offer first (only the ones installed on this PC are shown)
FONT_CHOICES = ["Segoe UI", "Segoe UI Variable Text", "Calibri", "Arial", "Verdana", "Tahoma", "Trebuchet MS",
                "Georgia", "Cambria", "Candara", "Corbel", "Constantia", "Bahnschrift", "Consolas",
                "Comic Sans MS", "Ink Free", "Segoe Print", "Times New Roman"]
PHOTO_DIR = HERE / "photos"

T = {}     # the active theme (filled in by Zee.apply_theme)
LOOK = {}  # Zee's icon style and the profile photos (filled in by Zee.apply_theme)


def load_settings():
    data = dict(DEFAULTS)
    try:
        data.update(json.loads(SETTINGS_FILE.read_text(encoding="utf-8")))
    except Exception:
        pass
    if data["theme"] not in THEMES:
        data["theme"] = DEFAULTS["theme"]
    return data


def save_settings(data):
    try:
        SETTINGS_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except Exception:
        pass


# ---------------------------------------------------------------- colour helpers
def rgb(c):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def mix(top, under, a):
    """Colour of `top` laid over `under` at opacity a (0..1) — fakes transparency."""
    t, u = rgb(top), rgb(under)
    return "#%02x%02x%02x" % tuple(int(u[i] + (t[i] - u[i]) * a) for i in range(3))


def palette(th, glass, wall=False):
    """Work out every UI colour from a theme + the glass amount (0 = solid, 1 = very clear).
    wall=True: a wallpaper is behind the chat, so bubbles become denser frosted glass with text shadows."""
    P = _palette(th, glass)
    if wall and not P["solid"]:
        if P["light"]:
            P.update(zee_tint="#ffffff", zee_a=0.80 + (1 - glass) * 0.15, me_a=0.88 + (1 - glass) * 0.1)
        else:  # smoky dark glass: the wallpaper shows faintly, the words sit on a calm base
            P.update(zee_tint=mix("#000000", th["bg1"], 0.3), zee_a=0.62 + (1 - glass) * 0.3,
                     me_a=0.86 + (1 - glass) * 0.12)
        P["shadow"] = (255, 255, 255, 190) if P["light"] else (0, 0, 0, 175)
    return P


def with_text_prefs(P, st):
    """Add your chosen text colours and weight to a palette."""
    P.update(zee_text=st.get("text_zee") or "", me_text=st.get("text_me") or "",
             weight=st.get("text_weight") or "regular")
    return P


def _palette(th, glass):
    W, light = "#ffffff", th.get("light", False)
    mid = mix(th["bg1"], th["bg2"], 0.5)
    if th.get("blob1"):
        mid = mix(th["blob1"], mid, 0.15)
    if th.get("solid"):
        zee, me = th["zee"], th["me"]
    elif light:
        zee, me = mix(th["zee"], mid, 0.45 + (1 - glass) * 0.5), mix(th["me"], mid, 0.6 + (1 - glass) * 0.4)
    else:
        zee, me = mix(th["zee"], mid, 0.07 + (1 - glass) * 0.45), mix(th["me"], mid, 0.5 + (1 - glass) * 0.5)
    head = mix(W, th["bg1"], 0.55 if light else 0.07)
    foot = mix(W, th["bg2"], 0.35 if light else 0.03)
    return dict(
        mid=mid, zee=zee, me=me,
        zee_hot=mix("#000000" if light else W, zee, 0.06 if light else 0.08),
        me_hot=mix(W, me, 0.12),
        zee_edge=mix(W, zee, 0.7 if light else 0.22), me_edge=mix(W, me, 0.3),
        head=head, head_line=mix("#000000" if light else W, head, 0.08 if light else 0.12),
        foot=foot, chip=mix(W, foot, 0.65 if light else 0.08),
        chip_hot=mix(th["accent"], mix(W, foot, 0.65 if light else 0.08), 0.25),
        input=mix(W, foot, 0.8 if light else 0.06), input_line=mix("#000000" if light else W, foot, 0.12),
        # real see-through glass (used by the smooth Pillow renderer): tint colour + opacity
        zee_tint=th["zee"], me_tint=th["me"],
        zee_a=1.0 if th.get("solid") else (0.45 + (1 - glass) * 0.5 if light else 0.08 + (1 - glass) * 0.45),
        me_a=1.0 if th.get("solid") else (0.6 + (1 - glass) * 0.4 if light else 0.5 + (1 - glass) * 0.5),
        ink=th["ink"], muted=th["muted"], me_ink="#ffffff", accent=th["accent"],
        accent_hot=mix(W, th["accent"], 0.15), online="#2bb673" if light else "#5be3a8",
        solid=th.get("solid", False), light=light, shadow=None,
    )


def backdrop_pil(w, h, th):
    """Smooth glowing gradient (Pillow): soft blurred lights over a top-to-bottom gradient."""
    w, h = max(2, int(w)), max(2, int(h))
    sw, sh = max(2, w // 4), max(2, h // 4)
    mask = Image.linear_gradient("L").resize((sw, sh))
    base = Image.composite(Image.new("RGB", (sw, sh), th["bg2"]), Image.new("RGB", (sw, sh), th["bg1"]), mask)
    base = base.convert("RGBA")
    if th.get("blob1") and th.get("blob2"):
        layer = Image.new("RGBA", (sw, sh), rgb(th["blob1"]) + (0,))
        d = ImageDraw.Draw(layer)
        for fx, fy, fr, col, st in ((0.12, 0.18, 0.5, th["blob1"], 0.55), (0.95, 0.6, 0.55, th["blob2"], 0.45),
                                    (0.3, 1.02, 0.42, th["blob1"], 0.3)):
            cx, cy, r = fx * sw, fy * sh, fr * sw
            d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=rgb(col) + (int(255 * st),))
        layer = layer.filter(ImageFilter.GaussianBlur(radius=max(2, sw * 0.16)))
        base = Image.alpha_composite(base, layer)
    return base.convert("RGB").resize((w, h), Image.BICUBIC)


# ---------------------------------------------------------------- chat wallpapers
# Everything is painted at the window's real pixel size (or bigger, then shrunk with Lanczos),
# so wallpapers stay sharp on high-resolution / 4K screens with no stair-stepped edges.
_WALLS = {}


def _gradient(w, h, top, bottom):
    mask = Image.linear_gradient("L").resize((w, h), Image.BICUBIC)
    return Image.composite(Image.new("RGB", (w, h), bottom), Image.new("RGB", (w, h), top), mask).convert("RGBA")


def preset_wallpaper_pil(kind, w, h, th):
    """Built-in wallpapers drawn in the theme's colours at 2–3× size, then smoothly shrunk."""
    rnd = random.Random(7)
    c1, c2 = th.get("blob1") or th["accent"], th.get("blob2") or th["me"]
    if kind == "bokeh":
        k = 2
        W, H = w * k, h * k
        img = _gradient(W, H, th["bg1"], th["bg2"])
        for blur, count, size, alpha in ((W * 0.03, 10, (0.10, 0.22), (40, 80)),
                                         (W * 0.012, 16, (0.05, 0.12), (50, 100)),
                                         (W * 0.003, 22, (0.02, 0.06), (60, 130))):
            layer = Image.new("RGBA", (W, H), rgb(c1) + (0,))
            d = ImageDraw.Draw(layer)
            for _ in range(count):
                r = rnd.uniform(*size) * W
                x, y = rnd.uniform(-0.05, 1.05) * W, rnd.uniform(-0.05, 1.05) * H
                col = rgb(rnd.choice((c1, c2, th["accent"], "#ffffff")))
                a = rnd.randint(*alpha)
                d.ellipse((x - r, y - r, x + r, y + r), fill=col + (a,), outline=col + (min(255, a + 60),),
                          width=max(2, int(r * 0.06)))
            img = Image.alpha_composite(img, layer.filter(ImageFilter.GaussianBlur(blur)))
    elif kind == "waves":
        k = 3
        W, H = w * k, h * k
        img = _gradient(W, H, th["bg1"], th["bg2"])
        glow = Image.new("RGBA", (W, H), rgb(c1) + (0,))
        ImageDraw.Draw(glow).ellipse((-0.3 * W, -0.25 * H, 0.9 * W, 0.45 * H), fill=rgb(c1) + (90,))
        img = Image.alpha_composite(img, glow.filter(ImageFilter.GaussianBlur(W * 0.12)))
        for i in range(6):
            layer = Image.new("RGBA", (W, H), rgb(c2) + (0,))
            base_y = H * (0.42 + i * 0.1)
            amp, freq, phase = H * (0.035 + 0.01 * (i % 3)), rnd.uniform(1.2, 2.4), rnd.uniform(0, 6.28)
            pts = [(x, base_y + amp * math.sin(x / W * freq * 6.283 + phase)
                    + amp * 0.4 * math.sin(x / W * freq * 13 + phase * 2)) for x in range(0, W + 8, 8)]
            col = rgb(mix(c2 if i % 2 else c1, th["bg2"], 0.55 - i * 0.05))
            ImageDraw.Draw(layer).polygon(pts + [(W, H), (0, H)], fill=col + (95,))
            img = Image.alpha_composite(img, layer.filter(ImageFilter.GaussianBlur(k * 0.6)))
    else:  # stars
        k = 3
        W, H = w * k, h * k
        img = _gradient(W, H, mix("#000000", th["bg1"], 0.35), mix("#000000", th["bg2"], 0.2))
        glow = Image.new("RGBA", (W, H), rgb(c1) + (0,))
        gd = ImageDraw.Draw(glow)
        gd.ellipse((0.35 * W, -0.2 * H, 1.3 * W, 0.5 * H), fill=rgb(c1) + (85,))
        gd.ellipse((-0.4 * W, 0.55 * H, 0.6 * W, 1.25 * H), fill=rgb(c2) + (70,))
        img = Image.alpha_composite(img, glow.filter(ImageFilter.GaussianBlur(W * 0.14)))
        stars = Image.new("RGBA", (W, H), (255, 255, 255, 0))
        d = ImageDraw.Draw(stars)
        for _ in range(int(w * h / 900)):
            x, y, r = rnd.uniform(0, W), rnd.uniform(0, H), rnd.uniform(0.6, 1.9) * k
            d.ellipse((x - r, y - r, x + r, y + r), fill=(255, 255, 255, rnd.randint(110, 255)))
        halo = stars.filter(ImageFilter.GaussianBlur(k * 2.2))
        img = Image.alpha_composite(Image.alpha_composite(img, halo), stars)
    return img.convert("RGB").resize((w, h), Image.LANCZOS)


def wallpaper_pil(choice, w, h, th):
    """The chosen wallpaper at exactly w×h pixels (cover-cropped, high-quality resampling)."""
    if choice.startswith("preset:"):
        return preset_wallpaper_pil(choice.split(":", 1)[1], w, h, th)
    im = Image.open(choice)
    if im.format == "JPEG":
        im.draft("RGB", (w * 2, h * 2))  # decode big photos faster, still at least 2× the size needed
    im = ImageOps.exif_transpose(im).convert("RGB")
    return ImageOps.fit(im, (w, h), Image.LANCZOS, centering=(0.5, 0.5))


def chat_backdrop_pil(w, h, th, st):
    """What sits behind the chat bubbles: your wallpaper (dimmed/blurred as you like) or the theme glow."""
    choice = st.get("wallpaper") or ""
    w, h = int(w), int(h)
    if not choice or not HAS_PIL:
        return backdrop_pil(w, h, th)
    try:
        mtime = Path(choice).stat().st_mtime if not choice.startswith("preset:") else 0
    except OSError:
        return backdrop_pil(w, h, th)
    dim, blur = float(st.get("wallpaper_dim", 0.3)), float(st.get("wallpaper_blur", 0))
    key = (choice, mtime, w, h, dim, blur, th["bg1"], th["bg2"], th.get("blob1"), th.get("blob2"), th["accent"])
    if key not in _WALLS:
        try:
            im = wallpaper_pil(choice, w, h, th)
        except Exception:
            return backdrop_pil(w, h, th)
        if blur > 0:
            im = im.filter(ImageFilter.GaussianBlur(blur))
        if dim > 0:  # tint towards the theme's dark colour so bubbles and text stay easy to read
            im = Image.blend(im, Image.new("RGB", (w, h), th["bg1"]), dim)
        _WALLS.clear()  # keep only the current one in memory
        _WALLS[key] = im
    return _WALLS[key]


def make_backdrop(w, h, th, k=3):
    """Paint the glowing gradient that sits behind the glass."""
    if HAS_PIL:
        return ImageTk.PhotoImage(backdrop_pil(w, h, th))
    sw, sh = max(2, int(w // k)), max(2, int(h // k))
    c1, c2 = rgb(th["bg1"]), rgb(th["bg2"])
    blobs = []
    if th.get("blob1") and th.get("blob2"):
        blobs = [(0.12 * sw, 0.18 * sh, 0.65 * sw, rgb(th["blob1"]), 0.55),
                 (0.95 * sw, 0.6 * sh, 0.7 * sw, rgb(th["blob2"]), 0.45),
                 (0.3 * sw, 1.02 * sh, 0.55 * sw, rgb(th["blob1"]), 0.3)]
    rows = []
    for y in range(sh):
        t = y / (sh - 1)
        base = [c1[i] + (c2[i] - c1[i]) * t for i in range(3)]
        row = []
        for x in range(sw):
            r, g, b = base
            for bx, by, rad, col, st in blobs:
                d2 = ((x - bx) ** 2 + (y - by) ** 2) / (rad * rad)
                if d2 < 4:
                    wt = math.exp(-d2 * 1.6) * st
                    r += (col[0] - r) * wt
                    g += (col[1] - g) * wt
                    b += (col[2] - b) * wt
            row.append("#%02x%02x%02x" % (int(r), int(g), int(b)))
        rows.append("{" + " ".join(row) + "}")
    img = tk.PhotoImage(width=sw, height=sh)
    img.put(" ".join(rows))
    return img.zoom(k)


# ---------------------------------------------------------------- drawing helpers
def work_area():
    """Screen area without the taskbar: (left, top, right, bottom)."""
    try:
        from ctypes import wintypes
        rect = wintypes.RECT()
        ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(rect), 0)  # SPI_GETWORKAREA
        return rect.left, rect.top, rect.right, rect.bottom
    except Exception:
        return None


def round_corners(win):
    """Ask Windows 11 to round the window's corners (ignored on older Windows)."""
    try:
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id()) or win.winfo_id()
        pref = ctypes.c_int(2)  # DWMWCP_ROUND
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(pref), ctypes.sizeof(pref))
    except Exception:
        pass


def rounded_rect(c, x1, y1, x2, y2, r, **kw):
    r = max(1, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
           x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return c.create_polygon(pts, smooth=True, **kw)


# ---------------------------------------------------------------- profile photos
_PHOTO_CACHE = {}


def circle_photo(path, d):
    """Load a picture as a round d×d image (cached). Returns None if it can't be read."""
    d = max(8, int(d))
    try:
        key = (path, d, Path(path).stat().st_mtime)
    except OSError:
        return None
    if key in _PHOTO_CACHE:
        return _PHOTO_CACHE[key]
    img = None
    try:
        if HAS_PIL:
            im = Image.open(path).convert("RGBA")
            side = min(im.size)
            left, top = (im.width - side) // 2, (im.height - side) // 2
            big = d * 4  # draw the mask large, then shrink it, for smooth round edges
            im = im.crop((left, top, left + side, top + side)).resize((big, big), Image.LANCZOS)
            mask = Image.new("L", (big, big), 0)
            ImageDraw.Draw(mask).ellipse((0, 0, big - 1, big - 1), fill=255)
            im.putalpha(mask)
            img = ImageTk.PhotoImage(im.resize((d, d), Image.LANCZOS))
        else:  # PNG / GIF with plain Tk: shrink by whole steps, crop the middle, cut a circle
            src = tk.PhotoImage(file=path)
            k = max(1, min(src.width(), src.height()) // d)
            small = src.subsample(k) if k > 1 else src
            if min(small.width(), small.height()) < d:
                small = small.zoom(math.ceil(d / min(small.width(), small.height())))
            x0, y0 = (small.width() - d) // 2, (small.height() - d) // 2
            img = small.copy(from_coords=(x0, y0, x0 + d, y0 + d))
            r = d / 2
            for y in range(d):
                for x in range(d):
                    if (x + 0.5 - r) ** 2 + (y + 0.5 - r) ** 2 > r * r:
                        img.transparency_set(x, y, True)
    except Exception:
        img = None
    _PHOTO_CACHE[key] = img
    return img


def draw_photo(c, cx, cy, R, path, tags=()):
    """Round profile photo with a white ring. Returns False if the photo can't be shown."""
    if not path:
        return False
    if HAS_PIL:
        img = face_tk(R, (0, 0), False, False, None, True, None, photo_override=path)
        if img is None:
            return False
        keep(c, img)
        c.create_image(cx, cy, image=img, tags=tags)
        return True
    img = circle_photo(path, R * 2)
    if img is None:
        return False
    c.create_image(cx, cy, image=img, tags=tags)
    c.create_oval(cx - R, cy - R, cx + R, cy + R, outline="#ffffff", width=max(1, R * 0.08), tags=tags)
    return True


# ---------------------------------------------------------------- smooth (anti-aliased) rendering
# Tk draws curves without smoothing, which gives jagged, dotted-looking edges. Instead, every
# shape is painted with Pillow at 3–4× size and scaled down, then shown as an image.
FLOAT_EDGE = "#2a2440"     # colour the floating icon's outer edge is smoothed against
_FACES = OrderedDict()     # recently drawn Zee faces (limited size)
_SHAPES = {}               # bubbles, buttons, pills, cards


def keep(widget, img):
    """Hold a reference so Tk doesn't drop an image that's still on screen."""
    widget.__dict__.setdefault("_zee_images", set()).add(img)


def rgba(c, a=255):
    return tuple(c) if isinstance(c, tuple) else rgb(c) + (int(a),)


def smooth_points(pts, steps=10):
    """Same curve Tk uses for smooth=True polygons (quadratic splines through midpoints)."""
    P = [(pts[i], pts[i + 1]) for i in range(0, len(pts) - 1, 2)]
    n, out = len(P), []
    for i in range(n):
        a, b, c = P[i], P[(i + 1) % n], P[(i + 2) % n]
        m0 = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        m1 = ((b[0] + c[0]) / 2, (b[1] + c[1]) / 2)
        for k in range(steps):
            t = k / steps
            out += [(1 - t) ** 2 * m0[0] + 2 * (1 - t) * t * b[0] + t * t * m1[0],
                    (1 - t) ** 2 * m0[1] + 2 * (1 - t) * t * b[1] + t * t * m1[1]]
    return out


class PilCanvas:
    """Looks like a Tk canvas to the icon-style functions, but paints smoothly with Pillow."""

    def __init__(self, size, ss=4):
        self.size, self.ss = int(size), ss
        self.img = Image.new("RGBA", (self.size * ss, self.size * ss), (255, 255, 255, 0))
        self.d = ImageDraw.Draw(self.img)

    @staticmethod
    def _flat(args):
        return list(args[0]) if len(args) == 1 and isinstance(args[0], (list, tuple)) else list(args)

    def _w(self, width):
        return max(1, int(round(float(width) * self.ss)))

    def _box(self, x1, y1, x2, y2, grow=0.0):
        s = self.ss
        return [x1 * s - grow, y1 * s - grow, x2 * s + grow, y2 * s + grow]

    def create_oval(self, x1, y1, x2, y2, fill="", outline="", width=1, **_):
        w = self._w(width) if outline else 0
        self.d.ellipse(self._box(x1, y1, x2, y2, w / 2), fill=fill or None, outline=outline or None, width=w)

    def create_rectangle(self, x1, y1, x2, y2, fill="", outline="", width=1, **_):
        w = self._w(width) if outline else 0
        self.d.rectangle(self._box(x1, y1, x2, y2, w / 2), fill=fill or None, outline=outline or None, width=w)

    def create_polygon(self, *args, fill="", outline="", width=1, smooth=False, **_):
        pts = self._flat(args)
        if smooth:
            pts = smooth_points(pts)
        xy = [(pts[i] * self.ss, pts[i + 1] * self.ss) for i in range(0, len(pts) - 1, 2)]
        if fill:
            self.d.polygon(xy, fill=fill)
        if outline:
            self.d.line(xy + [xy[0], xy[1]], fill=outline, width=self._w(width), joint="curve")

    def create_line(self, *args, fill="black", width=1, capstyle="", **_):
        pts = self._flat(args)
        xy = [(pts[i] * self.ss, pts[i + 1] * self.ss) for i in range(0, len(pts) - 1, 2)]
        w = self._w(width)
        self.d.line(xy, fill=fill, width=w, joint="curve")
        if capstyle == "round":
            for x, y in (xy[0], xy[-1]):
                self.d.ellipse((x - w / 2, y - w / 2, x + w / 2, y + w / 2), fill=fill)

    def create_arc(self, x1, y1, x2, y2, start=0, extent=90, outline="black", width=1, **_):
        w = self._w(width)
        s0 = (-(start + extent)) % 360  # Tk turns anticlockwise, Pillow clockwise
        self.d.arc(self._box(x1, y1, x2, y2, w / 2), s0, s0 + extent, fill=outline, width=w)

    def paste(self, im, cx, cy):
        """Paste a Pillow image (already at the big size) centred on (cx, cy)."""
        self.img.alpha_composite(im, (int(cx * self.ss - im.width / 2), int(cy * self.ss - im.height / 2)))

    def result(self):
        return self.img.resize((self.size, self.size), Image.LANCZOS)


def photo_ring_pil(path, d, ring):
    """Round photo d×d px with a white ring (drawn big; PilCanvas shrinks it smoothly)."""
    try:
        im = Image.open(path).convert("RGBA")
    except Exception:
        return None
    side = min(im.size)
    left, top = (im.width - side) // 2, (im.height - side) // 2
    im = im.crop((left, top, left + side, top + side)).resize((d, d), Image.LANCZOS)
    mask = Image.new("L", (d, d), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, d - 1, d - 1), fill=255)
    im.putalpha(mask)
    ImageDraw.Draw(im).ellipse((0, 0, d - 1, d - 1), outline=(255, 255, 255, 255), width=max(1, int(ring)))
    return im


def flatten_edges(im, edge):
    """For the see-through floating window: no half-transparent pixels, smooth edge against `edge`."""
    bg = Image.new("RGBA", im.size, rgba(edge))
    out = Image.alpha_composite(bg, im)
    out.putalpha(im.getchannel("A").point(lambda v: 255 if v >= 100 else 0))
    return out


def face_tk(R, look, blink, talking, style, use_photo, key_bg, photo_override=None):
    """Zee (or a profile photo) as a smooth image. Recently used frames are cached."""
    R = max(4, int(round(R)))
    style = style or LOOK.get("style", "Classic")  # resolve now so the cache knows which style it holds
    photo = photo_override or (LOOK.get("zee_photo", "") if use_photo else "")
    try:
        mtime = Path(photo).stat().st_mtime if photo else 0
    except OSError:
        photo, mtime = "", 0
    lk = (round(look[0], 1), round(look[1], 1))
    key = (R, lk, blink, talking, style, photo, mtime, T.get("body"), key_bg)
    if key in _FACES:
        _FACES.move_to_end(key)
        return _FACES[key]
    pad = int(R * 0.32) + 3
    pc = PilCanvas(2 * (R + pad))
    cx = cy = R + pad
    drew = False
    if photo:
        im = photo_ring_pil(photo, 2 * R * pc.ss, R * 0.08 * pc.ss)
        if im is not None:
            pc.paste(im, cx, cy)
            drew = True
            if talking and not photo_override:
                d = R * 0.2
                pc.create_oval(cx + R * 0.55, cy - R * 0.95, cx + R * 0.55 + d * 2, cy - R * 0.95 + d * 2,
                               fill="#5be3a8", outline="#ffffff", width=1)
        elif photo_override:
            return None
    if not drew:
        STYLE_DRAWERS.get(style or LOOK.get("style", "Classic"), style_classic)(
            pc, cx, cy, R, T.get("body", "#7c5cff"), lk, blink, talking, ())
    im = pc.result()
    if key_bg:
        im = flatten_edges(im, key_bg)
    img = ImageTk.PhotoImage(im)
    _FACES[key] = img
    if len(_FACES) > 300:
        _FACES.popitem(last=False)
    return img


def rrect_pil(w, h, r, fill, outline=None, ow=1.0, ss=3):
    """Smooth rounded rectangle as a Pillow RGBA image."""
    w, h = max(2, int(round(w))), max(2, int(round(h)))
    W, H = w * ss, h * ss
    fill = rgba(fill)
    im = Image.new("RGBA", (W, H), fill[:3] + (0,))
    rad = max(1, min(int(r * ss), (min(W, H) - 1) // 2))
    ImageDraw.Draw(im).rounded_rectangle((0, 0, W - 1, H - 1), radius=rad, fill=fill,
                                         outline=rgba(outline) if outline else None,
                                         width=max(1, int(round(ow * ss))) if outline else 0)
    return im.resize((w, h), Image.LANCZOS)


def rrect_tk(w, h, r, fill, outline=None, ow=1.0):
    key = ("rrect", int(round(w)), int(round(h)), round(r, 1), rgba(fill), rgba(outline) if outline else None, ow)
    if key not in _SHAPES:
        _SHAPES[key] = ImageTk.PhotoImage(rrect_pil(w, h, r, fill, outline, ow))
    return _SHAPES[key]


def pill_tk(w, h, fill):
    return rrect_tk(w, h, min(w, h) / 2, fill)


def bubble_pil(w, h, r, P, mine, hot=False):
    """A chat bubble made of glass: see-through tint, bright thin edge, soft shine at the top."""
    w, h = max(4, int(round(w))), max(4, int(round(h)))
    if P["solid"]:
        col = (P["me_hot"] if hot else P["me"]) if mine else (P["zee_hot"] if hot else P["zee"])
        return rrect_pil(w, h, r, col)
    a = min(1.0, (P["me_a"] if mine else P["zee_a"]) + (0.1 if hot else 0))
    tint = P["me_tint"] if mine else P["zee_tint"]
    edge_a = 0.85 if P["light"] else (0.34 if mine else 0.26)
    im = rrect_pil(w, h, r, rgba(tint, 255 * a), (255, 255, 255, int(255 * edge_a)), 1.1)
    sw, sh = max(2, w - 4), max(2, int(h * 0.5))
    sheen = rrect_pil(sw, sh, max(1, r - 2), (255, 255, 255, int(255 * (0.5 if P["light"] else 0.16))))
    fade = ImageOps.invert(Image.linear_gradient("L").resize((sw, sh)))
    sheen.putalpha(ImageChops.multiply(sheen.getchannel("A"), fade))
    im.alpha_composite(sheen, (2, 1))
    return im


def bubble_tk(w, h, r, P, mine, hot=False):
    key = ("bubble", int(round(w)), int(round(h)), round(r, 1), mine, hot, P["me_tint"], P["zee_tint"],
           P["me_a"], P["zee_a"], P["solid"], P["light"], P["me"], P["zee"])
    if key not in _SHAPES:
        _SHAPES[key] = ImageTk.PhotoImage(bubble_pil(w, h, r, P, mine, hot))
    return _SHAPES[key]


def card_tk(cw, ch, th, s):
    """Theme preview card: the theme's backdrop with two little glass bubbles."""
    key = ("card", cw, ch, tuple(sorted((k, str(v)) for k, v in th.items())))
    if key not in _SHAPES:
        tp = palette(th, 0.7)
        im = backdrop_pil(cw, ch, th).convert("RGBA")
        im.alpha_composite(bubble_pil(44 * s, 14 * s, 7 * s, tp, False), (int(8 * s), int(10 * s)))
        im.alpha_composite(bubble_pil(42 * s, 14 * s, 7 * s, tp, True), (int(cw - 50 * s), int(30 * s)))
        _SHAPES[key] = ImageTk.PhotoImage(im)
    return _SHAPES[key]


# ---------------------------------------------------------------- colour emoji + message text
# Tk can only show emoji in black-and-white, so messages are drawn with Pillow, using
# Windows 11's built-in colour emoji font (Microsoft's Fluent emoji, "Segoe UI Emoji").
FONT_DIR = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
EMOJI_FONT_FILE = FONT_DIR / "seguiemj.ttf"
HAS_EMOJI = HAS_PIL and EMOJI_FONT_FILE.exists()
_EMOJI_CHARS = ("\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\u2300-\u23FF\u2190-\u21FF\u25A0-\u25FF"
                "\u2934\u2935\u3030\u303D\u3297\u3299\u00A9\u00AE\u2122\u2139\u203C\u2049\u24C2")
EMOJI_RE = re.compile(
    "[\U0001F1E6-\U0001F1FF]{2}"                      # flags
    "|[#*0-9]\uFE0F?\u20E3"                            # keycaps
    f"|[{_EMOJI_CHARS}][\uFE0F\U0001F3FB-\U0001F3FF]*"
    f"(?:\u200D[{_EMOJI_CHARS}][\uFE0F\U0001F3FB-\U0001F3FF]*)*")
SKIN_TONES = "".join(chr(c) for c in range(0x1F3FB, 0x1F400))
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp"}
RISKY_EXTS = {".exe", ".bat", ".cmd", ".com", ".msi", ".ps1", ".vbs", ".js", ".jse", ".wsf", ".scr", ".lnk",
              ".jar", ".reg", ".hta", ".cpl", ".pif"}

# Emoji picker collection: (tab icon, name, emoji). Only emoji that draw cleanly are listed.
EMOJI_SETS = [
    ("😀", "Smileys", "😀😃😄😁😆😅🤣😂🙂🙃😉😊😇🥰😍🤩😘😗😚😙🥲😋😛😜🤪😝🤑🤗🤭🤫🤔🤐🤨😐😑😶😏😒🙄😬🤥😌"
                      "😔😪🤤😴😷🤒🤕🤢🤮🤧🥵🥶🥴😵🤯🤠🥳🥸😎🤓🧐😕😟🙁😮😯😲😳🥺😦😧😨😰😥😢😭😱😖😣"
                      "😞😓😩😫🥱😤😡😠🤬😈👿💀💩🤡👹👺👻👽👾🤖😺😸😹😻😼😽🙀😿😾💋💌💘💝💖💗💓💞💕"),
    ("👋", "People", "👋🤚🖐✋🖖👌🤌🤏✌🤞🤟🤘🤙👈👉👆👇☝👍👎✊👊🤛🤜👏🙌👐🤲🤝🙏✍💅🤳💪🦾🦵🦶👂🦻👃"
                     "🧠🦷🦴👀👁👅👄👶🧒👦👧🧑👱👨🧔👩🧓👴👵🙍🙎🙅🙆💁🙋🧏🙇🤦🤷👮🕵💂🥷👷🤴👸👳👲🧕"
                     "🤵👰🤰🤱👼🎅🤶🦸🦹🧙🧚🧛🧜🧝🧞🧟💆💇🚶🧍🧎🏃💃🕺👯🧖🧘🛀🛌👭👫👬💏💑👪"),
    ("🐶", "Animals & nature", "🐶🐱🐭🐹🐰🦊🐻🐼🐨🐯🦁🐮🐷🐽🐸🐵🙈🙉🙊🐒🐔🐧🐦🐤🐣🐥🦆🦅🦉🦇🐺🐗🐴🦄🐝🐛🦋🐌"
                               "🐞🐜🦟🦗🕷🦂🐢🐍🦎🦖🦕🐙🦑🦐🦞🦀🐡🐠🐟🐬🐳🐋🦈🐊🐅🐆🦓🦍🦧🐘🦛🦏🐪🐫🦒🦘🐃"
                               "🐂🐄🐎🐖🐏🐑🦙🐐🦌🐕🐩🦮🐈🐓🦃🦚🦜🦢🦩🕊🐇🦝🦨🦡🦦🦥🐁🐀🐿🦔🌵🎄🌲🌳🌴🌱🌿"
                               "☘🍀🎍🎋🍃🍂🍁🍄🐚🌾💐🌷🌹🥀🌺🌸🌼🌻🌞🌝🌛🌜🌚🌕🌗🌑🌙🌎🌍🌏🪐💫⭐🌟✨⚡☄💥"
                               "🔥🌪🌈☀🌤⛅🌥☁🌦🌧⛈🌩🌨❄☃⛄🌬💨💧💦☔☂🌊🌫"),
    ("🍔", "Food & drink", "🍏🍎🍐🍊🍋🍌🍉🍇🍓🫐🍈🍒🍑🥭🍍🥥🥝🍅🍆🥑🥦🥬🥒🌶🫑🌽🥕🫒🧄🧅🥔🍠🥐🥯🍞🥖🥨🧀🥚"
                           "🍳🧈🥞🧇🥓🥩🍗🍖🌭🍔🍟🍕🫓🥪🥙🧆🌮🌯🫔🥗🥘🫕🥫🍝🍜🍲🍛🍣🍱🥟🦪🍤🍙🍚🍘🍥🥠"
                           "🥮🍢🍡🍧🍨🍦🥧🧁🍰🎂🍮🍭🍬🍫🍿🍩🍪🌰🥜🍯🥛🍼🫖☕🍵🧃🥤🧋🍶🍺🍻🥂🍷🥃🍸🍹🧉"
                           "🍾🧊🥄🍴🍽🥣🥡🥢🧂"),
    ("⚽", "Activities", "⚽🏀🏈⚾🥎🎾🏐🏉🥏🎱🪀🏓🏸🏒🏑🥍🏏🪃🥅⛳🪁🏹🎣🤿🥊🥋🎽🛹🛼🛷⛸🥌🎿🎯🎮🕹🎰🎲🧩"
                         "🧸🪅🪆♟🎭🖼🎨🧵🪡🧶🪢🎤🎧🎼🎹🥁🪘🎷🎺🪗🎸🪕🎻🎬🏆🥇🥈🥉🏅🎖🏵🎗🎫🎟🎪🎉🎊🎈🎁🎀"),
    ("🚗", "Travel & places", "🚗🚕🚙🚌🚎🏎🚓🚑🚒🚐🛻🚚🚛🚜🛴🚲🛵🏍🛺🚨🚔🚍🚘🚖🚡🚠🚟🚃🚋🚞🚝🚄🚅🚈🚂🚆🚇"
                              "🚊🚉✈🛫🛬🛩💺🛰🚀🛸🚁🛶⛵🚤🛥🛳⛴🚢⚓⛽🚧🚦🚥🚏🗺🗿🗽🗼🏰🏯🏟🎡🎢🎠⛲⛱🏖🏝"
                              "🏜🌋⛰🏔🗻🏕⛺🛖🏠🏡🏘🏚🏗🏭🏢🏬🏣🏤🏥🏦🏨🏪🏫🏩💒🏛⛪🕌🕍🛕🕋⛩🌅🌄🌠🎇🎆🌇"
                              "🌆🏙🌃🌌🌉🌁"),
    ("💡", "Objects", "⌚📱📲💻⌨🖥🖨🖱🖲💽💾💿📀📼📷📸📹🎥📽🎞📞☎📟📠📺📻🎙🎚🎛🧭⏱⏲⏰🕰⌛⏳📡🔋🔌💡"
                      "🔦🕯🪔🧯💸💵💴💶💷🪙💰💳💎⚖🪜🧰🪛🔧🔨⚒🛠⛏🪚🔩⚙🧱⛓🧲💣🧨🪓🔪🗡⚔🛡⚰🏺🔮📿🧿"
                      "💈⚗🔭🔬🩹🩺💊💉🩸🧬🦠🧫🧪🌡🧹🧺🧻🚽🚰🚿🛁🧼🪥🧽🧴🛎🔑🗝🚪🪑🛋🛏🪞🪟🛍🛒🪄🎏🎎"
                      "🏮🎐🧧✉📩📨📧📥📤📦🏷📪📫📬📭📮📯📜📃📄📑🧾📊📈📉🗒🗓📆📅🗑📇🗃🗳🗄📋📁📂🗂"
                      "🗞📰📓📔📒📕📗📘📙📚📖🔖🧷🔗📎🖇📐📏🧮📌📍✂🖊🖋✒🖌🖍📝✏🔍🔎🔏🔐🔒🔓"),
    ("❤", "Symbols", "❤🧡💛💚💙💜🖤🤍🤎💔❣💟☮✝☪🕉☸✡🔯☯☦🛐⛎♈♉♊♋♌♍♎♏♐♑♒♓🆔⚛☢☣📴📳✴🆚💮"
                     "🅰🅱🆎🆑🅾🆘❌⭕🛑⛔📛🚫💯💢♨🚷🚯🚳🚱🔞📵🚭❗❕❓❔‼⁉🔅🔆〽⚠🚸🔱⚜🔰♻✅💹❇✳❎🌐💠"
                     "Ⓜ🌀💤🏧🚾♿🅿🛂🛃🛄🛅🚹🚺🚼🚻🚮🎦📶🔣ℹ🔤🔡🔠🆖🆗🆙🆒🆕🆓🔟🔢▶⏸⏯⏹⏺⏭⏮⏩⏪⏫"
                     "⏬◀🔼🔽➡⬅⬆⬇↗↘↙↖↕↔↪↩⤴⤵🔀🔁🔂🔄🔃🎵🎶➕➖➗✖♾💲💱™©®〰➰➿🔚🔙🔛🔝🔜✔☑"
                     "🔘🔴🟠🟡🟢🔵🟣⚫⚪🟤🔺🔻🔸🔹🔶🔷🔳🔲▪▫◾◽◼◻🟥🟧🟨🟩🟦🟪⬛⬜🟫🔈🔇🔉🔊🔔🔕📣📢💬"
                     "💭🗯♠♣♥♦🃏🎴🀄🕐🕑🕒🕓🕔🕕🕖🕗🕘🕙🕚🕛"),
]
FILE_ICONS = [({".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".svg", ".heic"}, "🖼"),
              ({".pdf"}, "📕"), ({".doc", ".docx", ".txt", ".rtf", ".odt", ".md"}, "📝"),
              ({".xls", ".xlsx", ".csv", ".ods"}, "📊"), ({".ppt", ".pptx", ".odp", ".key"}, "📽"),
              ({".zip", ".rar", ".7z", ".tar", ".gz"}, "📦"), ({".mp3", ".wav", ".m4a", ".flac", ".ogg", ".aac"}, "🎵"),
              ({".mp4", ".mov", ".avi", ".mkv", ".webm", ".wmv"}, "🎬"),
              ({".py", ".pyw", ".java", ".js", ".ts", ".html", ".css", ".c", ".cpp", ".cs", ".json", ".xml"}, "💻"),
              ({".exe", ".msi", ".bat", ".cmd", ".ps1"}, "⚙")]
IMAGE_REPLIES = ["Nice picture! 📸 I can't look inside photos yet, but it's saved here in our chat. Click it to open.",
                 "Picha nzuri sana! 😍 Click it any time to see it full size.",
                 "Ooh, a photo! 🖼️ Thanks for sharing. Click it to open it."]
FILE_REPLIES = ["Got your file “{name}” 📎 ({size}). Click it to open.",
                "Nimepokea faili “{name}” 👍 ({size}). Click the card to open it.",
                "Thanks! “{name}” is here in our chat ({size}). 📂"]


def human_size(n):
    for unit in ("bytes", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "bytes" else f"{n:.1f} {unit}"
        n /= 1024


def file_icon(path):
    ext = Path(path).suffix.lower()
    return next((icon for exts, icon in FILE_ICONS if ext in exts), "📄")


def emoji_base(cluster):
    """Without a text shaper, combined emoji can't merge; keep the first part, drop modifiers."""
    if "\u20E3" in cluster or "\U0001F1E6" <= cluster[0] <= "\U0001F1FF":
        return cluster.replace("\uFE0F", "")
    base = cluster.split("\u200D")[0]
    return "".join(ch for ch in base if ch not in "\uFE0F\uFE0E" and ch not in SKIN_TONES) or cluster[0]


def emoji_name(e):
    try:
        return unicodedata.name(e[0]).lower()
    except ValueError:
        return ""


_FONT_FILES = None
_PIL_FONTS = {}


def font_files():
    """Map installed font names to their files (from the Windows registry)."""
    global _FONT_FILES
    if _FONT_FILES is None:
        _FONT_FILES = {}
        try:
            import winreg
            for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                try:
                    key = winreg.OpenKey(root, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts")
                except OSError:
                    continue
                i = 0
                while True:
                    try:
                        name, file, _ = winreg.EnumValue(key, i)
                    except OSError:
                        break
                    i += 1
                    path = Path(str(file))
                    if not path.is_absolute():
                        path = FONT_DIR / path
                    clean = re.sub(r"\s*\((TrueType|OpenType)\)\s*$", "", str(name))
                    for part in clean.split(" & "):
                        _FONT_FILES.setdefault(part.strip().lower(), str(path))
        except Exception:
            pass
    return _FONT_FILES


def pil_font(family, px, bold=False, weight="regular"):
    """The font file for `family` at px pixels; weight: regular, semibold or bold (falls back gracefully)."""
    if bold:
        weight = "bold"
    key = (family, px, weight)
    if key not in _PIL_FONTS:
        files, font = font_files(), None
        heavier = {"bold": [f"{family} bold", f"{family} semibold"],
                   "semibold": [f"{family} semibold", f"{family} medium", f"{family} demibold",
                                f"{family} semibold regular"]}.get(weight, [])
        names = heavier + [family, f"{family} regular", "segoe ui", "arial"]
        for n in names:
            path = files.get(n.lower())
            if path:
                try:
                    font = ImageFont.truetype(path, px)
                    break
                except OSError:
                    pass
        _PIL_FONTS[key] = font or ImageFont.load_default(px)
    return _PIL_FONTS[key]


def emoji_font(px):
    key = ("emoji", px)
    if key not in _PIL_FONTS:
        _PIL_FONTS[key] = ImageFont.truetype(str(EMOJI_FONT_FILE), px)
    return _PIL_FONTS[key]


def text_runs(text):
    """Split text into (is_emoji, piece) runs."""
    out, pos = [], 0
    if HAS_EMOJI:
        for m in EMOJI_RE.finditer(text):
            if m.start() > pos:
                out.append((False, text[pos:m.start()]))
            out.append((True, emoji_base(m.group())))
            pos = m.end()
    if pos < len(text):
        out.append((False, text[pos:]))
    return out


def is_big_emoji(text):
    """1–3 emoji on their own are shown large without a bubble (like on phones)."""
    runs = [r for r in text_runs(text.strip()) if not (not r[0] and r[1].isspace())]
    return HAS_EMOJI and 0 < len(runs) <= 3 and all(is_e for is_e, _ in runs)


def layout_text(text, family, px, maxw, emoji_scale=1.18, bold=False, weight="regular"):
    """Word-wrap text + emoji into lines that fit maxw pixels."""
    font = pil_font(family, px, bold, weight)
    epx = max(8, round(px * emoji_scale))
    efont = emoji_font(epx) if HAS_EMOJI else font
    asc, desc = font.getmetrics()
    tokens = []
    for is_e, run in text_runs(text):
        if is_e:
            tokens.append(("e", run, efont.getlength(run)))
            continue
        for part in re.findall(r"\n|[^\S\n]+|\S+", run):
            if part == "\n":
                tokens.append(("nl", "", 0))
            elif part.isspace():
                tokens.append(("sp", part, font.getlength(part)))
            else:
                w = font.getlength(part)
                if w <= maxw:
                    tokens.append(("t", part, w))
                else:  # a very long word: break it into pieces that fit
                    chunk = ""
                    for ch in part:
                        if chunk and font.getlength(chunk + ch) > maxw:
                            tokens.append(("t", chunk, font.getlength(chunk)))
                            chunk = ""
                        chunk += ch
                    if chunk:
                        tokens.append(("t", chunk, font.getlength(chunk)))
    lines, widths = [[]], [0.0]
    for kind, s_, w in tokens:
        if kind == "nl":
            lines.append([])
            widths.append(0.0)
            continue
        if kind == "sp" and not lines[-1]:
            continue
        if kind != "sp" and lines[-1] and widths[-1] + w > maxw:
            while lines[-1] and lines[-1][-1][0] == "sp":
                widths[-1] -= lines[-1].pop()[2]
            lines.append([])
            widths.append(0.0)
        lines[-1].append((kind, s_, w))
        widths[-1] += w
    for i, line in enumerate(lines):
        while line and line[-1][0] == "sp":
            widths[i] -= line.pop()[2]
    ebox = efont.getbbox("😀", anchor="ls") if HAS_EMOJI else (0, -asc, 0, desc)
    e_h = ebox[3] - ebox[1]
    heights = [max(asc + desc, e_h + 2 if any(k == "e" for k, _, _ in ln) else 0) for ln in lines]
    gap = round(px * 0.22)
    return dict(lines=lines, heights=heights, gap=gap, font=font, efont=efont, asc=asc, desc=desc,
                e_drop=((-asc + desc) / 2) - (ebox[1] + ebox[3]) / 2,
                width=math.ceil(max(widths) if widths else 0),
                height=math.ceil(sum(heights) + gap * (len(lines) - 1)))


def draw_layout(im, x, y, L, color, text_only=False, stroke=0, stroke_fill=None):
    d = ImageDraw.Draw(im)
    top = y
    for line, lh in zip(L["lines"], L["heights"]):
        base = round(top + (lh - (L["asc"] + L["desc"])) / 2 + L["asc"])  # whole pixels = crisp letters
        cx = x
        for kind, s_, w in line:
            if kind == "e":
                if not text_only:
                    d.text((round(cx), base + round(L["e_drop"])), s_, font=L["efont"], embedded_color=True,
                           anchor="ls")
            elif kind == "t":
                d.text((round(cx), base), s_, font=L["font"], fill=color, anchor="ls",
                       stroke_width=stroke, stroke_fill=stroke_fill)
            cx += w
        top += lh + L["gap"]


def luminance(c):
    def lin(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(v) for v in rgb(c))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    """WCAG contrast ratio between two colours (1 = same, 21 = black on white; 4.5+ reads well)."""
    la, lb = luminance(a), luminance(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def bubble_colour(P, mine):
    """Roughly what colour a bubble looks like on screen (its glass tint over the background)."""
    if P["solid"]:
        return P["me"] if mine else P["zee"]
    tint, a = (P["me_tint"], P["me_a"]) if mine else (P["zee_tint"], P["zee_a"])
    return mix(tint, P["mid"], min(1.0, a))


def text_colour(P, mine):
    return P.get("me_text" if mine else "zee_text") or (P["me_ink"] if mine else P["ink"])


def text_px(pt, s):
    return max(8, round(pt * 96 * s / 72))


def message_pil(text, P, mine, hot, family, pt, s, maxw, bx, by, r):
    """A whole chat message (glass bubble + text + colour emoji) as one smooth image."""
    px = text_px(pt, s)
    if is_big_emoji(text):
        L = layout_text(text.strip(), family, px, maxw, emoji_scale=2.6)
        im = Image.new("RGBA", (L["width"] + 8, L["height"] + 8), (255, 255, 255, 0))
        draw_layout(im, 4, 4, L, rgba(P["ink"]))
        return im
    L = layout_text(text, family, px, maxw - 2 * bx, weight=P.get("weight", "regular"))
    im = bubble_pil(L["width"] + 2 * bx, L["height"] + 2 * by, r, P, mine, hot)
    ink = text_colour(P, mine)
    behind = bubble_colour(P, mine)
    light_text = luminance(ink) > luminance(behind)
    shadow = P.get("shadow")
    ratio = contrast(ink, behind)
    if ratio < 4.5 and not shadow:  # low contrast: add a soft shadow on the opposite side of brightness
        shadow = (0, 0, 0, 170) if light_text else (255, 255, 255, 190)
    if shadow:  # soft shadow under the letters so they stay sharp over glass and wallpapers
        shade = Image.new("RGBA", im.size, shadow[:3] + (0,))
        draw_layout(shade, round(bx), round(by) + max(1, round(s)), L, shadow, text_only=True)
        im.alpha_composite(shade.filter(ImageFilter.GaussianBlur(max(1.0, 1.3 * s))))
    # very low contrast (e.g. white text on a pale bubble): a thin outline keeps every letter readable
    outline = 1 if ratio < 2.6 else 0
    edge = (0, 0, 0, 150) if light_text else (255, 255, 255, 170)
    draw_layout(im, round(bx), round(by), L, rgba(ink), stroke=outline, stroke_fill=edge if outline else None)
    return im


def message_tk(text, P, mine, hot, family, pt, s, maxw, bx, by, r):
    key = ("msg", text, mine, hot, family, pt, round(maxw), P["me_tint"], P["zee_tint"], P["me_a"], P["zee_a"],
           P["solid"], P["light"], P["ink"], P["me"], P["zee"], P.get("shadow"), P.get("zee_text"),
           P.get("me_text"), P.get("weight"))
    if key not in _SHAPES:
        _SHAPES[key] = ImageTk.PhotoImage(message_pil(text, P, mine, hot, family, pt, s, maxw, bx, by, r))
    return _SHAPES[key]


def chip_pil(label, P, hot, family, s):
    """A suggestion chip: an oval of clear glass with a colour emoji and a word."""
    icon, word = label.split(" ", 1)
    px = text_px(9, s)
    font = pil_font(family, px)
    epx = round(px * 1.3)
    pad, gap = round(11 * s), round(5 * s)
    has_icon = HAS_EMOJI
    w = pad * 2 + (epx + gap if has_icon else 0) + math.ceil(font.getlength(word))
    h = round(px * 2.35)
    im = bubble_pil(w, h, h / 2, P, False, hot)
    if has_icon:
        im.alpha_composite(emoji_pil(icon, epx), (pad - 3, (h - epx - 6) // 2))
    asc, desc = font.getmetrics()
    ImageDraw.Draw(im).text((pad + (epx + gap if has_icon else 0), (h - (asc + desc)) / 2 + asc), word,
                            font=font, fill=rgba(P["ink"]), anchor="ls")
    return im


def chip_tk(label, P, hot, family, s):
    key = ("chip", label, hot, family, round(s, 2), P["zee_tint"], P["zee_a"], P["solid"], P["light"], P["ink"],
           P["zee"])
    if key not in _SHAPES:
        _SHAPES[key] = ImageTk.PhotoImage(chip_pil(label, P, hot, family, s))
    return _SHAPES[key]


def emoji_pil(e, px):
    im = Image.new("RGBA", (px + 6, px + 6), (255, 255, 255, 0))
    ImageDraw.Draw(im).text(((px + 6) / 2, (px + 6) / 2), emoji_base(e), font=emoji_font(px),
                            embedded_color=True, anchor="mm")
    return im


def emoji_tk(e, px):
    """One colour emoji as an image (for buttons, chips and the picker)."""
    px = int(px)
    key = ("emoji", e, px)
    if key not in _SHAPES:
        _SHAPES[key] = ImageTk.PhotoImage(emoji_pil(e, px))
    return _SHAPES[key]


def image_message_pil(path, P, mine, hot, maxw, maxh, r):
    """A photo you sent: rounded corners and a thin glass edge."""
    im = Image.open(path)
    im = ImageOps.exif_transpose(im).convert("RGBA")
    im.thumbnail((int(maxw), int(maxh)), Image.LANCZOS)
    w, h = im.size
    big = Image.new("L", (w * 3, h * 3), 0)
    ImageDraw.Draw(big).rounded_rectangle((0, 0, w * 3 - 1, h * 3 - 1), radius=int(r * 3), fill=255)
    mask = big.resize((w, h), Image.LANCZOS)
    im.putalpha(ImageChops.multiply(im.getchannel("A"), mask))
    edge = rrect_pil(w, h, r, (255, 255, 255, 0), (255, 255, 255, 200 if hot else 110), 1.4 if hot else 1.0)
    im.alpha_composite(edge)
    return im


def file_message_pil(path, name, size, P, mine, hot, family, pt, s, width, r):
    """A file you sent: a glass card with an icon, the name and the size."""
    px = text_px(pt, s)
    h = round(px * 4.2)
    im = bubble_pil(width, h, r, P, mine, hot)
    d = ImageDraw.Draw(im)
    ipx = round(px * 2.1)
    icon = emoji_pil(file_icon(path), ipx) if HAS_EMOJI else None
    x0 = round(12 * s)
    if icon:
        im.alpha_composite(icon, (x0, (h - icon.height) // 2))
    tx = x0 + ipx + round(16 * s)
    ink = rgba(text_colour(P, mine))
    f_name = pil_font(family, px, bold=True)
    room = width - tx - round(12 * s)
    shown = name
    while shown and f_name.getlength(shown) > room:
        shown = shown[:-2]
    if shown != name:
        shown = shown[:-1] + "…"
    d.text((tx, h * 0.42), shown, font=f_name, fill=ink, anchor="ls")
    sub = rgba(mix("#ffffff", P["me"], 0.75) if mine else P["muted"])
    d.text((tx, h * 0.42 + px * 1.45), f"{size}  ·  Click to open", font=pil_font(family, round(px * 0.85)),
           fill=sub, anchor="ls")
    return im


# ---------------------------------------------------------------- Zee's icon styles
EYE, CHEEK = "#1b1530", "#ff8fb1"


def _eyes(c, cx, ey, R, look, blink, tags, er=None, square=False, color="white", pupil=EYE):
    er = er or R * 0.2
    lx, ly = look[0] * R * 0.08, look[1] * R * 0.07
    for sx in (-1, 1):
        x = cx + sx * R * 0.33
        if blink:
            c.create_line(x - er, ey, x + er, ey, fill=color if square else EYE, width=max(1, R * 0.09),
                          capstyle="round", tags=tags)
            continue
        if square:   # robot LED eyes
            rounded_rect(c, x - er + lx, ey - er + ly, x + er + lx, ey + er + ly, er * 0.45, fill=color,
                         outline="", tags=tags)
            continue
        c.create_oval(x - er, ey - er * 1.1, x + er, ey + er * 1.1, fill=color, outline="", tags=tags)
        pr = er * 0.55
        c.create_oval(x + lx - pr, ey + ly - pr, x + lx + pr, ey + ly + pr, fill=pupil, outline="", tags=tags)
        if R > 14:
            c.create_oval(x + lx - pr * 0.2, ey + ly - pr * 0.75, x + lx + pr * 0.35, ey + ly - pr * 0.2,
                          fill="white", outline="", tags=tags)


def _mouth(c, cx, cy, R, talking, tags, color=EYE, dy=0.0):
    if talking:
        c.create_oval(cx - R * 0.09, cy + R * (0.3 + dy), cx + R * 0.09, cy + R * (0.5 + dy), fill=color,
                      outline="", tags=tags)
    else:
        c.create_arc(cx - R * 0.24, cy + R * (0.08 + dy), cx + R * 0.24, cy + R * (0.46 + dy), start=200,
                     extent=140, style="arc", outline=color, width=max(1, R * 0.075), tags=tags)


def _cheeks(c, cx, cy, R, tags):
    for sx in (-1, 1):
        c.create_oval(cx + sx * R * 0.58 - R * 0.13, cy + R * 0.18 - R * 0.08,
                      cx + sx * R * 0.58 + R * 0.13, cy + R * 0.18 + R * 0.08, fill=CHEEK, outline="", tags=tags)


def _head(c, cx, cy, R, body, tags):
    c.create_oval(cx - R, cy - R, cx + R, cy + R, fill=body, outline="#ffffff", width=max(1, R * 0.09), tags=tags)
    c.create_oval(cx - R * 0.62, cy - R * 0.78, cx - R * 0.12, cy - R * 0.42, fill=mix("#ffffff", body, 0.35),
                  outline="", tags=tags)


def style_classic(c, cx, cy, R, body, look, blink, talking, tags):
    _head(c, cx, cy, R, body, tags)
    _cheeks(c, cx, cy, R, tags)
    _eyes(c, cx, cy - R * 0.08, R, look, blink, tags)
    _mouth(c, cx, cy, R, talking, tags)


def style_kitty(c, cx, cy, R, body, look, blink, talking, tags):
    R *= 0.88
    cy += R * 0.1
    for sx in (-1, 1):
        c.create_polygon(cx + sx * R * 0.92, cy - R * 0.2, cx + sx * R * 0.8, cy - R * 1.18,
                         cx + sx * R * 0.15, cy - R * 0.82, fill=body, outline="#ffffff",
                         width=max(1, R * 0.08), tags=tags)
        c.create_polygon(cx + sx * R * 0.74, cy - R * 0.45, cx + sx * R * 0.72, cy - R * 0.98,
                         cx + sx * R * 0.36, cy - R * 0.76, fill=CHEEK, outline="", tags=tags)
    _head(c, cx, cy, R, body, tags)
    whisker = mix("#ffffff", body, 0.7)
    for sx in (-1, 1):
        for k in (-1, 1):
            c.create_line(cx + sx * R * 0.5, cy + R * (0.22 + k * 0.06), cx + sx * R * 1.08,
                          cy + R * (0.16 + k * 0.16), fill=whisker, width=max(1, R * 0.035), tags=tags)
    _eyes(c, cx, cy - R * 0.1, R, look, blink, tags)
    c.create_polygon(cx - R * 0.08, cy + R * 0.1, cx + R * 0.08, cy + R * 0.1, cx, cy + R * 0.19,
                     fill=CHEEK, outline="", tags=tags)
    if talking:
        _mouth(c, cx, cy, R, True, tags)
    else:
        for sx in (-1, 1):
            c.create_arc(cx + (sx - 1) * R * 0.08, cy + R * 0.1, cx + (sx + 1) * R * 0.08, cy + R * 0.3,
                         start=180, extent=180, style="arc", outline=EYE, width=max(1, R * 0.06), tags=tags)


def style_bear(c, cx, cy, R, body, look, blink, talking, tags):
    R *= 0.88
    cy += R * 0.08
    for sx in (-1, 1):
        ex, ey, er = cx + sx * R * 0.7, cy - R * 0.72, R * 0.32
        c.create_oval(ex - er, ey - er, ex + er, ey + er, fill=body, outline="#ffffff", width=max(1, R * 0.08),
                      tags=tags)
        c.create_oval(ex - er * 0.55, ey - er * 0.55, ex + er * 0.55, ey + er * 0.55,
                      fill=mix(CHEEK, body, 0.6), outline="", tags=tags)
    _head(c, cx, cy, R, body, tags)
    _eyes(c, cx, cy - R * 0.2, R, look, blink, tags, er=R * 0.16)
    c.create_oval(cx - R * 0.36, cy + R * 0.0, cx + R * 0.36, cy + R * 0.5, fill=mix("#ffffff", body, 0.6),
                  outline="", tags=tags)
    c.create_oval(cx - R * 0.1, cy + R * 0.06, cx + R * 0.1, cy + R * 0.19, fill=EYE, outline="", tags=tags)
    _mouth(c, cx, cy, R * 0.8, talking, tags, dy=0.15)


def style_robot(c, cx, cy, R, body, look, blink, talking, tags):
    R *= 0.86
    cy += R * 0.12
    led = "#7df9ff"
    c.create_line(cx, cy - R * 0.8, cx, cy - R * 1.08, fill="#ffffff", width=max(1, R * 0.07), tags=tags)
    br = R * 0.12
    c.create_oval(cx - br, cy - R * 1.12 - br, cx + br, cy - R * 1.12 + br,
                  fill="#ff5e7a" if talking else "#5be3a8", outline="#ffffff", width=1, tags=tags)
    for sx in (-1, 1):
        c.create_rectangle(cx + sx * R * 0.92 - R * 0.08, cy - R * 0.2, cx + sx * R * 0.92 + R * 0.08,
                           cy + R * 0.2, fill=mix("#ffffff", body, 0.45), outline="", tags=tags)
    rounded_rect(c, cx - R * 0.9, cy - R * 0.8, cx + R * 0.9, cy + R * 0.82, R * 0.38, fill=body,
                 outline="#ffffff", width=max(1, R * 0.08), tags=tags)
    rounded_rect(c, cx - R * 0.68, cy - R * 0.52, cx + R * 0.68, cy + R * 0.56, R * 0.28, fill="#141026",
                 outline="", tags=tags)
    _eyes(c, cx, cy - R * 0.1, R * 0.95, look, blink, tags, er=R * 0.14, square=True, color=led)
    _mouth(c, cx, cy, R * 0.75, talking, tags, color=led, dy=0.05)


def style_ghost(c, cx, cy, R, body, look, blink, talking, tags):
    R *= 0.95
    pts = [cx - R * 0.88, cy + R * 0.9, cx - R * 0.88, cy - R * 0.1, cx - R * 0.88, cy - R * 0.98,
           cx + R * 0.88, cy - R * 0.98, cx + R * 0.88, cy - R * 0.1, cx + R * 0.88, cy + R * 0.9,
           cx + R * 0.58, cy + R * 0.62, cx + R * 0.29, cy + R * 0.95, cx, cy + R * 0.62,
           cx - R * 0.29, cy + R * 0.95, cx - R * 0.58, cy + R * 0.62]
    c.create_polygon(pts, smooth=True, fill=body, outline="#ffffff", width=max(1, R * 0.08), tags=tags)
    c.create_oval(cx - R * 0.55, cy - R * 0.72, cx - R * 0.1, cy - R * 0.42, fill=mix("#ffffff", body, 0.35),
                  outline="", tags=tags)
    _cheeks(c, cx, cy - R * 0.05, R, tags)
    _eyes(c, cx, cy - R * 0.15, R, look, blink, tags, er=R * 0.17, color=EYE, pupil="#ffffff")
    _mouth(c, cx, cy - R * 0.05, R, talking, tags)


STYLE_DRAWERS = {"Classic": style_classic, "Kitty": style_kitty, "Bear": style_bear,
                 "Robot": style_robot, "Ghost": style_ghost}


def draw_face(c, cx, cy, R, look=(0.0, 0.0), blink=False, talking=False, tags=(), style=None, use_photo=True,
              key_bg=None, hold=True):
    """Draw Zee at (cx, cy), size R: her profile photo if one is set, otherwise her icon style."""
    if HAS_PIL:
        img = face_tk(R, look, blink, talking, style, use_photo, key_bg)
        if img is not None:
            if hold:
                keep(c, img)
            c.create_image(cx, cy, image=img, tags=tags)
            return
    if use_photo and LOOK.get("zee_photo") and draw_photo(c, cx, cy, R, LOOK["zee_photo"], tags):
        if talking:  # small "thinking" dot so you can still see she's replying
            d = R * 0.2
            c.create_oval(cx + R * 0.55, cy - R * 0.95, cx + R * 0.55 + d * 2, cy - R * 0.95 + d * 2,
                          fill="#5be3a8", outline="#ffffff", width=1, tags=tags)
        return
    drawer = STYLE_DRAWERS.get(style or LOOK.get("style", "Classic"), style_classic)
    drawer(c, cx, cy, R, T.get("body", "#7c5cff"), look, blink, talking, tags)


# ---------------------------------------------------------------- chat window
class ChatWindow:
    def __init__(self, app):
        self.app, self.s = app, app.s
        s = self.s
        self.w, self.h = int(370 * s), int(560 * s)
        self.visible = False
        self.on_left = True
        self.busy = False
        self.sent, self.recall = [], 0
        self.history = []          # (who, text, time) — kept when the theme changes
        self.n = 0
        self.y = 0.0
        self.dots = []
        self.placeholder = True
        self.backdrop = None
        self.last_voice = False

        win = self.win = tk.Toplevel(app.root)
        win.withdraw()
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.bind("<Escape>", lambda e: self.picker.close() if self.picker.is_open() else self.hide())
        self.picker = EmojiPicker(self)
        self.build()

    # ---------- layout ----------
    def build(self):
        s, win = self.s, self.win
        has_wall = HAS_PIL and bool(self.app.settings.get("wallpaper"))
        P = self.P = with_text_prefs(palette(T, self.app.settings["glass"], wall=has_wall), self.app.settings)
        self.family = self.app.settings.get("font_family") or "Segoe UI"
        self.font = (self.family, int(self.app.settings["font_size"]))
        win.configure(bg=P["foot"])
        win.attributes("-alpha", 1 - float(self.app.settings["see_through"]))

        # Header (frosted glass bar)
        head = tk.Frame(win, bg=P["head"], height=int(60 * s))
        head.pack(side="top", fill="x")
        head.pack_propagate(False)
        av = tk.Canvas(head, width=int(38 * s), height=int(38 * s), bg=P["head"], highlightthickness=0)
        av.pack(side="left", padx=(int(14 * s), int(10 * s)))
        draw_face(av, 19 * s, 19 * s, 16 * s)
        info = tk.Frame(head, bg=P["head"])
        info.pack(side="left")
        name = tk.Label(info, text=self.app.bot.name, bg=P["head"], fg=P["ink"], font=(self.family, 12, "bold"))
        name.pack(anchor="w")
        self.status = tk.Label(info, text="● online", bg=P["head"], fg=P["online"], font=("Segoe UI", 8))
        self.status.pack(anchor="w")
        for icon, cmd in (("✕", self.hide), ("⚙", self.app.customizer.open), ("⟲", self.clear)):
            b = tk.Label(head, text=icon, bg=P["head"], fg=P["muted"], font=("Segoe UI Symbol", 12),
                         width=2, cursor="hand2")
            b.pack(side="right", padx=(0, int(4 * s)))
            b.bind("<Button-1>", lambda e, f=cmd: f())
            b.bind("<Enter>", lambda e, w=b: w.configure(bg=P["head_line"], fg=P["ink"]))
            b.bind("<Leave>", lambda e, w=b: w.configure(bg=P["head"], fg=P["muted"]))
        for w in (head, info, name, self.status, av):
            w.bind("<ButtonPress-1>", self.drag_start, add="+")
            w.bind("<B1-Motion>", self.drag_move, add="+")
        tk.Frame(win, bg=P["head_line"], height=1).pack(side="top", fill="x")

        # Input bar (bottom)
        ih = int(58 * s)
        self.ib = ib = tk.Canvas(win, width=self.w, height=ih, bg=P["foot"], highlightthickness=0)
        ib.pack(side="bottom", fill="x")
        pad, bh = 12 * s, 40 * s
        top = (ih - bh) / 2
        box_w = self.w - 2 * pad - bh - 8 * s
        if HAS_PIL:  # smooth rounded box; the outline turns accent-coloured while you type
            self.box_imgs = (rrect_tk(box_w, bh, 20 * s, P["input"], P["input_line"], 1.0),
                             rrect_tk(box_w, bh, 20 * s, P["input"], P["accent"], 1.6))
            self.box = ib.create_image(pad, top, image=self.box_imgs[0], anchor="nw")
        else:
            self.box_imgs = None
            self.box = rounded_rect(ib, pad, top, pad + box_w, top + bh, 20 * s,
                                    fill=P["input"], outline=P["input_line"], width=1)
        self.entry = tk.Entry(ib, bg=P["input"], fg=P["muted"], insertbackground=P["ink"], bd=0,
                              font=self.font, highlightthickness=0, relief="flat")
        ib.create_window(pad + 40 * s, ih / 2, window=self.entry, anchor="w",
                         width=box_w - 112 * s, height=26 * s)
        # inside the message box: 😊 emoji (left) · 🎙 voice typing and 📎 photo/file (right)
        self.icon_button(ib, "😊", pad + 21 * s, ih / 2, self.picker.toggle, "emoji_btn")
        self.icon_button(ib, "🎙", pad + box_w - 53 * s, ih / 2, lambda: self.start_listening("type"), "dictate_btn")
        self.icon_button(ib, "📎", pad + box_w - 21 * s, ih / 2, self.attach, "attach_btn")
        self.placeholder = True
        self.entry.insert(0, "Message Zee…")
        cx, cy, r = self.w - pad - bh / 2, ih / 2, bh / 2
        self.send_geom = (cx, cy, r)
        self.listening, self.btn_hot = False, False
        fams = set(tkfont.families(win))
        self.icon_font = next((f for f in ("Segoe Fluent Icons", "Segoe MDL2 Assets") if f in fams), None)
        colors = {"accent": (P["accent"], P["accent_hot"]), "red": ("#ff4d6d", "#ff6b85")}
        # soft pulsing ring shown while Zee is listening
        self.ring = ib.create_image(cx, cy, state="hidden") if HAS_PIL else None
        if HAS_PIL:
            self.send_imgs = {k: (pill_tk(2 * r, 2 * r, a), pill_tk(2 * r, 2 * r, b)) for k, (a, b) in colors.items()}
            self.send_btn = ib.create_image(cx - r, cy - r, image=self.send_imgs["accent"][0], anchor="nw",
                                            tags="send")
        else:
            self.send_imgs = None
            self.btn_colors = colors
            self.send_btn = ib.create_oval(cx - r, cy - r, cx + r, cy + r, fill=P["accent"], outline="",
                                           tags="send")
        self.send_icon = ib.create_text(cx + 1 * s, cy, text="➤", fill="white", font=("Segoe UI Symbol", 13),
                                        tags="send")
        ib.tag_bind("send", "<Button-1>", lambda e: self.send_click())
        self.paint_send_button()  # starts as 🎤, since the box is empty
        ib.tag_bind("send", "<Enter>", lambda e: (self.send_hover(True), ib.configure(cursor="hand2")))
        ib.tag_bind("send", "<Leave>", lambda e: (self.send_hover(False), ib.configure(cursor="")))
        self.entry.bind("<FocusIn>", self.focus_in)
        self.entry.bind("<FocusOut>", self.focus_out)
        self.entry.bind("<Return>", lambda e: self.send_typed())
        self.entry.bind("<KeyRelease>", lambda e: self.paint_send_button(), add="+")
        self.entry.bind("<Up>", lambda e: self.recall_sent(-1))
        self.entry.bind("<Down>", lambda e: self.recall_sent(1))

        # Suggestion chips (above the input): oval glass pills over the same glowing background
        if HAS_PIL:
            self.build_glass_chips()
        else:
            self.build_plain_chips()

        # Messages area, with the glowing backdrop pinned behind the bubbles
        self.cv = tk.Canvas(win, bg=P["mid"], highlightthickness=0, yscrollincrement=int(16 * s),
                            yscrollcommand=lambda first, last: self.on_view(first, last))
        self.cv.pack(side="top", fill="both", expand=True)
        self.cv.bind("<MouseWheel>", lambda e: self.cv.yview_scroll(int(-e.delta / 40), "units"))
        # side scrollbar (drawn on the canvas so it matches the glass theme)
        self.view, self.sb_hover, self.sb_drag, self.repeat_job = (0.0, 1.0), False, None, None
        self.cv.bind("<Motion>", self.sb_motion)
        self.cv.bind("<Leave>", lambda e: self.sb_set_hover(False))
        self.cv.bind("<ButtonPress-1>", self.sb_press)
        self.cv.bind("<B1-Motion>", self.sb_move)
        self.cv.bind("<ButtonRelease-1>", self.sb_release)
        # floating "jump to latest" button, shown when you've scrolled up
        self.latest = tk.Label(win, text="↓  Latest", bg=P["accent"], fg="white", font=("Segoe UI Semibold", 9),
                               padx=int(12 * s), pady=int(4 * s), cursor="hand2")
        self.latest.bind("<Button-1>", lambda e: self.cv.yview_moveto(1.0))
        self.latest.bind("<Enter>", lambda e: self.latest.configure(bg=P["accent_hot"]))
        self.latest.bind("<Leave>", lambda e: self.latest.configure(bg=P["accent"]))
        self.latest_shown = False
        # keyboard scrolling while typing
        self.entry.bind("<Prior>", lambda e: self.cv.yview_scroll(-1, "pages"))
        self.entry.bind("<Next>", lambda e: self.cv.yview_scroll(1, "pages"))
        self.entry.bind("<Control-Home>", lambda e: self.cv.yview_moveto(0.0))
        self.entry.bind("<Control-End>", lambda e: self.cv.yview_moveto(1.0))
        if HAS_PIL:  # your wallpaper (or the theme glow), at the window's exact pixel size
            self.backdrop = ImageTk.PhotoImage(chat_backdrop_pil(self.w, self.h, T, self.app.settings))
        else:
            self.backdrop = make_backdrop(self.w, self.h, T)
        self.render_history()

    def rebuild(self):
        """Re-draw everything in the current theme, keeping the conversation."""
        self.picker.close()
        for child in self.win.winfo_children():
            child.destroy()
        self.dots = []
        self.build()

    def pin_backdrop(self):
        c = self.cv
        c.coords("backdrop", 0, c.canvasy(0))
        c.tag_lower("backdrop")

    # ---------- side scrollbar ----------
    def on_view(self, first, last):
        """Called by Tk whenever the visible part of the chat changes."""
        self.view = (float(first), float(last))
        self.pin_backdrop()
        self.draw_scrollbar()
        at_bottom = self.view[1] >= 0.995
        if not at_bottom and not self.latest_shown:
            self.latest.place(in_=self.cv, relx=0.5, rely=1.0, y=-int(10 * self.s), anchor="s")
            self.latest.lift()
            self.latest_shown = True
        elif at_bottom and self.latest_shown:
            self.latest.place_forget()
            self.latest_shown = False

    def sb_geometry(self):
        """Positions (in window pixels) of the scrollbar parts."""
        s, H = self.s, self.cv.winfo_height()
        arrow = 18 * s
        wide = self.sb_hover or self.sb_drag is not None
        bw = 8 * s if wide else 5 * s
        x2 = self.w - 5 * s
        top, bottom = 6 * s, H - 6 * s
        t1, t2 = top + arrow, bottom - arrow           # the track between the two arrows
        first, last = self.view
        th = max(t2 - t1, 1)
        y1 = t1 + first * th
        y2 = max(t1 + last * th, y1 + 26 * s)
        if y2 > t2:
            y1, y2 = t2 - (y2 - y1), t2
        return dict(x1=x2 - bw, x2=x2, top=top, bottom=bottom, t1=t1, t2=t2, th=th, y1=y1, y2=y2,
                    zone=self.w - 20 * s)

    def draw_scrollbar(self):
        c, s, P = self.cv, self.s, self.P
        c.delete("sb")
        if c.winfo_height() <= 1 or self.view[1] - self.view[0] >= 0.999:
            return  # everything fits on screen: no scrollbar needed
        g, oy = self.sb_geometry(), c.canvasy(0)
        wide = self.sb_hover or self.sb_drag is not None
        if HAS_PIL:  # smooth pill shapes; the track is see-through glass
            bw = g["x2"] - g["x1"]
            track = rgba(P["ink"], 255 * (0.16 if wide else 0.09))
            thumb = rgba(P["accent"]) if wide else rgba(P["ink"], 255 * 0.45)
            c.create_image(g["x1"], oy + g["t1"], image=pill_tk(bw, g["t2"] - g["t1"], track), anchor="nw",
                           tags=("sb",))
            c.create_image(g["x1"], oy + g["y1"], image=pill_tk(bw, g["y2"] - g["y1"], thumb), anchor="nw",
                           tags=("sb",))
        else:
            track = mix(P["ink"], P["mid"], 0.10 if wide else 0.06)
            thumb = P["accent"] if wide else mix(P["ink"], P["mid"], 0.45)
            rounded_rect(c, g["x1"], oy + g["t1"], g["x2"], oy + g["t2"], (g["x2"] - g["x1"]) / 2,
                         fill=track, outline="", tags=("sb",))
            rounded_rect(c, g["x1"], oy + g["y1"], g["x2"], oy + g["y2"], (g["x2"] - g["x1"]) / 2,
                         fill=thumb, outline="", tags=("sb",))
        cx = (g["x1"] + g["x2"]) / 2
        arrow_col = P["ink"] if wide else P["muted"]
        c.create_text(cx, oy + g["top"] + 8 * s, text="▲", fill=arrow_col, font=("Segoe UI Symbol", 7),
                      tags=("sb",))
        c.create_text(cx, oy + g["bottom"] - 8 * s, text="▼", fill=arrow_col, font=("Segoe UI Symbol", 7),
                      tags=("sb",))
        c.tag_raise("sb")

    def sb_set_hover(self, on):
        if on != self.sb_hover:
            self.sb_hover = on
            self.draw_scrollbar()

    def sb_motion(self, e):
        self.sb_set_hover(e.x >= self.sb_geometry()["zone"] and self.view[1] - self.view[0] < 0.999)

    def sb_press(self, e):
        if not self.sb_hover:
            return
        g = self.sb_geometry()
        if e.y < g["t1"]:                       # ▲ arrow: scroll back, repeat while held
            self.sb_repeat(lambda: self.cv.yview_scroll(-2, "units"))
        elif e.y > g["t2"]:                     # ▼ arrow: scroll forward
            self.sb_repeat(lambda: self.cv.yview_scroll(2, "units"))
        elif g["y1"] <= e.y <= g["y2"]:         # the handle: start dragging
            self.sb_drag = (e.y, self.view[0])
            self.draw_scrollbar()
        else:                                   # empty track: jump a page towards the click
            step = -1 if e.y < g["y1"] else 1
            self.sb_repeat(lambda: self.cv.yview_scroll(step, "pages"))
        return "break"

    def sb_move(self, e):
        if self.sb_drag is not None:
            y0, first0 = self.sb_drag
            self.cv.yview_moveto(first0 + (e.y - y0) / self.sb_geometry()["th"])

    def sb_release(self, e):
        if self.repeat_job:
            self.win.after_cancel(self.repeat_job)
            self.repeat_job = None
        if self.sb_drag is not None:
            self.sb_drag = None
            self.sb_motion(e)
            self.draw_scrollbar()

    def sb_repeat(self, action, delay=350):
        action()
        self.repeat_job = self.win.after(delay, lambda: self.sb_repeat(action, 60))

    # ---------- show / hide ----------
    def show(self):
        self.place_near()
        self.win.deiconify()
        self.win.lift()
        round_corners(self.win)
        self.visible = True
        if not self.history:
            self.win.after(250, lambda: self.add("zee", f"Hi! I'm {self.app.bot.name} 👋\n"
                                                        "Ask me anything, or tap a suggestion below."))
        self.win.after(60, lambda: (self.win.focus_force(), self.entry.focus_set()))

    def hide(self):
        self.picker.close()
        self.win.withdraw()
        self.visible = False

    def place_near(self):
        a = self.app
        L, T_, R, B = a.area
        gap = int(12 * self.s)
        self.on_left = a.x - self.w - gap >= L
        x = a.x - self.w - gap if self.on_left else a.x + a.size + gap
        y = min(max(a.y + a.size / 2 - self.h / 2, T_ + gap), B - self.h - gap)
        x = min(max(x, L), R - self.w)
        self.win.geometry(f"{self.w}x{self.h}+{int(x)}+{int(y)}")

    def drag_start(self, e):
        self._off = (e.x_root - self.win.winfo_x(), e.y_root - self.win.winfo_y())

    def drag_move(self, e):
        self.win.geometry(f"+{e.x_root - self._off[0]}+{e.y_root - self._off[1]}")

    # ---------- input ----------
    def build_glass_chips(self):
        """Suggestion chips as oval glass pills, on a strip of the chat's glowing background."""
        s, P, win = self.s, self.P, self.win
        ch = int(42 * s)
        cv = tk.Canvas(win, width=self.w, height=ch, bg=P["foot"], highlightthickness=0)
        cv.pack(side="bottom", fill="x")
        # continue the glow from the message area, so the glass has colour to show through
        visible = int(self.h - 61 * s - ch - 58 * s)
        strip = chat_backdrop_pil(self.w, self.h, T, self.app.settings).crop((0, visible, self.w, visible + ch))
        bg_img = ImageTk.PhotoImage(strip)
        keep(cv, bg_img)
        cv.create_image(0, 0, image=bg_img, anchor="nw")
        pills = [(chip_tk(label, P, False, self.family, s), chip_tk(label, P, True, self.family, s), query)
                 for label, query in CHIPS]
        gap = 6 * s
        total = sum(p[0].width() for p in pills) + gap * (len(pills) - 1)
        x = max(10 * s, (self.w - total) / 2)
        for i, (normal, hot, query) in enumerate(pills):
            tag = f"chip{i}"
            item = cv.create_image(x, ch / 2, image=normal, anchor="w", tags=(tag,))
            cv.tag_bind(tag, "<Enter>", lambda e, it=item, im=hot: (cv.itemconfigure(it, image=im),
                                                                   cv.configure(cursor="hand2")))
            cv.tag_bind(tag, "<Leave>", lambda e, it=item, im=normal: (cv.itemconfigure(it, image=im),
                                                                      cv.configure(cursor="")))
            # a tiny press-down when clicked, then send
            cv.tag_bind(tag, "<ButtonPress-1>", lambda e, t=tag: cv.move(t, 0, 1.5 * s))
            cv.tag_bind(tag, "<ButtonRelease-1>", lambda e, t=tag, q=query: (cv.move(t, 0, -1.5 * s), self.send(q)))
            x += normal.width() + gap

    def build_plain_chips(self):
        s, P = self.s, self.P
        chips = tk.Frame(self.win, bg=P["foot"])
        chips.pack(side="bottom", fill="x", padx=int(10 * s), pady=(int(8 * s), 0))
        for label, query in CHIPS:
            c = tk.Label(chips, text=label, bg=P["chip"], fg=P["ink"], font=(self.family, 9),
                         padx=int(7 * s), pady=int(3 * s), cursor="hand2")
            c.pack(side="left", padx=int(2 * s))
            c.bind("<Button-1>", lambda e, q=query: self.send(q))
            c.bind("<Enter>", lambda e, w=c: w.configure(bg=P["chip_hot"]))
            c.bind("<Leave>", lambda e, w=c: w.configure(bg=P["chip"]))

    def icon_button(self, cv, emoji, cx, cy, cmd, tag):
        """Small round button showing a colour emoji, with a soft highlight on hover."""
        s, P = self.s, self.P
        d = 30 * s
        if HAS_PIL:
            hl = cv.create_image(cx - d / 2, cy - d / 2, anchor="nw", state="hidden", tags=(tag,),
                                 image=pill_tk(d, d, rgba(P["ink"], 34)))
        else:
            hl = cv.create_oval(cx - d / 2, cy - d / 2, cx + d / 2, cy + d / 2, fill=P["chip"], outline="",
                                state="hidden", tags=(tag,))
        if HAS_EMOJI:
            cv.create_image(cx, cy, image=emoji_tk(emoji, 19 * s), tags=(tag,))
        else:
            cv.create_text(cx, cy, text=emoji, font=("Segoe UI Emoji", 13), fill=P["muted"], tags=(tag,))
        cv.tag_bind(tag, "<Button-1>", lambda e: cmd())
        cv.tag_bind(tag, "<Enter>", lambda e: (cv.itemconfigure(hl, state="normal"), cv.configure(cursor="hand2")))
        cv.tag_bind(tag, "<Leave>", lambda e: (cv.itemconfigure(hl, state="hidden"), cv.configure(cursor="")))

    def insert_emoji(self, e):
        if self.placeholder:
            self.entry.delete(0, "end")
            self.entry.configure(fg=self.P["ink"])
            self.placeholder = False
        self.entry.insert("insert", e)
        self.entry.focus_set()
        self.paint_send_button()

    def box_focus(self, on):
        if self.box_imgs:
            self.ib.itemconfigure(self.box, image=self.box_imgs[1 if on else 0])
        else:
            self.ib.itemconfigure(self.box, outline=self.P["accent" if on else "input_line"])

    def send_hover(self, on):
        self.btn_hot = on
        self.paint_send_button()

    def has_text(self):
        return not self.placeholder and bool(self.entry.get().strip())

    def paint_send_button(self):
        """➤ when there's text to send, 🎤 when the box is empty, ■ (red) while listening."""
        if not hasattr(self, "send_icon"):
            return
        color = "red" if self.listening else "accent"
        if self.send_imgs:
            self.ib.itemconfigure(self.send_btn, image=self.send_imgs[color][1 if self.btn_hot else 0])
        else:
            self.ib.itemconfigure(self.send_btn, fill=self.btn_colors[color][1 if self.btn_hot else 0])
        s = self.s
        if self.listening:
            text, font = ("", (self.icon_font, 12)) if self.icon_font else ("■", ("Segoe UI Symbol", 12))
        elif self.has_text():
            text, font = "➤", ("Segoe UI Symbol", 13)
        else:
            text, font = ("", (self.icon_font, 14)) if self.icon_font else ("🎤", ("Segoe UI Emoji", 12))
        cx, cy, _ = self.send_geom
        self.ib.itemconfigure(self.send_icon, text=text, font=font)
        self.ib.coords(self.send_icon, cx + (1 * s if text == "➤" else 0), cy)

    def send_click(self):
        if self.listening:
            self.stop_listening(cancel=True)
        elif self.has_text():
            self.send_typed()
        else:
            self.start_listening("chat")

    # ---------- talking to Zee with the microphone ----------
    def start_listening(self, mode="chat"):
        """mode "chat": speak to Zee and she answers out loud.  mode "type": your words go into the box."""
        if self.busy or self.listening:
            return
        self.picker.close()
        voice = self.app.voice
        voice.stop()
        self.listening, self.listen_mode, self.mic_level = True, mode, 0
        self.typed_before = "" if self.placeholder else self.entry.get()
        self.entry.delete(0, "end")
        self.entry.insert(0, "Listening… speak now" if mode == "chat" else "Voice typing… speak now")
        self.entry.configure(fg=self.P["muted"])
        self.placeholder = True
        self.status.configure(text="● getting the mic ready…" if not voice.ready else "● listening…",
                              fg="#ff6b85")
        voice.when_ready(lambda: self.listening and self.status.configure(text="● listening…"))
        self.paint_send_button()
        self.pulse()
        voice.listen(self.heard, self.on_mic_level)

    def on_mic_level(self, level):
        self.mic_level = level

    def stop_listening(self, note=None, cancel=False, keep_text=""):
        if cancel:
            self.app.voice.cancel_listen()
        self.listening = False
        if self.ring is not None:
            self.ib.itemconfigure(self.ring, state="hidden")
        self.entry.delete(0, "end")
        restore = keep_text or getattr(self, "typed_before", "")
        if restore:
            self.entry.insert(0, restore)
            self.entry.configure(fg=self.P["ink"])
            self.placeholder = False
            self.entry.icursor("end")
            self.entry.focus_set()
        else:
            self.placeholder = False
            self.focus_out(None)
        self.status.configure(text="● online", fg=self.P["online"])
        self.paint_send_button()
        if note:
            self.toast(note)

    def heard(self, kind, text):
        if not self.listening:
            return  # you cancelled
        mode = self.listen_mode
        if kind == "HEARD" and text.strip():
            words = text.strip()
            if mode == "type":  # voice typing: add the words to the message box
                before = self.typed_before
                self.stop_listening(keep_text=(before + " " if before and not before.endswith(" ") else before)
                                    + words)
            else:
                self.stop_listening()
                self.send(words, from_voice=True)
        elif kind == "NOTHING":
            try:
                loudest = int(text)
            except ValueError:
                loudest = 0
            if loudest < 3:
                self.stop_listening("🔇 Your mic sounds silent. Turn up its volume: ⚙ → 🎙 Voice → Microphone settings")
            else:
                self.stop_listening("I heard you but couldn't make out the words 👂 Speak a bit slower and closer")
        elif text == "nomic":
            self.stop_listening("Speech recognition isn't available on this PC")
        else:
            self.stop_listening("Couldn't use the microphone. Is one plugged in?")

    def pulse(self):
        """Red ring around the button: breathes gently, and grows with your voice so you can see Zee hears you."""
        if not self.listening or self.ring is None:
            return
        cx, cy, r = self.send_geom
        k = (math.sin(time.time() * 5) + 1) / 2
        voice_boost = min(self.mic_level, 60) / 60      # 0 (silent) … 1 (loud)
        d = round(2 * r + 4 * self.s + (k * 4 + voice_boost * 10) * self.s)
        alpha = 60 + 10 * round(5 * max(voice_boost, 1 - k) * 0.8)  # fixed steps keep the image count small
        self.ib.itemconfigure(self.ring, state="normal", image=pill_tk(d, d, rgba("#ff4d6d", alpha)))
        self.ib.coords(self.ring, cx, cy)
        self.win.after(50, self.pulse)

    def focus_in(self, _):
        if self.placeholder:
            self.entry.delete(0, "end")
            self.entry.configure(fg=self.P["ink"])
            self.placeholder = False
        self.box_focus(True)

    def focus_out(self, _):
        self.box_focus(False)
        if not self.entry.get():
            self.entry.insert(0, "Message Zee…")
            self.entry.configure(fg=self.P["muted"])
            self.placeholder = True
        self.paint_send_button()

    def recall_sent(self, step):
        if not self.sent:
            return
        self.recall = min(max(self.recall + step, 0), len(self.sent))
        text = self.sent[self.recall] if self.recall < len(self.sent) else ""
        self.entry.delete(0, "end")
        self.entry.insert(0, text)

    def send_typed(self):
        if self.placeholder:
            return
        text = self.entry.get().strip()
        if text and not self.busy:
            self.entry.delete(0, "end")
            self.send(text)
            self.paint_send_button()

    def send(self, text, from_voice=False):
        if self.busy:
            return
        self.last_voice = from_voice   # spoken messages get spoken answers
        self.picker.close()
        self.sent.append(text)
        self.recall = len(self.sent)
        self.add("me", text)
        self.app.bot.reload()  # pick up edits to faq.json straight away
        self.respond(self.app.bot.reply(text)["reply"])

    def respond(self, reply):
        """Show Zee typing for a moment, then her reply."""
        self.busy = self.app.typing = True
        self.status.configure(text="typing…", fg=self.P["muted"])
        self.win.after(250, self.show_typing)
        self.win.after(700 + min(len(reply) * 12, 900), lambda: self.finish(reply))

    def attach(self):
        """Send a photo or any file from your PC."""
        if self.busy:
            return
        self.picker.close()
        pics = " ".join(f"*{e}" for e in sorted(IMAGE_EXTS))
        path = filedialog.askopenfilename(parent=self.win, title="Send a photo or file",
                                          filetypes=[("All files", "*.*"), ("Photos", pics)])
        if not path:
            return
        try:
            size = os.path.getsize(path)
        except OSError:
            self.toast("Can't open that file")
            return
        is_pic = HAS_PIL and Path(path).suffix.lower() in IMAGE_EXTS
        self.add("me", {"type": "image" if is_pic else "file", "path": path, "name": Path(path).name,
                        "size": size})
        if is_pic:
            self.respond(random.choice(IMAGE_REPLIES))
        else:
            self.respond(random.choice(FILE_REPLIES).format(name=Path(path).name, size=human_size(size)))

    def open_attachment(self, path):
        if not Path(path).exists():
            self.toast("That file was moved or deleted")
            return
        try:
            if Path(path).suffix.lower() in RISKY_EXTS:
                # never run programs from the chat: show the file in its folder instead
                subprocess.Popen(["explorer", "/select,", str(Path(path))])
            else:
                os.startfile(path)
        except OSError:
            self.toast("Windows couldn't open that file")

    def toast(self, text):
        label = tk.Label(self.win, text=text, bg=self.P["accent"], fg="white", font=("Segoe UI", 9),
                         padx=int(10 * self.s), pady=int(4 * self.s))
        label.place(relx=0.5, y=int(72 * self.s), anchor="n")
        self.win.after(1400, label.destroy)

    def finish(self, reply):
        self.hide_typing()
        self.add("zee", reply)
        mode = self.app.settings.get("speak_mode", "voice")
        if mode == "always" or (mode == "voice" and self.last_voice):
            self.app.voice.say(reply)
        self.busy = self.app.typing = False
        self.status.configure(text="● online", fg=self.P["online"])

    # ---------- messages ----------
    def clear(self):
        self.history = []
        self.render_history()
        self.add("zee", "Fresh start! ✨ What would you like to talk about?")

    def render_history(self):
        c = self.cv
        c.delete("all")
        c.create_image(0, 0, image=self.backdrop, anchor="nw", tags=("backdrop",))
        self.n, self.y = 0, 12 * self.s
        for who, text, stamp in self.history:
            self.draw_bubble(who, text, stamp, animate=False)
        self.update_scroll()

    def update_scroll(self):
        h = max(self.y + 10 * self.s, self.cv.winfo_height())
        self.cv.configure(scrollregion=(0, 0, self.w, h))
        self.cv.yview_moveto(1.0)
        self.pin_backdrop()

    def add(self, who, text):
        stamp = datetime.now().strftime("%H:%M")
        self.history.append((who, text, stamp))
        self.draw_bubble(who, text, stamp, animate=True)

    def message_images(self, payload, mine, maxw, bx, by, r):
        """(normal, hover) images for one message: text, photo or file card."""
        P, s = self.P, self.s
        fam, pt = self.family, int(self.app.settings["font_size"])
        if isinstance(payload, dict):
            key = ("att", payload["path"], payload["type"], mine, fam, pt, P["me_tint"], P["zee_tint"],
                   P["me_a"], P["zee_a"], P["solid"], P["me"], P.get("zee_text"), P.get("me_text"))
            if key not in _SHAPES:
                pics = None
                if payload["type"] == "image":
                    try:
                        pics = [ImageTk.PhotoImage(image_message_pil(payload["path"], P, mine, hot, maxw,
                                                                     220 * s, 14 * s)) for hot in (False, True)]
                    except Exception:
                        pics = None  # can't read it as a picture: show it as a file card instead
                if pics is None:
                    size = human_size(payload.get("size", 0))
                    pics = [ImageTk.PhotoImage(file_message_pil(payload["path"], payload["name"], size, P, mine,
                                                                hot, fam, pt, s, round(maxw * 0.92), r))
                            for hot in (False, True)]
                _SHAPES[key] = pics
            return _SHAPES[key]
        return [message_tk(payload, P, mine, hot, fam, pt, s, maxw, bx, by, r) for hot in (False, True)]

    def draw_bubble(self, who, payload, stamp, animate):
        c, s, P = self.cv, self.s, self.P
        mine = who == "me"
        attach = isinstance(payload, dict)
        text = payload if not attach else f"📎 {payload['name']}  ({human_size(payload.get('size', 0))})"
        tag = f"m{self.n}"
        self.n += 1
        pad, bx, by, r = 12 * s, 13 * s, 9 * s, 18 * s
        av = 28 * s
        maxw = self.w * 0.72
        y = self.y + 4 * s
        my_pic = mine and has_my_avatar()
        right = self.w - pad - 8 * s - (av + 8 * s if my_pic else 0)  # room for the scrollbar (+ your photo)
        t = None
        if HAS_PIL:  # the whole message is one smooth picture: glass + text + colour emoji
            normal_img, hot_img = self.message_images(payload, mine, maxw, bx, by, r)
            bw, bh = normal_img.width(), normal_img.height()
            left = right - bw if mine else pad + av + 8 * s
            body = c.create_image(left, y, image=normal_img, anchor="nw", tags=(tag,))

            def light_up(on):
                c.itemconfigure(body, image=hot_img if on else normal_img)
                c.configure(cursor="hand2" if on and attach else "")
        else:
            t = c.create_text(0, 0, text=text, width=maxw - 2 * bx, anchor="nw", font=self.font,
                              fill=P["me_ink"] if mine else P["ink"], tags=(tag,))
            x1, y1, x2, y2 = c.bbox(t)
            bw, bh = (x2 - x1) + 2 * bx, (y2 - y1) + 2 * by
            left = right - bw if mine else pad + av + 8 * s
            fill, hot = (P["me"], P["me_hot"]) if mine else (P["zee"], P["zee_hot"])
            edge = fill if P["solid"] else (P["me_edge"] if mine else P["zee_edge"])
            body = rounded_rect(c, left, y, left + bw, y + bh, r, fill=fill, outline=edge, width=1, tags=(tag,))
            sheen = None
            if not P["solid"]:
                sheen = rounded_rect(c, left + 3 * s, y + 2 * s, left + bw - 3 * s, y + bh * 0.48, r * 0.8,
                                     fill=mix("#ffffff", fill, 0.07), outline="", tags=(tag,))

            def light_up(on):
                col = hot if on else fill
                c.itemconfigure(body, fill=col)
                if sheen:
                    c.itemconfigure(sheen, fill=mix("#ffffff", col, 0.07))
            c.coords(t, left + bx, y + by)
            c.tag_raise(t)
        if not mine:
            draw_face(c, pad + av / 2, y + bh - av / 2, av / 2 - 1, tags=(tag,))
        elif my_pic:
            draw_my_avatar(c, right + 8 * s + av / 2, y + bh - av / 2, av / 2 - 1, P, tags=(tag,))
        tx, stamp_text = (left + bw - 4 * s if mine else left + 4 * s), stamp + ("  ✓✓" if mine else "")
        if P.get("shadow"):  # over a wallpaper: brighter time with a shadow under it
            shade = "#%02x%02x%02x" % P["shadow"][:3]
            c.create_text(tx + 1, y + bh + 3 * s + 1, text=stamp_text, font=(self.family, 8), fill=shade,
                          anchor="ne" if mine else "nw", tags=(tag,))
        ts = c.create_text(tx, y + bh + 3 * s, text=stamp_text, font=(self.family, 8),
                           fill=P["ink"] if P.get("shadow") else P["muted"], anchor="ne" if mine else "nw",
                           tags=(tag,))
        if not attach and HAS_EMOJI and speech_text(text):
            # 🔊 next to the time: click to hear this message read aloud (Zee's or yours)
            bx1, by1, bx2, by2 = c.bbox(ts)
            spk = f"{tag}spk"
            if mine:
                c.create_image(bx1 - 8 * s, (by1 + by2) / 2, image=emoji_tk("🔊", 12 * s), anchor="e",
                               tags=(tag, spk))
            else:
                c.create_image(bx2 + 8 * s, (by1 + by2) / 2, image=emoji_tk("🔊", 12 * s), anchor="w",
                               tags=(tag, spk))
            c.tag_bind(spk, "<Button-1>", lambda e: self.app.voice.say(text))
            c.tag_bind(spk, "<Enter>", lambda e: c.configure(cursor="hand2"), add="+")
            c.tag_bind(spk, "<Leave>", lambda e: c.configure(cursor=""), add="+")
        self.y = y + bh + 20 * s

        c.tag_bind(tag, "<Enter>", lambda e: light_up(True))
        c.tag_bind(tag, "<Leave>", lambda e: light_up(False))
        if attach:  # click a photo or file to open it
            c.tag_bind(tag, "<Button-1>", lambda e: self.open_attachment(payload["path"]))
        else:
            c.tag_bind(tag, "<Double-Button-1>", lambda e: self.copy(text))

        if animate:
            self.update_scroll()
            c.move(tag, 0, 14 * s)
            self.slide_in(tag, 8, 14 * s)

    def slide_in(self, tag, steps, dist):
        """Bubble rises into place over a few frames."""
        if steps <= 0:
            return
        step = dist / steps
        self.cv.move(tag, 0, -step)
        self.win.after(16, lambda: self.slide_in(tag, steps - 1, dist - step))

    def show_typing(self):
        if not self.busy:
            return
        c, s, P = self.cv, self.s, self.P
        pad, av = 12 * s, 28 * s
        y, left, bw, bh = self.y + 4 * s, pad + av + 8 * s, 58 * s, 34 * s
        if HAS_PIL:
            c.create_image(left, y, image=bubble_tk(bw, bh, 17 * s, P, False), anchor="nw", tags=("typing",))
        else:
            edge = P["zee"] if P["solid"] else P["zee_edge"]
            rounded_rect(c, left, y, left + bw, y + bh, 17 * s, fill=P["zee"], outline=edge, tags=("typing",))
        draw_face(c, pad + av / 2, y + bh - av / 2, av / 2 - 1, talking=True, tags=("typing",))
        self.dots = []
        for i in range(3):
            dot = c.create_oval(0, 0, 0, 0, fill=P["muted"], outline="", tags=("typing",))
            self.dots.append((dot, left + 17 * s + i * 12 * s, y + bh / 2))
        c.configure(scrollregion=(0, 0, self.w, max(y + bh + 20 * s, c.winfo_height())))
        c.yview_moveto(1.0)
        self.pin_backdrop()
        self.animate_dots()

    def animate_dots(self):
        if not self.dots:
            return
        t, s = time.time(), self.s
        for i, (d, dx, cy) in enumerate(self.dots):
            k = math.sin(t * 7 - i * 0.9)
            off = max(k, 0) * 4 * s
            self.cv.coords(d, dx - 3.5 * s, cy - 3.5 * s - off, dx + 3.5 * s, cy + 3.5 * s - off)
            self.cv.itemconfigure(d, fill=self.P["ink"] if k > 0.5 else self.P["muted"])
        self.win.after(40, self.animate_dots)

    def hide_typing(self):
        self.dots = []
        self.cv.delete("typing")

    def copy(self, text):
        self.win.clipboard_clear()
        self.win.clipboard_append(text)
        self.toast("Copied ✓")


# ---------------------------------------------------------------- your emoji profile picture
def my_emoji_pil(e, d, P):
    """Round avatar: a glossy accent-coloured disc with a white ring and a big colour emoji."""
    big = int(d) * 4
    im = Image.new("RGBA", (big, big), (255, 255, 255, 0))
    dr = ImageDraw.Draw(im)
    dr.ellipse((0, 0, big - 1, big - 1), fill=rgba(mix("#ffffff", P["accent"], 0.18)))
    shine = Image.new("RGBA", (big, big), (255, 255, 255, 0))
    ImageDraw.Draw(shine).ellipse((big * 0.12, big * 0.04, big * 0.88, big * 0.55), fill=(255, 255, 255, 55))
    im.alpha_composite(shine.filter(ImageFilter.GaussianBlur(big * 0.04)))
    mask = Image.new("L", (big, big), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, big - 1, big - 1), fill=255)
    im.putalpha(ImageChops.multiply(im.getchannel("A"), mask))
    face = Image.new("RGBA", (big, big), (255, 255, 255, 0))
    ImageDraw.Draw(face).text((big / 2, big / 2), emoji_base(e), font=emoji_font(int(big * 0.6)),
                              embedded_color=True, anchor="mm")
    im.alpha_composite(face)
    ImageDraw.Draw(im).ellipse((0, 0, big - 1, big - 1), outline=(255, 255, 255, 255), width=max(2, big // 22))
    return im.resize((int(d), int(d)), Image.LANCZOS)


def has_my_avatar():
    if LOOK.get("my_emoji") and HAS_EMOJI:
        return True
    return bool(LOOK.get("my_photo")) and circle_photo(LOOK["my_photo"], 24) is not None


def draw_my_avatar(c, cx, cy, R, P, tags=()):
    """Your picture: the emoji you chose, or your photo. Returns False if there's neither."""
    if LOOK.get("my_emoji") and HAS_EMOJI:
        key = ("my_emoji", LOOK["my_emoji"], int(R), P["accent"])
        if key not in _SHAPES:
            _SHAPES[key] = ImageTk.PhotoImage(my_emoji_pil(LOOK["my_emoji"], 2 * int(R), P))
        c.create_image(cx, cy, image=_SHAPES[key], tags=tags)
        return True
    return draw_photo(c, cx, cy, R, LOOK.get("my_photo", ""), tags)


# ---------------------------------------------------------------- voice: listen + speak
# Uses Windows' own speech engine (System.Speech): offline, nothing to install, your voice stays on
# this PC. A small PowerShell helper runs in the background; Zee sends it one command per line.
VOICE_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Speech
function Send-Line($s) { [Console]::Out.WriteLine($s); [Console]::Out.Flush() }
function From-B64($b) { [System.Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($b)) }
function To-B64($s) { [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes([string]$s)) }
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$synth.SetOutputToDefaultAudioDevice()
$rec = $null
try {
  $all = [System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers()
  $info = $all | Where-Object { $_.Culture.Name -eq 'en-US' } | Select-Object -First 1
  if (-not $info) { $info = $all | Select-Object -First 1 }
  if ($info) {
    $rec = New-Object System.Speech.Recognition.SpeechRecognitionEngine($info)
    $rec.LoadGrammar((New-Object System.Speech.Recognition.DictationGrammar))
    $rec.InitialSilenceTimeout = [TimeSpan]::FromSeconds(8)
    $rec.EndSilenceTimeout = [TimeSpan]::FromSeconds(1.0)
    Register-ObjectEvent -InputObject $rec -EventName SpeechRecognized -SourceIdentifier 'zee.ok' | Out-Null
    Register-ObjectEvent -InputObject $rec -EventName SpeechRecognitionRejected -SourceIdentifier 'zee.unsure' | Out-Null
    Register-ObjectEvent -InputObject $rec -EventName RecognizeCompleted -SourceIdentifier 'zee.end' | Out-Null
  }
} catch { $rec = $null }
$voices = ($synth.GetInstalledVoices() | Where-Object { $_.Enabled } | ForEach-Object { $_.VoiceInfo.Name }) -join '|'
$micState = if ($rec) { 'mic' } else { 'nomic' }
Send-Line ("READY " + $micState + " " + (To-B64 $voices))
while ($true) {
  $line = [Console]::In.ReadLine()
  if ($line -eq $null) { break }
  $parts = $line.Split(' ', 2)
  $cmd = $parts[0]
  $arg = if ($parts.Count -gt 1) { $parts[1] } else { '' }
  try {
    switch ($cmd) {
      'say'   { $synth.SpeakAsyncCancelAll(); [void]$synth.SpeakAsync((From-B64 $arg)) }
      'stop'  { $synth.SpeakAsyncCancelAll() }
      'voice' { $synth.SelectVoice((From-B64 $arg)) }
      'rate'  { $synth.Rate = [int]$arg }
      'listen' {
        if (-not $rec) { Send-Line 'ERROR nomic'; break }
        $synth.SpeakAsyncCancelAll()
        Get-Event | Remove-Event
        $rec.SetInputToDefaultAudioDevice()
        $rec.RecognizeAsync([System.Speech.Recognition.RecognizeMode]::Single)
        $text = $null; $loudest = 0; $finished = $false; $start = [DateTime]::Now
        while (-not $finished) {
          Start-Sleep -Milliseconds 80
          $level = $rec.AudioLevel
          if ($level -gt $loudest) { $loudest = $level }
          Send-Line ("LEVEL " + $level)          # live mic level (a number only) for the on-screen meter
          foreach ($ev in @(Get-Event)) {
            $res = $ev.SourceEventArgs.Result
            if ($ev.SourceIdentifier -eq 'zee.ok' -and $res -and $res.Text) { $text = $res.Text }
            elseif ($ev.SourceIdentifier -eq 'zee.unsure' -and -not $text -and $res -and $res.Alternates.Count -gt 0) {
              # Windows wasn't sure: keep its best guess instead of throwing it away
              $alt = $res.Alternates[0]
              if ($alt.Text -and $alt.Confidence -ge 0.1) { $text = $alt.Text }
            }
            if ($ev.SourceIdentifier -eq 'zee.end') { $finished = $true }
            Remove-Event -EventIdentifier $ev.EventIdentifier
          }
          if (-not $finished -and ([DateTime]::Now - $start).TotalSeconds -gt 20) { $rec.RecognizeAsyncCancel() }
        }
        $rec.SetInputToNull()
        if ($text) { Send-Line ("HEARD " + (To-B64 $text)) } else { Send-Line ("NOTHING " + $loudest) }
      }
      'quit'  { exit }
    }
  } catch { Send-Line ("ERROR " + (To-B64 $_.Exception.Message)) }
}
"""


def b64(s):
    return base64.b64encode(s.encode("utf-8")).decode("ascii")


def unb64(s):
    try:
        return base64.b64decode(s).decode("utf-8", "replace")
    except Exception:
        return s


def speech_text(text):
    """What Zee says out loud: the words without emoji or symbols."""
    t = EMOJI_RE.sub(" ", text)
    t = t.replace("“", '"').replace("”", '"').replace("…", "...")
    return re.sub(r"\s+", " ", t).strip()


class Voice:
    """Talks to the background speech helper: speak(), listen(), voice and speed settings."""

    def __init__(self, app):
        self.app = app
        self.proc = None
        self.lines = queue.Queue()
        self.ready = False
        self.has_mic = False
        self.voices = []
        self.waiting = []      # commands sent before the helper finished starting
        self.on_heard = None
        self.on_level = None
        self.on_ready = []

    def start(self):
        if self.proc is not None and self.proc.poll() is None:
            return
        self.ready = False
        script = base64.b64encode(VOICE_SCRIPT.encode("utf-16-le")).decode("ascii")
        try:
            self.proc = subprocess.Popen(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", script],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError:
            self.proc = None
            return
        threading.Thread(target=self._read, args=(self.proc,), daemon=True).start()
        self.app.root.after(100, self._poll)

    def _read(self, proc):
        for raw in proc.stdout:
            self.lines.put(raw.decode("utf-8", "replace").strip())
        self.lines.put("EXIT")

    def _poll(self):
        try:
            while True:
                self._handle(self.lines.get_nowait())
        except queue.Empty:
            pass
        if self.proc is not None:
            self.app.root.after(100, self._poll)

    def _handle(self, line):
        cmd, _, arg = line.partition(" ")
        if cmd == "READY":
            mic, _, names = arg.partition(" ")
            self.has_mic = mic == "mic"
            self.voices = [v for v in unb64(names).split("|") if v] if names else []
            self.ready = True
            self.apply_settings()
            for c in self.waiting:
                self._write(c)
            self.waiting = []
            callbacks, self.on_ready = self.on_ready, []
            for cb in callbacks:
                cb()
        elif cmd == "LEVEL":
            if self.on_level:
                try:
                    self.on_level(int(arg))
                except ValueError:
                    pass
        elif cmd == "NOTHING":
            cb, self.on_heard, self.on_level = self.on_heard, None, None
            if cb:
                cb("NOTHING", arg or "0")   # arg = the loudest mic level heard (0–100)
        elif cmd in ("HEARD", "ERROR"):
            cb, self.on_heard, self.on_level = self.on_heard, None, None
            if cb:
                cb(cmd, "nomic" if arg == "nomic" else unb64(arg))
        elif cmd == "EXIT":
            if self.proc is not None and self.proc.poll() is None:
                return  # an old helper (cancelled earlier) finished; the current one is still fine
            self.proc, self.ready = None, False
            cb, self.on_heard = self.on_heard, None
            if cb:
                cb("ERROR", "The speech helper stopped")

    def _write(self, cmd):
        try:
            self.proc.stdin.write((cmd + "\n").encode("ascii"))
            self.proc.stdin.flush()
        except (OSError, AttributeError, ValueError):
            pass

    def send(self, cmd):
        self.start()
        if self.ready:
            self._write(cmd)
        else:
            self.waiting.append(cmd)

    def when_ready(self, cb):
        if self.ready:
            cb()
        else:
            self.on_ready.append(cb)
            self.start()

    def default_voice(self):
        return next((v for v in self.voices if "zira" in v.lower()), self.voices[0] if self.voices else "")

    def current_voice(self):
        name = self.app.settings.get("voice_name") or ""
        return name if name in self.voices else self.default_voice()

    def apply_settings(self):
        if not self.ready:
            return
        if self.current_voice():
            self._write("voice " + b64(self.current_voice()))
        self._write(f"rate {int(self.app.settings.get('voice_rate', 0))}")

    def say(self, text):
        t = speech_text(text)
        if t:
            self.send("say " + b64(t))
            self.app.talk_until = time.time() + 0.6 + len(t) * 0.065  # Zee's mouth moves while she talks

    def stop(self):
        if self.ready:
            self._write("stop")
        self.app.talk_until = 0

    def listen(self, cb, on_level=None):
        self.on_heard, self.on_level = cb, on_level
        self.send("listen")

    def cancel_listen(self):
        """Stop listening right away: the helper is busy until it finishes, so restart it."""
        self.on_heard = self.on_level = None
        if self.proc is not None:
            proc, self.proc, self.ready = self.proc, None, False
            try:
                proc.kill()
            except OSError:
                pass

    def shutdown(self):
        if self.proc is not None:
            self._write("quit")
            try:
                self.proc.kill()
            except OSError:
                pass
            self.proc = None


# ---------------------------------------------------------------- emoji picker
class EmojiPicker:
    """Colour emoji panel above the message box: category tabs, search by name, recently used."""

    def __init__(self, chat, on_pick=None, master=None):
        self.chat = chat
        self.on_pick = on_pick      # set when the picker chooses something else (e.g. your profile emoji)
        self.master = master
        self.win = None
        self.cat = 0
        self.search_text = ""

    def is_open(self):
        return self.win is not None and self.win.winfo_exists()

    def toggle(self):
        if self.is_open():
            self.close()
        else:
            self.open()

    def close(self):
        if self.is_open():
            self.win.destroy()
        self.win = None

    def recent(self):
        return [e for e in self.chat.app.settings.get("recent_emoji", []) if isinstance(e, str) and e][:24]

    def categories(self):
        rec = self.recent()
        cats = [("🕘", "Recently used", rec)] if rec else []
        return cats + [(icon, name, list(chars)) for icon, name, chars in EMOJI_SETS]

    def open(self, near=None):
        if not HAS_EMOJI:
            self.chat.toast("Colour emoji need Pillow and Windows' emoji font")
            return
        chat, s, P = self.chat, self.chat.s, self.chat.P
        self.w, self.h = int(chat.w - 24 * s), int(310 * s)
        win = self.win = tk.Toplevel(self.master or chat.win)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg=P["head"])
        if near is not None:  # open just below the button that was clicked, kept on screen
            L, T_, R, B = chat.app.area
            x = min(max(near.winfo_rootx(), L), R - self.w)
            y = near.winfo_rooty() + near.winfo_height() + int(4 * s)
            if y + self.h > B:
                y = near.winfo_rooty() - self.h - int(4 * s)
        else:
            x = chat.win.winfo_x() + int(12 * s)
            y = chat.win.winfo_y() + chat.h - int(62 * s) - self.h   # just above the message box
        win.geometry(f"{self.w}x{self.h}+{int(x)}+{int(y)}")
        win.bind("<Escape>", lambda e: self.close())

        top = tk.Frame(win, bg=P["head"])
        top.pack(fill="x", padx=int(10 * s), pady=(int(10 * s), int(6 * s)))
        tk.Label(top, image=emoji_tk("🔍", 14 * s), bg=P["head"]).pack(side="left", padx=(0, int(6 * s)))
        self.q = tk.Entry(top, bg=P["input"], fg=P["ink"], insertbackground=P["ink"], bd=0, font=("Segoe UI", 9),
                          highlightthickness=1, highlightbackground=P["head_line"], highlightcolor=P["accent"])
        self.q.pack(side="left", fill="x", expand=True, ipady=int(3 * s))
        self.q.insert(0, self.search_text)
        self.q.bind("<KeyRelease>", lambda e: self.show() if e.keysym != "Escape" else None)
        close = tk.Label(top, text="✕", bg=P["head"], fg=P["muted"], font=("Segoe UI Symbol", 10), cursor="hand2")
        close.pack(side="left", padx=(int(8 * s), 0))
        close.bind("<Button-1>", lambda e: self.close())

        self.tabs = tk.Frame(win, bg=P["head"])
        self.tabs.pack(fill="x", padx=int(8 * s))
        self.title = tk.Label(win, text="", bg=P["head"], fg=P["muted"], font=("Segoe UI", 8))
        self.title.pack(anchor="w", padx=int(12 * s), pady=(int(6 * s), 0))
        self.cv = tk.Canvas(win, bg=P["head"], highlightthickness=0, yscrollincrement=int(12 * s), cursor="hand2")
        self.cv.pack(fill="both", expand=True, padx=int(6 * s), pady=(int(2 * s), int(8 * s)))
        self.cv.bind("<MouseWheel>", lambda e: self.cv.yview_scroll(int(-e.delta / 40), "units"))
        round_corners(win)
        if self.cat >= len(self.categories()):
            self.cat = 0
        self.show()

    def draw_tabs(self, searching):
        P, s = self.chat.P, self.chat.s
        for w in self.tabs.winfo_children():
            w.destroy()
        for i, (icon, name, _) in enumerate(self.categories()):
            sel = i == self.cat and not searching
            b = tk.Label(self.tabs, image=emoji_tk(icon, 17 * s), bg=P["accent"] if sel else P["head"],
                         padx=int(5 * s), pady=int(4 * s), cursor="hand2")
            b.pack(side="left", padx=int(1 * s))
            b.bind("<Button-1>", lambda e, k=i: self.pick_category(k))
            if not sel:
                b.bind("<Enter>", lambda e, w=b: w.configure(bg=P["chip_hot"]))
                b.bind("<Leave>", lambda e, w=b: w.configure(bg=P["head"]))

    def pick_category(self, i):
        self.cat = i
        self.q.delete(0, "end")
        self.show()

    def show(self):
        if not self.is_open():
            return
        s, P, c = self.chat.s, self.chat.P, self.cv
        q = self.q.get().strip().lower()
        self.search_text = q
        if q:
            seen, items = set(), []
            for _, _, chars in self.categories():
                for e in chars:
                    if e not in seen and q in emoji_name(e):
                        seen.add(e)
                        items.append(e)
            title = f"Results for “{q}”" if items else f"No emoji found for “{q}”"
        else:
            _, title, items = self.categories()[self.cat]
        self.draw_tabs(bool(q))
        self.title.configure(text=title)
        c.delete("all")
        c.yview_moveto(0)
        cols = 8
        cell = (self.w - 12 * s) / cols
        spots = []
        for i, e in enumerate(items):  # cell backgrounds first, so the whole square is clickable
            cx, cy = (i % cols) * cell + cell / 2, (i // cols) * cell + cell / 2
            tag = f"e{i}"
            c.create_rectangle(cx - cell / 2, cy - cell / 2, cx + cell / 2, cy + cell / 2, fill=P["head"],
                               outline="", tags=(tag,))
            spots.append((e, cx, cy, tag))
        hl = c.create_image(0, 0, anchor="nw", state="hidden",
                            image=rrect_tk(cell - 2 * s, cell - 2 * s, 9 * s, rgba(P["ink"], 40)))
        for e, cx, cy, tag in spots:
            c.create_image(cx, cy, image=emoji_tk(e, 25 * s), tags=(tag,))
            c.tag_bind(tag, "<Enter>", lambda ev, x=cx, y=cy: (c.coords(hl, x - cell / 2 + s, y - cell / 2 + s),
                                                               c.itemconfigure(hl, state="normal")))
            c.tag_bind(tag, "<Leave>", lambda ev: c.itemconfigure(hl, state="hidden"))
            c.tag_bind(tag, "<Button-1>", lambda ev, em=e: self.pick(em))
        rows = math.ceil(len(items) / cols)
        c.configure(scrollregion=(0, 0, self.w - 12 * s, max(rows * cell, 1)))

    def pick(self, e):
        if self.on_pick:
            self.close()
            self.on_pick(e)
            return
        self.chat.insert_emoji(e)
        st = self.chat.app.settings
        st["recent_emoji"] = ([e] + [x for x in st.get("recent_emoji", []) if x != e])[:24]
        save_settings(st)


# ---------------------------------------------------------------- customize window
class Customizer:
    """'Customize Zee' window: theme gallery, colour pickers and effect sliders."""

    def __init__(self, app):
        self.app, self.s = app, app.s
        self.win = None
        self.tab = "theme"

    def switch_tab(self, key):
        self.tab = key
        self.render()

    def small_button(self, parent, text, cmd, P, primary=False):
        s = self.s
        normal = P["accent"] if primary else P["chip"]
        b = tk.Label(parent, text=text, bg=normal, fg="white" if primary else P["ink"],
                     font=("Segoe UI Semibold", 9), padx=int(12 * s), pady=int(5 * s), cursor="hand2")
        b.bind("<Button-1>", lambda e: cmd())
        b.bind("<Enter>", lambda e: b.configure(bg=P["accent_hot"] if primary else P["chip_hot"]))
        b.bind("<Leave>", lambda e: b.configure(bg=normal))
        return b

    def render_look(self, P, bg, heading):
        """The 'Icon & photos' tab."""
        s, win, st = self.s, self.body, self.app.settings

        # --- icon styles
        heading("Zee's icon")
        grid = tk.Frame(win, bg=bg)
        grid.pack(anchor="w")
        cw = int(66 * s)
        for i, name in enumerate(ICON_STYLES):
            cell = tk.Frame(grid, bg=bg)
            cell.grid(row=0, column=i, padx=int(3 * s))
            cv = tk.Canvas(cell, width=cw, height=cw, bg=bg, highlightthickness=0, cursor="hand2")
            cv.pack()
            selected = name == LOOK.get("style") and not LOOK.get("zee_photo")
            if HAS_PIL:
                cv.create_image(0, 0, anchor="nw", image=rrect_tk(cw, cw, 12 * s, P["chip"],
                                                                  P["accent"] if selected else P["head_line"],
                                                                  2.5 if selected else 1.0))
            else:
                rounded_rect(cv, 2, 2, cw - 2, cw - 2, 12 * s, fill=P["chip"],
                             outline=P["accent"] if selected else P["head_line"], width=3 if selected else 1)
            draw_face(cv, cw / 2, cw / 2 + 2 * s, cw * 0.3, style=name, use_photo=False)
            cv.bind("<Button-1>", lambda e, n=name: self.pick_style(n))
            tk.Label(cell, text=("✓ " if selected else "") + name, bg=bg,
                     fg=P["ink"] if selected else P["muted"], font=("Segoe UI", 8)).pack()
        if LOOK.get("zee_photo"):
            tk.Label(win, text="Zee is showing her photo. Click a style to use an icon again.", bg=bg,
                     fg=P["muted"], font=("Segoe UI", 8)).pack(anchor="w", pady=(int(4 * s), 0))

        # --- photos
        types = "JPG, PNG, GIF, BMP or WEBP" if HAS_PIL else "PNG or GIF"
        for who, title, hint in (("zee", "Zee's profile photo", "Shown as Zee's floating icon and in the chat."),
                                 ("my", "Your profile photo", "Shown next to your messages.")):
            heading(title)
            row = tk.Frame(win, bg=bg)
            row.pack(anchor="w", fill="x")
            pv = tk.Canvas(row, width=int(60 * s), height=int(60 * s), bg=bg, highlightthickness=0)
            pv.pack(side="left")
            path = st.get(f"{who}_photo", "")
            mine_set = who == "my" and (st.get("my_emoji") or path)
            if who == "my":
                shown = draw_my_avatar(pv, 30 * s, 30 * s, 26 * s, P)
            else:
                shown = draw_photo(pv, 30 * s, 30 * s, 26 * s, path)
            if not shown:
                if who == "zee":
                    draw_face(pv, 30 * s, 30 * s, 26 * s, use_photo=False)
                else:
                    pv.create_oval(4 * s, 4 * s, 56 * s, 56 * s, fill=P["chip"], outline=P["head_line"])
                    pv.create_text(30 * s, 30 * s, text="You", fill=P["muted"], font=("Segoe UI", 9))
            col = tk.Frame(row, bg=bg)
            col.pack(side="left", padx=int(12 * s))
            tk.Label(col, text=hint, bg=bg, fg=P["muted"], font=("Segoe UI", 8)).pack(anchor="w")
            btns = tk.Frame(col, bg=bg)
            btns.pack(anchor="w", pady=(int(6 * s), 0))
            self.small_button(btns, "Choose photo…", lambda w=who: self.choose_photo(w), P, primary=True).pack(
                side="left")
            if who == "my" and HAS_EMOJI:  # any emoji as your profile picture
                eb = self.small_button(btns, "Choose emoji…", lambda: None, P, primary=True)
                eb.pack(side="left", padx=(int(6 * s), 0))
                eb.bind("<Button-1>", lambda e, b=eb: self.pick_my_emoji(b))
            if path or mine_set:
                self.small_button(btns, "Remove", lambda w=who: self.remove_photo(w), P).pack(
                    side="left", padx=(int(6 * s), 0))
        tk.Label(win, text=f"Use a {types} picture. It's copied into Zee's photos folder.", bg=bg,
                 fg=P["muted"], font=("Segoe UI", 8)).pack(anchor="w", pady=(int(10 * s), 0))

        bar = tk.Frame(win, bg=bg)
        bar.pack(fill="x", pady=(int(14 * s), 0))
        self.small_button(bar, "Done", self.close, P, primary=True).pack(side="right")

    def render_fonts(self, P, bg, heading):
        """The 'Fonts' tab: font cards, a searchable list of every font, text size and a live preview."""
        s, win, st = self.s, self.body, self.app.settings
        current = st.get("font_family") or "Segoe UI"
        size = int(st["font_size"])
        installed = set(tkfont.families(win))

        heading("Message font")
        grid = tk.Frame(win, bg=bg)
        grid.pack(anchor="w")
        choices = [f for f in FONT_CHOICES if f in installed][:9]
        if current not in choices and current in installed:
            choices = [current] + choices[:8]
        for i, fam in enumerate(choices):
            sel = fam == current
            card = tk.Frame(grid, bg=P["chip"], highlightthickness=2 if sel else 1, cursor="hand2",
                            highlightbackground=P["accent"] if sel else P["head_line"])
            card.grid(row=i // 3, column=i % 3, padx=int(3 * s), pady=int(3 * s), sticky="nsew")
            big = tk.Label(card, text="Aa", bg=P["chip"], fg=P["ink"], font=(fam, 13), cursor="hand2")
            big.pack(pady=(int(2 * s), 0))
            name = tk.Label(card, text=("✓ " if sel else "") + fam, bg=P["chip"], cursor="hand2",
                            fg=P["ink"] if sel else P["muted"], font=(fam, 8), width=17)
            name.pack(pady=(0, int(3 * s)))
            for w in (card, big, name):
                w.bind("<Button-1>", lambda e, f=fam: self.pick_font(f))

        heading("All fonts on this PC")
        search = tk.Entry(win, bg=P["input"], fg=P["ink"], insertbackground=P["ink"], bd=0, font=("Segoe UI", 9),
                          highlightthickness=1, highlightbackground=P["head_line"], highlightcolor=P["accent"])
        search.pack(fill="x", ipady=int(4 * s))
        search.insert(0, "")
        box = tk.Frame(win, bg=bg)
        box.pack(fill="x", pady=(int(6 * s), 0))
        lb = tk.Listbox(box, height=4, bg=P["input"], fg=P["ink"], selectbackground=P["accent"],
                        selectforeground="white", bd=0, highlightthickness=0, font=("Segoe UI", 9),
                        activestyle="none", exportselection=False)
        bar = tk.Scrollbar(box, command=lb.yview)
        lb.configure(yscrollcommand=bar.set)
        lb.pack(side="left", fill="x", expand=True)
        bar.pack(side="right", fill="y")
        every = sorted({f for f in installed if not f.startswith("@")}, key=str.lower)

        def refill(*_):
            q = search.get().strip().lower()
            lb.delete(0, "end")
            for f in every:
                if q in f.lower():
                    lb.insert("end", f)
                    if f == current:
                        lb.selection_set("end")
                        lb.see("end")
        search.bind("<KeyRelease>", refill)
        refill()
        lb.bind("<<ListboxSelect>>",
                lambda e: lb.curselection() and win.after_idle(self.pick_font, lb.get(lb.curselection()[0])))
        tk.Label(win, text="Type to search, then click a font.", bg=bg, fg=P["muted"], font=("Segoe UI", 8)).pack(
            anchor="w")

        heading("Text size")
        row = tk.Frame(win, bg=bg)
        row.pack(anchor="w", fill="x")
        val = tk.Label(row, text=f"{size} pt", bg=bg, fg=P["muted"], font=("Segoe UI", 9), width=6, anchor="w")
        sc = tk.Scale(row, from_=8, to=16, orient="horizontal", showvalue=False, length=int(220 * s),
                      bg=P["accent"], troughcolor=P["chip"], activebackground=P["accent_hot"], highlightthickness=0,
                      bd=0, sliderrelief="flat", sliderlength=int(16 * s), width=int(12 * s), cursor="hand2",
                      command=lambda v: val.configure(text=f"{int(float(v))} pt"))
        sc.set(size)
        sc.pack(side="left", pady=int(4 * s))
        val.pack(side="left", padx=int(8 * s))
        sc.bind("<ButtonRelease-1>", lambda e: self.app.update_setting("font_size", int(sc.get())))

        if HAS_PIL:
            self.render_text_style(P, bg, heading, current, size)
        else:
            tk.Label(win, text="Preview:  Habari! 👋  The quick brown fox jumps over the lazy dog.",
                     bg=P["chip"], fg=P["ink"], font=(current, size), wraplength=int(300 * s), justify="left",
                     padx=int(12 * s), pady=int(8 * s)).pack(anchor="w", fill="x", pady=(int(10 * s), 0))

        btns = tk.Frame(win, bg=bg)
        btns.pack(fill="x", pady=(int(14 * s), 0))
        self.small_button(btns, "Done", self.close, P, primary=True).pack(side="right")
        self.small_button(btns, "Reset font", lambda: self.pick_font("Segoe UI"), P).pack(
            side="right", padx=(0, int(6 * s)))

    def render_text_style(self, P, bg, heading, family, size):
        """Text weight, text colours for each side, and a preview drawn exactly like the chat."""
        s, win, st = self.s, self.body, self.app.settings

        heading("Text weight")
        row = tk.Frame(win, bg=bg)
        row.pack(anchor="w")
        cur_w = st.get("text_weight") or "regular"
        for key, name in TEXT_WEIGHTS:
            sel = key == cur_w
            b = tk.Label(row, text=name, bg=P["accent"] if sel else P["chip"], fg="white" if sel else P["ink"],
                         font=(family, 9, "bold" if key != "regular" else "normal"), padx=int(12 * s),
                         pady=int(4 * s), cursor="hand2")
            b.pack(side="left", padx=(0, int(6 * s)))
            b.bind("<Button-1>", lambda e, k=key: self.app.update_setting("text_weight", k))

        heading("Text colours")
        d = int(22 * s)
        for key, label, auto in (("text_zee", "Zee's messages", P["ink"]), ("text_me", "My messages", P["me_ink"])):
            row = tk.Frame(win, bg=bg)
            row.pack(anchor="w", fill="x", pady=int(2 * s))
            tk.Label(row, text=label, bg=bg, fg=P["ink"], font=("Segoe UI", 9), width=13, anchor="w").pack(side="left")
            cur = st.get(key) or ""
            choices = TEXT_COLORS + ([(cur, "Custom")] if cur and cur not in [c for c, _ in TEXT_COLORS] else [])
            for col, name in choices:
                sw = tk.Canvas(row, width=d, height=d, bg=bg, highlightthickness=0, cursor="hand2")
                sw.pack(side="left", padx=int(1 * s))
                fill = col or auto
                sw.create_image(d / 2, d / 2, image=pill_tk(d - 6 * s, d - 6 * s, fill))
                if not col:  # "Auto" swatch shows an A
                    sw.create_text(d / 2, d / 2, text="A", font=("Segoe UI", 7, "bold"),
                                   fill="#000000" if luminance(fill) > 0.4 else "#ffffff")
                if col == cur:
                    sw.create_image(d / 2, d / 2, image=rrect_tk(d - 1, d - 1, (d - 1) / 2, (255, 255, 255, 0),
                                                                 P["accent"], 2.2))
                sw.bind("<Button-1>", lambda e, k=key, c=col: self.app.update_setting(k, c))
            more = tk.Label(row, text="＋", bg=P["chip"], fg=P["ink"], font=("Segoe UI", 9), cursor="hand2",
                            padx=int(5 * s))
            more.pack(side="left", padx=(int(4 * s), 0))
            more.bind("<Button-1>", lambda e, k=key, c=cur or auto: self.pick_text_colour(k, c))

        heading("Preview")
        Pp = with_text_prefs(palette(T, st["glass"], wall=bool(st.get("wallpaper"))), st)
        pw = int(min(self.app.chat.w, 330 * s))
        bx, by, r = 13 * s, 9 * s, 18 * s
        z = message_pil("Habari! 👋 I'm Zee. Is this easy to read?", Pp, False, False, family, size, s,
                        pw * 0.8, bx, by, r)
        m = message_pil("Yes, it's super clear! 😄", Pp, True, False, family, size, s, pw * 0.8, bx, by, r)
        ph = z.height + m.height + int(30 * s)
        top = int(70 * s)
        im = chat_backdrop_pil(self.app.chat.w, self.app.chat.h, T, st).crop((0, top, pw, top + ph)).convert("RGBA")
        im.alpha_composite(z, (int(10 * s), int(10 * s)))
        im.alpha_composite(m, (pw - m.width - int(10 * s), int(20 * s) + z.height))
        img = ImageTk.PhotoImage(im)
        prev = tk.Label(win, image=img, bg=bg, bd=0)
        keep(prev, img)
        prev.pack(anchor="w")
        worst = min(contrast(text_colour(Pp, False), bubble_colour(Pp, False)),
                    contrast(text_colour(Pp, True), bubble_colour(Pp, True)))
        if worst < 4.5:
            tk.Label(win, text="💡 Some colours are low-contrast, so Zee adds a soft shadow or outline\n"
                               "to keep every letter readable. For the clearest text pick a stronger colour.",
                     bg=bg, fg=P["muted"], font=("Segoe UI", 8), justify="left").pack(anchor="w", pady=(int(4 * s), 0))

    def pick_text_colour(self, key, current):
        colour = colorchooser.askcolor(color=current, parent=self.win, title="Choose a text colour")[1]
        if colour:
            self.app.update_setting(key, colour)

    def pick_font(self, family):
        self.app.settings["font_family"] = family
        self.app.apply_theme()

    def pick_style(self, name):
        self.app.settings["icon_style"] = name
        self.app.settings["zee_photo"] = ""   # choosing an icon style switches back from the photo
        self.app.apply_theme()

    def choose_photo(self, who):
        types = [("Pictures", "*.png *.jpg *.jpeg *.gif *.bmp *.webp")] if HAS_PIL else [("Pictures", "*.png *.gif")]
        path = filedialog.askopenfilename(parent=self.win, title="Choose a profile photo",
                                          filetypes=types + [("All files", "*.*")])
        if not path:
            return
        if circle_photo(path, 40) is None:
            messagebox.showerror("Zee", "Sorry, I can't open that picture. Try a different file.", parent=self.win)
            return
        PHOTO_DIR.mkdir(exist_ok=True)
        name = "zee" if who == "zee" else "me"
        for old in PHOTO_DIR.glob(f"{name}.*"):   # replace the previous photo
            old.unlink(missing_ok=True)
        dest = PHOTO_DIR / f"{name}{Path(path).suffix.lower()}"
        shutil.copyfile(path, dest)
        self.app.settings[f"{who}_photo"] = str(dest)
        if who == "my":
            self.app.settings["my_emoji"] = ""   # a photo replaces your emoji
        self.app.apply_theme()

    def remove_photo(self, who):
        self.app.settings[f"{who}_photo"] = ""
        if who == "my":
            self.app.settings["my_emoji"] = ""
        self.app.apply_theme()

    def pick_my_emoji(self, button):
        """Open the emoji picker; the emoji you click becomes your profile picture."""
        self.avatar_picker = EmojiPicker(self.app.chat, on_pick=self.set_my_emoji, master=self.win)
        self.avatar_picker.open(near=button)

    def set_my_emoji(self, e):
        self.app.settings["my_emoji"] = e
        self.app.settings["my_photo"] = ""   # an emoji replaces your photo
        self.app.apply_theme()

    def render_voice(self, P, bg, heading):
        """The 'Voice' tab: Zee's voice, speed, when she talks, and the microphone."""
        s, win, st, v = self.s, self.body, self.app.settings, self.app.voice
        if not v.ready:
            tk.Label(win, text="Starting Windows speech… one moment ⏳", bg=bg, fg=P["muted"],
                     font=("Segoe UI", 9)).pack(anchor="w", pady=int(20 * s))
            v.when_ready(lambda: self.tab == "voice" and self.refresh())
            return

        def option(parent, text, selected, cmd):
            row = tk.Label(parent, text=("◉  " if selected else "○  ") + text, anchor="w", cursor="hand2",
                           bg=P["accent"] if selected else P["chip"], fg="white" if selected else P["ink"],
                           font=("Segoe UI", 9), padx=int(10 * s), pady=int(5 * s))
            row.pack(fill="x", pady=int(2 * s))
            row.bind("<Button-1>", lambda e: cmd())
            if not selected:
                row.bind("<Enter>", lambda e: row.configure(bg=P["chip_hot"]))
                row.bind("<Leave>", lambda e: row.configure(bg=P["chip"]))

        heading("Zee's voice")
        current = v.current_voice()
        for name in v.voices:
            nice = name.replace("Microsoft ", "").replace(" Desktop", "")
            option(win, nice, name == current, lambda n=name: self.set_voice("voice_name", n))
        if not v.voices:
            tk.Label(win, text="No voices are installed in Windows.", bg=bg, fg=P["muted"],
                     font=("Segoe UI", 9)).pack(anchor="w")

        heading("Speaking speed")
        row = tk.Frame(win, bg=bg)
        row.pack(anchor="w", fill="x")
        words = {-5: "very slow", -2: "slow", 0: "normal", 2: "fast", 5: "very fast"}
        val = tk.Label(row, text="", bg=bg, fg=P["muted"], font=("Segoe UI", 9), width=10, anchor="w")
        sc = tk.Scale(row, from_=-5, to=5, orient="horizontal", showvalue=False, length=int(200 * s),
                      bg=P["accent"], troughcolor=P["chip"], activebackground=P["accent_hot"], highlightthickness=0,
                      bd=0, sliderrelief="flat", sliderlength=int(16 * s), width=int(12 * s), cursor="hand2",
                      command=lambda x: val.configure(text=words.get(int(float(x)), f"{int(float(x)):+d}")))
        sc.set(int(st.get("voice_rate", 0)))
        sc.pack(side="left", pady=int(4 * s))
        val.pack(side="left", padx=int(8 * s))
        sc.bind("<ButtonRelease-1>", lambda e: self.set_voice("voice_rate", int(sc.get())))

        heading("When should Zee talk out loud?")
        for key, text in SPEAK_MODES:
            option(win, text, st.get("speak_mode", "voice") == key, lambda k=key: self.set_voice("speak_mode", k))

        heading("Microphone")
        ok = v.has_mic
        tk.Label(win, text=("✓  Ready: Windows speech recognition (English), works offline" if ok else
                            "✗  Speech recognition isn't installed in Windows"),
                 bg=bg, fg=P["online"] if ok else "#ff6b85", font=("Segoe UI", 9)).pack(anchor="w")
        tk.Label(win, text="🎤 round button (empty box): talk to Zee, she answers out loud.\n"
                           "🎙 inside the box: voice typing — your words appear as text to edit and send.\n"
                           "🔊 under any message: hear it read aloud.\n"
                           "Not hearing you? Raise the mic's input volume and speak close to it.",
                 bg=bg, fg=P["muted"], font=("Segoe UI", 8), justify="left").pack(anchor="w", pady=(int(4 * s), 0))

        bar = tk.Frame(win, bg=bg)
        bar.pack(fill="x", pady=(int(14 * s), 0))
        self.small_button(bar, "Done", self.close, P, primary=True).pack(side="right")
        self.small_button(bar, "🎚 Microphone settings", lambda: os.startfile("ms-settings:sound"), P).pack(
            side="left")
        self.small_button(bar, "▶  Test voice", lambda: v.say("Hi! I'm Zee. Habari yako? I'm happy to talk with you."),
                          P).pack(side="right", padx=(0, int(6 * s)))

    def render_wallpaper(self, P, bg, heading):
        """The 'Wallpaper' tab: none, built-in wallpapers or your own picture, plus dim and blur."""
        s, win, st = self.s, self.body, self.app.settings
        if not HAS_PIL:
            tk.Label(win, text="Wallpapers need the Pillow add-on for Python.", bg=bg, fg=P["muted"],
                     font=("Segoe UI", 9)).pack(anchor="w", pady=int(20 * s))
            return
        current = st.get("wallpaper") or ""
        is_photo = bool(current) and not current.startswith("preset:")
        heading("Chat wallpaper")
        grid = tk.Frame(win, bg=bg)
        grid.pack(anchor="w")
        cw, ch = int(74 * s), int(112 * s)   # same tall shape as the chat window
        cards = [("", "Theme glow")] + [(f"preset:{k}", name) for k, name in WALLPAPER_PRESETS] + \
                [(current if is_photo else "photo", "Your picture")]
        for i, (choice, name) in enumerate(cards):
            cell = tk.Frame(grid, bg=bg)
            cell.grid(row=0, column=i, padx=int(3 * s))
            cv = tk.Canvas(cell, width=cw, height=ch, bg=bg, highlightthickness=0, cursor="hand2")
            cv.pack()
            selected = (choice == current) or (choice == "" and not current)
            if choice == "photo":   # no picture chosen yet: a "+" card
                cv.create_image(0, 0, anchor="nw", image=rrect_tk(cw, ch, 10 * s, P["chip"], P["head_line"], 1.0))
                cv.create_text(cw / 2, ch / 2 - 8 * s, text="＋", fill=P["ink"], font=("Segoe UI", 18))
                cv.create_text(cw / 2, ch / 2 + 18 * s, text="Choose…", fill=P["muted"], font=("Segoe UI", 8))
            else:
                key = ("wallcard", choice, cw, ch, T["bg1"], T["bg2"], T.get("blob1"), T.get("blob2"))
                if key not in _SHAPES:
                    try:
                        im = wallpaper_pil(choice, cw, ch, T) if choice else backdrop_pil(cw, ch, T)
                    except Exception:
                        im = backdrop_pil(cw, ch, T)
                    big = Image.new("L", (cw * 3, ch * 3), 0)   # rounded corners, smooth
                    ImageDraw.Draw(big).rounded_rectangle((0, 0, cw * 3 - 1, ch * 3 - 1), radius=int(30 * s), fill=255)
                    im = im.convert("RGBA")
                    im.putalpha(big.resize((cw, ch), Image.LANCZOS))
                    _SHAPES[key] = ImageTk.PhotoImage(im)
                cv.create_image(0, 0, anchor="nw", image=_SHAPES[key])
            if selected:
                cv.create_image(0, 0, anchor="nw", image=rrect_tk(cw, ch, 10 * s, (255, 255, 255, 0), P["accent"], 3.0))
            cv.bind("<Button-1>", lambda e, c=choice: self.choose_wallpaper() if c == "photo" else
                    self.app.update_setting("wallpaper", c))
            tk.Label(cell, text=("✓ " if selected else "") + name, bg=bg, fg=P["ink"] if selected else P["muted"],
                     font=("Segoe UI", 8)).pack()
        if is_photo:
            row = tk.Frame(win, bg=bg)
            row.pack(anchor="w", pady=(int(6 * s), 0))
            self.small_button(row, "Change picture…", self.choose_wallpaper, P, primary=True).pack(side="left")

        if current:
            heading("Make it easy to read")

            def slider(label, lo, hi, value, key, scale, unit):
                r = tk.Frame(win, bg=bg)
                r.pack(anchor="w", fill="x")
                tk.Label(r, text=label, bg=bg, fg=P["ink"], font=("Segoe UI", 9), width=12, anchor="w").pack(side="left")
                val = tk.Label(r, text="", bg=bg, fg=P["muted"], font=("Segoe UI", 8), width=6, anchor="w")
                sc = tk.Scale(r, from_=lo, to=hi, orient="horizontal", showvalue=False, length=int(200 * s),
                              bg=P["accent"], troughcolor=P["chip"], activebackground=P["accent_hot"],
                              highlightthickness=0, bd=0, sliderrelief="flat", sliderlength=int(16 * s),
                              width=int(12 * s), cursor="hand2",
                              command=lambda v: val.configure(text=f"{int(float(v))}{unit}"))
                sc.set(value)
                sc.pack(side="left", pady=int(4 * s))
                val.pack(side="left", padx=int(6 * s))
                sc.bind("<ButtonRelease-1>", lambda e: self.app.update_setting(key, int(sc.get()) * scale))

            slider("Darken", 0, 70, int(round(float(st.get("wallpaper_dim", 0.3)) * 100)), "wallpaper_dim", 0.01, "%")
            slider("Soft blur", 0, 20, int(float(st.get("wallpaper_blur", 0))), "wallpaper_blur", 1, "")
            tk.Label(win, text="Tip: keep blur at 0 for the sharpest picture; add a little darkening\n"
                               "so the glass bubbles and text stand out.", bg=bg, fg=P["muted"],
                     font=("Segoe UI", 8), justify="left").pack(anchor="w", pady=(int(4 * s), 0))

        bar = tk.Frame(win, bg=bg)
        bar.pack(fill="x", pady=(int(14 * s), 0))
        self.small_button(bar, "Done", self.close, P, primary=True).pack(side="right")

    def choose_wallpaper(self):
        types = [("Pictures", "*.png *.jpg *.jpeg *.gif *.bmp *.webp"), ("All files", "*.*")]
        path = filedialog.askopenfilename(parent=self.win, title="Choose a chat wallpaper", filetypes=types)
        if not path:
            return
        try:
            with Image.open(path) as im:
                im.verify()
        except Exception:
            messagebox.showerror("Zee", "Sorry, I can't open that picture. Try a different file.", parent=self.win)
            return
        PHOTO_DIR.mkdir(exist_ok=True)
        for old in PHOTO_DIR.glob("wallpaper.*"):   # replace the previous wallpaper
            old.unlink(missing_ok=True)
        dest = PHOTO_DIR / f"wallpaper{Path(path).suffix.lower()}"
        shutil.copyfile(path, dest)
        self.app.update_setting("wallpaper", str(dest))

    def set_voice(self, key, value):
        self.app.settings[key] = value
        save_settings(self.app.settings)
        self.app.voice.apply_settings()
        self.render()

    def open(self):
        if self.win is not None and self.win.winfo_exists():
            self.win.deiconify()
            self.win.lift()
            return
        self.win = tk.Toplevel(self.app.root)
        self.win.title("Customize Zee")
        self.win.attributes("-topmost", True)
        self.win.resizable(False, False)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<MouseWheel>", self.on_wheel)
        chat = self.app.chat
        if chat.visible:
            x = chat.win.winfo_x() - int(340 * self.s) if chat.on_left else chat.win.winfo_x() + chat.w + 10
            self.win.geometry(f"+{max(0, x)}+{chat.win.winfo_y()}")
        self.render()

    def close(self):
        if self.win is not None:
            self.win.destroy()
            self.win = None

    def refresh(self):
        if self.win is not None and self.win.winfo_exists():
            self.render()

    def finish_layout(self):
        """Size the scrolling area to the content; add a scrollbar only if it doesn't fit on screen."""
        if self.win is None or not self.win.winfo_exists():
            return
        body, cv = self.body, self.body_cv
        body.update_idletasks()
        w, h = body.winfo_reqwidth(), body.winfo_reqheight() + int(14 * self.s)
        w = max(w, self.tabs_frame.winfo_reqwidth())
        L, T_, R, B = self.app.area
        room = (B - T_) - self.tabs_frame.winfo_reqheight() - int(70 * self.s)
        cv.configure(width=w, height=min(h, room), scrollregion=(0, 0, w, h))
        if h > room:
            self.body_sb.pack(side="right", fill="y")
        else:
            self.body_sb.pack_forget()
            cv.yview_moveto(0)
        self.fit_on_screen()

    def on_wheel(self, e):
        """Mouse wheel anywhere in the window scrolls it (lists keep their own scrolling)."""
        if isinstance(e.widget, tk.Listbox) or self.win is None:
            return
        try:
            if float(self.body_cv.cget("height")) < float(self.body_cv.bbox("all")[3]):
                self.body_cv.yview_scroll(int(-e.delta / 40), "units")
        except (tk.TclError, TypeError):
            pass

    def fit_on_screen(self):
        """Move the window up if its bottom would go past the taskbar."""
        win = self.win
        win.update_idletasks()
        L, T_, R, B = self.app.area
        h = win.winfo_reqheight() + int(56 * self.s)  # + title bar and a little breathing room
        x, y = win.winfo_x(), win.winfo_y()
        if y + h > B:
            win.geometry(f"+{x}+{max(T_, B - h)}")

    def render(self):
        s, top, st = self.s, self.win, self.app.settings
        for child in top.winfo_children():
            child.destroy()
        P = palette(T, st["glass"])
        bg = P["head"]
        top.configure(bg=bg, padx=0, pady=0)

        # tabs stay fixed at the top; everything below scrolls if it's taller than the screen
        tabs = self.tabs_frame = tk.Frame(top, bg=bg, padx=int(16 * s), pady=int(12 * s))
        tabs.pack(side="top", fill="x")
        area = tk.Frame(top, bg=bg)
        area.pack(side="top", fill="both", expand=True)
        self.body_sb = tk.Scrollbar(area, orient="vertical")
        self.body_cv = tk.Canvas(area, bg=bg, highlightthickness=0, yscrollcommand=self.body_sb.set)
        self.body_sb.configure(command=self.body_cv.yview)
        self.body_cv.pack(side="left", fill="both", expand=True)
        win = self.body = tk.Frame(self.body_cv, bg=bg, padx=int(16 * s), pady=0)
        self.body_cv.create_window(0, 0, window=win, anchor="nw")
        tk.Frame(win, bg=bg, height=int(4 * s)).pack()

        def heading(text):
            tk.Label(win, text=text, bg=bg, fg=P["ink"], font=("Segoe UI Semibold", 11)).pack(
                anchor="w", pady=(int(8 * s), int(4 * s)))

        top.after_idle(self.finish_layout)
        top.after(200, self.finish_layout)  # again once Windows has finished sizing it
        for key, label in (("theme", "🎨 Theme"), ("look", "🙂 Icon"), ("wall", "🖼 Wallpaper"),
                           ("font", "🔤 Fonts"), ("voice", "🎙 Voice")):
            sel = self.tab == key
            t = tk.Label(tabs, text=label, bg=P["accent"] if sel else P["chip"], fg="white" if sel else P["ink"],
                         font=("Segoe UI Semibold", 9), padx=int(12 * s), pady=int(5 * s), cursor="hand2")
            t.pack(side="left", padx=(0, int(6 * s)))
            t.bind("<Button-1>", lambda e, k=key: self.switch_tab(k))
        if self.tab == "look":
            self.render_look(P, bg, heading)
            return
        if self.tab == "font":
            self.render_fonts(P, bg, heading)
            return
        if self.tab == "voice":
            self.render_voice(P, bg, heading)
            return
        if self.tab == "wall":
            self.render_wallpaper(P, bg, heading)
            return

        # --- theme gallery
        heading("Themes")
        grid = tk.Frame(win, bg=bg)
        grid.pack(anchor="w")
        cw, ch = int(92 * s), int(58 * s)
        for i, (name, th) in enumerate(THEMES.items()):
            cell = tk.Frame(grid, bg=bg)
            cell.grid(row=i // 3, column=i % 3, padx=int(4 * s), pady=int(4 * s))
            cv = tk.Canvas(cell, width=cw, height=ch, highlightthickness=0, bg=bg, cursor="hand2")
            cv.pack()
            if HAS_PIL:
                cv.create_image(0, 0, image=card_tk(cw, ch, th, s), anchor="nw")
            else:
                img = make_backdrop(cw, ch, th, k=2)
                cv.create_image(0, 0, image=img, anchor="nw")
                cv.image = img  # keep a reference so Tk doesn't drop it
                tp = palette(th, 0.7)
                rounded_rect(cv, 8 * s, 10 * s, 52 * s, 24 * s, 7 * s, fill=tp["zee"],
                             outline=tp["zee"] if tp["solid"] else tp["zee_edge"])
                rounded_rect(cv, cw - 50 * s, 30 * s, cw - 8 * s, 44 * s, 7 * s, fill=tp["me"],
                             outline=tp["me"] if tp["solid"] else tp["me_edge"])
            selected = name == st["theme"]
            cv.create_rectangle(1, 1, cw - 1, ch - 1, outline=P["accent"] if selected else P["head_line"],
                                width=3 if selected else 1)
            cv.bind("<Button-1>", lambda e, n=name: self.app.set_theme(n))
            tk.Label(cell, text=("✓ " if selected else "") + name, bg=bg,
                     fg=P["ink"] if selected else P["muted"], font=("Segoe UI", 8)).pack()

        # --- colour pickers
        heading("Colors")
        colors = tk.Frame(win, bg=bg)
        colors.pack(anchor="w", fill="x")
        for i, (key, label) in enumerate(COLOR_KEYS):
            if not T.get(key):
                continue  # e.g. the solid theme has no glow lights
            row = tk.Frame(colors, bg=bg)
            row.grid(row=i // 2, column=i % 2, sticky="w", padx=(0, int(14 * s)), pady=int(2 * s))
            sw = tk.Label(row, bg=T[key], width=3, relief="flat", cursor="hand2",
                          highlightthickness=1, highlightbackground=P["head_line"])
            sw.pack(side="left")
            tk.Label(row, text=label, bg=bg, fg=P["ink"], font=("Segoe UI", 9)).pack(side="left", padx=int(6 * s))
            sw.bind("<Button-1>", lambda e, k=key, l=label: self.pick(k, l))

        # --- effect sliders
        heading("Effects")

        def slider(label, lo, hi, value, on_release=None, on_move=None, note=""):
            row = tk.Frame(win, bg=bg)
            row.pack(anchor="w", fill="x")
            tk.Label(row, text=label, bg=bg, fg=P["ink"], font=("Segoe UI", 9), width=19, anchor="w").pack(
                side="left")
            # In a Tk Scale, "bg" is the colour of the draggable handle.
            sc = tk.Scale(row, from_=lo, to=hi, orient="horizontal", showvalue=False, length=int(160 * s),
                          bg=P["accent"], troughcolor=P["chip"], activebackground=P["accent_hot"],
                          highlightthickness=0, bd=0, sliderrelief="flat", sliderlength=int(16 * s),
                          width=int(12 * s), cursor="hand2")
            sc.set(value)
            sc.pack(side="left", padx=int(6 * s), pady=int(4 * s))
            val = tk.Label(row, text="", bg=bg, fg=P["muted"], font=("Segoe UI", 8), width=6, anchor="w")
            val.pack(side="left")

            def moved(v):
                val.configure(text=f"{int(float(v))}{note}")
                if on_move:
                    on_move(float(v))
            sc.configure(command=moved)
            moved(value)
            if on_release:
                sc.bind("<ButtonRelease-1>", lambda e: on_release(float(sc.get())))

        slider("Glass clearness", 0, 100, int(st["glass"] * 100), note="%",
               on_release=lambda v: self.app.update_setting("glass", v / 100))
        slider("Window see-through", 0, 40, int(st["see_through"] * 100), note="%",
               on_move=lambda v: self.app.update_setting("see_through", v / 100, rebuild=False))
        if T.get("solid"):
            tk.Label(win, text="Glass clearness has no effect on the solid theme.", bg=bg, fg=P["muted"],
                     font=("Segoe UI", 8)).pack(anchor="w")

        # --- buttons
        bar = tk.Frame(win, bg=bg)
        bar.pack(fill="x", pady=(int(14 * s), 0))

        def button(text, cmd, primary=False):
            normal = P["accent"] if primary else P["chip"]
            b = tk.Label(bar, text=text, bg=normal, fg="white" if primary else P["ink"],
                         font=("Segoe UI Semibold", 9), padx=int(12 * s), pady=int(5 * s), cursor="hand2")
            b.pack(side="right", padx=(int(6 * s), 0))
            b.bind("<Button-1>", lambda e: cmd())
            b.bind("<Enter>", lambda e: b.configure(bg=P["accent_hot"] if primary else P["chip_hot"]))
            b.bind("<Leave>", lambda e: b.configure(bg=normal))

        button("Done", self.close, primary=True)
        button("Reset colors", self.app.reset_colors)
        if st["overrides"]:
            tk.Label(bar, text="✎ customized", bg=bg, fg=P["muted"], font=("Segoe UI", 8)).pack(side="left")

    def pick(self, key, label):
        color = colorchooser.askcolor(color=T[key], parent=self.win, title=f"Choose: {label}")[1]
        if color:
            self.app.settings["overrides"][key] = color
            self.app.apply_theme()


# ---------------------------------------------------------------- floating Zee
class Zee:
    def __init__(self):
        self.bot = Chatbot()
        self.settings = load_settings()
        self.root = tk.Tk()
        self.root.title("Zee")
        self.s = self.root.winfo_fpixels("1i") / 96  # DPI scale factor
        s = self.s
        self.size = int(84 * s)
        self.load_theme()

        r = self.root
        r.overrideredirect(True)                 # no title bar / border
        r.attributes("-topmost", True)           # always above other windows
        r.configure(bg=TRANSPARENT)
        r.attributes("-transparentcolor", TRANSPARENT)

        self.cv = tk.Canvas(r, width=self.size, height=self.size, bg=TRANSPARENT,
                            highlightthickness=0, cursor="hand2")
        self.cv.pack()

        self.area = work_area() or (0, 0, r.winfo_screenwidth(), r.winfo_screenheight())
        self.mode = tk.StringVar(value="orbit")
        self.angle = math.pi * 0.25              # start at the bottom-right of the orbit
        self.heading = random.uniform(0, 2 * math.pi)
        self.x, self.y = self.orbit_point()
        self.look = [0.0, 0.0]                   # where the eyes look (-1..1)
        self.next_blink, self.blink_until = time.time() + 2.5, 0.0
        self.hover = False
        self.drag = None
        self.typing = False
        self.talk_until = 0.0                    # Zee's mouth moves until this time while she speaks
        self.voice = Voice(self)
        self.customizer = Customizer(self)
        self.chat = ChatWindow(self)
        r.protocol("WM_DELETE_WINDOW", self.quit)

        self.cv.bind("<ButtonPress-1>", self.on_press)
        self.cv.bind("<B1-Motion>", self.on_drag)
        self.cv.bind("<ButtonRelease-1>", self.on_release)
        self.cv.bind("<Button-3>", self.on_menu)
        self.cv.bind("<Enter>", lambda e: setattr(self, "hover", True))
        self.cv.bind("<Leave>", lambda e: setattr(self, "hover", False))

        self.menu = tk.Menu(r, tearoff=0)
        self.menu.add_command(label="Chat with Zee", command=self.toggle_chat)
        self.menu.add_command(label="Themes & customize…", command=lambda: self.open_customizer("theme"))
        self.menu.add_command(label="Icon & profile photos…", command=lambda: self.open_customizer("look"))
        self.menu.add_command(label="Voice & microphone…", command=lambda: self.open_customizer("voice"))
        self.menu.add_separator()
        self.menu.add_radiobutton(label="Orbit around the screen", variable=self.mode, value="orbit")
        self.menu.add_radiobutton(label="Wander freely", variable=self.mode, value="wander")
        self.menu.add_radiobutton(label="Stay here", variable=self.mode, value="stay")
        self.menu.add_separator()
        self.menu.add_command(label="Quit Zee", command=self.quit)

        self.place()
        self.tick()
        if "--demo" in sys.argv:   # sample conversation, handy for previews
            self.chat.history = [("zee", "Hi! I'm Zee 👋\nAsk me anything, or tap a suggestion below.", "16:50"),
                                 ("me", "habari, unaitwa nani?", "16:50"),
                                 ("zee", "Mimi ni Zee, rafiki yako wa desktop.", "16:50"),
                                 ("me", "tell me a joke", "16:51"),
                                 ("zee", "Why do programmers prefer dark mode? Because light attracts bugs!", "16:51")]
            self.chat.render_history()
        if "--chat" in sys.argv or "--demo" in sys.argv:
            r.after(300, self.toggle_chat)
        if "--customize" in sys.argv:
            r.after(900, self.customizer.open)

    # ---------- themes ----------
    def load_theme(self):
        th = dict(THEMES[self.settings["theme"]])
        th.update(self.settings.get("overrides", {}))
        T.clear()
        T.update(th)
        style = self.settings.get("icon_style", "Classic")
        LOOK.update(style=style if style in STYLE_DRAWERS else "Classic",
                    zee_photo=self.settings.get("zee_photo", ""), my_photo=self.settings.get("my_photo", ""),
                    my_emoji=self.settings.get("my_emoji", ""))

    def quit(self):
        self.voice.shutdown()
        self.root.destroy()

    def open_customizer(self, tab):
        self.customizer.tab = tab
        self.customizer.open()
        self.customizer.refresh()

    def apply_theme(self):
        self.load_theme()
        save_settings(self.settings)
        self.chat.rebuild()
        self.customizer.refresh()

    def set_theme(self, name):
        self.settings["theme"] = name
        self.settings["overrides"] = {}   # a fresh preset starts from its own colours
        self.apply_theme()

    def reset_colors(self):
        self.settings["overrides"] = {}
        self.apply_theme()

    def update_setting(self, key, value, rebuild=True):
        self.settings[key] = value
        if rebuild:
            self.apply_theme()
        else:
            save_settings(self.settings)
            self.chat.win.attributes("-alpha", 1 - float(self.settings["see_through"]))

    # ---------- movement ----------
    def orbit_point(self):
        L, T_, R, B = self.area
        m, pad = self.size, 16 * self.s
        rx, ry = (R - L - m) / 2 - pad, (B - T_ - m) / 2 - pad
        cx, cy = (L + R) / 2, (T_ + B) / 2
        return cx + rx * math.cos(self.angle) - m / 2, cy + ry * math.sin(self.angle) - m / 2

    def move(self):
        L, T_, R, B = self.area
        m, s = self.size, self.s
        if self.mode.get() == "orbit":
            self.angle += 2 * math.pi * FRAME_MS / 1000 / ORBIT_SECONDS
            tx, ty = self.orbit_point()
            dx, dy = (tx - self.x) * 0.08, (ty - self.y) * 0.08
            step = math.hypot(dx, dy)
            cap = 9 * s                          # glide back smoothly after a drag
            if step > cap:
                dx, dy = dx / step * cap, dy / step * cap
            self.x += dx
            self.y += dy
        elif self.mode.get() == "wander":
            self.heading += random.uniform(-0.06, 0.06)
            speed = 1.7 * s
            self.x += math.cos(self.heading) * speed
            self.y += math.sin(self.heading) * speed
            if self.x < L or self.x > R - m:
                self.heading = math.pi - self.heading
                self.x = min(max(self.x, L), R - m)
            if self.y < T_ or self.y > B - m:
                self.heading = -self.heading
                self.y = min(max(self.y, T_), B - m)

    def place(self):
        self.root.geometry(f"{self.size}x{self.size}+{int(self.x)}+{int(self.y)}")

    def tick(self):
        now = time.time()
        px, py = self.x, self.y
        paused = self.chat.visible or self.drag is not None or self.hover
        if not paused:
            self.move()
        # Eyes follow the direction of travel (or look at the chat when it's open).
        dx, dy = self.x - px, self.y - py
        d = math.hypot(dx, dy)
        want = (dx / d, dy / d) if d > 0.2 else (0.0, 0.0)
        if self.chat.visible:
            want = (-1.0 if self.chat.on_left else 1.0, 0.2)
        self.look[0] += (want[0] - self.look[0]) * 0.15
        self.look[1] += (want[1] - self.look[1]) * 0.15
        if now > self.next_blink:
            self.blink_until = now + 0.14
            self.next_blink = now + random.uniform(2.5, 5.5)
        if (int(px), int(py)) != (int(self.x), int(self.y)):
            self.place()
        self.cv.delete("all")
        m = self.size
        bob = math.sin(now * 2.2) * 2.5 * self.s
        speaking = now < self.talk_until and int(now * 7) % 2 == 0   # mouth opens and closes while talking
        draw_face(self.cv, m / 2, m / 2 + bob, m * 0.40, look=self.look, blink=now < self.blink_until,
                  talking=self.typing or speaking, key_bg=FLOAT_EDGE, hold=False)
        self.root.after(FRAME_MS, self.tick)

    # ---------- mouse ----------
    def on_press(self, e):
        self.drag = {"x": e.x_root, "y": e.y_root, "ox": self.x, "oy": self.y, "moved": False}

    def on_drag(self, e):
        d = self.drag
        if not d:
            return
        dx, dy = e.x_root - d["x"], e.y_root - d["y"]
        if d["moved"] or math.hypot(dx, dy) > 4:
            d["moved"] = True
            self.x, self.y = d["ox"] + dx, d["oy"] + dy
            self.place()
            if self.chat.visible:
                self.chat.place_near()

    def on_release(self, e):
        moved = self.drag and self.drag["moved"]
        self.drag = None
        if not moved:
            self.toggle_chat()

    def on_menu(self, e):
        self.menu.tk_popup(e.x_root, e.y_root)

    def toggle_chat(self):
        if self.chat.visible:
            self.chat.hide()
        else:
            self.chat.show()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    Zee().run()
