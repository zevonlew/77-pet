import argparse
import calendar
import ctypes
import ctypes.wintypes
import html
import json
import math
import mimetypes
import os
import queue
import random
import re
import shutil
import smtplib
import ssl
import sys
import threading
import time
import tkinter as tk
import urllib.request
import webbrowser
from io import BytesIO
from email.message import EmailMessage
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from datetime import datetime, timedelta

try:
    from PIL import Image, ImageTk
except ImportError:
    Image = None
    ImageTk = None

from .assets import FOOD_TYPES
from .character_assets import ensure_assets, get_character_asset_dir, get_sprite_manifest
from .characters import CharacterFactory, default_character_names
from .config import (
    ASSET_DIR,
    BUBBLE_HEIGHT,
    FOOD_ASSET_DIR,
    LONG_IDLE_SECONDS,
    MOUSE_IDLE_FOLLOW_SECONDS,
    PROJECT_ROOT,
    SPRITE_SIZE,
    TICK_MS,
    TRANSPARENT_COLOR,
)
from .stats import HungerMeter, ThirstMeter
from .system import (
    WindowsInputMonitor,
    acquire_single_instance,
    get_work_area,
    get_work_areas,
    keep_window_visible,
    protect_from_show_desktop,
    set_window_bounds,
    set_window_z_order,
    show_window_in_taskbar,
)
from .preferences import load_settings, save_settings
from .wardrobe import OutfitFactory, default_character_outfits
from .weather import LocationWeatherService, get_json, parse_sunset_time, weather_advice


def clamp(value, low, high):
    return min(max(value, low), high)


def distance(ax, ay, bx, by):
    return math.hypot(ax - bx, ay - by)


def geometry_offset(x, y):
    return f"{int(x):+d}{int(y):+d}"


def parse_hhmm(value):
    if not isinstance(value, str):
        return None
    try:
        return datetime.strptime(value, "%H:%M").time()
    except ValueError:
        return None


def clean_header_value(value):
    return re.sub(r"[\r\n]+", " ", str(value or "")).strip()


INPUT_FIELD_BG = "#fffaf3"
INPUT_FIELD_PANEL_BG = "#ead8bc"
PREVIEW_FIELD_BG = "#f8ead5"
BUTTON_FIELD_BG = "#fff1d9"
BUTTON_FIELD_HOVER_BG = "#ffe5bd"
INPUT_CARET_COLOR = "#5f3a24"
AUTOCLICK_MIN_INTERVAL_MS = 20
AUTOCLICK_MAX_INTERVAL_MS = 60000
AUTOCLICK_DEFAULT_INTERVAL_MS = 100
AUTOCLICK_MAX_START_DELAY_SECONDS = 30
AUTOCLICK_DEFAULT_LOOP_INTERVAL_MS = 1000
AUTOCLICK_MAX_LOOP_INTERVAL_MS = 3600000
AUTOCLICK_DEFAULT_LOOP_COUNT = 1
AUTOCLICK_MAX_LOOP_COUNT = 9999
VK_F8 = 0x77
VK_F9 = 0x78
VK_LBUTTON = 0x01
VK_RBUTTON = 0x02
VK_MBUTTON = 0x04
WH_KEYBOARD_LL = 13
WH_MOUSE_LL = 14
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
WM_LBUTTONDOWN = 0x0201
WM_RBUTTONDOWN = 0x0204
WM_MBUTTONDOWN = 0x0207
WM_MOUSEWHEEL = 0x020A
KEYEVENTF_KEYUP = 0x0002
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_WHEEL = 0x0800
LLKHF_INJECTED = 0x00000010
LLMHF_INJECTED = 0x00000001


def blend_hex_color(base, tint, amount):
    base = str(base).lstrip("#")
    tint = str(tint).lstrip("#")
    if len(base) != 6 or len(tint) != 6:
        return f"#{base}" if len(base) == 6 else INPUT_FIELD_BG
    amount = max(0.0, min(1.0, float(amount)))
    channels = []
    for index in (0, 2, 4):
        left = int(base[index : index + 2], 16)
        right = int(tint[index : index + 2], 16)
        channels.append(round(left + (right - left) * amount))
    return "#" + "".join(f"{value:02x}" for value in channels)


def themed_field_palette(theme):
    return {
        "input_bg": blend_hex_color(theme.bubble_fill, theme.menu_bg, 0.42),
        "panel_bg": blend_hex_color(theme.bubble_fill, theme.menu_active_bg, 0.30),
        "preview_bg": blend_hex_color(theme.menu_bg, theme.menu_active_bg, 0.20),
        "button_bg": blend_hex_color(theme.bubble_fill, theme.menu_active_bg, 0.18),
        "button_hover_bg": blend_hex_color(theme.bubble_fill, theme.menu_active_bg, 0.34),
        "edge": blend_hex_color(theme.bubble_outline, theme.menu_active_bg, 0.20),
        "active_row_bg": blend_hex_color(theme.bubble_fill, theme.menu_active_bg, 0.12),
        "disabled_bg": blend_hex_color(theme.menu_bg, "#b8afa6", 0.30),
        "disabled_fg": blend_hex_color(theme.menu_fg, "#9a8f83", 0.45),
        "caret": theme.bubble_text,
    }


def style_input_field(widget, bg=INPUT_FIELD_BG, hide_insert=False, caret=INPUT_CARET_COLOR):
    options = {
        "bg": bg,
        "highlightthickness": 0,
        "bd": 0,
    }
    if hide_insert:
        options.update(
            {
                "insertbackground": bg,
                "insertwidth": 0,
                "insertofftime": 0,
                "insertontime": 0,
            }
        )
    else:
        options.update(
            {
                "insertbackground": caret,
                "insertwidth": 2,
                "insertofftime": 300,
                "insertontime": 600,
            }
        )
    try:
        widget.configure(**options)
    except tk.TclError:
        pass


def style_preview_text(widget, bg=PREVIEW_FIELD_BG):
    try:
        widget.configure(
            bg=bg,
            cursor="arrow",
            takefocus=0,
            highlightthickness=0,
            highlightbackground=bg,
            highlightcolor=bg,
            bd=0,
            insertwidth=0,
            insertofftime=0,
            insertontime=0,
        )
    except tk.TclError:
        pass


def use_arrow_cursor_outside_inputs(widget):
    if not isinstance(widget, (tk.Entry, tk.Text, ttk.Entry, ttk.Combobox, tk.Spinbox)):
        try:
            widget.configure(cursor="arrow")
        except tk.TclError:
            pass
    for child in widget.winfo_children():
        use_arrow_cursor_outside_inputs(child)


def make_display_widget_passive(widget):
    try:
        widget.configure(takefocus=0)
    except tk.TclError:
        pass
    if isinstance(widget, tk.Text):
        try:
            widget.configure(
                cursor="arrow",
                insertwidth=0,
                insertofftime=0,
                insertontime=0,
            )
        except tk.TclError:
            pass
    elif isinstance(widget, (tk.Frame, tk.Label, tk.Canvas, tk.Scrollbar)):
        try:
            widget.configure(cursor="arrow")
        except tk.TclError:
            pass


def hide_native_caret(widget):
    if sys.platform != "win32":
        return
    try:
        hwnd = int(widget.winfo_id())
    except (tk.TclError, ValueError):
        hwnd = 0
    try:
        ctypes.windll.user32.HideCaret(hwnd)
        ctypes.windll.user32.HideCaret(0)
    except Exception:
        pass


def suppress_display_caret(widget):
    if getattr(widget, "_display_caret_suppressed", False):
        return
    widget._display_caret_suppressed = True

    def hide(event=None):
        target = getattr(event, "widget", widget)
        if isinstance(target, tk.Text):
            try:
                target.configure(insertwidth=0, insertofftime=0, insertontime=0)
            except tk.TclError:
                pass
        hide_native_caret(target)
        hide_native_caret(widget)

    for sequence in ("<FocusIn>", "<Enter>", "<Motion>", "<Button-1>", "<ButtonRelease-1>", "<KeyRelease>"):
        widget.bind(sequence, hide, add="+")
    for delay in (0, 50, 150, 300):
        try:
            widget.after(delay, hide)
        except tk.TclError:
            pass


def suppress_display_caret_outside_entries(window):
    if getattr(window, "_display_caret_outside_entries_suppressed", False):
        return
    window._display_caret_outside_entries_suppressed = True

    def hide_when_not_typing(event=None):
        try:
            focus = window.focus_get()
        except tk.TclError:
            focus = None
        if isinstance(focus, (tk.Entry, tk.Text, ttk.Entry, ttk.Combobox)):
            return
        target = getattr(event, "widget", window)
        hide_native_caret(target)
        hide_native_caret(window)

    for sequence in ("<FocusIn>", "<Enter>", "<Motion>", "<ButtonRelease-1>"):
        window.bind(sequence, hide_when_not_typing, add="+")
    for delay in (0, 80, 180, 350, 700):
        try:
            window.after(delay, hide_when_not_typing)
        except tk.TclError:
            pass


def focus_without_visible_caret(window, bg=None):
    if getattr(window, "_no_caret_focus_sink", None) is None:
        try:
            bg = bg or window.cget("bg")
        except tk.TclError:
            bg = bg or "#ffffff"
        sink = tk.Frame(
            window,
            width=1,
            height=1,
            bg=bg,
            takefocus=1,
            highlightthickness=0,
            bd=0,
        )
        sink.place(x=-20, y=-20)
        window._no_caret_focus_sink = sink
    sink = window._no_caret_focus_sink

    def focus_sink():
        try:
            window.lift()
            sink.focus_force()
            hide_native_caret(sink)
            hide_native_caret(window)
        except tk.TclError:
            pass

    for delay in (0, 50, 150, 300):
        try:
            window.after(delay, focus_sink)
        except tk.TclError:
            pass
    return sink


def make_display_tree_passive(widget):
    make_display_widget_passive(widget)
    suppress_display_caret(widget)
    for child in widget.winfo_children():
        make_display_tree_passive(child)


NativeTkButton = tk.Button
NativeTkFrame = tk.Frame


class RoundedFrame(NativeTkFrame):
    def __init__(self, master=None, **kwargs):
        self._round_fill = kwargs.pop("bg", kwargs.pop("background", "#ffffff"))
        self._round_outline = kwargs.pop("highlightbackground", self._round_fill)
        self._round_thickness = int(kwargs.pop("highlightthickness", 0) or 0)
        self._round_radius = int(kwargs.pop("radius", 10) or 10)
        parent_bg = self._parent_bg(master, self._round_fill)
        super().__init__(master, bg=parent_bg, highlightthickness=0, bd=kwargs.pop("bd", 0), **kwargs)
        self._round_canvas = tk.Canvas(self, bg=parent_bg, highlightthickness=0, bd=0)
        self._round_canvas.place(x=0, y=0, relwidth=1, relheight=1)
        self._lower_round_canvas()
        self.bind("<Configure>", lambda event: self._draw_round_background())
        self._draw_round_background()

    def _parent_bg(self, master, fallback):
        try:
            return master.cget("bg")
        except Exception:
            return fallback

    def _round_rect(self, x1, y1, x2, y2, radius, **kwargs):
        radius = min(radius, max(1, int((y2 - y1) / 2)), max(1, int((x2 - x1) / 2)))
        points = [
            x1 + radius, y1,
            x2 - radius, y1,
            x2, y1,
            x2, y1 + radius,
            x2, y2 - radius,
            x2, y2,
            x2 - radius, y2,
            x1 + radius, y2,
            x1, y2,
            x1, y2 - radius,
            x1, y1 + radius,
            x1, y1,
        ]
        return self._round_canvas.create_polygon(points, smooth=True, splinesteps=12, **kwargs)

    def _lower_round_canvas(self):
        try:
            self.tk.call("lower", self._round_canvas._w)
        except tk.TclError:
            pass

    def _draw_round_background(self):
        self._round_canvas.delete("all")
        width = max(1, self.winfo_width())
        height = max(1, self.winfo_height())
        inset = max(0, self._round_thickness)
        self._round_rect(
            inset,
            inset,
            width - inset,
            height - inset,
            self._round_radius,
            fill=self._round_fill,
            outline=self._round_outline,
            width=self._round_thickness,
        )
        self._lower_round_canvas()

    def configure(self, cnf=None, **kwargs):
        if cnf:
            kwargs.update(cnf)
        redraw = False
        if "bg" in kwargs or "background" in kwargs:
            self._round_fill = kwargs.pop("bg", kwargs.pop("background", self._round_fill))
            redraw = True
        if "highlightbackground" in kwargs:
            self._round_outline = kwargs.pop("highlightbackground")
            redraw = True
        if "highlightthickness" in kwargs:
            self._round_thickness = int(kwargs.pop("highlightthickness") or 0)
            redraw = True
        if "radius" in kwargs:
            self._round_radius = int(kwargs.pop("radius") or 10)
            redraw = True
        if kwargs:
            super().configure(**kwargs)
        if redraw:
            self._draw_round_background()

    config = configure

    def cget(self, key):
        if key in {"bg", "background"}:
            return self._round_fill
        if key == "highlightbackground":
            return self._round_outline
        if key == "highlightthickness":
            return self._round_thickness
        return super().cget(key)

    def winfo_children(self):
        return [child for child in super().winfo_children() if child is not getattr(self, "_round_canvas", None)]


class RoundedButton(tk.Canvas):
    def __init__(self, master=None, **kwargs):
        self.command = kwargs.pop("command", None)
        self.text = kwargs.pop("text", "")
        self.bg_color = kwargs.pop("bg", kwargs.pop("background", "#ffffff"))
        self.fg_color = kwargs.pop("fg", kwargs.pop("foreground", "#333333"))
        self.active_bg = kwargs.pop("activebackground", self.bg_color)
        self.active_fg = kwargs.pop("activeforeground", self.fg_color)
        self.disabled_bg = kwargs.pop("disabledbackground", "#e9e3da")
        self.disabled_fg = kwargs.pop("disabledforeground", "#9a8f83")
        self.font = kwargs.pop("font", ("Microsoft YaHei UI", 9))
        self.padx = int(kwargs.pop("padx", 12) or 0)
        self.pady = int(kwargs.pop("pady", 6) or 0)
        self.radius = int(kwargs.pop("radius", 8) or 8)
        self.state = kwargs.pop("state", "normal")
        self.cursor_name = kwargs.pop("cursor", "hand2")
        self.anchor = kwargs.pop("anchor", "center")
        self.justify = kwargs.pop("justify", "center")
        self.wraplength = kwargs.pop("wraplength", None)
        width_chars = kwargs.pop("width", None)
        height_lines = kwargs.pop("height", None)
        kwargs.pop("relief", None)
        kwargs.pop("bd", None)
        kwargs.pop("borderwidth", None)
        kwargs.pop("highlightthickness", None)

        text_lines = str(self.text).splitlines() or [str(self.text)]
        text_width = max(1, max(len(line) for line in text_lines)) * 9
        if width_chars:
            text_width = max(text_width, int(width_chars) * 9)
        canvas_width = max(34, text_width + self.padx * 2)
        canvas_height = max(26, (int(height_lines) * 18 if height_lines else len(text_lines) * 18) + self.pady * 2)
        parent_bg = self._parent_bg(master, self.bg_color)
        super().__init__(
            master,
            width=canvas_width,
            height=canvas_height,
            bg=parent_bg,
            highlightthickness=0,
            bd=0,
            cursor=self.cursor_name if self.state != "disabled" else "arrow",
            **kwargs,
        )
        self.bind("<Configure>", lambda event: self._draw())
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self._hover = False
        self._pressed = False
        self._draw()

    def _resize_to_text(self):
        text_lines = str(self.text).splitlines() or [str(self.text)]
        text_width = max(1, max(len(line) for line in text_lines)) * 9
        width = max(int(float(self.cget("width") or 0)), min(420, text_width + self.padx * 2))
        height = max(26, len(text_lines) * 18 + self.pady * 2)
        super().configure(width=width, height=height)

    def _parent_bg(self, master, fallback):
        try:
            return master.cget("bg")
        except Exception:
            return fallback

    def _round_rect(self, x1, y1, x2, y2, radius, **kwargs):
        radius = min(radius, max(1, int((y2 - y1) / 2)), max(1, int((x2 - x1) / 2)))
        points = [
            x1 + radius, y1,
            x2 - radius, y1,
            x2, y1,
            x2, y1 + radius,
            x2, y2 - radius,
            x2, y2,
            x2 - radius, y2,
            x1 + radius, y2,
            x1, y2,
            x1, y2 - radius,
            x1, y1 + radius,
            x1, y1,
        ]
        return self.create_polygon(points, smooth=True, splinesteps=12, **kwargs)

    def _draw(self):
        self.delete("all")
        width = max(1, self.winfo_width())
        height = max(1, self.winfo_height())
        if self.state == "disabled":
            fill = self.disabled_bg
            text_fill = self.disabled_fg
        elif self._pressed:
            fill = self.active_bg
            text_fill = self.active_fg
        elif self._hover:
            fill = self.active_bg
            text_fill = self.active_fg
        else:
            fill = self.bg_color
            text_fill = self.fg_color
        self._round_rect(1, 1, width - 1, height - 1, self.radius, fill=fill, outline=fill)
        if str(self.anchor).lower() in {"w", "west"}:
            text_x = self.padx
            text_anchor = "w"
        elif str(self.anchor).lower() in {"e", "east"}:
            text_x = width - self.padx
            text_anchor = "e"
        else:
            text_x = width / 2
            text_anchor = "center"
        self.create_text(
            text_x,
            height / 2,
            text=self.text,
            fill=text_fill,
            font=self.font,
            anchor=text_anchor,
            justify=self.justify,
            width=self.wraplength,
        )

    def _on_enter(self, _event):
        if self.state == "disabled":
            return
        self._hover = True
        self._draw()

    def _on_leave(self, _event):
        self._hover = False
        self._pressed = False
        self._draw()

    def _on_press(self, _event):
        if self.state == "disabled":
            return
        self._pressed = True
        self._draw()

    def _on_release(self, _event):
        if self.state == "disabled":
            return
        was_pressed = self._pressed
        self._pressed = False
        self._draw()
        if was_pressed and callable(self.command):
            self.command()

    def configure(self, cnf=None, **kwargs):
        if cnf:
            kwargs.update(cnf)
        redraw = False
        for key, value in list(kwargs.items()):
            if key in {"text"}:
                self.text = value
                self._resize_to_text()
                redraw = True
                kwargs.pop(key)
            elif key in {"command"}:
                self.command = value
                kwargs.pop(key)
            elif key in {"bg", "background"}:
                self.bg_color = value
                redraw = True
                kwargs.pop(key)
            elif key in {"fg", "foreground"}:
                self.fg_color = value
                redraw = True
                kwargs.pop(key)
            elif key == "activebackground":
                self.active_bg = value
                redraw = True
                kwargs.pop(key)
            elif key == "activeforeground":
                self.active_fg = value
                redraw = True
                kwargs.pop(key)
            elif key == "font":
                self.font = value
                self._resize_to_text()
                redraw = True
                kwargs.pop(key)
            elif key == "anchor":
                self.anchor = value
                redraw = True
                kwargs.pop(key)
            elif key == "justify":
                self.justify = value
                redraw = True
                kwargs.pop(key)
            elif key == "wraplength":
                self.wraplength = value
                redraw = True
                kwargs.pop(key)
            elif key == "state":
                self.state = value
                super().configure(cursor=self.cursor_name if value != "disabled" else "arrow")
                redraw = True
                kwargs.pop(key)
            elif key == "cursor":
                self.cursor_name = value
                super().configure(cursor=value if self.state != "disabled" else "arrow")
                kwargs.pop(key)
            elif key in {"relief", "bd", "borderwidth", "highlightthickness"}:
                kwargs.pop(key)
        if kwargs:
            super().configure(**kwargs)
        if redraw:
            self._draw()

    config = configure

    def cget(self, key):
        if key in {"text"}:
            return self.text
        if key in {"bg", "background"}:
            return self.bg_color
        if key in {"fg", "foreground"}:
            return self.fg_color
        if key == "state":
            return self.state
        return super().cget(key)

    def invoke(self):
        if self.state != "disabled" and callable(self.command):
            return self.command()
        return None


WEATHER_REFRESH_MS = 3 * 60 * 1000
WINDOW_ANIMATION_MS = 240
WINDOW_ANIMATION_STEPS = 12
WINDOW_ENTER_OFFSET = 24
WINDOW_EXIT_OFFSET = 18
DISPLAY_REFRESH_SECONDS = 1.0
DEFAULT_MEMO_SMTP_SERVER = "smtp.qq.com"
DEFAULT_MEMO_SMTP_SSL_PORT = 465
DEFAULT_MEMO_SMTP_TLS_PORT = 587
MEMO_SMTP_TIMEOUT = 45
MEMO_FILE_DIR = PROJECT_ROOT / "files"
MEMO_IMAGE_DIR = MEMO_FILE_DIR
LEGACY_MEMO_IMAGE_DIR = PROJECT_ROOT / "memo_images"
LEGACY_MEMO_FILE_DIR = PROJECT_ROOT / "memo_files"
MEMO_IMAGE_EXTS = {".png", ".gif", ".jpg", ".jpeg", ".bmp", ".webp"}
MEMO_EMAIL_MAX_IMAGE_BYTES = 900 * 1024
MEMO_EMAIL_MAX_FILE_BYTES = 8 * 1024 * 1024
MEMO_EMAIL_MAX_TOTAL_ATTACHMENT_BYTES = 12 * 1024 * 1024
TIME_LEVEL_SECONDS = 5 * 60 * 60
TIME_PROGRESS_SAVE_SECONDS = 60
ENABLE_RIFT_EVENT = False
CLICK_FEEDBACK_MIN_INTERVAL = 0.22

SCALE_OPTIONS = [
    ("1/4（超小）", 0.25),
    ("2/4（小）", 0.5),
    ("3/4（一般小）", 0.75),
    ("4/4（正常）", 1.0),
]


FUN_EVENTS = [
    "groom",
    "stretch",
    "inspect_mouse",
    "tiny_patrol",
    "daydream",
    "tail_chase",
    "hide",
    "keyboard_guard",
    "sniff_food",
    "compliment",
]

JOKE_API_PROVIDERS = [
    {
        "key": "vvhan_joke",
        "name": "韩小韩API",
        "url": "https://api.vvhan.com/api/joke?type=json",
    },
    {
        "key": "timeless_joke",
        "name": "TimelessQ 笑话",
        "url": "https://api.timelessq.com/joke/random",
    },
    {
        "key": "mir6_joke",
        "name": "米人API",
        "url": "https://api.mir6.com/api/yulu?txt=3&type=json",
    },
    {
        "key": "apiopen_joke",
        "name": "apiopen.top",
        "url": "https://api.apiopen.top/api/getJoke",
    },
    {
        "key": "laifudao_joke",
        "name": "来福岛笑话",
        "url": "http://api.laifudao.com/open/xiaohua.json",
    },
]

FACT_API_PROVIDERS = [
    {
        "key": "useless_facts",
        "name": "Useless Facts API",
        "url": "https://uselessfacts.jsph.pl/api/v2/facts/random?language=en",
    },
    {
        "key": "numbers",
        "name": "Numbers API",
        "url": "http://numbersapi.com/random/trivia?json",
    },
    {
        "key": "catfact_ninja",
        "name": "Catfact Ninja",
        "url": "https://catfact.ninja/fact",
    },
    {
        "key": "dog_api",
        "name": "Dog API",
        "url": "https://dogapi.dog/api/v2/facts",
    },
    {
        "key": "meowfacts",
        "name": "MeowFacts",
        "url": "https://meowfacts.herokuapp.com/",
    },
]

LOT_RESULTS = [
    ("上上签", "适合主动一点，今天的好运偏向先迈出去的人。"),
    ("上签", "适合推进正事，别把好状态浪费在反复犹豫里。"),
    ("中上签", "稳扎稳打会有收获，先做最清楚的那一步。"),
    ("中签", "今天宜整理、复盘、补齐小缺口。"),
    ("小吉", "不用急着赢，保持节奏就是赢。"),
    ("末吉", "适合低调处理，不适合硬碰硬。"),
    ("待转运", "先喝水、伸展、换个角度，运气会慢慢回头。"),
]

FALLBACK_JOKES = [
    "为什么程序员喜欢黑暗模式？因为光会吸引 bug。",
    "我刚刚讲了一个 UDP 笑话，不知道你收没收到。",
    "有个函数很孤独，因为它没有被调用。",
]

FALLBACK_FACTS = [
    "冷知识：蜂蜜在合适保存条件下很难变质。",
    "冷知识：章鱼有三颗心脏，而且血液偏蓝色。",
    "冷知识：香蕉从植物学角度属于浆果。草莓反而不算真正的浆果。",
    "冷知识：人的鼻子和耳朵看起来会一直变大，主要和软骨、皮肤弹性变化有关。",
    "冷知识：月球正在以每年约 3.8 厘米的速度缓慢远离地球。",
    "冷知识：热水在某些条件下可能比冷水更快结冰，这被称为姆潘巴效应。",
    "冷知识：世界上第一封电子邮件大约发送于 1971 年。",
    "冷知识：人类指纹在胎儿时期就会形成，而且会受微小环境差异影响。",
]

MANUAL_HOLIDAYS = {
    "01-01": {"localName": "元旦", "name": "New Year's Day"},
    "02-14": {"localName": "情人节", "name": "Valentine's Day"},
    "10-01": {"localName": "国庆节", "name": "National Day"},
    "12-24": {"localName": "平安夜", "name": "Christmas Eve"},
    "12-25": {"localName": "圣诞节", "name": "Christmas Day"},
}

HOLIDAY_NAME_ZH = {
    "new year's day": "元旦",
    "spring festival": "春节",
    "chinese new year": "春节",
    "qing ming jie": "清明节",
    "qingming festival": "清明节",
    "tomb-sweeping day": "清明节",
    "labour day": "劳动节",
    "labor day": "劳动节",
    "dragon boat festival": "端午节",
    "mid-autumn festival": "中秋节",
    "national day": "国庆节",
    "christmas eve": "平安夜",
    "christmas day": "圣诞节",
    "christmas": "圣诞节",
    "valentine's day": "情人节",
    "children's day": "儿童节",
}


class DesktopPet:
    def __init__(self):
        self.settings = load_settings()
        self.character_id = self.normalize_character_id(self.settings.get("character_id", "cat"))
        self.character_names = self.ensure_character_names(self.settings.get("character_names"))
        self.character_outfits = self.ensure_character_outfits(self.settings.get("character_outfits"))
        self.character_progress = self.ensure_character_progress(self.settings.get("character_progress"))
        self.settings["character_progress"] = self.character_progress
        self.last_time_growth_update = time.time()
        self.next_time_growth_save = self.last_time_growth_update + TIME_PROGRESS_SAVE_SECONDS
        self.outfit_id = self.normalize_outfit_id(self.character_outfits.get(self.character_id, "none"), self.character_id)
        self.character_outfits[self.character_id] = self.outfit_id
        self.settings["character_outfits"] = self.character_outfits
        self.character = CharacterFactory.create(self.character_id)
        self.pet_name = self.character_names.get(self.character_id, self.character.default_name)
        self.scale_ratio = self.normalize_scale_ratio(self.settings.get("pet_scale", 1.0))
        self.window_layer = self.normalize_window_layer(self.settings.get("window_layer", "top"))
        self.sleep_locked = False
        self.update_scale_metrics()
        ensure_assets(character_ids=[self.character_id], outfit_ids=[self.outfit_id])
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title(self.pet_name)
        self.root.overrideredirect(True)
        self.root.configure(bg=TRANSPARENT_COLOR)
        self.window_alpha = 1.0
        self.window_visible_y = None
        self.window_anim_after = None
        self.is_closing = False
        self.exit_requested = False
        self.reminder_window = None
        self.reminder_status_var = None
        self.autoclicker_window = None
        self.autoclicker_after = None
        self.autoclicker_running = False
        self.autoclicker_interval_ms = AUTOCLICK_DEFAULT_INTERVAL_MS
        self.autoclicker_button = "left"
        self.autoclicker_count = 0
        self.autoclicker_points = []
        self.autoclicker_point_index = 0
        self.autoclicker_use_recorded_intervals = False
        self.autoclicker_loop_enabled = False
        self.autoclicker_loop_interval_ms = AUTOCLICK_DEFAULT_LOOP_INTERVAL_MS
        self.autoclicker_loop_count = AUTOCLICK_DEFAULT_LOOP_COUNT
        self.autoclicker_completed_loops = 0
        self.autoclicker_status_var = None
        self.autoclicker_hotkey_down = False
        self.autoclicker_record_hotkey_down = False
        self.autoclicker_refresh_controls = None
        if sys.platform == "win32":
            self.root.wm_attributes("-transparentcolor", TRANSPARENT_COLOR)
        self.set_window_alpha(1.0)

        self.canvas = tk.Canvas(
            self.root,
            width=self.base_window_width,
            height=self.base_window_height,
            bg=TRANSPARENT_COLOR,
            highlightthickness=0,
            bd=0,
        )
        self.canvas.pack()

        self.refresh_scaled_assets()
        self.bubble_height = self.base_bubble_height
        self.window_height = self.base_window_height
        self.window_width = self.base_window_width
        self.image_item = self.canvas.create_image(self.mid_x(), self.image_y(), image=self.images["idle"])
        self.bubble = None
        self.bubble_after = None
        self.food_items = []
        self.rift_items = []
        self.zzz_items = []
        self.surprise_items = []
        self.level_up_items = []

        self.work_areas = [tuple(area) for area in get_work_areas(self.root)]
        self.work_area = list(self.combine_work_areas(self.work_areas))
        self.next_display_refresh = time.time() + DISPLAY_REFRESH_SECONDS
        self.wander_target = None
        left, top, right, bottom = self.work_area
        self.x = right - self.window_width - 52
        self.y = bottom - self.window_height - 22
        self.vx = -1
        self.facing_left = True
        self.state = "idle"
        self.frame = 0
        self.drag_start = None
        self.drag_origin = None
        self.click_moved = False

        self.input_monitor = WindowsInputMonitor()
        self.weather_service = LocationWeatherService()
        self.weather_service.refresh_async()
        self.hunger = HungerMeter()
        self.thirst = ThirstMeter()
        self.manual_until = 0.0
        self.rest_mode = None
        self.rest_until = 0.0
        self.last_message_tag = None
        self.last_behavior = None
        self.last_snapshot = None
        self.happy_until = 0.0
        self.reaction_until = 0.0
        self.speed_boost_until = 0.0
        self.next_meow_time = time.time() + random.uniform(10, 22)
        self.next_rift_time = time.time() + random.uniform(35, 75)
        self.next_fun_event_time = time.time() + random.uniform(8, 18)
        self.next_think_of_you_time = time.time() + random.uniform(240, 420)
        self.rift_start = 0.0
        self.fun_event_until = 0.0
        self.fun_event_name = None
        self.click_streak = 0
        self.last_click_time = 0.0
        self.last_click_feedback_time = 0.0
        self.surprise_until = 0.0
        self.level_up_until = 0.0
        self.last_hunger_reminder_level = 0
        self.next_hunger_reminder_time = time.time() + 8
        self.last_thirst_reminder_level = 0
        self.next_thirst_reminder_time = time.time() + 10
        self.schedule_reminded = set()
        self.sunset_reminded_date = None
        self.memo_reminded = set()
        self.day_event_reminded_date = None
        self.next_day_event_check = time.time() + 20
        self.holiday_checked_date = None
        self.holiday_fetching = False
        self.holiday_country_code = str(self.settings.get("holiday_country_code", "CN") or "CN").upper()
        self.active_reminder = None
        self.reminder_memos = []
        self.reminder_index = 0
        self.outing_offer_pending = False
        self.outing_offer_window = None
        self.outing_offer_label = None
        self.outing_offer_deadline = 0.0
        self.next_outing_offer_time = time.time() + random.uniform(80, 150)
        self.outing_stage = None
        self.outing_edge = None
        self.outing_home = None
        self.outing_exit_target = None
        self.outing_return_at = 0.0

        self.setup_events()
        self.build_menu()
        protect_from_show_desktop(self.root)
        show_window_in_taskbar(self.root)
        self.apply_window_layer(self.window_layer, persist=False)
        self.schedule_weather_refresh()
        self.say(self.character.startup_text(self.pet_name))
        self.check_holiday_easter_egg_async(auto=True)
        self.place_window()
        self.root.deiconify()
        self.play_enter_animation()
        self.tick()

    def combine_work_areas(self, areas):
        if not areas:
            return get_work_area(self.root)
        return (
            min(area[0] for area in areas),
            min(area[1] for area in areas),
            max(area[2] for area in areas),
            max(area[3] for area in areas),
        )

    def refresh_display_layout(self, force=False):
        now = time.time()
        if not force and now < self.next_display_refresh:
            return
        self.next_display_refresh = now + DISPLAY_REFRESH_SECONDS
        areas = [tuple(area) for area in get_work_areas(self.root)]
        if not areas or areas == self.work_areas:
            return
        self.work_areas = areas
        self.work_area = list(self.combine_work_areas(areas))
        self.wander_target = None
        self.rest_mode = None
        self.place_window()

    def area_for_point(self, x, y):
        for area in self.work_areas:
            left, top, right, bottom = area
            if left <= x < right and top <= y < bottom:
                return area

        def distance_to_area(area):
            left, top, right, bottom = area
            near_x = clamp(x, left, right)
            near_y = clamp(y, top, bottom)
            return distance(x, y, near_x, near_y)

        return min(self.work_areas, key=distance_to_area) if self.work_areas else tuple(self.work_area)

    def clamp_to_area(self, x, y, area):
        left, top, right, bottom = area
        max_x = right - self.window_width
        max_y = bottom - self.window_height
        return (
            left if max_x < left else clamp(x, left, max_x),
            top if max_y < top else clamp(y, top, max_y),
        )

    def random_window_position_in_area(self, area, margin_x=20, margin_y=30):
        left, top, right, bottom = area
        min_x = left + margin_x
        max_x = right - self.window_width - margin_x
        min_y = top + margin_y
        max_y = bottom - self.window_height - margin_y
        if max_x < min_x:
            min_x = max_x = left
        if max_y < min_y:
            min_y = max_y = top
        return (random.randint(int(min_x), int(max_x)), random.randint(int(min_y), int(max_y)))

    def choose_wander_target(self):
        if self.wander_target is None or distance(self.x, self.y, self.wander_target[0], self.wander_target[1]) < 12:
            weighted_areas = []
            for area in self.work_areas:
                left, top, right, bottom = area
                weight = max(1, (right - left) * (bottom - top))
                weighted_areas.append((area, weight))
            total_weight = sum(weight for _, weight in weighted_areas)
            pick = random.uniform(0, total_weight) if total_weight else 0
            area = weighted_areas[-1][0] if weighted_areas else tuple(self.work_area)
            upto = 0
            for candidate, weight in weighted_areas:
                upto += weight
                if pick <= upto:
                    area = candidate
                    break
            self.wander_target = self.random_window_position_in_area(area)
        return self.wander_target

    def normalize_scale_ratio(self, value):
        try:
            ratio = float(value)
        except (TypeError, ValueError):
            ratio = 1.0
        for _, option in SCALE_OPTIONS:
            if abs(option - ratio) < 1e-6:
                return option
        return 1.0

    def normalize_window_layer(self, value):
        return "bottom" if value == "bottom" else "top"

    def normalize_character_id(self, value):
        return CharacterFactory.normalize_id(value)

    def normalize_outfit_id(self, value, character_id=None):
        return OutfitFactory.normalize_id(value, character_id or self.character_id)

    def ensure_character_names(self, value):
        names = default_character_names()
        if isinstance(value, dict):
            names.update(
                {
                    key: item
                    for key, item in value.items()
                    if isinstance(item, str) and item.strip()
                }
            )
        return names

    def ensure_character_outfits(self, value):
        outfits = default_character_outfits()
        if isinstance(value, dict):
            outfits.update(
                {
                    key: item
                    for key, item in value.items()
                    if isinstance(item, str) and item.strip()
                }
            )
        return {
            character_id: OutfitFactory.normalize_id(outfit_id, character_id)
            for character_id, outfit_id in outfits.items()
        }

    def default_progress_for_character(self, character_id):
        return {
            "level": 1,
            "feed_exp": 0.0,
            "total_feed_exp": 0.0,
            "time_growth_seconds": 0.0,
            "unlock_tokens": 2,
            "unlocked_foods": [],
            "unlocked_outfits": [],
        }

    def ensure_character_progress(self, value):
        progress = {}
        source = value if isinstance(value, dict) else {}
        for character in CharacterFactory.all_characters():
            character_id = character.character_id
            entry = self.default_progress_for_character(character_id)
            loaded = source.get(character_id)
            if isinstance(loaded, dict):
                try:
                    entry["level"] = max(1, min(999, int(loaded.get("level", 1))))
                except (TypeError, ValueError):
                    entry["level"] = 1
                for key in ("feed_exp", "total_feed_exp", "time_growth_seconds"):
                    try:
                        entry[key] = max(0.0, float(loaded.get(key, 0.0)))
                    except (TypeError, ValueError):
                        entry[key] = 0.0
                try:
                    if "unlock_tokens" in loaded:
                        entry["unlock_tokens"] = max(0, int(loaded.get("unlock_tokens", entry["unlock_tokens"])))
                    else:
                        entry["unlock_tokens"] = max(
                            0,
                            int(loaded.get("level_unlocks", 0))
                            + int(loaded.get("free_food_unlocks", 1))
                            + int(loaded.get("free_outfit_unlocks", 1)),
                        )
                except (TypeError, ValueError):
                    entry["unlock_tokens"] = 2
                valid_foods = set(character.food_keys)
                valid_outfits = {
                    outfit.outfit_id
                    for outfit in OutfitFactory.available_outfits(character_id)
                    if outfit.outfit_id != "none"
                }
                entry["unlocked_foods"] = [
                    food_key
                    for food_key in loaded.get("unlocked_foods", [])
                    if isinstance(food_key, str) and food_key in valid_foods
                ]
                entry["unlocked_outfits"] = [
                    outfit_id
                    for outfit_id in loaded.get("unlocked_outfits", [])
                    if isinstance(outfit_id, str) and outfit_id in valid_outfits
                ]
            selected_outfit = self.character_outfits.get(character_id)
            if selected_outfit and selected_outfit != "none" and selected_outfit not in entry["unlocked_outfits"]:
                entry["unlocked_outfits"].append(selected_outfit)
            progress[character_id] = entry
        return progress

    def current_progress(self):
        return self.character_progress[self.character_id]

    def save_progress(self):
        self.settings["character_progress"] = self.character_progress
        save_settings(self.settings)

    def level_feed_requirement(self, level=None):
        current_level = self.current_progress()["level"] if level is None else level
        return min(4000.0, 60.0 + max(0, current_level - 1) * 18.0)

    def is_food_unlocked(self, food_key, character_id=None):
        target_id = character_id or self.character_id
        return food_key in self.character_progress[target_id]["unlocked_foods"]

    def is_outfit_unlocked(self, outfit_id, character_id=None):
        if outfit_id == "none":
            return True
        target_id = character_id or self.character_id
        return outfit_id in self.character_progress[target_id]["unlocked_outfits"]

    def available_unlock_count(self):
        progress = self.current_progress()
        return progress["unlock_tokens"]

    def spend_unlock_token(self):
        progress = self.current_progress()
        if progress["unlock_tokens"] <= 0:
            return False
        progress["unlock_tokens"] -= 1
        return True

    def unlock_food(self, food_key, auto_feed=False):
        if self.is_food_unlocked(food_key):
            if auto_feed:
                self.feed(food_key)
            return True
        if not self.spend_unlock_token():
            self.say("还没有可用的解锁机会，去升级可以获得新的机会。", 2200)
            return False
        self.current_progress()["unlocked_foods"].append(food_key)
        self.populate_food_menu()
        self.populate_outfit_menu()
        self.save_progress()
        food = FOOD_TYPES[food_key]
        self.say(f"已永久解锁{food['label']}。", 1800)
        if auto_feed:
            self.feed(food_key)
        return True

    def unlock_outfit(self, outfit_id, auto_apply=False):
        if self.is_outfit_unlocked(outfit_id):
            if auto_apply:
                self.apply_outfit(outfit_id)
            return True
        if not self.spend_unlock_token():
            self.say("还没有可用的解锁机会，去升级可以获得新的机会。", 2200)
            return False
        self.current_progress()["unlocked_outfits"].append(outfit_id)
        self.populate_food_menu()
        self.populate_outfit_menu()
        self.save_progress()
        label = OutfitFactory.create(outfit_id, self.character_id).display_label(self.character_id)
        self.say(f"已永久解锁{label}。", 1800)
        if auto_apply:
            self.apply_outfit(outfit_id)
        return True

    def gain_feed_progress(self, amount):
        progress = self.current_progress()
        if progress["level"] >= 999:
            progress["total_feed_exp"] += amount
            self.save_progress()
            return 0
        progress["total_feed_exp"] += amount
        progress["feed_exp"] += amount
        level_ups = 0
        while progress["level"] < 999:
            requirement = self.level_feed_requirement(progress["level"])
            if progress["feed_exp"] < requirement:
                break
            progress["feed_exp"] -= requirement
            progress["level"] += 1
            progress["unlock_tokens"] += 1
            level_ups += 1
        self.save_progress()
        return level_ups

    def gain_time_progress(self):
        now = time.time()
        elapsed = max(0.0, now - self.last_time_growth_update)
        self.last_time_growth_update = now
        if elapsed <= 0:
            return
        progress = self.current_progress()
        if progress["level"] >= 999:
            progress["time_growth_seconds"] = 0.0
            if now >= self.next_time_growth_save:
                self.save_progress()
                self.next_time_growth_save = now + TIME_PROGRESS_SAVE_SECONDS
            return
        progress["time_growth_seconds"] = progress.get("time_growth_seconds", 0.0) + elapsed
        level_ups = 0
        while progress["level"] < 999 and progress["time_growth_seconds"] >= TIME_LEVEL_SECONDS:
            progress["time_growth_seconds"] -= TIME_LEVEL_SECONDS
            progress["level"] += 1
            progress["unlock_tokens"] += 1
            level_ups += 1
        if level_ups:
            self.populate_food_menu()
            self.populate_outfit_menu()
            self.save_progress()
            self.next_time_growth_save = now + TIME_PROGRESS_SAVE_SECONDS
            self.spawn_level_up_effect(level_ups)
        elif now >= self.next_time_growth_save:
            self.save_progress()
            self.next_time_growth_save = now + TIME_PROGRESS_SAVE_SECONDS

    def scale_menu_value(self):
        for label, ratio in SCALE_OPTIONS:
            if abs(ratio - self.scale_ratio) < 1e-6:
                return label
        return "4/4（正常）"

    def update_scale_metrics(self):
        self.sprite_size = max(32, int(round(SPRITE_SIZE * self.scale_ratio)))
        self.base_window_width = self.sprite_size
        self.base_bubble_height = max(18, int(round(BUBBLE_HEIGHT * max(0.7, self.scale_ratio))))
        self.base_window_height = self.sprite_size + self.base_bubble_height

    def movement_scale(self):
        return 0.65 + self.scale_ratio * 0.55

    def bubble_width_limit(self):
        return max(92, int((self.base_window_width - 28) * 1.5))

    def refresh_scaled_assets(self):
        asset_dir = get_character_asset_dir(self.character_id, self.outfit_id)
        sprite_manifest = get_sprite_manifest(self.character_id)
        subsample = max(1, int(round(2 / self.scale_ratio)))
        self.images = {
            key: tk.PhotoImage(file=str(asset_dir / filename)).subsample(subsample, subsample)
            for key, (filename, _, _) in sprite_manifest.items()
        }
        self.food_images = {
            key: tk.PhotoImage(file=str(FOOD_ASSET_DIR / food["filename"])).subsample(subsample, subsample)
            for key, food in FOOD_TYPES.items()
        }

    def apply_scale(self, ratio, persist=True):
        ratio = self.normalize_scale_ratio(ratio)
        if abs(ratio - self.scale_ratio) < 1e-6 and hasattr(self, "images"):
            return

        pet_center_x = self.x + self.mid_x() if hasattr(self, "window_width") else None
        image_screen_y = self.y + self.image_y() if hasattr(self, "window_height") else None
        self.scale_ratio = ratio
        self.update_scale_metrics()
        self.refresh_scaled_assets()
        self.bubble_height = self.base_bubble_height
        self.window_width = self.base_window_width
        self.window_height = self.base_window_height
        self.canvas.configure(width=self.window_width, height=self.window_height)
        self.canvas.coords(self.image_item, self.mid_x(), self.image_y())
        self.canvas.itemconfigure(self.image_item, image=self.images.get("idle", self.images["idle"]))
        if pet_center_x is not None:
            self.x = pet_center_x - self.mid_x()
        if image_screen_y is not None:
            self.y = image_screen_y - self.image_y()
        self.clear_bubble()
        self.clear_food_effect()
        self.clear_rift_visual()
        self.clear_zzz()
        self.clear_surprise_effect()
        self.clear_level_up_effect()
        self.place_window()
        if hasattr(self, "scale_var"):
            self.scale_var.set(self.scale_menu_value())
        if persist:
            self.settings["pet_scale"] = self.scale_ratio
            save_settings(self.settings)

    def apply_window_layer(self, mode, persist=True):
        self.window_layer = self.normalize_window_layer(mode)
        set_window_z_order(self.root, self.window_layer)
        if hasattr(self, "layer_var"):
            self.layer_var.set(self.window_layer)
        if persist:
            self.settings["window_layer"] = self.window_layer
            save_settings(self.settings)

    def restyle_menus(self):
        for menu_name in [
            "menu",
            "interact_menu",
            "info_menu",
            "memo_menu",
            "days_menu",
            "fun_menu",
            "settings_menu",
            "food_menu",
            "size_menu",
            "layer_menu",
            "character_menu",
            "outfit_menu",
        ]:
            menu = getattr(self, menu_name, None)
            if menu is not None:
                self.style_menu(menu)

    def apply_character(self, character_id, persist=True, announce=True):
        character_id = self.normalize_character_id(character_id)
        if character_id == self.character_id and hasattr(self, "images"):
            if hasattr(self, "character_var"):
                self.character_var.set(self.character_id)
            return

        pet_center_x = self.x + self.mid_x() if hasattr(self, "window_width") else None
        image_screen_y = self.y + self.image_y() if hasattr(self, "window_height") else None
        self.character_id = character_id
        self.close_outing_offer()
        self.outing_offer_pending = False
        self.outing_stage = None
        self.character = CharacterFactory.create(character_id)
        if self.character_id not in self.character_names:
            self.character_names[self.character_id] = self.character.default_name
        self.outfit_id = self.normalize_outfit_id(self.character_outfits.get(self.character_id, "none"), self.character_id)
        if not self.is_outfit_unlocked(self.outfit_id, self.character_id):
            self.outfit_id = "none"
        self.character_outfits[self.character_id] = self.outfit_id
        self.pet_name = self.character_names[self.character_id]
        ensure_assets(character_ids=[self.character_id], outfit_ids=[self.outfit_id])
        self.refresh_scaled_assets()
        if hasattr(self, "character_var"):
            self.character_var.set(self.character_id)
        if hasattr(self, "outfit_var"):
            self.outfit_var.set(self.outfit_id)
        if hasattr(self, "image_item"):
            self.canvas.itemconfigure(self.image_item, image=self.images.get("idle", self.images["idle"]))
            self.canvas.coords(self.image_item, self.mid_x(), self.image_y())
        self.root.title(self.pet_name)
        self.last_message_tag = None
        if pet_center_x is not None:
            self.x = pet_center_x - self.mid_x()
        if image_screen_y is not None:
            self.y = image_screen_y - self.image_y()
        self.clear_bubble()
        self.clear_food_effect()
        self.clear_rift_visual()
        self.clear_zzz()
        self.clear_surprise_effect()
        self.clear_level_up_effect()
        if hasattr(self, "food_menu"):
            self.populate_food_menu()
        if hasattr(self, "outfit_menu"):
            self.populate_outfit_menu()
        self.restyle_menus()
        self.refresh_menu_title()
        self.place_window()
        if persist:
            self.settings["character_id"] = self.character_id
            self.settings["character_names"] = self.character_names
            self.settings["character_outfits"] = self.character_outfits
            self.settings["pet_name"] = self.pet_name
            save_settings(self.settings)
        if announce:
            self.say(self.character.switch_text(self.pet_name), 1800)

    def apply_outfit(self, outfit_id, persist=True, announce=True, allow_locked=False):
        outfit_id = self.normalize_outfit_id(outfit_id, self.character_id)
        if not allow_locked and not self.is_outfit_unlocked(outfit_id):
            self.say("这个装扮还没有解锁。", 1800)
            return
        if outfit_id == self.outfit_id and hasattr(self, "images"):
            if hasattr(self, "outfit_var"):
                self.outfit_var.set(self.outfit_id)
            return

        self.outfit_id = outfit_id
        self.character_outfits[self.character_id] = self.outfit_id
        ensure_assets(character_ids=[self.character_id], outfit_ids=[self.outfit_id])
        self.refresh_scaled_assets()
        if hasattr(self, "outfit_var"):
            self.outfit_var.set(self.outfit_id)
        if hasattr(self, "image_item"):
            self.canvas.itemconfigure(self.image_item, image=self.images.get(self.state, self.images["idle"]))
            self.canvas.coords(self.image_item, self.mid_x(), self.image_y())
        self.clear_bubble()
        self.clear_food_effect()
        self.clear_rift_visual()
        self.clear_zzz()
        self.clear_surprise_effect()
        self.clear_level_up_effect()
        self.restyle_menus()
        self.place_window()
        if persist:
            self.settings["character_outfits"] = self.character_outfits
            save_settings(self.settings)
        if announce:
            label = OutfitFactory.create(self.outfit_id, self.character_id).display_label(self.character_id)
            self.say(f"{self.pet_name} 换上了{label}", 1600)

    def setup_events(self):
        self.canvas.bind("<ButtonPress-1>", self.start_drag)
        self.canvas.bind("<B1-Motion>", self.drag)
        self.canvas.bind("<ButtonRelease-1>", self.stop_drag)
        self.canvas.bind("<Double-Button-1>", lambda event: self.cheer(manual=True))
        self.canvas.bind("<Button-3>", self.show_menu)
        self.canvas.bind("<Enter>", lambda event: self.apply_window_layer(self.window_layer, persist=False))
        self.root.bind("<Escape>", lambda event: self.request_exit())
        self.root.protocol("WM_DELETE_WINDOW", self.request_exit)

    def style_menu(self, menu):
        theme = self.character.theme
        menu.configure(
            bg=theme.menu_bg,
            fg=theme.menu_fg,
            activebackground=theme.menu_active_bg,
            activeforeground=theme.menu_active_fg,
            selectcolor=theme.menu_select,
            relief="flat",
            bd=0,
            font=("Microsoft YaHei UI", 10),
        )

    def populate_food_menu(self):
        self.food_menu.delete(0, tk.END)
        for key in self.character.food_keys:
            food = FOOD_TYPES[key]
            detail = f"解渴+{food['amount']}" if key == "water" else f"饱腹+{food['amount']}"
            if self.is_food_unlocked(key):
                self.food_menu.add_command(
                    label=f"{food['label']}  {detail}",
                    command=lambda food_key=key: self.feed(food_key),
                )
            else:
                self.food_menu.add_command(
                    label=f"[未解锁]  {food['label']}  {detail}",
                    command=lambda food_key=key: self.unlock_food(food_key, auto_feed=True),
                )

    def populate_outfit_menu(self):
        self.outfit_menu.delete(0, tk.END)
        for outfit in OutfitFactory.available_outfits(self.character_id):
            if self.is_outfit_unlocked(outfit.outfit_id):
                self.outfit_menu.add_radiobutton(
                    label=outfit.label,
                    value=outfit.outfit_id,
                    variable=self.outfit_var,
                    command=lambda outfit_id=outfit.outfit_id: self.apply_outfit(outfit_id),
                )
            else:
                self.outfit_menu.add_command(
                    label=f"[未解锁]  {outfit.label}",
                    command=lambda outfit_id=outfit.outfit_id: self.unlock_outfit(outfit_id, auto_apply=True),
                )

    def build_menu(self):
        self.menu = tk.Menu(self.root, tearoff=0)
        self.interact_menu = tk.Menu(self.menu, tearoff=0)
        self.info_menu = tk.Menu(self.menu, tearoff=0)
        self.memo_menu = tk.Menu(self.menu, tearoff=0)
        self.days_menu = tk.Menu(self.menu, tearoff=0)
        self.fun_menu = tk.Menu(self.menu, tearoff=0)
        self.settings_menu = tk.Menu(self.menu, tearoff=0)
        self.food_menu = tk.Menu(self.menu, tearoff=0)
        self.outfit_menu = tk.Menu(self.menu, tearoff=0)
        self.size_menu = tk.Menu(self.menu, tearoff=0)
        self.layer_menu = tk.Menu(self.menu, tearoff=0)
        self.character_menu = tk.Menu(self.menu, tearoff=0)
        for menu in [
            self.menu,
            self.interact_menu,
            self.info_menu,
            self.memo_menu,
            self.days_menu,
            self.fun_menu,
            self.settings_menu,
            self.food_menu,
            self.outfit_menu,
            self.size_menu,
            self.layer_menu,
            self.character_menu,
        ]:
            self.style_menu(menu)
        self.scale_var = tk.StringVar(value=self.scale_menu_value())
        self.layer_var = tk.StringVar(value=self.window_layer)
        self.character_var = tk.StringVar(value=self.character_id)
        self.outfit_var = tk.StringVar(value=self.outfit_id)
        self.populate_food_menu()
        self.populate_outfit_menu()
        for character in CharacterFactory.all_characters():
            self.character_menu.add_radiobutton(
                label=character.label,
                value=character.character_id,
                variable=self.character_var,
                command=lambda selected=character.character_id: self.apply_character(selected),
            )
        for label, ratio in SCALE_OPTIONS:
            self.size_menu.add_radiobutton(
                label=label,
                value=label,
                variable=self.scale_var,
                command=lambda scale_ratio=ratio: self.apply_scale(scale_ratio),
            )
        self.layer_menu.add_radiobutton(
            label="置顶显示",
            value="top",
            variable=self.layer_var,
            command=lambda: self.apply_window_layer("top"),
        )
        self.layer_menu.add_radiobutton(
            label="贴底显示",
            value="bottom",
            variable=self.layer_var,
            command=lambda: self.apply_window_layer("bottom"),
        )
        self.interact_menu.add_command(label="摸摸它", command=lambda: self.cheer(manual=True))
        self.interact_menu.add_command(label="出去散步", command=lambda: self.set_state("patrol", manual=True))
        self.interact_menu.add_command(label="睡一会儿", command=lambda: self.set_state("sleep", manual=True))
        self.interact_menu.add_command(label="叫醒它", command=lambda: self.set_state("idle", manual=True))

        self.info_menu.add_command(label="查看天气", command=self.show_weather)
        self.info_menu.add_command(label="今日节日", command=self.show_today_holiday)

        self.memo_menu.add_command(label="新增备忘录", command=self.add_memo)
        self.memo_menu.add_command(label="查看备忘录", command=self.show_memos)

        self.days_menu.add_command(label="新增日子", command=self.add_day_event)
        self.days_menu.add_command(label="查看日子", command=self.show_day_events)
        self.days_menu.add_command(label="最近日子", command=self.say_next_day_event)

        self.fun_menu.add_command(label="抽一签", command=self.draw_lot)
        self.fun_menu.add_command(label="讲笑话", command=self.tell_joke)
        self.fun_menu.add_command(label="冷知识", command=self.tell_fact)
        self.fun_menu.add_command(label="随机选择器", command=self.show_random_picker)
        self.fun_menu.add_command(label="连点器", command=self.show_autoclicker)
        self.fun_menu.add_separator()
        self.fun_menu.add_command(label="玩贪吃蛇", command=lambda: self.open_html_game("贪吃蛇.html"))
        self.fun_menu.add_command(label="玩俄罗斯方块", command=lambda: self.open_html_game("俄罗斯方块.html"))

        self.settings_menu.add_command(label="修改名字", command=self.rename_pet)
        self.settings_menu.add_command(label="配置邮箱发送", command=self.show_email_settings)
        self.settings_menu.add_cascade(label="切换角色", menu=self.character_menu)
        self.settings_menu.add_cascade(label="调整大小", menu=self.size_menu)
        self.settings_menu.add_cascade(label="窗口层级", menu=self.layer_menu)

        self.menu.add_command(label=f"{self.pet_name} 的菜单", state="disabled")
        self.menu.add_command(label="", state="disabled")
        self.menu.add_command(label="", state="disabled")
        self.menu.add_separator()
        self.menu.add_cascade(label="互动", menu=self.interact_menu)
        self.menu.add_cascade(label="饮食", menu=self.food_menu)
        self.menu.add_cascade(label="装扮", menu=self.outfit_menu)
        self.menu.add_cascade(label="倒数日", menu=self.days_menu)
        self.menu.add_cascade(label="备忘录", menu=self.memo_menu)
        self.menu.add_cascade(label="趣味", menu=self.fun_menu)
        self.menu.add_cascade(label="信息", menu=self.info_menu)
        self.menu.add_cascade(label="设置", menu=self.settings_menu)
        self.menu.add_separator()
        self.menu.add_command(label="退出桌宠", command=self.request_exit)
        self.refresh_menu_status()

    def refresh_menu_title(self):
        if hasattr(self, "menu"):
            self.menu.entryconfigure(0, label=f"{self.pet_name} 的菜单")
            self.refresh_menu_status()

    def menu_status_lines(self):
        progress = self.current_progress()
        outfit_label = OutfitFactory.create(self.outfit_id, self.character_id).display_label(self.character_id)
        line1 = (
            f"状态  Lv.{progress['level']}  "
            f"饱腹 {self.hunger.fullness_percent}%  水分 {self.thirst.hydration_percent}%"
        )
        line2 = f"装扮  {outfit_label}  解锁机会 {progress['unlock_tokens']}"
        return line1, line2

    def refresh_menu_status(self):
        if not hasattr(self, "menu"):
            return
        line1, line2 = self.menu_status_lines()
        self.menu.entryconfigure(1, label=line1)
        self.menu.entryconfigure(2, label=line2)

    def show_menu(self, event):
        self.refresh_menu_status()
        try:
            self.menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.menu.grab_release()

    def start_drag(self, event):
        self.drag_start = (event.x_root, event.y_root)
        self.drag_origin = (self.x, self.y)
        self.click_moved = False
        self.set_state("idle", manual=True)

    def drag(self, event):
        if not self.drag_start:
            return
        dx = event.x_root - self.drag_start[0]
        dy = event.y_root - self.drag_start[1]
        if abs(dx) > 3 or abs(dy) > 3:
            self.click_moved = True
        self.x = self.drag_origin[0] + dx
        self.y = self.drag_origin[1] + dy
        self.place_window()

    def stop_drag(self, event):
        self.drag_start = None
        self.drag_origin = None
        if self.click_moved:
            self.say(self.character.random_drag_text())
        elif self.active_reminder:
            self.acknowledge_reminder()
        else:
            self.react_to_click()

    def set_state(self, state, manual=False, message=None):
        if self.state != state:
            self.frame = 0
        self.state = state
        if state == "sleep":
            self.sleep_locked = manual
        elif state != "go_sleep":
            self.sleep_locked = False
        if manual:
            self.manual_until = time.time() + 8
        if state in {"patrol", "follow_mouse", "follow_caret"} and self.vx == 0:
            self.vx = -1 if self.facing_left else 1
        if state == "sleep":
            self.vx = 0
        if message:
            self.say(message)

    def say(self, text, ms=1700, sticky=False):
        if self.active_reminder and not sticky:
            return
        theme = self.character.theme
        had_bubble = self.bubble is not None
        self.cancel_bubble_timer()
        if self.bubble:
            for item in self.bubble:
                self.canvas.delete(item)
        max_text_width = self.bubble_width_limit()
        label = self.canvas.create_text(
            self.mid_x(),
            10,
            text=text,
            width=max_text_width,
            anchor="n",
            fill=theme.bubble_text,
            font=("Microsoft YaHei UI", 12),
        )
        bbox = self.canvas.bbox(label) or (self.mid_x() - 40, 10, self.mid_x() + 40, 30)
        rect_width = max(92, min(self.bubble_width_limit() + 20, bbox[2] - bbox[0] + 16))
        target_width = max(self.base_window_width, int(rect_width + 12))
        if had_bubble:
            target_width = max(self.window_width, target_width)
        self.set_window_width(target_width)
        center_x = self.mid_x()
        self.canvas.coords(label, center_x, 10)
        bbox = self.canvas.bbox(label) or (center_x - 40, 10, center_x + 40, 30)
        x0 = center_x - rect_width / 2
        x1 = center_x + rect_width / 2
        rect = self.canvas.create_rectangle(
            x0,
            max(4, bbox[1] - 5),
            x1,
            bbox[3] + 5,
            fill=theme.bubble_fill,
            outline=theme.bubble_outline,
            width=1,
        )
        self.canvas.tag_lower(rect, label)
        self.bubble = [rect, label]
        target_height = bbox[3] + 11
        if had_bubble:
            target_height = max(self.bubble_height, target_height)
        self.set_bubble_height(target_height)
        if sticky:
            return
        self.bubble_after = self.root.after(ms, self.clear_bubble)

    def say_once(self, tag, text, ms=1700):
        if self.last_message_tag == tag:
            return
        self.last_message_tag = tag
        self.say(text, ms)

    def clear_bubble(self):
        if self.active_reminder:
            return
        self.cancel_bubble_timer()
        self.discard_bubble()
        self.set_bubble_height(BUBBLE_HEIGHT)
        self.set_window_width(self.base_window_width)

    def cancel_bubble_timer(self):
        if self.bubble_after is None:
            return
        try:
            self.root.after_cancel(self.bubble_after)
        except tk.TclError:
            pass
        self.bubble_after = None

    def discard_bubble(self):
        if self.bubble:
            for item in self.bubble:
                self.canvas.delete(item)
            self.bubble = None

    def image_y(self):
        return self.bubble_height + self.sprite_size / 2

    def ground_y(self):
        return self.bubble_height + self.sprite_size - max(4, int(round(12 * self.scale_ratio)))

    def mid_x(self):
        return self.window_width / 2

    def set_bubble_height(self, height):
        height = max(self.base_bubble_height, int(height))
        if height == self.bubble_height:
            return
        image_screen_y = self.y + self.image_y()
        self.bubble_height = height
        self.window_height = self.sprite_size + self.bubble_height
        self.canvas.configure(height=self.window_height)
        self.canvas.coords(self.image_item, self.mid_x(), self.image_y())
        self.y = image_screen_y - self.image_y()
        self.place_window()

    def set_window_width(self, width):
        width = max(self.base_window_width, int(width))
        if width == self.window_width:
            return
        pet_screen_x = self.x + self.mid_x()
        self.window_width = width
        self.canvas.configure(width=self.window_width)
        self.canvas.coords(self.image_item, self.mid_x(), self.image_y())
        self.x = pet_screen_x - self.mid_x()
        self.place_window()

    def feed(self, food_key="fish"):
        if food_key not in self.character.food_keys:
            return
        food = FOOD_TYPES[food_key]
        level_ups = 0
        if food_key == "water":
            if not self.is_food_unlocked(food_key):
                self.unlock_food(food_key, auto_feed=True)
                return
            if self.thirst.is_full:
                self.say(self.character.full_drink(self.pet_name), 1800)
                return
            self.thirst.drink(food["amount"])
            if self.thirst.thirst < 45:
                self.last_thirst_reminder_level = 0
            self.next_thirst_reminder_time = time.time() + 18
        else:
            if not self.is_food_unlocked(food_key):
                self.unlock_food(food_key, auto_feed=True)
                return
            if self.hunger.is_full:
                self.say(self.character.full_food(self.pet_name), 1800)
                return
            self.hunger.feed(food["amount"])
            if self.hunger.hunger < 45:
                self.last_hunger_reminder_level = 0
            self.next_hunger_reminder_time = time.time() + 18
            level_ups = self.gain_feed_progress(food["amount"])
            if level_ups:
                self.populate_food_menu()
                self.populate_outfit_menu()
        self.spawn_food_effect(food_key)
        self.react_to_food(food)
        if food_key != "water":
            self.maybe_schedule_outing_offer()
            if level_ups:
                self.root.after(900, lambda gained=level_ups: self.spawn_level_up_effect(gained))

    def maybe_schedule_outing_offer(self):
        now = time.time()
        if (
            self.outing_offer_pending
            or self.outing_offer_window
            or self.outing_stage
            or now < self.next_outing_offer_time
            or self.hunger.fullness_percent < 78
        ):
            return
        self.outing_offer_pending = True
        if random.random() >= 0.45:
            self.outing_offer_pending = False
            self.next_outing_offer_time = now + random.uniform(45, 90)
            return
        self.root.after(1900, self.show_outing_offer_if_ready)

    def show_outing_offer_if_ready(self):
        self.outing_offer_pending = False
        if (
            self.outing_offer_window
            or self.outing_stage
            or self.drag_start
            or self.active_reminder
            or self.state == "rift"
            or self.hunger.fullness_percent < 70
        ):
            self.next_outing_offer_time = time.time() + random.uniform(120, 200)
            return

        self.outing_offer_deadline = time.time() + 30
        self.outing_offer_window = tk.Toplevel(self.root)
        self.outing_offer_window.attributes("-topmost", True)
        self.outing_offer_window.overrideredirect(True)
        self.outing_offer_window.resizable(False, False)
        self.outing_offer_window.configure(bg=self.character.theme.bubble_fill)
        make_display_widget_passive(self.outing_offer_window)
        suppress_display_caret(self.outing_offer_window)
        frame = tk.Frame(
            self.outing_offer_window,
            bg=self.character.theme.bubble_fill,
            highlightbackground=self.character.theme.bubble_outline,
            highlightthickness=1,
            bd=0,
        )
        frame.pack()

        prompt = tk.Label(
            frame,
            text=self.character.outing_invite(self.pet_name),
            bg=self.character.theme.bubble_fill,
            fg=self.character.theme.bubble_text,
            font=("Microsoft YaHei UI", 10),
            wraplength=260,
            justify="left",
            padx=14,
            pady=12,
        )
        prompt.pack()

        self.outing_offer_label = tk.Label(
            frame,
            text="30 秒后自动当作不可以",
            bg=self.character.theme.bubble_fill,
            fg=self.character.theme.bubble_outline,
            font=("Microsoft YaHei UI", 9),
            pady=2,
        )
        self.outing_offer_label.pack()

        button_bar = tk.Frame(frame, bg=self.character.theme.bubble_fill, padx=12, pady=12)
        button_bar.pack(fill="x")

        no_btn = tk.Button(
            button_bar,
            text="不可以",
            command=lambda: self.decline_outing_offer(timeout=False),
            width=10,
            bg="#f2d8db",
            fg="#5d3a40",
            relief="flat",
        )
        no_btn.pack(side="right", padx=(8, 0))

        yes_btn = tk.Button(
            button_bar,
            text="可以",
            command=self.accept_outing_offer,
            width=10,
            bg="#d8ebd9",
            fg="#2e5632",
            relief="flat",
        )
        yes_btn.pack(side="right")
        make_display_tree_passive(frame)

        self.outing_offer_window.update_idletasks()
        prompt_w = self.outing_offer_window.winfo_width()
        prompt_h = self.outing_offer_window.winfo_height()
        left, top, right, bottom = self.work_area
        target_x = clamp(int(self.x + self.window_width / 2 - prompt_w / 2), left + 8, right - prompt_w - 8)
        target_y = int(self.y - prompt_h - 10)
        if target_y < top + 8:
            target_y = clamp(int(self.y + self.window_height + 10), top + 8, bottom - prompt_h - 8)
        self.outing_offer_window.geometry(geometry_offset(target_x, target_y))
        self.say(self.character.outing_invite(self.pet_name), 2600)
        self.update_outing_offer_countdown()

    def update_outing_offer_countdown(self):
        if not self.outing_offer_window or not self.outing_offer_label:
            return
        remain = max(0, int(math.ceil(self.outing_offer_deadline - time.time())))
        self.outing_offer_label.configure(text=f"{remain} 秒后自动当作不可以")
        if remain <= 0:
            self.decline_outing_offer(timeout=True)
            return
        self.root.after(250, self.update_outing_offer_countdown)

    def close_outing_offer(self):
        if self.outing_offer_window:
            try:
                self.outing_offer_window.destroy()
            except tk.TclError:
                pass
        self.outing_offer_window = None
        self.outing_offer_label = None
        self.outing_offer_deadline = 0.0

    def decline_outing_offer(self, timeout=False):
        if not self.outing_offer_window:
            return
        self.close_outing_offer()
        self.set_state("wink", manual=True)
        self.reaction_until = time.time() + 1.8
        self.next_outing_offer_time = time.time() + random.uniform(180, 320)
        self.say(self.character.outing_declined(self.pet_name), 2400)

    def nearest_outing_edge(self):
        left, top, right, bottom = self.work_area
        distances = {
            "left": self.x - left,
            "right": right - (self.x + self.window_width),
            "top": self.y - top,
            "bottom": bottom - (self.y + self.window_height),
        }
        return min(distances, key=distances.get)

    def edge_exit_target(self, edge):
        left, top, right, bottom = self.work_area
        if edge == "left":
            return (left - self.window_width - 8, self.y)
        if edge == "right":
            return (right + 8, self.y)
        if edge == "top":
            return (self.x, top - self.window_height - 8)
        return (self.x, bottom + 8)

    def accept_outing_offer(self):
        if not self.outing_offer_window:
            return
        self.close_outing_offer()
        now = time.time()
        self.outing_edge = self.nearest_outing_edge()
        self.outing_home = (self.x, self.y)
        self.outing_exit_target = self.edge_exit_target(self.outing_edge)
        self.outing_return_at = now + random.uniform(60, 300)
        self.outing_stage = "exiting"
        self.vx = 0
        self.set_state("outing")
        self.manual_until = now + 12
        self.say(self.character.outing_depart(self.pet_name), 2400)

    def update_outing_motion(self):
        if not self.outing_stage:
            return False
        now = time.time()
        if self.outing_stage == "exiting":
            if self.move_towards(self.outing_exit_target, 3.2):
                self.outing_stage = "away"
                self.root.withdraw()
            self.place_window(allow_offscreen=True)
            return True
        if self.outing_stage == "away":
            if now >= self.outing_return_at:
                self.root.deiconify()
                show_window_in_taskbar(self.root)
                self.apply_window_layer(self.window_layer, persist=False)
                self.x, self.y = self.outing_exit_target
                self.outing_stage = "returning"
                self.set_state("outing")
            return True
        if self.outing_stage == "returning":
            if self.move_towards(self.outing_home, 3.0):
                self.outing_stage = None
                self.outing_edge = None
                self.outing_exit_target = None
                self.outing_return_at = 0.0
                self.next_outing_offer_time = now + random.uniform(260, 420)
                self.set_state("happy", manual=True)
                self.reaction_until = now + 1.8
                self.say(self.character.outing_return(self.pet_name), 2200)
            self.place_window(allow_offscreen=True)
            return True
        return False

    def show_status(self):
        outfit_label = OutfitFactory.create(self.outfit_id, self.character_id).display_label(self.character_id)
        progress = self.current_progress()
        food_unlocked = len(progress["unlocked_foods"])
        outfit_unlocked = len(progress["unlocked_outfits"])
        next_requirement = (
            "MAX"
            if progress["level"] >= 999
            else round(max(0.0, self.level_feed_requirement() - progress["feed_exp"]))
        )
        next_time_level = (
            "MAX"
            if progress["level"] >= 999
            else f"{max(0.0, TIME_LEVEL_SECONDS - progress.get('time_growth_seconds', 0.0)) / 3600:.1f}h"
        )
        self.say(
            f"{self.pet_name} Lv.{progress['level']} 饱腹{self.hunger.fullness_percent}%（{self.hunger.label}） "
            f"水分{self.thirst.hydration_percent}%（{self.thirst.label}） "
            f"穿搭{outfit_label} 已解锁食物{food_unlocked}/{len(self.character.food_keys)} "
            f"已解锁装扮{outfit_unlocked}/{max(0, len(OutfitFactory.available_outfits(self.character_id)) - 1)} "
            f"解锁机会{progress['unlock_tokens']} 下级需求{next_requirement} 时间成长{next_time_level}",
            4200,
        )

    def show_weather(self):
        self.run_bubble_task(
            "我重新定位查天气。",
            self.refresh_weather_message,
            ms=5200,
        )

    def refresh_weather_message(self):
        self.weather_service.refresh(clear_on_error=True)
        return self.format_weather_message(use_cached=False)

    def format_weather_message(self, prefix=None, use_cached=False):
        location, weather, error, ready, refreshing = self.weather_service.snapshot()
        if not ready:
            if use_cached and refreshing:
                return "天气还在更新"
            self.weather_service.refresh_async()
            return "天气还在更新"
        if (not location or not weather) and error:
            reason = error or "没有获取到定位或天气数据"
            return f"天气查询失败：{reason}"
        if not location or not weather:
            return "天气还在更新"
        text = weather.get("weather_text") or "天气变化中"
        code = weather.get("weather_code")
        advice = weather_advice(code)
        temp = weather.get("temperature")
        address = getattr(location, "address", None) or location.city
        weather_part = f"{address}：{text}"
        if temp is not None:
            weather_part = f"{weather_part} {round(temp)}°C"
        weather_part = f"{weather_part}，{advice}"
        if refreshing:
            weather_part = f"{weather_part}"
        if prefix:
            return f"{prefix}。{weather_part}"
        return weather_part

    def clean_public_text(self, text, limit=240):
        cleaned = html.unescape(str(text or ""))
        cleaned = re.sub(r"<[^>]+>", " ", cleaned)
        cleaned = re.sub(r"https?://\S+", "", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip(" \t\r\n-—_：:")
        if len(cleaned) > limit:
            cleaned = cleaned[: max(0, limit - 3)].rstrip() + "..."
        return cleaned

    def contains_chinese(self, text):
        return bool(re.search(r"[\u4e00-\u9fff]", text or ""))

    def fetch_public_payload(self, provider):
        try:
            return get_json(
                provider["url"],
                timeout=8,
                headers=provider.get("headers"),
            )
        except Exception:
            request_headers = {"User-Agent": "77-desktop-pet/1.0"}
            request_headers.update(provider.get("headers") or {})
            request = urllib.request.Request(provider["url"], headers=request_headers)
            with urllib.request.urlopen(request, timeout=8) as response:
                text = response.read().decode("utf-8", errors="ignore")
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                return text

    def collect_public_texts(self, data, preferred_keys=None):
        preferred_keys = preferred_keys or ()
        ignored_keys = {
            "id",
            "code",
            "status",
            "success",
            "url",
            "image",
            "pic",
            "msg",
            "message",
            "error",
            "reason",
            "time",
            "created_at",
            "updated_at",
        }
        texts = []

        def visit(value):
            if isinstance(value, str):
                text = self.clean_public_text(value)
                if len(text) >= 6:
                    texts.append(text)
                return
            if isinstance(value, (int, float, bool)) or value is None:
                return
            if isinstance(value, list):
                items = list(value)
                random.shuffle(items)
                for item in items:
                    visit(item)
                return
            if isinstance(value, dict):
                for key in preferred_keys:
                    if key in value:
                        visit(value.get(key))
                for key, item in value.items():
                    if key in preferred_keys or key in ignored_keys:
                        continue
                    visit(item)

        visit(data)
        unique = []
        seen = set()
        for text in texts:
            if text in seen:
                continue
            seen.add(text)
            unique.append(text)
        return unique

    def run_bubble_task(self, loading_text, worker, ms=6200):
        self.say(loading_text, 1800)

        def run():
            try:
                message = worker()
            except Exception as exc:
                message = f"暂时没取到内容：{exc}"

            def finish():
                if not self.is_closing:
                    self.say(message, ms)

            self.root.after(0, finish)

        threading.Thread(target=run, daemon=True).start()

    def extract_joke_text(self, provider_key, data):
        preferred = ("joke", "content", "text", "data", "result", "title", "contentText")
        if provider_key == "jokeapi":
            if data.get("type") == "twopart":
                return [self.clean_public_text(f"{data.get('setup', '')} {data.get('delivery', '')}")]
            return [self.clean_public_text(data.get("joke"))]
        if provider_key == "official_joke":
            return [self.clean_public_text(f"{data.get('setup', '')} {data.get('punchline', '')}")]
        return self.collect_public_texts(data, preferred)

    def extract_fact_text(self, provider_key, data):
        preferred = ("fact", "text", "content", "body", "data", "result", "title")
        if provider_key == "useless_facts":
            return [self.clean_public_text(data.get("text"))]
        if provider_key == "numbers":
            return [self.clean_public_text(data.get("text"))]
        if provider_key == "catfact_ninja":
            return [self.clean_public_text(data.get("fact"))]
        if provider_key == "dog_api":
            facts = data.get("data") or []
            if facts:
                return [self.clean_public_text(((facts[0].get("attributes") or {}).get("body")))]
        if provider_key == "meowfacts":
            facts = data.get("data") or []
            if facts:
                return [self.clean_public_text(facts[0])]
        return self.collect_public_texts(data, preferred)

    def fetch_public_item(self, providers, extractor, fallback_items, title):
        candidates = list(providers)
        random.shuffle(candidates)
        result_queue = queue.Queue()
        finished = threading.Event()

        def worker(provider):
            try:
                data = self.fetch_public_payload(provider)
                texts = extractor(provider["key"], data)
                if isinstance(texts, str):
                    texts = [texts]
                texts = [self.clean_public_text(text) for text in texts if self.clean_public_text(text)]
                random.shuffle(texts)
                for text in texts:
                    if self.contains_chinese(text):
                        if not finished.is_set():
                            result_queue.put(("ok", provider, text))
                        return
                result_queue.put(("skip", provider, None))
            except Exception as exc:
                result_queue.put(("error", provider, exc))

        for provider in candidates:
            threading.Thread(target=worker, args=(provider,), daemon=True).start()

        for _ in candidates:
            status, provider, payload = result_queue.get()
            if status == "ok":
                finished.set()
                return f"{title}：{payload}\n来源：{provider['name']}"
        return f"{title}：{random.choice(fallback_items)}\n来源：本地中文知识库"

    def tell_joke(self):
        self.run_bubble_task(
            "我去翻一个笑话给你。",
            lambda: self.fetch_public_item(
                JOKE_API_PROVIDERS,
                self.extract_joke_text,
                FALLBACK_JOKES,
                "笑话",
            ),
            ms=7000,
        )

    def tell_fact(self):
        self.run_bubble_task(
            "我去找一条冷知识。",
            lambda: self.fetch_public_item(
                FACT_API_PROVIDERS,
                self.extract_fact_text,
                FALLBACK_FACTS,
                "冷知识",
            ),
            ms=7000,
        )

    def draw_lot(self):
        title, detail = random.choice(LOT_RESULTS)
        self.set_state("happy", manual=True)
        self.say(f"今日签：{title}\n{detail}", 5200)

    def open_html_game(self, filename):
        game_path = PROJECT_ROOT / "assets" / "html" / filename
        if not game_path.exists():
            self.say(f"找不到小游戏：{filename}", 2200)
            return
        if sys.platform == "win32":
            os.startfile(str(game_path.resolve()))
        else:
            webbrowser.open(game_path.resolve().as_uri())
        self.say(f"打开小游戏：{game_path.stem}", 1600)

    def autoclicker_supported(self):
        return sys.platform == "win32" and hasattr(ctypes, "windll")

    def normalize_autoclicker_interval(self, value):
        try:
            interval = int(float(value))
        except (TypeError, ValueError):
            interval = AUTOCLICK_DEFAULT_INTERVAL_MS
        return int(clamp(interval, AUTOCLICK_MIN_INTERVAL_MS, AUTOCLICK_MAX_INTERVAL_MS))

    def normalize_autoclicker_delay(self, value):
        try:
            delay = int(float(value))
        except (TypeError, ValueError):
            delay = 3
        return int(clamp(delay, 0, AUTOCLICK_MAX_START_DELAY_SECONDS))

    def normalize_autoclicker_loop_interval(self, value):
        try:
            interval = int(float(value))
        except (TypeError, ValueError):
            interval = AUTOCLICK_DEFAULT_LOOP_INTERVAL_MS
        return int(clamp(interval, 0, AUTOCLICK_MAX_LOOP_INTERVAL_MS))

    def normalize_autoclicker_loop_count(self, value):
        try:
            count = int(float(value))
        except (TypeError, ValueError):
            count = AUTOCLICK_DEFAULT_LOOP_COUNT
        return int(clamp(count, 1, AUTOCLICK_MAX_LOOP_COUNT))

    def normalize_autoclicker_button(self, value):
        return value if value in {"left", "right", "middle"} else "left"

    def normalize_autoclicker_action_delay(self, value):
        try:
            delay = int(float(value))
        except (TypeError, ValueError):
            delay = 0
        return int(clamp(delay, 0, AUTOCLICK_MAX_LOOP_INTERVAL_MS))

    def normalize_autoclicker_points(self, points):
        normalized = []
        if not isinstance(points, list):
            return normalized
        for point in points:
            if isinstance(point, dict):
                action_type = str(point.get("type") or "mouse").lower()
                delay_ms = self.normalize_autoclicker_action_delay(point.get("delay_ms", 0))
                if action_type == "key":
                    try:
                        vk = int(float(point.get("vk")))
                    except (TypeError, ValueError):
                        continue
                    event = str(point.get("event") or "down").lower()
                    if event not in {"down", "up"}:
                        event = "down"
                    if 0 < vk < 256 and vk not in {VK_F8, VK_F9}:
                        normalized.append({"type": "key", "vk": vk, "event": event, "delay_ms": delay_ms})
                    continue
                if action_type == "wheel":
                    try:
                        delta = int(float(point.get("delta")))
                    except (TypeError, ValueError):
                        continue
                    if delta:
                        action = {"type": "wheel", "delta": delta, "delay_ms": delay_ms}
                        try:
                            action["x"] = int(float(point.get("x")))
                            action["y"] = int(float(point.get("y")))
                        except (TypeError, ValueError):
                            pass
                        normalized.append(action)
                    continue
                raw_x = point.get("x")
                raw_y = point.get("y")
                raw_button = point.get("button", "left")
            elif isinstance(point, (list, tuple)) and len(point) >= 2:
                raw_x, raw_y = point[0], point[1]
                raw_button = point[2] if len(point) >= 3 else "left"
            else:
                continue
            try:
                x = int(float(raw_x))
                y = int(float(raw_y))
            except (TypeError, ValueError):
                continue
            normalized.append({
                "type": "mouse",
                "x": x,
                "y": y,
                "button": self.normalize_autoclicker_button(raw_button),
                "delay_ms": delay_ms if isinstance(point, dict) else 0,
            })
        return normalized

    def normalize_autoclicker_profiles(self):
        profiles = self.settings.get("autoclicker_profiles", {})
        if not isinstance(profiles, dict):
            profiles = {}
        normalized = {}
        for name, profile in profiles.items():
            clean_name = str(name or "").strip()
            if not clean_name or not isinstance(profile, dict):
                continue
            points = self.normalize_autoclicker_points(profile.get("points", []))
            normalized[clean_name] = {
                "points": points,
                "interval_ms": self.normalize_autoclicker_interval(profile.get("interval_ms")),
                "button": self.normalize_autoclicker_button(profile.get("button")),
                "use_recorded_intervals": bool(profile.get("use_recorded_intervals", False)),
                "loop": bool(profile.get("loop", False)),
                "loop_interval_ms": self.normalize_autoclicker_loop_interval(profile.get("loop_interval_ms")),
                "loop_count": self.normalize_autoclicker_loop_count(profile.get("loop_count")),
            }
        self.settings["autoclicker_profiles"] = normalized
        return normalized

    def current_cursor_position(self):
        if not self.autoclicker_supported():
            return None

        class Point(ctypes.Structure):
            _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

        point = Point()
        try:
            if ctypes.windll.user32.GetCursorPos(ctypes.byref(point)):
                return {"x": int(point.x), "y": int(point.y)}
        except Exception:
            return None
        return None

    def autoclicker_button_label(self, value=None):
        labels = {"left": "左键", "right": "右键", "middle": "中键"}
        return labels.get(value or self.autoclicker_button, "左键")

    def autoclicker_delay_label(self, delay_ms):
        delay = self.normalize_autoclicker_action_delay(delay_ms)
        if delay >= 1000 and delay % 1000 == 0:
            return f"{delay // 1000} 秒"
        return f"{delay} ms"

    def autoclicker_action_label(self, action):
        action_type = (action or {}).get("type", "mouse")
        if action_type == "key":
            event_label = "按下" if action.get("event") == "down" else "松开"
            label = f"键盘{event_label} VK{action.get('vk')}"
        elif action_type == "wheel":
            direction = "上滚" if int(action.get("delta", 0)) > 0 else "下滚"
            label = f"滚轮{direction}"
        else:
            label = f"{self.autoclicker_button_label(action.get('button'))}({action.get('x')},{action.get('y')})"
        if "delay_ms" in (action or {}):
            label = f"等待 {self.autoclicker_delay_label(action.get('delay_ms'))} 后 {label}"
        return label

    def send_autoclick(self, point=None):
        if not self.autoclicker_supported():
            return False
        if point is not None and point.get("type") == "key":
            flags = 0 if point.get("event") == "down" else KEYEVENTF_KEYUP
            try:
                ctypes.windll.user32.keybd_event(int(point["vk"]), 0, flags, 0)
                return True
            except Exception:
                return False
        if point is not None and point.get("type") == "wheel":
            try:
                if "x" in point and "y" in point:
                    ctypes.windll.user32.SetCursorPos(int(point["x"]), int(point["y"]))
                ctypes.windll.user32.mouse_event(MOUSEEVENTF_WHEEL, 0, 0, int(point["delta"]), 0)
                return True
            except Exception:
                return False
        button = self.normalize_autoclicker_button((point or {}).get("button") if point else self.autoclicker_button)
        flags = {
            "left": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
            "right": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
            "middle": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
        }.get(button, (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP))
        try:
            if point is not None:
                ctypes.windll.user32.SetCursorPos(int(point["x"]), int(point["y"]))
            ctypes.windll.user32.mouse_event(flags[0], 0, 0, 0, 0)
            ctypes.windll.user32.mouse_event(flags[1], 0, 0, 0, 0)
            return True
        except Exception:
            return False

    def set_autoclicker_status(self, text):
        if self.autoclicker_status_var is not None:
            try:
                self.autoclicker_status_var.set(text)
            except tk.TclError:
                pass

    def cancel_autoclicker_after(self):
        if self.autoclicker_after is not None:
            try:
                self.root.after_cancel(self.autoclicker_after)
            except tk.TclError:
                pass
            self.autoclicker_after = None

    def stop_autoclicker(self, message=None):
        self.autoclicker_running = False
        self.cancel_autoclicker_after()
        if message is None:
            message = f"已停止，共点击 {self.autoclicker_count} 次。"
        self.set_autoclicker_status(message)
        refresh_controls = getattr(self, "autoclicker_refresh_controls", None)
        if callable(refresh_controls):
            try:
                refresh_controls()
            except tk.TclError:
                pass

    def autoclicker_tick(self):
        self.autoclicker_after = None
        if not self.autoclicker_running:
            return
        point = None
        if self.autoclicker_points:
            if self.autoclicker_point_index >= len(self.autoclicker_points):
                if not self.autoclicker_loop_enabled:
                    self.stop_autoclicker(f"方案执行完成，共点击 {self.autoclicker_count} 次。")
                    return
                self.autoclicker_point_index = 0
            point = self.autoclicker_points[self.autoclicker_point_index]
        if not self.send_autoclick(point):
            self.stop_autoclicker("当前系统不支持自动点击。")
            return
        self.autoclicker_count += 1
        if self.autoclicker_points:
            self.autoclicker_point_index += 1
            current = min(self.autoclicker_point_index, len(self.autoclicker_points))
            loop_prefix = ""
            if self.autoclicker_loop_enabled:
                loop_index = min(self.autoclicker_completed_loops + 1, self.autoclicker_loop_count)
                loop_prefix = f"第 {loop_index}/{self.autoclicker_loop_count} 次循环，"
            next_wait = ""
            if self.autoclicker_use_recorded_intervals and self.autoclicker_point_index < len(self.autoclicker_points):
                next_delay = self.normalize_autoclicker_action_delay(
                    self.autoclicker_points[self.autoclicker_point_index].get("delay_ms", self.autoclicker_interval_ms)
                )
                next_wait = f"下一步等待 {self.autoclicker_delay_label(next_delay)}。"
            self.set_autoclicker_status(
                f"运行中：{loop_prefix}动作 {current}/{len(self.autoclicker_points)}，已执行 {self.autoclicker_count} 步。{next_wait}"
            )
            if self.autoclicker_point_index >= len(self.autoclicker_points):
                if self.autoclicker_loop_enabled:
                    self.autoclicker_completed_loops += 1
                    if self.autoclicker_completed_loops >= self.autoclicker_loop_count:
                        self.stop_autoclicker(
                            f"动作执行完成：循环 {self.autoclicker_completed_loops} 次，共执行 {self.autoclicker_count} 步。"
                        )
                    else:
                        next_loop = self.autoclicker_completed_loops + 1
                        self.set_autoclicker_status(
                            f"第 {self.autoclicker_completed_loops}/{self.autoclicker_loop_count} 次循环完成，等待 {self.autoclicker_loop_interval_ms} ms 后开始第 {next_loop}/{self.autoclicker_loop_count} 次循环。"
                        )
                        self.autoclicker_after = self.root.after(self.autoclicker_loop_interval_ms, self.autoclicker_tick)
                else:
                    self.stop_autoclicker(f"方案执行完成，共执行 {self.autoclicker_count} 步。")
            else:
                delay = self.autoclicker_interval_ms
                if self.autoclicker_use_recorded_intervals:
                    delay = self.normalize_autoclicker_action_delay(
                        self.autoclicker_points[self.autoclicker_point_index].get("delay_ms", self.autoclicker_interval_ms)
                    )
                self.autoclicker_after = self.root.after(delay, self.autoclicker_tick)
            return
        self.set_autoclicker_status(
            f"运行中：{self.autoclicker_button_label()}，每 {self.autoclicker_interval_ms} ms 点击一次。已点击 {self.autoclicker_count} 次。"
        )
        self.autoclicker_after = self.root.after(self.autoclicker_interval_ms, self.autoclicker_tick)

    def start_autoclicker(self, interval_value, button_value, delay_value, points=None, loop_enabled=False, loop_interval_value=None, loop_count_value=None, use_recorded_intervals=False):
        if not self.autoclicker_supported():
            self.set_autoclicker_status("当前系统不支持连点器。")
            return
        self.autoclicker_interval_ms = self.normalize_autoclicker_interval(interval_value)
        self.autoclicker_button = self.normalize_autoclicker_button(button_value)
        delay = self.normalize_autoclicker_delay(delay_value)
        self.autoclicker_points = self.normalize_autoclicker_points(points or [])
        self.autoclicker_point_index = 0
        self.autoclicker_use_recorded_intervals = bool(use_recorded_intervals and self.autoclicker_points)
        self.autoclicker_loop_enabled = bool(loop_enabled)
        self.autoclicker_loop_interval_ms = self.normalize_autoclicker_loop_interval(loop_interval_value)
        self.autoclicker_loop_count = self.normalize_autoclicker_loop_count(loop_count_value)
        self.autoclicker_completed_loops = 0
        self.settings["autoclicker_interval_ms"] = self.autoclicker_interval_ms
        self.settings["autoclicker_use_recorded_intervals"] = self.autoclicker_use_recorded_intervals
        self.settings["autoclicker_button"] = self.autoclicker_button
        self.settings["autoclicker_start_delay"] = delay
        self.settings["autoclicker_loop"] = self.autoclicker_loop_enabled
        self.settings["autoclicker_loop_interval_ms"] = self.autoclicker_loop_interval_ms
        self.settings["autoclicker_loop_count"] = self.autoclicker_loop_count
        save_settings(self.settings)
        self.stop_autoclicker("")
        self.autoclicker_count = 0
        self.autoclicker_running = True
        mode = f"{len(self.autoclicker_points)} 个录制动作" if self.autoclicker_points else "当前鼠标位置"
        if delay:
            self.set_autoclicker_status(f"{delay} 秒后开始：{mode}，按 F8 可停止。")
            self.autoclicker_after = self.root.after(delay * 1000, self.autoclicker_tick)
        else:
            self.set_autoclicker_status(f"已开始：{mode}，按 F8 可停止。")
            self.autoclicker_tick()

    def show_autoclicker(self):
        if self.autoclicker_window is not None and self.autoclicker_window.winfo_exists():
            self.autoclicker_window.lift()
            return

        theme = self.character.theme
        field_palette = themed_field_palette(theme)
        window = tk.Toplevel(self.root)
        self.autoclicker_window = window
        window.title("连点器")
        window.attributes("-topmost", True)
        window.resizable(False, False)
        window.transient(self.root)
        window.configure(bg=theme.menu_bg)

        profiles = self.normalize_autoclicker_profiles()
        last_profile_name = str(self.settings.get("autoclicker_last_profile", "") or "")
        initial_profile = profiles.get(last_profile_name, {})
        recorded_points = self.normalize_autoclicker_points(initial_profile.get("points", []))
        interval_var = tk.StringVar(
            value=str(self.normalize_autoclicker_interval(initial_profile.get("interval_ms", self.settings.get("autoclicker_interval_ms", AUTOCLICK_DEFAULT_INTERVAL_MS))))
        )
        use_recorded_intervals_var = tk.BooleanVar(
            value=bool(initial_profile.get("use_recorded_intervals", False))
        )
        delay_var = tk.StringVar(
            value=str(self.normalize_autoclicker_delay(self.settings.get("autoclicker_start_delay", 3)))
        )
        loop_var = tk.BooleanVar(value=bool(initial_profile.get("loop", self.settings.get("autoclicker_loop", False))))
        loop_interval_var = tk.StringVar(
            value=str(self.normalize_autoclicker_loop_interval(initial_profile.get("loop_interval_ms", self.settings.get("autoclicker_loop_interval_ms", AUTOCLICK_DEFAULT_LOOP_INTERVAL_MS))))
        )
        loop_count_var = tk.StringVar(
            value=str(self.normalize_autoclicker_loop_count(initial_profile.get("loop_count", self.settings.get("autoclicker_loop_count", AUTOCLICK_DEFAULT_LOOP_COUNT))))
        )
        profile_var = tk.StringVar(value=last_profile_name if last_profile_name in profiles else "")
        points_var = tk.StringVar()
        self.autoclicker_status_var = tk.StringVar(
            value="F9 开始/结束录制点击动作，F8 执行动作或停止。"
        )

        self.autoclicker_status_var.set("F9：录制/停止录制。F8：执行/停止")

        card = tk.Frame(
            window,
            bg=theme.bubble_fill,
            highlightbackground=theme.bubble_outline,
            highlightthickness=1,
            bd=0,
            padx=16,
            pady=16,
        )
        card.pack(padx=12, pady=12)

        tk.Label(
            card,
            text="连点器",
            bg=theme.bubble_fill,
            fg=theme.bubble_text,
            font=("Microsoft YaHei UI", 13, "bold"),
            anchor="w",
        ).pack(fill="x")
        hotkey_tip = tk.Label(
            card,
            text="F9 开始录制，再按 F9 结束；保存后可从动作下拉框选择并执行。",
            bg=theme.bubble_fill,
            fg=theme.menu_fg,
            font=("Microsoft YaHei UI", 9),
            anchor="w",
            justify="left",
            wraplength=330,
        )
        hotkey_tip.pack(fill="x", pady=(4, 12))
        hotkey_tip.configure(text="F9：录制/停止录制。F8：执行/停止")

        form = tk.Frame(card, bg=theme.bubble_fill)
        form.pack(fill="x")

        def row(label):
            wrapper = tk.Frame(form, bg=theme.bubble_fill)
            wrapper.pack(fill="x", pady=(0, 8))
            tk.Label(
                wrapper,
                text=label,
                bg=theme.bubble_fill,
                fg=theme.bubble_text,
                font=("Microsoft YaHei UI", 10, "bold"),
                width=10,
                anchor="w",
            ).pack(side="left")
            return wrapper

        def style_number_spinbox(spinbox):
            number_bg = blend_hex_color(field_palette["input_bg"], theme.menu_active_bg, 0.18)
            style_input_field(spinbox, bg=number_bg, caret=field_palette["caret"])
            try:
                spinbox.configure(
                    relief="flat",
                    bd=0,
                    highlightthickness=0,
                    buttonbackground=field_palette["button_bg"],
                    disabledbackground=field_palette["disabled_bg"],
                    disabledforeground=field_palette["disabled_fg"],
                    readonlybackground=number_bg,
                )
            except tk.TclError:
                spinbox.configure(relief="flat", bd=0, highlightthickness=0)

        def wheel_direction(event):
            if getattr(event, "num", None) == 4:
                return 1
            if getattr(event, "num", None) == 5:
                return -1
            return 1 if getattr(event, "delta", 0) > 0 else -1

        def bind_spinbox_wheel(spinbox, variable, step, normalizer):
            def on_wheel(event):
                if str(spinbox.cget("state")) == "disabled":
                    return "break"
                try:
                    current = int(float(variable.get() or 0))
                except (TypeError, ValueError):
                    current = 0
                variable.set(str(normalizer(current + wheel_direction(event) * step)))
                return "break"

            spinbox.bind("<MouseWheel>", on_wheel)
            spinbox.bind("<Button-4>", on_wheel)
            spinbox.bind("<Button-5>", on_wheel)

        recorded_interval_row = row("录制间隔")
        recorded_interval_check = tk.Checkbutton(
            recorded_interval_row,
            text="记录动作之间的真实时间",
            variable=use_recorded_intervals_var,
            bg=theme.bubble_fill,
            fg=theme.menu_fg,
            activebackground=theme.bubble_fill,
            activeforeground=theme.menu_fg,
            selectcolor=theme.menu_bg,
            relief="flat",
            bd=0,
            highlightthickness=0,
            font=("Microsoft YaHei UI", 9),
            cursor="hand2",
        )
        recorded_interval_check.pack(side="left")

        interval_row = row("点击间隔")
        interval_entry = tk.Spinbox(
            interval_row,
            from_=AUTOCLICK_MIN_INTERVAL_MS,
            to=AUTOCLICK_MAX_INTERVAL_MS,
            increment=10,
            textvariable=interval_var,
            width=8,
            relief="flat",
            bd=0,
            bg=field_palette["input_bg"],
            fg=theme.menu_fg,
            insertbackground=field_palette["caret"],
            justify="center",
            font=("Microsoft YaHei UI", 10, "bold"),
        )
        style_number_spinbox(interval_entry)
        bind_spinbox_wheel(interval_entry, interval_var, 10, self.normalize_autoclicker_interval)
        interval_entry.pack(side="left")
        tk.Label(
            interval_row,
            text="ms",
            bg=theme.bubble_fill,
            fg=theme.menu_fg,
            font=("Microsoft YaHei UI", 10),
            padx=6,
        ).pack(side="left")

        def refresh_interval_inputs(*_):
            if use_recorded_intervals_var.get():
                interval_row.pack_forget()
            else:
                interval_row.pack(fill="x", pady=(0, 8), after=recorded_interval_row)

        recorded_interval_check.configure(command=refresh_interval_inputs)

        delay_row = row("启动延迟")
        delay_entry = tk.Spinbox(
            delay_row,
            from_=0,
            to=AUTOCLICK_MAX_START_DELAY_SECONDS,
            increment=1,
            textvariable=delay_var,
            width=8,
            relief="flat",
            bd=0,
            bg=field_palette["input_bg"],
            fg=theme.menu_fg,
            insertbackground=field_palette["caret"],
            justify="center",
            font=("Microsoft YaHei UI", 10, "bold"),
        )
        style_number_spinbox(delay_entry)
        bind_spinbox_wheel(delay_entry, delay_var, 1, self.normalize_autoclicker_delay)
        delay_entry.pack(side="left")
        tk.Label(
            delay_row,
            text="秒",
            bg=theme.bubble_fill,
            fg=theme.menu_fg,
            font=("Microsoft YaHei UI", 10),
            padx=6,
        ).pack(side="left")

        loop_row = row("循环")
        loop_check = tk.Checkbutton(
            loop_row,
            text="循环执行录制方案",
            variable=loop_var,
            bg=theme.bubble_fill,
            fg=theme.menu_fg,
            activebackground=theme.bubble_fill,
            activeforeground=theme.menu_fg,
            selectcolor=theme.menu_bg,
            relief="flat",
            bd=0,
            highlightthickness=0,
            font=("Microsoft YaHei UI", 9),
            cursor="hand2",
        )
        loop_check.pack(side="left")

        loop_interval_row = row("轮次间隔")
        loop_interval_entry = tk.Spinbox(
            loop_interval_row,
            from_=0,
            to=AUTOCLICK_MAX_LOOP_INTERVAL_MS,
            increment=100,
            textvariable=loop_interval_var,
            width=8,
            relief="flat",
            bd=0,
            bg=field_palette["input_bg"],
            fg=theme.menu_fg,
            insertbackground=field_palette["caret"],
            justify="center",
            font=("Microsoft YaHei UI", 10, "bold"),
        )
        style_number_spinbox(loop_interval_entry)
        bind_spinbox_wheel(loop_interval_entry, loop_interval_var, 100, self.normalize_autoclicker_loop_interval)
        loop_interval_entry.pack(side="left")
        tk.Label(
            loop_interval_row,
            text="ms",
            bg=theme.bubble_fill,
            fg=theme.menu_fg,
            font=("Microsoft YaHei UI", 10),
            padx=6,
        ).pack(side="left")

        profile_row = row("动作")
        profile_combo = tk.Button(
            profile_row,
            text=profile_var.get() or "选择动作",
            command=lambda: show_profile_dropdown(),
            relief="flat",
            bd=0,
            bg=field_palette["button_bg"],
            fg=theme.menu_fg,
            activebackground=field_palette["button_hover_bg"],
            activeforeground=theme.menu_fg,
            padx=12,
            pady=5,
            font=("Microsoft YaHei UI", 9),
            cursor="hand2",
        )
        profile_combo.pack(side="left")
        profile_dropdown_ref = {"window": None}
        selected_profile_state = {"name": profile_var.get()}

        loop_count_row = row("循环次数")
        loop_count_entry = tk.Spinbox(
            loop_count_row,
            from_=1,
            to=AUTOCLICK_MAX_LOOP_COUNT,
            increment=1,
            textvariable=loop_count_var,
            width=8,
            relief="flat",
            bd=0,
            bg=field_palette["input_bg"],
            fg=theme.menu_fg,
            insertbackground=field_palette["caret"],
            justify="center",
            font=("Microsoft YaHei UI", 10, "bold"),
        )
        style_number_spinbox(loop_count_entry)
        bind_spinbox_wheel(loop_count_entry, loop_count_var, 1, self.normalize_autoclicker_loop_count)
        loop_count_entry.pack(side="left")
        tk.Label(
            loop_count_row,
            text="次",
            bg=theme.bubble_fill,
            fg=theme.menu_fg,
            font=("Microsoft YaHei UI", 10),
            padx=6,
        ).pack(side="left")

        def refresh_loop_inputs(*_):
            state = "normal" if loop_var.get() else "disabled"
            number_bg = blend_hex_color(field_palette["input_bg"], theme.menu_active_bg, 0.18)
            colors = {
                "bg": number_bg if loop_var.get() else field_palette["disabled_bg"],
                "fg": theme.menu_fg if loop_var.get() else field_palette["disabled_fg"],
                "buttonbackground": field_palette["button_bg"] if loop_var.get() else field_palette["disabled_bg"],
            }
            for spinbox in (loop_interval_entry, loop_count_entry):
                try:
                    spinbox.configure(state=state, **colors)
                except tk.TclError:
                    spinbox.configure(state=state)
        loop_check.configure(command=refresh_loop_inputs)

        points_row = row("动作内容")
        tk.Label(
            points_row,
            textvariable=points_var,
            bg=theme.bubble_fill,
            fg=theme.menu_fg,
            font=("Microsoft YaHei UI", 9),
            anchor="w",
            justify="left",
            wraplength=250,
        ).pack(side="left", fill="x", expand=True)

        def refresh_points_label():
            if not recorded_points:
                points_var.set("还没有录制动作。按 F9 开始录制，再按 F9 结束。")
                return
            preview_points = "；".join(
                f"{index + 1}.{self.autoclicker_action_label(point)}"
                for index, point in enumerate(recorded_points[:3])
            )
            suffix = f"；等 {len(recorded_points)} 步" if len(recorded_points) > 3 else ""
            points_var.set(preview_points + suffix)

        def refresh_profile_combo():
            profile_combo.configure(text=profile_var.get() or "选择动作")

        def close_profile_dropdown():
            dropdown = profile_dropdown_ref.get("window")
            if dropdown is not None:
                try:
                    dropdown.destroy()
                except tk.TclError:
                    pass
            profile_dropdown_ref["window"] = None

        def show_action_context_menu(event, name):
            menu = tk.Menu(window, tearoff=0)
            self.style_menu(menu)
            menu.add_command(label="删除该动作", command=lambda: (close_profile_dropdown(), delete_profile(name)))
            try:
                menu.tk_popup(event.x_root, event.y_root)
            finally:
                menu.grab_release()
            return "break"

        def show_profile_dropdown():
            existing = profile_dropdown_ref.get("window")
            if existing is not None and existing.winfo_exists():
                close_profile_dropdown()
                return
            dropdown = tk.Toplevel(window)
            profile_dropdown_ref["window"] = dropdown
            dropdown.overrideredirect(True)
            dropdown.attributes("-topmost", True)
            dropdown.configure(bg=field_palette["edge"])

            x = profile_combo.winfo_rootx()
            y = profile_combo.winfo_rooty() + profile_combo.winfo_height() + 2
            width = max(profile_combo.winfo_width(), 230)
            dropdown.geometry(f"{width}x1+{x}+{y}")

            body = tk.Frame(dropdown, bg=theme.menu_bg, padx=1, pady=1)
            body.pack(fill="both", expand=True)
            names = sorted(profiles.keys())
            if not names:
                tk.Label(
                    body,
                    text="还没有保存动作",
                    bg=theme.menu_bg,
                    fg=field_palette["disabled_fg"],
                    anchor="w",
                    padx=10,
                    pady=8,
                    font=("Microsoft YaHei UI", 9),
                ).pack(fill="x")
            for name in names:
                row_frame = tk.Frame(body, bg=field_palette["button_bg"])
                row_frame.pack(fill="x", pady=(0, 1))
                name_button = tk.Button(
                    row_frame,
                    text=name,
                    command=lambda selected=name: (close_profile_dropdown(), load_profile(selected)),
                    relief="flat",
                    bd=0,
                    bg=field_palette["button_bg"],
                    fg=theme.menu_fg,
                    activebackground=field_palette["button_hover_bg"],
                    activeforeground=theme.menu_fg,
                    anchor="w",
                    padx=10,
                    pady=6,
                    font=("Microsoft YaHei UI", 9),
                    cursor="hand2",
                )
                name_button.pack(side="left", fill="x", expand=True)
                delete_button = tk.Button(
                    row_frame,
                    text="删除",
                    command=lambda selected=name: (close_profile_dropdown(), delete_profile(selected)),
                    relief="flat",
                    bd=0,
                    bg=field_palette["button_bg"],
                    fg=theme.menu_fg,
                    activebackground=theme.menu_active_bg,
                    activeforeground=theme.menu_active_fg,
                    padx=8,
                    pady=6,
                    font=("Microsoft YaHei UI", 9),
                    cursor="hand2",
                )
                delete_button.pack(side="right")
                for widget in (row_frame, name_button, delete_button):
                    widget.bind("<Button-3>", lambda event, selected=name: show_action_context_menu(event, selected))
            dropdown.update_idletasks()
            height = min(max(dropdown.winfo_reqheight(), 34), 220)
            dropdown.geometry(f"{width}x{height}+{x}+{y}")
            dropdown.bind("<Escape>", lambda event: (close_profile_dropdown(), "break")[1])
            dropdown.focus_force()

        recording_state = {"active": False, "last_time": None}
        mouse_down_state = {"left": False, "right": False, "middle": False}
        recording_hook_state = {
            "keyboard": None,
            "mouse": None,
            "keyboard_proc": None,
            "mouse_proc": None,
            "keys": set(),
        }
        recording_event_queue = queue.Queue()

        class KeyboardHookInfo(ctypes.Structure):
            _fields_ = [
                ("vkCode", ctypes.wintypes.DWORD),
                ("scanCode", ctypes.wintypes.DWORD),
                ("flags", ctypes.wintypes.DWORD),
                ("time", ctypes.wintypes.DWORD),
                ("dwExtraInfo", ctypes.c_void_p),
            ]

        class MouseHookPoint(ctypes.Structure):
            _fields_ = [("x", ctypes.wintypes.LONG), ("y", ctypes.wintypes.LONG)]

        class MouseHookInfo(ctypes.Structure):
            _fields_ = [
                ("pt", MouseHookPoint),
                ("mouseData", ctypes.wintypes.DWORD),
                ("flags", ctypes.wintypes.DWORD),
                ("time", ctypes.wintypes.DWORD),
                ("dwExtraInfo", ctypes.c_void_p),
            ]

        hook_result_type = ctypes.c_longlong if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_long
        hook_callback_factory = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)
        hook_proc_type = hook_callback_factory(
            hook_result_type,
            ctypes.c_int,
            ctypes.wintypes.WPARAM,
            ctypes.wintypes.LPARAM,
        )

        def sync_mouse_down_state():
            if not self.autoclicker_supported():
                return
            for button, vk in (("left", VK_LBUTTON), ("right", VK_RBUTTON), ("middle", VK_MBUTTON)):
                mouse_down_state[button] = bool(ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8000)

        def append_recorded_action(action):
            action = dict(action)
            recorded_at = action.pop("_recorded_at", time.monotonic())
            if use_recorded_intervals_var.get():
                last_time = recording_state.get("last_time")
                action["delay_ms"] = 0 if last_time is None else self.normalize_autoclicker_action_delay((recorded_at - last_time) * 1000)
                recording_state["last_time"] = recorded_at
            normalized = self.normalize_autoclicker_points([action])
            if not normalized:
                return
            recorded_points.append(normalized[0])
            refresh_points_label()
            self.set_autoclicker_status(
                f"录制中：已记录 {len(recorded_points)} 步，最近一步 {self.autoclicker_action_label(normalized[0])}。"
            )

        def queue_recorded_action(action):
            if not recording_state["active"]:
                return
            try:
                action = dict(action)
                action["_recorded_at"] = time.monotonic()
                recording_event_queue.put_nowait(action)
            except Exception:
                pass

        def drain_recording_events():
            drained = 0
            while drained < 80:
                try:
                    action = recording_event_queue.get_nowait()
                except queue.Empty:
                    break
                append_recorded_action(action)
                drained += 1

        def uninstall_recording_hooks():
            user32 = ctypes.windll.user32
            for key in ("keyboard", "mouse"):
                hook = recording_hook_state.get(key)
                if hook:
                    try:
                        user32.UnhookWindowsHookEx(hook)
                    except Exception:
                        pass
                    recording_hook_state[key] = None
            recording_hook_state["keyboard_proc"] = None
            recording_hook_state["mouse_proc"] = None
            recording_hook_state["keys"].clear()
            while True:
                try:
                    recording_event_queue.get_nowait()
                except queue.Empty:
                    break

        def install_recording_hooks():
            if not self.autoclicker_supported():
                return False
            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            user32.SetWindowsHookExW.restype = ctypes.c_void_p
            user32.SetWindowsHookExW.argtypes = [ctypes.c_int, hook_proc_type, ctypes.c_void_p, ctypes.wintypes.DWORD]
            user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
            user32.CallNextHookEx.restype = hook_result_type
            user32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.wintypes.WPARAM, ctypes.wintypes.LPARAM]
            kernel32.GetModuleHandleW.restype = ctypes.c_void_p
            kernel32.GetModuleHandleW.argtypes = [ctypes.wintypes.LPCWSTR]

            def keyboard_callback(n_code, w_param, l_param):
                try:
                    if n_code >= 0:
                        info = ctypes.cast(l_param, ctypes.POINTER(KeyboardHookInfo)).contents
                        vk = int(info.vkCode)
                        if vk not in {VK_F8, VK_F9} and not (int(info.flags) & LLKHF_INJECTED):
                            if int(w_param) in {WM_KEYDOWN, WM_SYSKEYDOWN}:
                                if vk not in recording_hook_state["keys"]:
                                    recording_hook_state["keys"].add(vk)
                                    queue_recorded_action({"type": "key", "vk": vk, "event": "down"})
                            elif int(w_param) in {WM_KEYUP, WM_SYSKEYUP}:
                                recording_hook_state["keys"].discard(vk)
                                queue_recorded_action({"type": "key", "vk": vk, "event": "up"})
                except Exception:
                    pass
                return user32.CallNextHookEx(recording_hook_state.get("keyboard"), n_code, w_param, l_param)

            def mouse_callback(n_code, w_param, l_param):
                try:
                    if n_code >= 0:
                        info = ctypes.cast(l_param, ctypes.POINTER(MouseHookInfo)).contents
                        if not (int(info.flags) & LLMHF_INJECTED):
                            button = {
                                WM_LBUTTONDOWN: "left",
                                WM_RBUTTONDOWN: "right",
                                WM_MBUTTONDOWN: "middle",
                            }.get(int(w_param))
                            if button:
                                queue_recorded_action({"type": "mouse", "x": int(info.pt.x), "y": int(info.pt.y), "button": button})
                            elif int(w_param) == WM_MOUSEWHEEL:
                                delta = ctypes.c_short((int(info.mouseData) >> 16) & 0xFFFF).value
                                queue_recorded_action({"type": "wheel", "x": int(info.pt.x), "y": int(info.pt.y), "delta": int(delta)})
                except Exception:
                    pass
                return user32.CallNextHookEx(recording_hook_state.get("mouse"), n_code, w_param, l_param)

            keyboard_proc = hook_proc_type(keyboard_callback)
            mouse_proc = hook_proc_type(mouse_callback)
            h_instance = kernel32.GetModuleHandleW(None)
            keyboard_hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, keyboard_proc, h_instance, 0)
            mouse_hook = user32.SetWindowsHookExW(WH_MOUSE_LL, mouse_proc, h_instance, 0)
            if not keyboard_hook or not mouse_hook:
                if keyboard_hook:
                    user32.UnhookWindowsHookEx(keyboard_hook)
                if mouse_hook:
                    user32.UnhookWindowsHookEx(mouse_hook)
                return False
            recording_hook_state.update(
                {
                    "keyboard": keyboard_hook,
                    "mouse": mouse_hook,
                    "keyboard_proc": keyboard_proc,
                    "mouse_proc": mouse_proc,
                }
            )
            recording_hook_state["keys"].clear()
            return True

        def record_click_action(button):
            point = self.current_cursor_position()
            if point is None:
                self.set_autoclicker_status("当前系统不支持读取鼠标位置。")
                return
            point["type"] = "mouse"
            if use_recorded_intervals_var.get():
                recorded_at = time.monotonic()
                last_time = recording_state.get("last_time")
                point["delay_ms"] = 0 if last_time is None else self.normalize_autoclicker_action_delay((recorded_at - last_time) * 1000)
                recording_state["last_time"] = recorded_at
            point["button"] = self.normalize_autoclicker_button(button)
            recorded_points.append(point)
            refresh_points_label()
            self.set_autoclicker_status(
                f"录制中：已记录 {len(recorded_points)} 步，最近一步 {self.autoclicker_action_label(point)}。"
            )

        def toggle_recording():
            if self.autoclicker_running:
                self.set_autoclicker_status("连点器运行中，先停止再录制。")
                return
            recording_state["active"] = not recording_state["active"]
            if recording_state["active"]:
                recorded_points.clear()
                recording_state["last_time"] = None
                sync_mouse_down_state()
                if not install_recording_hooks():
                    recording_state["active"] = False
                    self.set_autoclicker_status("录制启动失败：当前系统没有开启键鼠录制权限。")
                    return
                refresh_points_label()
                self.set_autoclicker_status("开始录制：会记录鼠标点击、滚轮和键盘操作，再按 F9 结束。")
            else:
                drain_recording_events()
                uninstall_recording_hooks()
                recording_state["last_time"] = None
                refresh_points_label()
                if not recorded_points:
                    self.set_autoclicker_status("录制结束：没有记录到动作。")
                    return
                if messagebox.askyesno("保存录制", f"本次录制了 {len(recorded_points)} 步，是否保存？", parent=window):
                    save_profile()
                else:
                    self.set_autoclicker_status(f"录制结束：共 {len(recorded_points)} 步，未保存。")

        def save_profile():
            if recording_state["active"]:
                toggle_recording()
            if not recorded_points:
                self.set_autoclicker_status("还没有录制动作，不能保存。")
                return
            name = simpledialog.askstring("保存动作", "动作名称：", parent=window)
            name = (name or "").strip()
            if not name:
                self.set_autoclicker_status("已取消保存。")
                return
            profiles[name] = {
                "points": list(recorded_points),
                "interval_ms": self.normalize_autoclicker_interval(interval_var.get()),
                "use_recorded_intervals": bool(use_recorded_intervals_var.get()),
                "loop": bool(loop_var.get()),
                "loop_interval_ms": self.normalize_autoclicker_loop_interval(loop_interval_var.get()),
                "loop_count": self.normalize_autoclicker_loop_count(loop_count_var.get()),
            }
            self.settings["autoclicker_profiles"] = profiles
            self.settings["autoclicker_last_profile"] = name
            save_settings(self.settings)
            profile_var.set(name)
            selected_profile_state["name"] = name
            refresh_profile_combo()
            self.set_autoclicker_status(f"已保存动作：{name}")

        def load_profile(name=None):
            target = (name or profile_var.get()).strip()
            profile = profiles.get(target)
            if not profile:
                self.set_autoclicker_status("请选择一个已保存方案。")
                return
            recorded_points[:] = self.normalize_autoclicker_points(profile.get("points", []))
            interval_var.set(str(self.normalize_autoclicker_interval(profile.get("interval_ms"))))
            use_recorded_intervals_var.set(bool(profile.get("use_recorded_intervals", False)))
            loop_var.set(bool(profile.get("loop", False)))
            loop_interval_var.set(str(self.normalize_autoclicker_loop_interval(profile.get("loop_interval_ms"))))
            loop_count_var.set(str(self.normalize_autoclicker_loop_count(profile.get("loop_count"))))
            refresh_loop_inputs()
            refresh_interval_inputs()
            self.settings["autoclicker_last_profile"] = target
            selected_profile_state["name"] = target
            profile_var.set(target)
            save_settings(self.settings)
            refresh_points_label()
            refresh_profile_combo()
            self.set_autoclicker_status(f"已选择动作：{target}")

        def delete_profile(target=None):
            target = (target or profile_var.get()).strip()
            if not target or target not in profiles:
                profile_var.set(selected_profile_state["name"])
                self.set_autoclicker_status("请选择要删除的动作。")
                return
            if not messagebox.askyesno("删除动作", f"确定删除动作“{target}”吗？", parent=window):
                profile_var.set(selected_profile_state["name"])
                return
            profiles.pop(target, None)
            self.settings["autoclicker_profiles"] = profiles
            if self.settings.get("autoclicker_last_profile") == target:
                self.settings["autoclicker_last_profile"] = ""
            save_settings(self.settings)
            profile_var.set("")
            selected_profile_state["name"] = ""
            recorded_points.clear()
            refresh_points_label()
            refresh_profile_combo()
            self.set_autoclicker_status(f"已删除动作：{target}")

        status = tk.Label(
            card,
            textvariable=self.autoclicker_status_var,
            bg=theme.bubble_fill,
            fg=theme.menu_fg,
            font=("Microsoft YaHei UI", 9),
            anchor="w",
            justify="left",
            wraplength=330,
        )
        status.pack(fill="x", pady=(4, 0))

        buttons = tk.Frame(card, bg=theme.bubble_fill)
        buttons.pack(fill="x", pady=(14, 0))
        stop_button_ref = {"widget": None}
        start_button_ref = {"widget": None}

        def refresh_run_buttons():
            running = self.autoclicker_running
            if start_button_ref["widget"] is not None:
                start_button_ref["widget"].configure(
                    state="disabled" if running else "normal",
                    bg=field_palette["disabled_bg"] if running else theme.menu_active_bg,
                    fg=field_palette["disabled_fg"] if running else theme.menu_active_fg,
                    cursor="arrow" if running else "hand2",
                )
            if stop_button_ref["widget"] is not None:
                stop_button_ref["widget"].configure(
                    state="normal" if running else "disabled",
                    bg=theme.menu_active_bg if running else field_palette["disabled_bg"],
                    fg=theme.menu_active_fg if running else field_palette["disabled_fg"],
                    cursor="hand2" if running else "arrow",
                )

        self.autoclicker_refresh_controls = refresh_run_buttons

        def start_from_form():
            if recording_state["active"]:
                toggle_recording()
            self.start_autoclicker(
                interval_var.get(),
                "left",
                delay_var.get(),
                points=recorded_points,
                loop_enabled=loop_var.get(),
                loop_interval_value=loop_interval_var.get(),
                loop_count_value=loop_count_var.get(),
                use_recorded_intervals=use_recorded_intervals_var.get(),
            )
            refresh_run_buttons()

        def stop_from_form():
            self.stop_autoclicker()
            refresh_run_buttons()

        def poll_hotkey():
            if self.autoclicker_window is None or not self.autoclicker_window.winfo_exists():
                return
            if recording_state["active"]:
                drain_recording_events()
            if self.autoclicker_supported():
                pressed = bool(ctypes.windll.user32.GetAsyncKeyState(VK_F8) & 0x8000)
                if pressed and not self.autoclicker_hotkey_down:
                    if self.autoclicker_running:
                        self.stop_autoclicker("已通过 F8 停止。")
                    else:
                        if recording_state["active"]:
                            toggle_recording()
                        self.start_autoclicker(
                            interval_var.get(),
                            "left",
                            delay_var.get(),
                            points=recorded_points,
                            loop_enabled=loop_var.get(),
                            loop_interval_value=loop_interval_var.get(),
                            loop_count_value=loop_count_var.get(),
                            use_recorded_intervals=use_recorded_intervals_var.get(),
                        )
                    refresh_run_buttons()
                self.autoclicker_hotkey_down = pressed
                record_pressed = bool(ctypes.windll.user32.GetAsyncKeyState(VK_F9) & 0x8000)
                if record_pressed and not self.autoclicker_record_hotkey_down and not self.autoclicker_running:
                    toggle_recording()
                self.autoclicker_record_hotkey_down = record_pressed
                if not recording_state["active"]:
                    for button in mouse_down_state:
                        mouse_down_state[button] = False
            window.after(25, poll_hotkey)

        start_button = tk.Button(
            buttons,
            text="开始",
            command=start_from_form,
            relief="flat",
            bd=0,
            bg=theme.menu_active_bg,
            fg=theme.menu_active_fg,
            padx=16,
            pady=8,
            font=("Microsoft YaHei UI", 10, "bold"),
            cursor="hand2",
        )
        start_button.pack(side="right")
        start_button_ref["widget"] = start_button
        stop_button = tk.Button(
            buttons,
            text="停止",
            command=stop_from_form,
            relief="flat",
            bd=0,
            bg=field_palette["disabled_bg"],
            fg=field_palette["disabled_fg"],
            padx=16,
            pady=8,
            font=("Microsoft YaHei UI", 10, "bold"),
            cursor="arrow",
            state="disabled",
        )
        stop_button.pack(side="right", padx=(0, 8))
        stop_button_ref["widget"] = stop_button
        tk.Button(
            buttons,
            text="关闭",
            command=lambda: close_window(),
            relief="flat",
            bd=0,
            bg=field_palette["button_bg"],
            fg=theme.menu_fg,
            padx=14,
            pady=8,
            font=("Microsoft YaHei UI", 10),
            cursor="hand2",
        ).pack(side="right", padx=(0, 8))

        def close_window():
            self.stop_autoclicker("连点器已关闭。")
            uninstall_recording_hooks()
            close_profile_dropdown()
            self.autoclicker_window = None
            self.autoclicker_status_var = None
            self.autoclicker_refresh_controls = None
            try:
                window.destroy()
            except tk.TclError:
                pass

        window.bind("<Escape>", lambda event: (stop_from_form(), "break")[1])
        window.protocol("WM_DELETE_WINDOW", close_window)
        refresh_interval_inputs()
        refresh_loop_inputs()
        refresh_profile_combo()
        refresh_points_label()
        refresh_run_buttons()
        use_arrow_cursor_outside_inputs(window)
        window.after_idle(lambda: (window.lift(), interval_entry.focus_force()))
        poll_hotkey()

    def split_choice_text(self, text):
        return [
            item.strip()
            for item in re.split(r"[\n,，;；、]+", text or "")
            if item.strip()
        ]

    def show_random_picker(self):
        theme = self.character.theme
        field_palette = themed_field_palette(theme)
        window = tk.Toplevel(self.root)
        window.title("随机选择器")
        window.attributes("-topmost", True)
        window.resizable(False, False)
        window.transient(self.root)
        window.configure(bg=theme.menu_bg)
        suppress_display_caret_outside_entries(window)
        card = tk.Frame(
            window,
            bg=theme.bubble_fill,
            highlightbackground=theme.bubble_outline,
            highlightthickness=1,
            bd=0,
            padx=16,
            pady=16,
        )
        card.pack(padx=12, pady=12)

        tk.Label(
            card,
            text="随机选择器",
            bg=theme.bubble_fill,
            fg=theme.bubble_text,
            font=("Microsoft YaHei UI", 13, "bold"),
            anchor="w",
        ).pack(fill="x")
        tk.Label(
            card,
            text="每行一个选项，也可以用逗号、分号或顿号分隔。",
            bg=theme.bubble_fill,
            fg=theme.menu_fg,
            font=("Microsoft YaHei UI", 9),
            anchor="w",
        ).pack(fill="x", pady=(5, 8))

        editor = tk.Text(
            card,
            width=38,
            height=8,
            wrap="word",
            relief="flat",
            bd=0,
            bg=theme.bubble_fill,
            fg=theme.menu_fg,
            font=("Microsoft YaHei UI", 10),
            padx=10,
            pady=10,
        )
        style_input_field(editor, bg=theme.bubble_fill, caret=field_palette["caret"])
        editor.pack(fill="x")
        editor.insert("1.0", self.settings.get("random_picker_options", ""))
        result_var = tk.StringVar(value="等你把选项交给我。")
        tk.Label(
            card,
            textvariable=result_var,
            bg=theme.bubble_fill,
            fg=theme.bubble_text,
            font=("Microsoft YaHei UI", 10, "bold"),
            anchor="w",
            justify="left",
            wraplength=360,
        ).pack(fill="x", pady=(10, 0))

        def choose():
            raw = editor.get("1.0", "end-1c")
            options = self.split_choice_text(raw)
            if len(options) < 2:
                result_var.set("至少给我两个选项，选择才有灵魂。")
                return
            picked = random.choice(options)
            self.settings["random_picker_options"] = raw
            save_settings(self.settings)
            result_var.set(f"我选：{picked}")
            self.say(f"我选：{picked}", 3200)

        buttons = tk.Frame(card, bg=theme.bubble_fill)
        buttons.pack(fill="x", pady=(12, 0))
        tk.Button(
            buttons,
            text="帮我选",
            command=choose,
            relief="flat",
            bd=0,
            bg=theme.menu_active_bg,
            fg=theme.menu_active_fg,
            padx=16,
            pady=8,
            font=("Microsoft YaHei UI", 10, "bold"),
            cursor="hand2",
        ).pack(side="right")
        tk.Button(
            buttons,
            text="关闭",
            command=window.destroy,
            relief="flat",
            bd=0,
            bg=field_palette["button_bg"],
            fg=theme.menu_fg,
            padx=14,
            pady=8,
            font=("Microsoft YaHei UI", 10),
            cursor="hand2",
        ).pack(side="right", padx=(0, 8))
        window.after_idle(lambda: (window.lift(), editor.focus_force()))

    def parse_day_date(self, value):
        try:
            return datetime.strptime(str(value).strip(), "%Y-%m-%d").date()
        except (TypeError, ValueError):
            return None

    def day_event_categories(self):
        return {
            "生活": {"icon": "assets/day_categories/life.png", "bg": "#e7f4ea", "fg": "#2d6a42"},
            "工作": {"icon": "assets/day_categories/work.png", "bg": "#e8eefb", "fg": "#2f5597"},
            "纪念日": {"icon": "assets/day_categories/anniversary.png", "bg": "#fdecef", "fg": "#a23b59"},
            "学习": {"icon": "assets/day_categories/study.png", "bg": "#fff4d6", "fg": "#8a5a00"},
            "生日": {"icon": "assets/day_categories/birthday.png", "bg": "#f4eafa", "fg": "#74439a"},
        }

    def load_day_category_icon(self, category, size=28):
        if not hasattr(self, "_day_category_icon_cache"):
            self._day_category_icon_cache = {}
        key = (category, size)
        if key in self._day_category_icon_cache:
            return self._day_category_icon_cache[key]
        style = self.day_event_categories().get(category) or self.day_event_categories()["生活"]
        path = PROJECT_ROOT / style["icon"]
        photo = None
        if Image is not None and ImageTk is not None and path.exists():
            try:
                image = Image.open(path)
                image.thumbnail((size, size))
                photo = ImageTk.PhotoImage(image)
            except Exception:
                photo = None
        if photo is None and path.exists():
            try:
                raw = tk.PhotoImage(file=str(path))
                scale = max(math.ceil(raw.width() / size), math.ceil(raw.height() / size), 1)
                photo = raw.subsample(scale, scale) if scale > 1 else raw
            except tk.TclError:
                photo = None
        self._day_category_icon_cache[key] = photo
        return photo

    def day_event_category(self, event):
        category = str(event.get("category", "")).strip()
        return category if category in self.day_event_categories() else "生活"

    def day_event_category_style(self, event):
        return self.day_event_categories()[self.day_event_category(event)]

    def normalize_day_events(self):
        normalized = []
        for item in self.settings.get("day_events", []):
            if not isinstance(item, dict):
                continue
            title = str(item.get("title", "")).strip()
            event_date = self.parse_day_date(item.get("date"))
            if not title or event_date is None:
                continue
            normalized.append(
                {
                    "id": str(item.get("id") or int(time.time() * 1000) + random.randint(1, 999)),
                    "title": title,
                    "date": event_date.isoformat(),
                    "category": self.day_event_category(item),
                    "repeat_rule": self.day_event_repeat_rule(item),
                    "repeat": self.day_event_repeat_rule(item) != "none",
                }
            )
        self.settings["day_events"] = normalized
        return normalized

    def day_event_repeat_rule(self, event):
        rule = str(event.get("repeat_rule", "")).strip().lower()
        if rule in {"none", "daily", "weekly", "monthly", "yearly"}:
            return rule
        kind = str(event.get("kind", "")).strip().lower()
        if kind == "anniversary":
            return "yearly"
        return "yearly" if event.get("repeat", False) else "none"

    def add_months_to_date(self, origin, months):
        month_index = origin.month - 1 + months
        year = origin.year + month_index // 12
        month = month_index % 12 + 1
        day = min(origin.day, calendar.monthrange(year, month)[1])
        return datetime(year, month, day).date()

    def day_event_occurrence(self, event, today=None):
        today = today or datetime.now().date()
        origin = self.parse_day_date(event.get("date"))
        if origin is None:
            return None
        rule = self.day_event_repeat_rule(event)
        if rule == "none":
            target = origin
            days = (target - today).days
            return target, days, ""
        if rule == "daily":
            days = max(0, (origin - today).days)
            target = today if origin <= today else origin
            return target, (target - today).days, ""
        if rule == "weekly":
            if origin > today:
                target = origin
            else:
                elapsed = (today - origin).days
                step = elapsed % 7
                target = today if step == 0 else today + timedelta(days=7 - step)
            weeks = max(1, ((target - origin).days // 7) + 1)
            return target, (target - today).days, f"第 {weeks} 次"
        if rule == "monthly":
            if origin > today:
                target = origin
                months = 0
            else:
                months = (today.year - origin.year) * 12 + today.month - origin.month
                target = self.add_months_to_date(origin, months)
                if target < today:
                    months += 1
                    target = self.add_months_to_date(origin, months)
            return target, (target - today).days, f"第 {months + 1} 次"
        try:
            target = origin.replace(year=today.year)
        except ValueError:
            target = datetime(today.year, 3, 1).date()
        if target < today:
            try:
                target = origin.replace(year=today.year + 1)
            except ValueError:
                target = datetime(today.year + 1, 3, 1).date()
        years = max(1, target.year - origin.year)
        return target, (target - today).days, f"第 {years} 年"

    def describe_day_event(self, event):
        occurrence = self.day_event_occurrence(event)
        if occurrence is None:
            return "日期无效"
        target, days, years_text = occurrence
        rule_labels = {
            "none": "不重复",
            "daily": "每天",
            "weekly": "每周",
            "monthly": "每月",
            "yearly": "每年",
        }
        mode_text = rule_labels.get(self.day_event_repeat_rule(event), "不重复")
        if days == 0:
            day_text = "今天"
        elif days > 0:
            day_text = f"还有 {days} 天"
        else:
            day_text = f"已过去 {abs(days)} 天"
        lines = [
            f"状态：{day_text}",
            f"日期：{target.strftime('%Y-%m-%d')}",
            f"重复：{mode_text}",
        ]
        if years_text:
            lines.append(f"计数：{years_text}")
        return "\n".join(lines)

    def day_event_list_text(self, event):
        return (
            f"类别：{self.day_event_category(event)}\n"
            f"内容：{event.get('title', '')}\n"
            f"{self.describe_day_event(event)}"
        )

    def sorted_day_events(self):
        today = datetime.now().date()

        def event_key(event):
            occurrence = self.day_event_occurrence(event, today=today)
            if occurrence is None:
                return (999999, event.get("title", ""))
            _, days, _ = occurrence
            return (days if days >= 0 else 100000 + abs(days), event.get("title", ""))

        return sorted(self.normalize_day_events(), key=event_key)

    def open_day_event_editor(self, initial_event=None, parent=None):
        initial_event = initial_event or {}
        theme = self.character.theme
        owner = parent or self.root
        window = tk.Toplevel(owner)
        editing = bool(initial_event)
        window.title("修改倒数日" if editing else "新增倒数日")
        window.attributes("-topmost", True)
        window.resizable(False, False)
        window.transient(owner)
        window.grab_set()
        window.lift()
        window.configure(bg=theme.menu_bg)
        suppress_display_caret_outside_entries(window)

        card = tk.Frame(
            window,
            bg=theme.bubble_fill,
            highlightbackground=theme.bubble_outline,
            highlightthickness=1,
            bd=0,
            padx=16,
            pady=16,
        )
        card.pack(padx=14, pady=14)

        now = datetime.now().date()
        event_date = self.parse_day_date(initial_event.get("date")) or now
        title_var = tk.StringVar(value=initial_event.get("title", ""))
        date_var = tk.StringVar(value=event_date.isoformat())
        category_var = tk.StringVar(value=self.day_event_category(initial_event))
        repeat_rule_var = tk.StringVar(value=self.day_event_repeat_rule(initial_event))
        helper_var = tk.StringVar(value="写下日子名称、日期和重复规则，右侧会实时显示效果。")
        preview_title_var = tk.StringVar()
        preview_meta_var = tk.StringVar()
        result = {"event": None}

        tk.Label(
            card,
            text="修改倒数日" if editing else "添加一个倒数日",
            bg=theme.bubble_fill,
            fg=theme.bubble_text,
            font=("Microsoft YaHei UI", 13, "bold"),
            anchor="w",
        ).pack(fill="x")
        tk.Label(
            card,
            text="用一个安静一点的面板把日子记清楚：名称、日期、类别和重复规则。",
            bg=theme.bubble_fill,
            fg=theme.menu_fg,
            font=("Microsoft YaHei UI", 9),
            anchor="w",
            justify="left",
        ).pack(fill="x", pady=(4, 12))

        body = tk.Frame(card, bg=theme.bubble_fill)
        body.pack(fill="both")
        form = tk.Frame(body, bg=theme.bubble_fill)
        form.pack(side="left", fill="both")
        field_palette = themed_field_palette(theme)
        preview_bg = field_palette["preview_bg"]
        day_input_bg = field_palette["panel_bg"]
        edge_color = field_palette["edge"]
        preview = tk.Frame(
            body,
            bg=preview_bg,
            highlightbackground=edge_color,
            highlightthickness=1,
            bd=0,
            padx=14,
            pady=12,
            width=300,
            height=260,
        )
        preview.pack(side="left", fill="both", padx=(14, 0))
        preview.pack_propagate(False)

        def section_label(parent_widget, text):
            label = tk.Label(
                parent_widget,
                text=text,
                bg=theme.bubble_fill,
                fg=theme.bubble_text,
                font=("Microsoft YaHei UI", 10, "bold"),
                anchor="w",
            )
            label.pack(fill="x", pady=(0, 6))
            return label

        section_label(form, "日子名称")
        title_frame = tk.Frame(
            form,
            bg=day_input_bg,
            highlightbackground=edge_color,
            highlightthickness=1,
            bd=0,
            padx=10,
            pady=6,
        )
        title_frame.pack(fill="x")
        title_entry = tk.Entry(
            title_frame,
            textvariable=title_var,
            width=32,
            relief="flat",
            bd=0,
            bg=day_input_bg,
            fg=theme.menu_fg,
            insertbackground=INPUT_CARET_COLOR,
            font=("Microsoft YaHei UI", 11),
        )
        style_input_field(title_entry, bg=day_input_bg, caret=field_palette["caret"])
        title_entry.pack(fill="x")

        section_label(form, "日期")
        date_frame = tk.Frame(
            form,
            bg=day_input_bg,
            highlightbackground=edge_color,
            highlightthickness=1,
            bd=0,
            padx=10,
            pady=6,
        )
        date_frame.pack(fill="x")
        date_entry = tk.Entry(
            date_frame,
            textvariable=date_var,
            width=18,
            relief="flat",
            bd=0,
            bg=day_input_bg,
            fg=theme.menu_fg,
            insertbackground=INPUT_CARET_COLOR,
            font=("Microsoft YaHei UI", 11, "bold"),
        )
        style_input_field(date_entry, bg=day_input_bg, caret=field_palette["caret"])
        date_entry.pack(fill="x")

        quick_row = tk.Frame(form, bg=theme.bubble_fill)
        quick_row.pack(fill="x", pady=(8, 0))

        def set_date(value):
            date_var.set(value.isoformat())
            refresh_preview()

        def quick_button(label, date_factory):
            tk.Button(
                quick_row,
                text=label,
                command=lambda: set_date(date_factory()),
                relief="flat",
                bd=0,
                bg=field_palette["button_bg"],
                fg=theme.menu_fg,
                padx=10,
                pady=5,
                font=("Microsoft YaHei UI", 9),
                cursor="hand2",
            ).pack(side="left", padx=(0, 6), pady=(0, 6))

        quick_button("今天", lambda: now)
        quick_button("明天", lambda: now + timedelta(days=1))
        quick_button("下周", lambda: now + timedelta(days=7))
        quick_button("一个月后", lambda: now + timedelta(days=30))

        section_label(form, "类别")
        category_row = tk.Frame(form, bg=theme.bubble_fill)
        category_row.pack(fill="x")
        category_buttons = {}

        def style_category_buttons():
            for value, button in category_buttons.items():
                style = self.day_event_categories()[value]
                active = category_var.get() == value
                button.configure(
                    bg=style["bg"],
                    fg=style["fg"],
                    activebackground=style["bg"],
                    activeforeground=style["fg"],
                    relief="solid" if active else "flat",
                    highlightbackground=style["fg"] if active else style["bg"],
                    highlightcolor=style["fg"],
                    highlightthickness=1 if active else 0,
                )

        def set_category(value):
            category_var.set(value)
            style_category_buttons()
            refresh_preview()

        for category, style in self.day_event_categories().items():
            button = tk.Button(
                category_row,
                text=category,
                command=lambda selected=category: set_category(selected),
                relief="flat",
                bd=0,
                padx=10,
                pady=6,
                font=("Microsoft YaHei UI", 9, "bold"),
                cursor="hand2",
            )
            button.pack(side="left", padx=(0, 6), pady=(0, 6))
            category_buttons[category] = button

        section_label(form, "重复规则")
        repeat_rule_row = tk.Frame(form, bg=theme.bubble_fill)
        repeat_rule_row.pack(fill="x")
        repeat_rule_buttons = {}

        def style_repeat_rule_buttons():
            for value, button in repeat_rule_buttons.items():
                active = repeat_rule_var.get() == value
                button.configure(
                    bg=theme.menu_active_bg if active else field_palette["button_bg"],
                    fg=theme.menu_active_fg if active else theme.menu_fg,
                )

        def set_repeat_rule(value):
            repeat_rule_var.set(value)
            style_repeat_rule_buttons()
            refresh_preview()

        for label, value in (("不重复", "none"), ("每天", "daily"), ("每周", "weekly"), ("每月", "monthly"), ("每年", "yearly")):
            button = tk.Button(
                repeat_rule_row,
                text=label,
                command=lambda selected=value: set_repeat_rule(selected),
                relief="flat",
                bd=0,
                padx=12,
                pady=7,
                font=("Microsoft YaHei UI", 10),
                cursor="hand2",
            )
            button.pack(side="left", padx=(0, 8))
            repeat_rule_buttons[value] = button

        helper = tk.Label(
            form,
            textvariable=helper_var,
            bg=theme.bubble_fill,
            fg=theme.menu_fg,
            font=("Microsoft YaHei UI", 9),
            anchor="w",
            justify="left",
            wraplength=320,
        )
        helper.pack(fill="x", pady=(10, 0))

        tk.Label(
            preview,
            text="预览",
            bg=preview_bg,
            fg=theme.bubble_text,
            font=("Microsoft YaHei UI", 10, "bold"),
            anchor="w",
        ).pack(fill="x")
        tk.Label(
            preview,
            textvariable=preview_title_var,
            bg=preview_bg,
            fg=theme.bubble_text,
            font=("Microsoft YaHei UI", 15, "bold"),
            anchor="w",
            justify="left",
            wraplength=260,
        ).pack(fill="x", pady=(14, 8))
        tk.Label(
            preview,
            textvariable=preview_meta_var,
            bg=preview_bg,
            fg=theme.menu_fg,
            font=("Microsoft YaHei UI", 10),
            anchor="w",
            justify="left",
            wraplength=260,
        ).pack(fill="x")
        make_display_tree_passive(preview)

        def current_preview_event():
            parsed = self.parse_day_date(date_var.get())
            title = title_var.get().strip() or "这个日子"
            if parsed is None:
                return None
            return {
                "id": initial_event.get("id") or "preview",
                "title": title,
                "date": parsed.isoformat(),
                "category": category_var.get(),
                "repeat_rule": repeat_rule_var.get(),
                "repeat": repeat_rule_var.get() != "none",
            }

        def refresh_preview(*_):
            event = current_preview_event()
            if event is None:
                preview_title_var.set(title_var.get().strip() or "这个日子")
                preview_meta_var.set("日期格式需要是 YYYY-MM-DD")
                helper_var.set("日期格式要写成 YYYY-MM-DD，比如 2026-05-20。")
                return
            style = self.day_event_category_style(event)
            preview_title_var.set(event["title"])
            preview_meta_var.set(f"类别：{self.day_event_category(event)}\n{self.describe_day_event(event)}")
            helper_texts = {
                "none": "不重复适合考试、旅行、截止日这类一次性的目标。",
                "daily": "每天重复适合每日打卡、服药、习惯提醒。",
                "weekly": "每周重复适合周会、课程、固定安排。",
                "monthly": "每月重复适合账单日、月度复盘、定期事项。",
                "yearly": "每年重复适合生日、纪念日、节日。",
            }
            helper_var.set(helper_texts.get(repeat_rule_var.get(), helper_texts["none"]))

        def event_direction(event):
            delta = getattr(event, "delta", 0)
            if delta:
                return 1 if delta > 0 else -1
            return 1 if getattr(event, "num", 0) == 4 else -1

        def adjust_date_value(event):
            current = self.parse_day_date(date_var.get()) or now
            current += timedelta(days=event_direction(event))
            date_var.set(current.isoformat())
            refresh_preview()
            return "break"

        def bind_wheel(widget, handler):
            widget.bind("<MouseWheel>", handler)
            widget.bind("<Button-4>", handler)
            widget.bind("<Button-5>", handler)

        bind_wheel(date_entry, adjust_date_value)
        title_var.trace_add("write", refresh_preview)
        date_var.trace_add("write", refresh_preview)

        buttons = tk.Frame(card, bg=theme.bubble_fill)
        buttons.pack(fill="x", pady=(14, 0))

        def submit():
            title = title_var.get().strip()
            event_date = self.parse_day_date(date_var.get())
            if not title:
                helper_var.set("先给这个日子起个名字。")
                title_entry.focus_set()
                return
            if event_date is None:
                helper_var.set("日期格式要写成 YYYY-MM-DD。")
                date_entry.focus_set()
                return
            result["event"] = {
                "id": initial_event.get("id") or str(int(time.time() * 1000)),
                "title": title,
                "date": event_date.isoformat(),
                "category": category_var.get(),
                "repeat_rule": repeat_rule_var.get(),
                "repeat": repeat_rule_var.get() != "none",
            }
            window.destroy()

        def cancel():
            window.destroy()

        tk.Button(
            buttons,
            text="保存日子",
            command=submit,
            relief="flat",
            bd=0,
            bg=theme.menu_active_bg,
            fg=theme.menu_active_fg,
            padx=18,
            pady=8,
            font=("Microsoft YaHei UI", 10, "bold"),
            cursor="hand2",
        ).pack(side="right")
        tk.Button(
            buttons,
            text="取消",
            command=cancel,
            relief="flat",
            bd=0,
            bg=field_palette["button_bg"],
            fg=theme.menu_fg,
            padx=16,
            pady=8,
            font=("Microsoft YaHei UI", 10),
            cursor="hand2",
        ).pack(side="right", padx=(0, 8))

        window.protocol("WM_DELETE_WINDOW", cancel)
        style_category_buttons()
        style_repeat_rule_buttons()
        refresh_preview()
        use_arrow_cursor_outside_inputs(window)
        window.after_idle(lambda: (window.lift(), title_entry.focus_force()))
        self.root.wait_window(window)
        return result["event"]

    def add_day_event(self, parent=None):
        event = self.open_day_event_editor(parent=parent)
        if not event:
            return
        events = self.normalize_day_events()
        events.append(event)
        self.settings["day_events"] = events
        save_settings(self.settings)
        self.say(f"记下这个日子了：{event['title']}", 2200)

    def say_next_day_event(self):
        events = self.sorted_day_events()
        if not events:
            self.say("还没有日子，先新增一个吧。", 2200)
            return
        event = events[0]
        self.say(f"{event['title']}\n{self.describe_day_event(event)}", 4600)

    def show_day_events(self):
        theme = self.character.theme
        field_palette = themed_field_palette(theme)
        PREVIEW_FIELD_BG = field_palette["preview_bg"]
        window = tk.Toplevel(self.root)
        window.title("倒数日")
        window.attributes("-topmost", True)
        window.resizable(False, False)
        window.transient(self.root)
        window.configure(bg=theme.menu_bg)
        make_display_widget_passive(window)
        suppress_display_caret(window)

        card = tk.Frame(
            window,
            bg=theme.bubble_fill,
            highlightbackground=theme.bubble_outline,
            highlightthickness=1,
            bd=0,
            padx=16,
            pady=16,
        )
        card.pack(padx=12, pady=12)

        tk.Label(
            card,
            text="倒数日",
            bg=theme.bubble_fill,
            fg=theme.bubble_text,
            font=("Microsoft YaHei UI", 13, "bold"),
            anchor="w",
        ).pack(fill="x")

        body = tk.Frame(card, bg=theme.bubble_fill)
        body.pack(fill="both", pady=(10, 0))
        list_wrap = tk.Frame(body, bg=PREVIEW_FIELD_BG, height=380, width=500)
        list_wrap.pack(fill="both")
        list_wrap.pack_propagate(False)
        list_canvas = tk.Canvas(list_wrap, bg=PREVIEW_FIELD_BG, highlightthickness=0, bd=0)
        list_rows = tk.Frame(list_canvas, bg=PREVIEW_FIELD_BG)
        scroll = tk.Scrollbar(list_wrap, orient="vertical", command=list_canvas.yview)
        rows_window = list_canvas.create_window((0, 0), window=list_rows, anchor="nw")
        list_canvas.configure(yscrollcommand=scroll.set)
        list_canvas.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        detail_var = tk.StringVar(value="")
        detail_label = tk.Label(
            card,
            textvariable=detail_var,
            bg=theme.bubble_fill,
            fg=theme.bubble_text,
            font=("Microsoft YaHei UI", 10),
            anchor="w",
            justify="left",
            wraplength=420,
        )
        detail_label.pack(fill="x", pady=(10, 0))

        event_view = []
        event_row_widgets = []
        selected_index_state = {"value": 0}

        def selected_event():
            index = selected_index_state["value"]
            if not event_view or index < 0 or index >= len(event_view):
                return None
            return event_view[index]

        def render_detail(event=None):
            event = event or selected_event()
            if event is None:
                detail_var.set("还没有记录任何日子。")
                detail_label.configure(fg=theme.bubble_text)
                return
            style = self.day_event_category_style(event)
            detail_label.configure(fg=style["fg"])
            detail_var.set(self.day_event_list_text(event))

        def sync_list_scrollregion(event=None):
            list_canvas.configure(scrollregion=list_canvas.bbox("all"))

        def sync_rows_width(event):
            list_canvas.itemconfigure(rows_window, width=event.width)

        def on_day_list_wheel(event):
            bbox = list_canvas.bbox("all")
            if not bbox or bbox[3] <= list_canvas.winfo_height():
                return "break"
            if getattr(event, "num", None) == 4:
                units = -3
            elif getattr(event, "num", None) == 5:
                units = 3
            else:
                units = -3 if getattr(event, "delta", 0) > 0 else 3
            list_canvas.yview_scroll(units, "units")
            return "break"

        def bind_day_list_wheel(widget):
            widget.bind("<MouseWheel>", on_day_list_wheel)
            widget.bind("<Button-4>", on_day_list_wheel)
            widget.bind("<Button-5>", on_day_list_wheel)

        def select_day_event(index):
            if index < 0 or index >= len(event_view):
                return
            selected_index_state["value"] = index
            refresh_row_styles()
            render_detail(event_view[index])

        def refresh_row_styles():
            for index, row in enumerate(event_row_widgets):
                event = event_view[index]
                style = self.day_event_category_style(event)
                row_bg = theme.menu_active_bg if index == selected_index_state["value"] else style["bg"]
                row.configure(bg=row_bg)
                for child in row.winfo_children():
                    try:
                        child.configure(bg=row_bg)
                    except tk.TclError:
                        pass

        list_rows.bind("<Configure>", sync_list_scrollregion)
        list_canvas.bind("<Configure>", sync_rows_width)
        bind_day_list_wheel(list_wrap)
        bind_day_list_wheel(list_canvas)
        bind_day_list_wheel(list_rows)
        bind_day_list_wheel(scroll)

        def refresh():
            selected_id = (selected_event() or {}).get("id")
            event_view.clear()
            event_view.extend(self.sorted_day_events())
            event_row_widgets.clear()
            for child in list_rows.winfo_children():
                child.destroy()
            for index, event in enumerate(event_view):
                style = self.day_event_category_style(event)
                row = tk.Frame(list_rows, bg=style["bg"], padx=10, pady=10)
                row.pack(fill="x", padx=6, pady=(6, 0))
                icon = self.load_day_category_icon(self.day_event_category(event), size=34)
                if icon is not None:
                    icon_label = tk.Label(row, image=icon, bg=style["bg"])
                    icon_label.image = icon
                    icon_label.pack(side="left", padx=(0, 10), anchor="n")
                text_label = tk.Label(
                    row,
                    text=self.day_event_list_text(event),
                    bg=style["bg"],
                    fg=style["fg"],
                    font=("Microsoft YaHei UI", 10),
                    anchor="w",
                    justify="left",
                    wraplength=390,
                )
                text_label.pack(side="left", fill="x", expand=True, anchor="w")
                for widget in (row, text_label):
                    widget.bind("<Button-1>", lambda _event, value=index: select_day_event(value))
                    bind_day_list_wheel(widget)
                if icon is not None:
                    icon_label.bind("<Button-1>", lambda _event, value=index: select_day_event(value))
                    bind_day_list_wheel(icon_label)
                event_row_widgets.append(row)
            make_display_tree_passive(card)
            if event_view:
                selected_index = 0
                for index, event in enumerate(event_view):
                    if selected_id is not None and event.get("id") == selected_id:
                        selected_index = index
                        break
                selected_index_state["value"] = selected_index
                refresh_row_styles()
                render_detail(event_view[selected_index])
            else:
                render_detail(None)

        def edit_selected():
            event = selected_event()
            if event is None:
                return
            updated = self.open_day_event_editor(event.copy(), parent=window)
            if not updated:
                return
            for item in self.settings.get("day_events", []):
                if item.get("id") == event.get("id"):
                    item.update(updated)
                    break
            save_settings(self.settings)
            refresh()
            self.say("倒数日改好了", 1600)

        def delete_selected():
            event = selected_event()
            if event is None:
                return
            if not messagebox.askyesno("删除日子", f"删除“{event['title']}”吗？", parent=window):
                return
            self.settings["day_events"] = [
                item
                for item in self.settings.get("day_events", [])
                if item.get("id") != event.get("id")
            ]
            save_settings(self.settings)
            refresh()

        buttons = tk.Frame(card, bg=theme.bubble_fill)
        buttons.pack(fill="x", pady=(12, 0))
        tk.Button(
            buttons,
            text="新增",
            command=lambda: (self.add_day_event(parent=window), refresh()),
            relief="flat",
            bd=0,
            bg=field_palette["button_bg"],
            fg=theme.menu_fg,
            padx=14,
            pady=8,
            font=("Microsoft YaHei UI", 9),
            cursor="hand2",
        ).pack(side="left")
        tk.Button(
            buttons,
            text="修改",
            command=edit_selected,
            relief="flat",
            bd=0,
            bg=theme.menu_active_bg,
            fg=theme.menu_active_fg,
            padx=14,
            pady=8,
            font=("Microsoft YaHei UI", 9, "bold"),
            cursor="hand2",
        ).pack(side="left", padx=(8, 0))
        tk.Button(
            buttons,
            text="删除",
            command=delete_selected,
            relief="flat",
            bd=0,
            bg=field_palette["button_hover_bg"],
            fg=theme.menu_fg,
            padx=14,
            pady=8,
            font=("Microsoft YaHei UI", 9, "bold"),
            cursor="hand2",
        ).pack(side="left", padx=(8, 0))
        tk.Button(
            buttons,
            text="关闭",
            command=window.destroy,
            relief="flat",
            bd=0,
            bg=field_palette["button_bg"],
            fg=theme.menu_fg,
            padx=14,
            pady=8,
            font=("Microsoft YaHei UI", 9),
            cursor="hand2",
        ).pack(side="right")
        refresh()
        use_arrow_cursor_outside_inputs(window)
        focus_without_visible_caret(window, theme.menu_bg)

    def maybe_day_event_reminders(self):
        now = time.time()
        if now < self.next_day_event_check:
            return
        self.next_day_event_check = now + 300
        today_key = datetime.now().date().isoformat()
        if self.day_event_reminded_date == today_key:
            return
        todays = [
            event
            for event in self.sorted_day_events()
            if (self.day_event_occurrence(event) or (None, 1, ""))[1] == 0
        ]
        if not todays:
            return
        self.day_event_reminded_date = today_key
        names = "、".join(event["title"] for event in todays[:3])
        extra = "" if len(todays) <= 3 else f"等 {len(todays)} 个日子"
        self.say(f"今天是 {names}{extra}。记得给它一点仪式感。", 5200)

    def fetch_holiday_entries(self, year=None):
        year = year or datetime.now().year
        entries = []
        error = None
        try:
            url = f"https://date.nager.at/api/v3/PublicHolidays/{year}/{self.holiday_country_code}"
            data = get_json(url, timeout=8)
            if isinstance(data, list):
                entries.extend(item for item in data if isinstance(item, dict))
        except Exception as exc:
            error = str(exc)
        for month_day, item in MANUAL_HOLIDAYS.items():
            entries.append(
                {
                    "date": f"{year}-{month_day}",
                    "localName": item["localName"],
                    "name": item["name"],
                    "_manual": True,
                }
            )
        unique = {}
        for item in entries:
            key = (item.get("date"), item.get("localName") or item.get("name"))
            unique[key] = item
        return list(unique.values()), error

    def holiday_display_name(self, holiday):
        local_name = str(holiday.get("localName") or "").strip()
        name = str(holiday.get("name") or "").strip()
        names = []
        for candidate in (local_name, name):
            if not candidate:
                continue
            lower = candidate.lower()
            zh_name = HOLIDAY_NAME_ZH.get(lower)
            if zh_name is None:
                for keyword, translated in HOLIDAY_NAME_ZH.items():
                    if keyword in lower:
                        zh_name = translated
                        break
            if zh_name is None and self.contains_chinese(candidate):
                zh_name = candidate
            if zh_name and zh_name not in names:
                names.append(zh_name)
        return "、".join(names) if names else "节日"

    def holiday_greeting(self, holiday_name):
        lower = holiday_name.lower()
        if "春节" in holiday_name or "chinese new year" in lower:
            return "春节快乐，愿这一年有热乎乎的饭、亮堂堂的路，还有很多顺利的小事。"
        if "圣诞" in holiday_name or "christmas" in lower:
            return "圣诞快乐，愿今天有一点亮晶晶的小好运。"
        if "元旦" in holiday_name or "new year" in lower:
            return "新年快乐，新的日历页翻开啦。"
        if "国庆" in holiday_name or "national" in lower:
            return "节日快乐，今天适合把心情放宽一点。"
        if "端午" in holiday_name:
            return "端午安康，愿今天有粽香，也有稳稳当当的好心情。"
        if "中秋" in holiday_name:
            return "中秋快乐，愿你今天被圆满和温柔照顾到。"
        if "清明" in holiday_name:
            return "清明安康，今天适合慢一点，也适合好好想念。"
        if "劳动" in holiday_name:
            return "劳动节快乐，辛苦的你今天也值得被好好犒劳。"
        return f"{holiday_name}快乐，今天也要被好好对待。"

    def build_holiday_status(self):
        today = datetime.now().date()
        entries, error = self.fetch_holiday_entries(today.year)
        dated_entries = []
        for item in entries:
            item_date = self.parse_day_date(item.get("date"))
            if item_date is not None:
                dated_entries.append((item_date, item))
        today_items = [item for item_date, item in dated_entries if item_date == today]
        if today_items:
            names = "、".join(self.holiday_display_name(item) for item in today_items)
            return f"今天是 {names}。\n{self.holiday_greeting(names)}", names, True
        upcoming = sorted((item_date, item) for item_date, item in dated_entries if item_date > today)
        if upcoming:
            item_date, item = upcoming[0]
            days = (item_date - today).days
            name = self.holiday_display_name(item)
            note = f"\nNager.Date 暂时不可用，先显示本地固定节日。" if error else ""
            return f"今天不是公共假日。\n下一个：{name}，还有 {days} 天。{note}", name, False
        if error:
            return f"Nager.Date 暂时查不到节日：{error}", "", False
        return "今天暂时没有查到节日。", "", False

    def holiday_outfit_candidates(self, holiday_name):
        lower = holiday_name.lower()
        if "春节" in holiday_name or "new year" in lower:
            return ["crown", "bowtie", "scarf"]
        if "圣诞" in holiday_name or "christmas" in lower:
            return ["scarf", "crown", "bowtie"]
        if "劳动" in holiday_name or "labour" in lower or "labor" in lower:
            return ["straw_hat", "glasses", "bowtie"]
        if "国庆" in holiday_name or "national" in lower:
            return ["crown", "bowtie", "glasses"]
        return ["bowtie", "scarf", "crown"]

    def apply_holiday_outfit(self, holiday_name):
        saved_outfit = self.character_outfits.get(self.character_id, "none")
        for outfit_id in self.holiday_outfit_candidates(holiday_name):
            outfit_id = self.normalize_outfit_id(outfit_id, self.character_id)
            if outfit_id == "none":
                continue
            self.apply_outfit(outfit_id, persist=False, announce=False, allow_locked=True)
            self.character_outfits[self.character_id] = saved_outfit
            self.settings["character_outfits"] = self.character_outfits
            return OutfitFactory.create(outfit_id, self.character_id).display_label(self.character_id)
        return None

    def check_holiday_easter_egg_async(self, auto=False):
        today_key = datetime.now().date().isoformat()
        if self.holiday_fetching:
            return
        if auto and self.holiday_checked_date == today_key:
            return
        self.holiday_fetching = True
        if not auto:
            self.say("我去查今天是不是节日。", 1800)

        def worker():
            try:
                message, holiday_name, is_today = self.build_holiday_status()
            except Exception as exc:
                message, holiday_name, is_today = f"节日查询暂时失败：{exc}", "", False

            def finish():
                self.holiday_fetching = False
                if auto:
                    self.holiday_checked_date = today_key
                if is_today:
                    outfit_label = self.apply_holiday_outfit(holiday_name)
                    if outfit_label:
                        message_with_outfit = f"{message}\n我也临时换上{outfit_label}啦。"
                    else:
                        message_with_outfit = message
                    self.say(message_with_outfit, 7200)
                elif not auto:
                    self.say(message, 5600)

            self.root.after(0, finish)

        threading.Thread(target=worker, daemon=True).start()

    def show_today_holiday(self):
        self.check_holiday_easter_egg_async(auto=False)

    def maybe_holiday_daily_check(self):
        today_key = datetime.now().date().isoformat()
        if self.holiday_checked_date != today_key:
            self.check_holiday_easter_egg_async(auto=True)

    def schedule_weather_refresh(self):
        self.weather_service.refresh_async()
        self.root.after(WEATHER_REFRESH_MS, self.schedule_weather_refresh)

    def rename_pet(self):
        name = simpledialog.askstring("设置名字", "桌宠叫什么？", initialvalue=self.pet_name)
        if not name:
            return
        self.pet_name = name.strip() or self.character.default_name
        self.character_names[self.character_id] = self.pet_name
        self.settings["pet_name"] = self.pet_name
        self.settings["character_names"] = self.character_names
        save_settings(self.settings)
        self.root.title(self.pet_name)
        self.refresh_menu_title()
        self.say(self.character.rename_text(self.pet_name), 1800)

    def add_memo(self):
        memo = self.open_memo_editor()
        if not memo:
            return
        self.settings.setdefault("memos", []).append(memo)
        save_settings(self.settings)
        self.say(f"记住了：{self.markdown_plain_text(memo['text']) or '一条备忘录'}", 2200)

    def markdown_plain_text(self, text):
        plain = text or ""
        plain = re.sub(r"```.*?```", lambda match: match.group(0).strip("`"), plain, flags=re.S)
        plain = re.sub(r"`([^`]+)`", r"\1", plain)
        plain = re.sub(r"!\[([^\]]*)\]\([^)]+\)", r"\1", plain)
        plain = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", plain)
        plain = re.sub(r"(^|\n)\s{0,3}(#{1,6}|\>|\- |\* )", r"\1", plain)
        plain = re.sub(r"(\*\*|__)(.*?)\1", r"\2", plain)
        plain = re.sub(r"(\*|_)(.*?)\1", r"\2", plain)
        plain = re.sub(r"\n{3,}", "\n\n", plain)
        return plain.strip()

    def configure_markdown_tags(self, widget, theme=None):
        theme = theme or self.character.theme
        widget.tag_configure("md_h1", font=("Microsoft YaHei UI", 15, "bold"), spacing1=6, spacing3=8)
        widget.tag_configure("md_h2", font=("Microsoft YaHei UI", 13, "bold"), spacing1=5, spacing3=6)
        widget.tag_configure("md_h3", font=("Microsoft YaHei UI", 12, "bold"), spacing1=4, spacing3=5)
        widget.tag_configure("md_bold", font=("Microsoft YaHei UI", 10, "bold"))
        widget.tag_configure("md_italic", font=("Microsoft YaHei UI", 10, "italic"))
        widget.tag_configure("md_code", font=("Consolas", 10), background="#f2eee7")
        widget.tag_configure("md_quote", lmargin1=14, lmargin2=14, foreground=theme.bubble_outline)
        widget.tag_configure("md_bullet", lmargin1=14, lmargin2=28)
        widget.tag_configure("md_link", foreground="#2f6db3", underline=True)
        widget.tag_configure("md_codeblock", font=("Consolas", 10), background="#f6f1e8", lmargin1=10, lmargin2=10)

    def insert_markdown_inline(self, widget, text):
        token_re = re.compile(r"(!\[[^\]]*\]\([^)]+\)|`[^`]+`|\*\*.+?\*\*|\*[^*\n]+\*|\[[^\]]+\]\([^)]+\))")
        last = 0
        for match in token_re.finditer(text):
            if match.start() > last:
                widget.insert(tk.END, text[last:match.start()])
            token = match.group(0)
            if token.startswith("!["):
                image_match = re.match(r"!\[([^\]]*)\]\(([^)]+)\)", token)
                if image_match:
                    image_path = image_match.group(2).strip()
                    self.insert_markdown_image(widget, image_path, image_match.group(1), max_width=300, max_height=180)
                else:
                    widget.insert(tk.END, token)
            elif token.startswith("**") and token.endswith("**"):
                widget.insert(tk.END, token[2:-2], ("md_bold",))
            elif token.startswith("*") and token.endswith("*"):
                widget.insert(tk.END, token[1:-1], ("md_italic",))
            elif token.startswith("`") and token.endswith("`"):
                widget.insert(tk.END, token[1:-1], ("md_code",))
            elif token.startswith("["):
                link_match = re.match(r"\[([^\]]+)\]\(([^)]+)\)", token)
                if link_match:
                    widget.insert(tk.END, link_match.group(1), ("md_link",))
                else:
                    widget.insert(tk.END, token)
            else:
                widget.insert(tk.END, token)
            last = match.end()
        if last < len(text):
            widget.insert(tk.END, text[last:])

    def insert_markdown_image(self, widget, image_path, alt_text="图片", max_width=300, max_height=180):
        photo, reason = self.load_memo_photo(image_path, max_width=max_width, max_height=max_height)
        if photo is None:
            detail = f"，{reason}" if reason else ""
            label = alt_text.strip() or Path(image_path).name or "图片"
            widget.insert(tk.END, f"[图片无法预览：{label}{detail}]")
            return
        widget._markdown_image_refs.append(photo)
        widget.image_create(tk.END, image=photo)

    def render_markdown(self, widget, markdown_text):
        content = markdown_text or ""
        widget.configure(state="normal")
        widget.delete("1.0", tk.END)
        widget._markdown_image_refs = []
        self.configure_markdown_tags(widget)
        lines = content.splitlines()
        if not lines:
            lines = [""]
        in_code_block = False
        for line in lines:
            stripped = line.rstrip("\n")
            if stripped.startswith("```"):
                in_code_block = not in_code_block
                continue
            if in_code_block:
                widget.insert(tk.END, stripped + "\n", ("md_codeblock",))
                continue
            image_line = re.fullmatch(r"\s*!\[([^\]]*)\]\(([^)]+)\)\s*", stripped)
            if image_line:
                self.insert_markdown_image(widget, image_line.group(2).strip(), image_line.group(1), max_width=300, max_height=180)
                widget.insert(tk.END, "\n")
                continue
            if not stripped.strip():
                widget.insert(tk.END, "\n")
                continue
            if stripped.startswith("# "):
                self.insert_markdown_inline(widget, stripped[2:].strip())
                widget.tag_add("md_h1", "end-1c linestart", "end-1c")
                widget.insert(tk.END, "\n")
                continue
            if stripped.startswith("## "):
                self.insert_markdown_inline(widget, stripped[3:].strip())
                widget.tag_add("md_h2", "end-1c linestart", "end-1c")
                widget.insert(tk.END, "\n")
                continue
            if stripped.startswith("### "):
                self.insert_markdown_inline(widget, stripped[4:].strip())
                widget.tag_add("md_h3", "end-1c linestart", "end-1c")
                widget.insert(tk.END, "\n")
                continue
            if stripped.startswith("> "):
                start = widget.index(tk.END)
                widget.insert(tk.END, "  ")
                self.insert_markdown_inline(widget, stripped[2:].strip())
                widget.insert(tk.END, "\n")
                widget.tag_add("md_quote", start, "end-1c")
                continue
            if stripped.startswith("> "):
                start = widget.index(tk.END)
                widget.insert(tk.END, "│ ")
                self.insert_markdown_inline(widget, stripped[2:].strip())
                widget.insert(tk.END, "\n")
                widget.tag_add("md_quote", start, "end-1c")
                continue
            if stripped.startswith("- ") or stripped.startswith("* "):
                start = widget.index(tk.END)
                widget.insert(tk.END, "• ")
                self.insert_markdown_inline(widget, stripped[2:].strip())
                widget.insert(tk.END, "\n")
                widget.tag_add("md_bullet", start, "end-1c")
                continue
            self.insert_markdown_inline(widget, stripped)
            widget.insert(tk.END, "\n")
        widget.configure(state="disabled")

    def wrap_text_selection(self, widget, prefix, suffix=None, placeholder="内容"):
        suffix = prefix if suffix is None else suffix
        try:
            start = widget.index("sel.first")
            end = widget.index("sel.last")
            selected = widget.get(start, end)
            widget.delete(start, end)
            widget.insert(start, f"{prefix}{selected}{suffix}")
            widget.tag_remove("sel", "1.0", tk.END)
            widget.tag_add("sel", start, f"{start}+{len(prefix) + len(selected) + len(suffix)}c")
        except tk.TclError:
            insert_at = widget.index("insert")
            snippet = f"{prefix}{placeholder}{suffix}"
            widget.insert(insert_at, snippet)
            widget.mark_set("insert", f"{insert_at}+{len(prefix)}c")
            widget.tag_remove("sel", "1.0", tk.END)
            widget.tag_add("sel", "insert", f"insert+{len(placeholder)}c")
        widget.focus_set()

    def prefix_text_lines(self, widget, prefix):
        try:
            start = widget.index("sel.first linestart")
            end = widget.index("sel.last lineend")
        except tk.TclError:
            start = widget.index("insert linestart")
            end = widget.index("insert lineend")
        text = widget.get(start, end)
        updated = "\n".join(f"{prefix}{line}" if line.strip() else prefix.rstrip() for line in text.splitlines() or [""])
        widget.delete(start, end)
        widget.insert(start, updated)
        widget.focus_set()

    def format_memo_repeat_text(self, memo):
        repeat = memo.get("repeat", "每天")
        if "一次" in repeat:
            return f"一次 {memo.get('date', '')}".strip()
        if "每天" in repeat:
            return "每天"
        if "周" in repeat:
            weekday_labels = {
                1: "周一",
                2: "周二",
                3: "周三",
                4: "周四",
                5: "周五",
                6: "周六",
                7: "周日",
            }
            days = "、".join(weekday_labels.get(day, str(day)) for day in memo.get("weekdays", []))
            return f"每周 {days}".strip()
        return repeat or "每天"

    def normalize_email_config(self, config=None):
        config = config if isinstance(config, dict) else self.settings.get("email_config", {})
        if not isinstance(config, dict):
            config = {}
        def port_value(key, fallback):
            try:
                value = int(float(config.get(key, fallback)))
            except (TypeError, ValueError):
                value = fallback
            return int(clamp(value, 1, 65535))

        return {
            "address": str(config.get("address", "") or "").strip(),
            "auth_code": str(config.get("auth_code", "") or "").strip(),
            "smtp_server": str(config.get("smtp_server", "") or DEFAULT_MEMO_SMTP_SERVER).strip(),
            "smtp_ssl_port": port_value("smtp_ssl_port", DEFAULT_MEMO_SMTP_SSL_PORT),
            "smtp_tls_port": port_value("smtp_tls_port", DEFAULT_MEMO_SMTP_TLS_PORT),
        }

    def email_configured(self):
        config = self.normalize_email_config()
        return bool(config["address"] and config["auth_code"] and config["smtp_server"])

    def show_email_settings(self):
        theme = self.character.theme
        field_palette = themed_field_palette(theme)
        current = self.normalize_email_config()

        window = tk.Toplevel(self.root)
        window.title("配置邮箱发送")
        window.attributes("-topmost", True)
        window.resizable(False, False)
        window.transient(self.root)
        window.configure(bg=theme.menu_bg)

        panel = tk.Frame(
            window,
            bg=theme.bubble_fill,
            highlightbackground=theme.bubble_outline,
            highlightthickness=1,
            bd=0,
            padx=16,
            pady=16,
        )
        panel.pack(padx=12, pady=12)

        tk.Label(
            panel,
            text="配置邮箱发送",
            bg=theme.bubble_fill,
            fg=theme.bubble_text,
            font=("Microsoft YaHei UI", 13, "bold"),
            anchor="w",
        ).pack(fill="x")
        tk.Label(
            panel,
            text="发件邮箱和授权码只保存在本地 pet_settings.json，不要提交到 GitHub。",
            bg=theme.bubble_fill,
            fg=theme.menu_fg,
            font=("Microsoft YaHei UI", 9),
            anchor="w",
            justify="left",
            wraplength=360,
        ).pack(fill="x", pady=(4, 12))

        form = tk.Frame(panel, bg=theme.bubble_fill)
        form.pack(fill="x")

        address_var = tk.StringVar(value=current["address"])
        auth_var = tk.StringVar(value=current["auth_code"])
        server_var = tk.StringVar(value=current["smtp_server"])
        ssl_port_var = tk.StringVar(value=str(current["smtp_ssl_port"]))
        tls_port_var = tk.StringVar(value=str(current["smtp_tls_port"]))
        status_var = tk.StringVar(value="")

        def add_row(label, variable, show=None):
            row = tk.Frame(form, bg=theme.bubble_fill)
            row.pack(fill="x", pady=(0, 8))
            tk.Label(
                row,
                text=label,
                bg=theme.bubble_fill,
                fg=theme.bubble_text,
                font=("Microsoft YaHei UI", 10, "bold"),
                width=10,
                anchor="w",
            ).pack(side="left")
            entry = tk.Entry(
                row,
                textvariable=variable,
                width=30,
                relief="flat",
                bd=0,
                bg=field_palette["input_bg"],
                fg=theme.menu_fg,
                insertbackground=field_palette["caret"],
                show=show,
                font=("Microsoft YaHei UI", 10),
            )
            style_input_field(entry, bg=field_palette["input_bg"], caret=field_palette["caret"])
            entry.pack(side="left", fill="x", expand=True, ipady=6)
            return entry

        address_entry = add_row("发件邮箱", address_var)
        auth_entry = add_row("授权码", auth_var, show="*")
        add_row("SMTP", server_var)
        add_row("SSL端口", ssl_port_var)
        add_row("TLS端口", tls_port_var)

        tk.Label(
            panel,
            textvariable=status_var,
            bg=theme.bubble_fill,
            fg=theme.menu_fg,
            font=("Microsoft YaHei UI", 9),
            anchor="w",
            justify="left",
            wraplength=360,
        ).pack(fill="x", pady=(2, 0))

        buttons = tk.Frame(panel, bg=theme.bubble_fill)
        buttons.pack(fill="x", pady=(14, 0))

        def save_email_config():
            config = self.normalize_email_config(
                {
                    "address": address_var.get(),
                    "auth_code": auth_var.get(),
                    "smtp_server": server_var.get(),
                    "smtp_ssl_port": ssl_port_var.get(),
                    "smtp_tls_port": tls_port_var.get(),
                }
            )
            if not config["address"] or not self.is_valid_email(config["address"]):
                status_var.set("请填写正确的发件邮箱。")
                address_entry.focus_set()
                return
            if not config["auth_code"]:
                status_var.set("请填写邮箱授权码或应用专用密码。")
                auth_entry.focus_set()
                return
            if not config["smtp_server"]:
                status_var.set("请填写 SMTP 服务器。")
                return
            self.settings["email_config"] = config
            save_settings(self.settings)
            status_var.set("邮箱发送配置已保存。")
            self.say("邮箱发送配置已保存", 1600)

        def clear_email_config():
            if not messagebox.askyesno("清空邮箱配置", "确定清空本地发件邮箱配置吗？", parent=window):
                return
            self.settings["email_config"] = self.normalize_email_config({})
            self.settings["email_config"]["address"] = ""
            self.settings["email_config"]["auth_code"] = ""
            save_settings(self.settings)
            address_var.set("")
            auth_var.set("")
            server_var.set(DEFAULT_MEMO_SMTP_SERVER)
            ssl_port_var.set(str(DEFAULT_MEMO_SMTP_SSL_PORT))
            tls_port_var.set(str(DEFAULT_MEMO_SMTP_TLS_PORT))
            status_var.set("已清空邮箱发送配置。")

        tk.Button(
            buttons,
            text="保存配置",
            command=save_email_config,
            relief="flat",
            bd=0,
            bg=theme.menu_active_bg,
            fg=theme.menu_active_fg,
            padx=14,
            pady=8,
            font=("Microsoft YaHei UI", 10, "bold"),
            cursor="hand2",
        ).pack(side="right")
        tk.Button(
            buttons,
            text="清空",
            command=clear_email_config,
            relief="flat",
            bd=0,
            bg=field_palette["button_bg"],
            fg=theme.menu_fg,
            padx=14,
            pady=8,
            font=("Microsoft YaHei UI", 10),
            cursor="hand2",
        ).pack(side="right", padx=(0, 8))
        tk.Button(
            buttons,
            text="关闭",
            command=window.destroy,
            relief="flat",
            bd=0,
            bg=field_palette["button_bg"],
            fg=theme.menu_fg,
            padx=14,
            pady=8,
            font=("Microsoft YaHei UI", 10),
            cursor="hand2",
        ).pack(side="right", padx=(0, 8))

        use_arrow_cursor_outside_inputs(window)
        window.after_idle(address_entry.focus_force)

    def memo_email_enabled(self, memo):
        return memo.get("email_enabled", False)

    def parse_email_targets(self, value):
        separators = str.maketrans({
            "；": ";",
            "，": ";",
            ",": ";",
            "\n": ";",
            "\r": ";",
        })
        parts = [item.strip() for item in (value or "").translate(separators).split(";")]
        return [item for item in parts if item]

    def normalize_email_targets(self, value):
        targets = []
        seen = set()
        for item in self.parse_email_targets(value):
            lowered = item.lower()
            if lowered in seen:
                continue
            seen.add(lowered)
            targets.append(item)
        return ";".join(targets)

    def is_valid_email(self, value):
        if not isinstance(value, str):
            return False
        return re.fullmatch(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", value.strip()) is not None

    def validate_email_targets(self, value):
        targets = self.parse_email_targets(value)
        if not targets:
            return False, [], "请输入至少一个收件邮箱。"
        invalid = [item for item in targets if not self.is_valid_email(item)]
        if invalid:
            return False, targets, f"这些邮箱格式不对：{'；'.join(invalid)}"
        return True, targets, ""

    def remember_email_targets(self, raw_value):
        normalized = self.normalize_email_targets(raw_value)
        if not normalized:
            return
        history = [item for item in self.settings.get("memo_email_history", []) if isinstance(item, str) and item.strip()]
        history = [item for item in history if item != normalized]
        history.insert(0, normalized)
        self.settings["memo_email_history"] = history[:12]
        self.settings["memo_last_email_targets"] = normalized

    def send_memo_email_async(self, memo):
        if not self.memo_email_enabled(memo):
            return

        memo_id = memo.get("id")
        self.update_reminder_email_status("正在发送邮箱提醒...", memo_id)

        def worker():
            try:
                self.send_memo_email(memo)
            except Exception as exc:
                error_message = self.classify_email_error(exc)
                def report_failure():
                    self.update_reminder_email_status(error_message, memo_id)
                    try:
                        messagebox.showerror("邮箱提醒发送失败", error_message, parent=self.root)
                    except tk.TclError:
                        pass
                self.root.after(0, report_failure)
                return
            self.root.after(0, lambda: self.update_reminder_email_status("邮箱提醒已发送", memo_id))

        threading.Thread(target=worker, daemon=True).start()

    def classify_email_error(self, exc):
        detail = self.email_exception_detail(exc)
        if isinstance(exc, ValueError):
            return f"邮箱提醒发送失败：{str(exc)}"
        if isinstance(exc, smtplib.SMTPAuthenticationError):
            return f"邮箱提醒发送失败：发件邮箱登录失败，授权码、发件邮箱或 SMTP 登录权限可能不正确。{detail}"
        if isinstance(exc, smtplib.SMTPRecipientsRefused):
            return f"邮箱提醒发送失败：收件邮箱被服务器拒收，请检查邮箱地址或对方邮箱是否可接收。{detail}"
        if isinstance(exc, smtplib.SMTPSenderRefused):
            return f"邮箱提醒发送失败：发件邮箱被服务器拒绝，可能是发件账号、授权码或发信权限异常。{detail}"
        if isinstance(exc, (smtplib.SMTPConnectError, smtplib.SMTPServerDisconnected, TimeoutError, OSError, ssl.SSLError)):
            return (
                "邮箱提醒发送失败：网络连接异常，或无法连接到 "
                f"已配置的 SMTP 服务器。{detail}"
            )
        if isinstance(exc, smtplib.SMTPDataError):
            return f"邮箱提醒发送失败：邮件内容或发送频率被邮件服务器拒绝。{detail}"
        if isinstance(exc, smtplib.SMTPException):
            return f"邮箱提醒发送失败：SMTP 邮件服务返回异常。{detail}"
        return f"邮箱提醒发送失败：程序遇到未识别错误。{detail}"

    def email_exception_detail(self, exc):
        parts = []
        code = getattr(exc, "smtp_code", None)
        if code:
            parts.append(f"错误码：{code}")
        smtp_error = getattr(exc, "smtp_error", None)
        if smtp_error:
            if isinstance(smtp_error, bytes):
                smtp_error = smtp_error.decode("utf-8", errors="replace")
            parts.append(f"服务器返回：{smtp_error}")
        recipients = getattr(exc, "recipients", None)
        if recipients:
            refused = []
            for address, reason in recipients.items():
                if isinstance(reason, tuple) and len(reason) >= 2:
                    reason_code, reason_text = reason[0], reason[1]
                    if isinstance(reason_text, bytes):
                        reason_text = reason_text.decode("utf-8", errors="replace")
                    refused.append(f"{address}（{reason_code} {reason_text}）")
                else:
                    refused.append(f"{address}（{reason}）")
            parts.append("拒收详情：" + "；".join(refused))
        message = str(exc).strip()
        if message and message not in parts:
            parts.append(f"异常信息：{message}")
        if not parts:
            parts.append(f"异常类型：{type(exc).__name__}")
        return "\n" + "\n".join(parts)

    def update_reminder_email_status(self, message, memo_id=None):
        if memo_id is not None:
            for memo in self.reminder_memos:
                if memo.get("id") == memo_id:
                    memo["_email_status_runtime"] = message
                    break
            current = self.current_reminder_memo()
            if current is None or current.get("id") != memo_id:
                return
        if self.reminder_status_var is not None:
            self.reminder_status_var.set(message)

    def send_memo_email(self, memo):
        email_config = self.normalize_email_config()
        if not email_config["address"] or not email_config["auth_code"] or not email_config["smtp_server"]:
            raise ValueError("还没有配置发件邮箱，请先在“设置 -> 配置邮箱发送”里填写发件邮箱、授权码和 SMTP 服务器。")
        if not self.is_valid_email(email_config["address"]):
            raise ValueError("发件邮箱格式不正确，请在“设置 -> 配置邮箱发送”里修改。")
        summary = self.markdown_plain_text(memo.get("text", "")) or "桌宠提醒"
        repeat_text = self.format_memo_repeat_text(memo)
        recipients = [clean_header_value(item) for item in self.parse_email_targets(memo.get("email_targets", ""))]
        recipients = [item for item in recipients if item]
        if not recipients:
            return
        file_paths = []
        for file_path in self.memo_file_paths(memo):
            resolved = self.resolve_memo_path(file_path)
            if resolved and resolved.exists() and resolved.is_file():
                file_paths.append(resolved)
        subject_summary = clean_header_value(summary)[:32] or "桌宠提醒"
        subject = clean_header_value(f"桌宠备忘提醒：{memo.get('time', '')} {subject_summary}")
        attachments, skipped_files = self.prepare_memo_email_attachments(file_paths)
        attachment_text = ""
        if attachments:
            attachment_text += "\n附件：\n" + "\n".join(item["filename"] for item in attachments) + "\n"
        if skipped_files:
            attachment_text += "\n未发送的附件：\n" + "\n".join(skipped_files) + "\n"
        plain_body = (
            f"提醒时间：{repeat_text} {memo.get('time', '')}\n\n"
            f"内容预览：\n{summary}\n\n"
            f"Markdown 原文：\n{memo.get('text', '')}\n"
            f"{attachment_text}"
        )

        message = EmailMessage()
        message["From"] = clean_header_value(email_config["address"])
        message["To"] = clean_header_value(", ".join(recipients))
        message["Subject"] = subject
        message.set_content(plain_body)

        attachment_block = ""
        if attachments:
            attachment_block = (
                "<div style='margin-top:12px;color:#7b5a43;font-size:13px;'>"
                "附件已随邮件发送："
                + "；".join(html.escape(item["filename"]) for item in attachments)
                + "</div>"
            )
        if skipped_files:
            attachment_block += (
                "<div style='margin-top:8px;color:#9a3f2f;font-size:13px;'>"
                "以下附件过大或无法读取，未随邮件发送："
                + "；".join(html.escape(name) for name in skipped_files)
                + "</div>"
            )
        if memo.get("email_html_enabled", True):
            html_content = (
                "<html><body style='font-family:Microsoft YaHei UI,Segoe UI,sans-serif;"
                "background:#fffaf2;color:#4f3128;padding:18px;'>"
                "<div style='max-width:560px;margin:0 auto;background:#fff7df;border:1px solid #d6b38d;"
                "border-radius:14px;padding:18px;'>"
                f"<h2 style='margin:0 0 8px;'>到提醒时间了</h2>"
                f"<div style='color:#7b5a43;font-size:13px;margin-bottom:14px;'>{html.escape(repeat_text)} {html.escape(memo.get('time', ''))}</div>"
                f"{self.markdown_to_email_html(memo.get('text', '') or '')}"
                f"{attachment_block}</div></body></html>"
            )
            message.add_alternative(html_content, subtype="html")
        for item in attachments:
            message.add_attachment(
                item["payload"],
                maintype=item["maintype"],
                subtype=item["subtype"],
                filename=item["filename"],
            )

        self.send_email_message(message, email_config)

    def send_email_message(self, message, email_config=None):
        email_config = self.normalize_email_config(email_config)
        context = ssl.create_default_context()
        first_error = None
        try:
            with smtplib.SMTP_SSL(
                email_config["smtp_server"],
                email_config["smtp_ssl_port"],
                context=context,
                timeout=MEMO_SMTP_TIMEOUT,
            ) as smtp:
                smtp.login(email_config["address"], email_config["auth_code"])
                smtp.send_message(message)
                return
        except (smtplib.SMTPConnectError, smtplib.SMTPServerDisconnected, TimeoutError, OSError, ssl.SSLError) as exc:
            first_error = exc

        try:
            with smtplib.SMTP(email_config["smtp_server"], email_config["smtp_tls_port"], timeout=MEMO_SMTP_TIMEOUT) as smtp:
                smtp.ehlo()
                smtp.starttls(context=context)
                smtp.ehlo()
                smtp.login(email_config["address"], email_config["auth_code"])
                smtp.send_message(message)
                return
        except (smtplib.SMTPConnectError, smtplib.SMTPServerDisconnected, TimeoutError, OSError, ssl.SSLError) as exc:
            raise smtplib.SMTPServerDisconnected(
                f"465 SSL 发送失败：{first_error}; 587 STARTTLS 发送失败：{exc}"
            ) from exc

    def prepare_memo_email_attachments(self, file_paths):
        attachments = []
        skipped = []
        total_size = 0
        for index, path in enumerate(file_paths, start=1):
            filename = clean_header_value(path.stem) or f"memo-image-{index}"
            attachment = None
            is_image = path.suffix.lower() in MEMO_IMAGE_EXTS
            if is_image and Image is not None:
                try:
                    with Image.open(path) as image:
                        image.thumbnail((1200, 1200))
                        if image.mode not in ("RGB", "L"):
                            image = image.convert("RGB")
                        buffer = BytesIO()
                        image.save(buffer, format="JPEG", quality=82, optimize=True)
                        payload = buffer.getvalue()
                    attachment = {
                        "payload": payload,
                        "maintype": "image",
                        "subtype": "jpeg",
                        "filename": f"{filename}.jpg",
                    }
                except Exception:
                    attachment = None
            if attachment is None:
                content_type, _ = mimetypes.guess_type(str(path))
                if not content_type:
                    content_type = "application/octet-stream"
                try:
                    payload = path.read_bytes()
                except OSError:
                    skipped.append(f"{path.name}（无法读取）")
                    continue
                maintype, subtype = content_type.split("/", 1)
                attachment = {
                    "payload": payload,
                    "maintype": maintype,
                    "subtype": subtype,
                    "filename": clean_header_value(path.name) or f"memo-image-{index}{path.suffix}",
                }
            payload_size = len(attachment["payload"])
            max_size = MEMO_EMAIL_MAX_IMAGE_BYTES if is_image else MEMO_EMAIL_MAX_FILE_BYTES
            if payload_size > max_size:
                skipped.append(f"{path.name}（超过 {max_size // 1024}KB）")
                continue
            if total_size + payload_size > MEMO_EMAIL_MAX_TOTAL_ATTACHMENT_BYTES:
                skipped.append(f"{path.name}（附件总大小超过限制）")
                continue
            total_size += payload_size
            attachments.append(attachment)
        return attachments, skipped

    def memo_image_paths(self, memo):
        images = memo.get("images", [])
        if not isinstance(images, list):
            return []
        return [path for path in images if isinstance(path, str) and path.strip()]

    def memo_file_paths(self, memo):
        return self.unique_image_paths(self.memo_image_paths(memo) + self.memo_attachment_paths(memo))

    def memo_attachment_paths(self, memo):
        files = memo.get("files", [])
        if not isinstance(files, list):
            return []
        return [path for path in files if isinstance(path, str) and path.strip()]

    def markdown_image_paths(self, markdown_text):
        paths = []
        for match in re.finditer(r"!\[[^\]]*\]\(([^)]+)\)", markdown_text or ""):
            path = match.group(1).strip()
            if path:
                paths.append(path)
        return paths

    def markdown_file_paths(self, markdown_text):
        paths = []
        image_spans = [match.span() for match in re.finditer(r"!\[[^\]]*\]\([^)]+\)", markdown_text or "")]
        for match in re.finditer(r"\[[^\]]+\]\(([^)]+)\)", markdown_text or ""):
            if any(start <= match.start() < end for start, end in image_spans):
                continue
            path = match.group(1).strip()
            if path:
                paths.append(path)
        return paths

    def memo_attachment_marker_targets(self, paths):
        targets = set()
        for path in paths:
            if not isinstance(path, str) or not path.strip():
                continue
            raw = path.strip()
            if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", raw):
                continue
            targets.add(raw.replace("\\", "/").lower())
            resolved = self.resolve_memo_path(raw)
            if resolved and resolved.exists():
                try:
                    targets.add(str(resolved.resolve()).replace("\\", "/").lower())
                except OSError:
                    targets.add(str(resolved).replace("\\", "/").lower())
        return targets

    def markdown_without_memo_attachment_markers(self, markdown_text, attachment_paths):
        targets = self.memo_attachment_marker_targets(attachment_paths)
        if not targets:
            return markdown_text or ""

        def is_attachment_marker(match):
            target = match.group(1).strip()
            if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", target):
                return False
            normalized = target.replace("\\", "/").lower()
            if normalized in targets:
                return True
            resolved = self.resolve_memo_path(target)
            if resolved and resolved.exists():
                try:
                    normalized = str(resolved.resolve()).replace("\\", "/").lower()
                except OSError:
                    normalized = str(resolved).replace("\\", "/").lower()
                return normalized in targets
            return False

        line_marker = re.compile(r"(?m)^[ \t]*(?:!\[[^\]]*\]|\[[^\]]+\])\(([^)]+)\)[ \t]*(?:\r?\n|$)")
        inline_marker = re.compile(r"(?:!\[[^\]]*\]|\[[^\]]+\])\(([^)]+)\)")
        cleaned = line_marker.sub(lambda match: "" if is_attachment_marker(match) else match.group(0), markdown_text or "")
        cleaned = inline_marker.sub(lambda match: "" if is_attachment_marker(match) else match.group(0), cleaned)
        return re.sub(r"\n{3,}", "\n\n", cleaned).strip()

    def unique_image_paths(self, paths):
        unique = []
        seen = set()
        for path in paths:
            if not isinstance(path, str) or not path.strip():
                continue
            normalized = path.strip()
            key = normalized.replace("\\", "/").lower()
            if key in seen:
                continue
            seen.add(key)
            unique.append(normalized)
        return unique

    def memo_extra_image_paths(self, memo):
        marked = set(self.markdown_image_paths(memo.get("text", "")))
        return [path for path in self.memo_image_paths(memo) if path not in marked]

    def memo_text_with_image_markers(self, memo):
        text = memo.get("text", "") or ""
        marked = set(self.markdown_image_paths(text) + self.markdown_file_paths(text))
        missing_markers = []
        for path in self.memo_file_paths(memo):
            if path in marked:
                continue
            if Path(path).suffix.lower() in MEMO_IMAGE_EXTS:
                missing_markers.append(f"![{Path(path).name}]({path})")
            else:
                missing_markers.append(f"[{Path(path).name}]({path})")
        if not missing_markers:
            return text
        parts = [part for part in (text.strip(), "\n".join(missing_markers)) if part]
        return "\n".join(parts)

    def resolve_memo_path(self, file_path):
        if not file_path:
            return None
        raw_path = Path(file_path).expanduser()
        path = raw_path
        if not path.is_absolute():
            path = PROJECT_ROOT / path
        legacy_path = None
        if not raw_path.is_absolute():
            parts = raw_path.parts
            if len(parts) >= 2 and parts[0] in {"memo_images", "memo_files"}:
                legacy_path = MEMO_FILE_DIR.joinpath(*parts[1:])
        if legacy_path is not None and legacy_path.exists() and not path.exists():
            path = legacy_path
        try:
            return path.resolve()
        except OSError:
            return path

    def resolve_memo_image_path(self, image_path):
        return self.resolve_memo_path(image_path)

    def memo_image_storage_value(self, path):
        try:
            return str(path.resolve().relative_to(PROJECT_ROOT)).replace("\\", "/")
        except (OSError, ValueError):
            return str(path)

    def memo_file_storage_value(self, path):
        try:
            return str(path.resolve().relative_to(PROJECT_ROOT)).replace("\\", "/")
        except (OSError, ValueError):
            return str(path)

    def store_memo_files(self, file_paths):
        stored = []
        MEMO_FILE_DIR.mkdir(parents=True, exist_ok=True)
        for index, raw_path in enumerate(file_paths):
            source = self.resolve_memo_path(raw_path)
            if not source or not source.exists() or not source.is_file():
                continue
            try:
                source.relative_to(MEMO_FILE_DIR)
                stored.append(self.memo_file_storage_value(source))
                continue
            except ValueError:
                pass
            safe_suffix = source.suffix[:20]
            filename = f"memo_{int(time.time() * 1000)}_{index}{safe_suffix}"
            target = MEMO_FILE_DIR / filename
            try:
                shutil.copy2(source, target)
            except OSError:
                continue
            stored.append(self.memo_file_storage_value(target))
        return stored

    def store_memo_images(self, image_paths):
        stored = []
        MEMO_IMAGE_DIR.mkdir(parents=True, exist_ok=True)
        for index, raw_path in enumerate(image_paths):
            source = self.resolve_memo_image_path(raw_path)
            if not source or not source.exists() or not source.is_file():
                continue
            if source.suffix.lower() not in MEMO_IMAGE_EXTS:
                continue
            try:
                source.relative_to(MEMO_IMAGE_DIR)
                stored.append(self.memo_image_storage_value(source))
                continue
            except ValueError:
                pass
            filename = f"memo_{int(time.time() * 1000)}_{index}{source.suffix.lower()}"
            target = MEMO_IMAGE_DIR / filename
            try:
                shutil.copy2(source, target)
            except OSError:
                continue
            stored.append(self.memo_image_storage_value(target))
        return stored

    def load_memo_photo(self, image_path, max_width=260, max_height=180):
        path = self.resolve_memo_image_path(image_path)
        if not path or not path.exists():
            return None, "文件不存在"
        if Image is not None and ImageTk is not None:
            try:
                image = Image.open(path)
                image.thumbnail((max_width, max_height))
                return ImageTk.PhotoImage(image), ""
            except Exception:
                return None, "图片格式无法读取"
        if path.suffix.lower() not in {".png", ".gif"}:
            return None, "当前环境未安装 Pillow，JPG/WEBP/BMP 不能缩略预览"
        try:
            photo = tk.PhotoImage(file=str(path))
        except tk.TclError:
            return None, "Tk 无法读取这张图片"
        scale = max(
            math.ceil(photo.width() / max_width) if max_width else 1,
            math.ceil(photo.height() / max_height) if max_height else 1,
            1,
        )
        return (photo.subsample(scale, scale) if scale > 1 else photo), ""

    def render_memo_images(self, widget, image_paths, max_width=260, max_height=180):
        paths = [path for path in image_paths if isinstance(path, str) and path.strip()]
        widget._memo_image_refs = []
        if not paths:
            return
        widget.configure(state="normal")
        current_text = widget.get("1.0", "end-1c")
        if current_text.strip():
            widget.insert(tk.END, "\n")
        for path in paths:
            photo, reason = self.load_memo_photo(path, max_width=max_width, max_height=max_height)
            if photo is None:
                name = Path(path).name or "图片"
                detail = f"，{reason}" if reason else ""
                widget.insert(tk.END, f"[图片无法预览：{name}{detail}]\n")
                continue
            widget._memo_image_refs.append(photo)
            widget.image_create(tk.END, image=photo)
            widget.insert(tk.END, "\n")
        widget.configure(state="disabled")

    def markdown_inline_to_email_html(self, text):
        escaped = html.escape(text or "")
        escaped = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", r"<span style='color:#7b5a43;'>[图片：\1]</span>", escaped)
        escaped = re.sub(
            r"\[([^\]]+)\]\(([^)]+)\)",
            lambda match: f"<a href='{html.escape(match.group(2), quote=True)}' style='color:#2f6db3;'>{match.group(1)}</a>",
            escaped,
        )
        escaped = re.sub(r"`([^`]+)`", r"<code style='background:#f2eee7;padding:1px 4px;border-radius:4px;'>\1</code>", escaped)
        escaped = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)
        escaped = re.sub(r"\*([^*\n]+)\*", r"<em>\1</em>", escaped)
        return escaped

    def markdown_to_email_html(self, markdown_text):
        lines = (markdown_text or "").splitlines()
        if not lines:
            return "<div style='background:#fffdfa;border-radius:10px;padding:14px;border:1px solid #ead9c4;'>&nbsp;</div>"
        parts = ["<div style='background:#fffdfa;border-radius:10px;padding:14px;border:1px solid #ead9c4;'>"]
        in_code_block = False
        list_open = False
        for line in lines:
            stripped = line.rstrip()
            if stripped.startswith("```"):
                if list_open:
                    parts.append("</ul>")
                    list_open = False
                if in_code_block:
                    parts.append("</pre>")
                    in_code_block = False
                else:
                    parts.append("<pre style='white-space:pre-wrap;background:#f6f1e8;padding:10px;border-radius:8px;'>")
                    in_code_block = True
                continue
            if in_code_block:
                parts.append(html.escape(stripped) + "\n")
                continue
            if not stripped.strip():
                if list_open:
                    parts.append("</ul>")
                    list_open = False
                parts.append("<div style='height:8px;'></div>")
                continue
            if stripped.startswith("- ") or stripped.startswith("* "):
                if not list_open:
                    parts.append("<ul style='margin:6px 0 6px 20px;padding:0;'>")
                    list_open = True
                parts.append(f"<li>{self.markdown_inline_to_email_html(stripped[2:].strip())}</li>")
                continue
            if list_open:
                parts.append("</ul>")
                list_open = False
            image_line = re.fullmatch(r"\s*!\[([^\]]*)\]\(([^)]+)\)\s*", stripped)
            if image_line:
                label = image_line.group(1).strip() or Path(image_line.group(2)).name or "图片"
                parts.append(f"<div style='color:#7b5a43;margin:8px 0;'>[图片：{html.escape(label)}，见附件]</div>")
                continue
            if stripped.startswith("# "):
                parts.append(f"<h1 style='font-size:20px;margin:10px 0 8px;'>{self.markdown_inline_to_email_html(stripped[2:].strip())}</h1>")
            elif stripped.startswith("## "):
                parts.append(f"<h2 style='font-size:17px;margin:9px 0 7px;'>{self.markdown_inline_to_email_html(stripped[3:].strip())}</h2>")
            elif stripped.startswith("### "):
                parts.append(f"<h3 style='font-size:15px;margin:8px 0 6px;'>{self.markdown_inline_to_email_html(stripped[4:].strip())}</h3>")
            elif stripped.startswith("> "):
                parts.append(
                    "<blockquote style='border-left:3px solid #d6b38d;margin:8px 0;padding-left:10px;color:#7b5a43;'>"
                    f"{self.markdown_inline_to_email_html(stripped[2:].strip())}</blockquote>"
                )
            else:
                parts.append(f"<p style='margin:6px 0;'>{self.markdown_inline_to_email_html(stripped)}</p>")
        if list_open:
            parts.append("</ul>")
        if in_code_block:
            parts.append("</pre>")
        parts.append("</div>")
        return "".join(parts)

    def open_memo_editor(self, initial_memo=None, parent=None):
        initial_memo = initial_memo or {}
        theme = self.character.theme
        field_palette = themed_field_palette(theme)
        INPUT_FIELD_BG = field_palette["input_bg"]
        INPUT_FIELD_PANEL_BG = field_palette["panel_bg"]
        PREVIEW_FIELD_BG = field_palette["preview_bg"]
        BUTTON_FIELD_BG = field_palette["button_bg"]
        BUTTON_FIELD_HOVER_BG = field_palette["button_hover_bg"]
        INPUT_CARET_COLOR = field_palette["caret"]
        owner = parent or self.root
        window = tk.Toplevel(owner)
        editing = bool(initial_memo)
        window.title("修改备忘录" if editing else "新增备忘录")
        window.attributes("-topmost", True)
        window.resizable(False, False)
        window.transient(owner)
        window.grab_set()
        window.lift()
        window.configure(bg=theme.menu_bg)
        suppress_display_caret_outside_entries(window)

        card = tk.Frame(
            window,
            bg=theme.bubble_fill,
            highlightbackground=theme.bubble_outline,
            highlightthickness=1,
            bd=0,
            padx=16,
            pady=16,
        )
        card.pack(padx=14, pady=14)

        result = {"memo": None}
        now = datetime.now()
        initial_time = parse_hhmm(initial_memo.get("time")) if editing else None
        hour_var = tk.StringVar(value=f"{(initial_time.hour if initial_time else now.hour):02d}")
        minute_var = tk.StringVar(value=f"{(initial_time.minute if initial_time else now.minute):02d}")
        repeat_var = tk.StringVar(value=initial_memo.get("repeat", "一次"))
        date_var = tk.StringVar(value=initial_memo.get("date", now.strftime("%Y-%m-%d")))
        helper_var = tk.StringVar(value="可以直接写 Markdown，也可以点上面的按钮快速插入标题、加粗、列表、代码和附件。")
        preview_var = tk.StringVar()
        initial_weekdays = initial_memo.get("weekdays") if editing else None
        if not isinstance(initial_weekdays, list) or not initial_weekdays:
            initial_weekdays = [now.isoweekday()]
        weekday_vars = {day: tk.BooleanVar(value=day in initial_weekdays) for day in range(1, 8)}
        email_enabled_var = tk.BooleanVar(value=bool(initial_memo.get("email_enabled", False)))
        email_html_enabled_var = tk.BooleanVar(value=initial_memo.get("email_html_enabled", True))
        email_targets_var = tk.StringVar(
            value=initial_memo.get("email_targets") or self.settings.get("memo_last_email_targets", "")
        )
        single_email_var = tk.StringVar()
        initial_text = self.memo_text_with_image_markers(initial_memo)
        file_paths = self.unique_image_paths(
            self.memo_file_paths(initial_memo)
            + self.markdown_image_paths(initial_text)
            + self.markdown_file_paths(initial_text)
        )
        email_history = [
            item
            for item in self.settings.get("memo_email_history", [])
            if isinstance(item, str) and item.strip()
        ]

        title = tk.Label(
            card,
            text="修改备忘录" if editing else "添加一条备忘录",
            bg=theme.bubble_fill,
            fg=theme.bubble_text,
            font=("Microsoft YaHei UI", 13, "bold"),
            anchor="w",
        )
        title.pack(fill="x")

        subtitle = tk.Label(
            card,
            text="左边编写提醒内容，可添加附件，右边实时预览；邮箱提醒默认关闭，勾选后再填写收件邮箱。",
            bg=theme.bubble_fill,
            fg=theme.menu_fg,
            font=("Microsoft YaHei UI", 9),
            anchor="w",
            justify="left",
        )
        subtitle.pack(fill="x", pady=(4, 12))

        body = tk.Frame(card, bg=theme.bubble_fill)
        body.pack(fill="both")
        form = tk.Frame(body, bg=theme.bubble_fill)
        form.pack(side="left", fill="both", expand=True)
        preview_box = tk.Frame(
            body,
            bg=theme.menu_bg,
            highlightthickness=0,
            bd=0,
            padx=12,
            pady=10,
            width=340,
        )
        preview_box.pack(side="left", fill="y", padx=(14, 0))
        preview_box.pack_propagate(False)

        def section_label(parent, text):
            label = tk.Label(
                parent,
                text=text,
                bg=theme.bubble_fill,
                fg=theme.bubble_text,
                font=("Microsoft YaHei UI", 10, "bold"),
                anchor="w",
            )
            label.pack(fill="x", pady=(0, 6))
            return label

        section_label(form, "提醒内容")
        editor_card = tk.Frame(
            form,
            bg=INPUT_FIELD_PANEL_BG,
            highlightbackground=theme.bubble_outline,
            highlightthickness=1,
            bd=0,
        )
        editor_card.pack(fill="x")

        toolbar = tk.Frame(editor_card, bg=INPUT_FIELD_PANEL_BG, padx=8, pady=6)
        toolbar.pack(fill="x")
        editor_wrap = tk.Frame(editor_card, bg=INPUT_FIELD_PANEL_BG, height=182)
        editor_wrap.pack(fill="x")
        editor_wrap.pack_propagate(False)
        editor = tk.Text(
            editor_wrap,
            width=40,
            height=8,
            wrap="word",
            relief="flat",
            bd=0,
            bg=INPUT_FIELD_BG,
            fg=theme.menu_fg,
            insertbackground=INPUT_FIELD_BG,
            font=("Microsoft YaHei UI", 10),
            undo=True,
            padx=10,
            pady=10,
        )
        style_input_field(editor, bg=INPUT_FIELD_BG, caret=INPUT_CARET_COLOR)
        editor_scroll = tk.Scrollbar(editor_wrap, orient="vertical", command=editor.yview)
        editor.configure(yscrollcommand=editor_scroll.set)
        editor.pack(side="left", fill="both", expand=True)
        editor_scroll.pack(side="right", fill="y")

        file_list_var = tk.StringVar()

        def refresh_file_list():
            if file_paths:
                file_list_var.set("已添加附件：" + "、".join(Path(path).name for path in file_paths))
            else:
                file_list_var.set("还没有添加附件")
            format_preview()

        def add_memo_files():
            chosen = filedialog.askopenfilenames(
                parent=window,
                title="选择备忘录附件",
                filetypes=[
                    ("所有文件", "*.*"),
                    ("图片文件", "*.png *.gif *.jpg *.jpeg *.bmp *.webp"),
                ],
            )
            stored_paths = self.store_memo_files(chosen)
            inserted_markers = []
            for path in stored_paths:
                if path and path not in file_paths:
                    file_paths.append(path)
                    if Path(path).suffix.lower() in MEMO_IMAGE_EXTS:
                        inserted_markers.append(f"![{Path(path).name}]({path})")
                    else:
                        inserted_markers.append(f"[{Path(path).name}]({path})")
            if inserted_markers:
                insert_at = editor.index("insert")
                before = editor.get(f"{insert_at} -1c", insert_at) if insert_at != "1.0" else ""
                after = editor.get(insert_at, f"{insert_at} +1c")
                prefix = "\n" if before and before != "\n" else ""
                suffix = "\n" if after != "\n" else ""
                marker_text = prefix + "\n".join(inserted_markers) + suffix
                editor.insert(insert_at, marker_text)
                editor.mark_set("insert", f"{insert_at}+{len(marker_text)}c")
                editor.edit_modified(True)
                helper_var.set("附件已插入，并在正文里留下 Markdown 标记。")
                refresh_file_list()
            elif chosen:
                helper_var.set("没有成功添加附件，请确认文件存在且可读取。")

        def clear_memo_files():
            current_text = editor.get("1.0", "end-1c")
            cleaned_text = self.markdown_without_memo_attachment_markers(current_text, file_paths)
            file_paths.clear()
            if cleaned_text != current_text:
                editor.delete("1.0", "end")
                if cleaned_text:
                    editor.insert("1.0", cleaned_text)
                editor.edit_modified(True)
            helper_var.set("已清空这条备忘录的附件。")
            refresh_file_list()

        def add_tool_button(label, command):
            tk.Button(
                toolbar,
                text=label,
                command=command,
                relief="flat",
                bd=0,
                bg=BUTTON_FIELD_BG,
                fg=theme.menu_fg,
                activebackground=BUTTON_FIELD_HOVER_BG,
                activeforeground=theme.menu_fg,
                padx=10,
                pady=4,
                font=("Microsoft YaHei UI", 9),
                cursor="hand2",
            ).pack(side="left", padx=(0, 6))

        add_tool_button("H1", lambda: self.prefix_text_lines(editor, "# "))
        add_tool_button("H2", lambda: self.prefix_text_lines(editor, "## "))
        add_tool_button("加粗", lambda: self.wrap_text_selection(editor, "**", "**", "重点"))
        add_tool_button("斜体", lambda: self.wrap_text_selection(editor, "*", "*", "强调"))
        add_tool_button("列表", lambda: self.prefix_text_lines(editor, "- "))
        add_tool_button("引用", lambda: self.prefix_text_lines(editor, "> "))
        add_tool_button("代码", lambda: self.wrap_text_selection(editor, "`", "`", "code"))
        add_tool_button("链接", lambda: self.wrap_text_selection(editor, "[", "](https://)", "链接文字"))
        add_tool_button("附件", add_memo_files)
        if initial_text:
            editor.insert("1.0", initial_text)
            editor.edit_modified(False)

        file_row = tk.Frame(form, bg=theme.bubble_fill)
        file_row.pack(fill="x", pady=(8, 0))
        tk.Label(
            file_row,
            textvariable=file_list_var,
            bg=theme.bubble_fill,
            fg=theme.menu_fg,
            font=("Microsoft YaHei UI", 9),
            anchor="w",
            justify="left",
            wraplength=270,
        ).pack(side="left", fill="x", expand=True)
        tk.Button(
            file_row,
            text="清空附件",
            command=clear_memo_files,
            relief="flat",
            bd=0,
            bg=BUTTON_FIELD_BG,
            fg=theme.menu_fg,
            activebackground=BUTTON_FIELD_HOVER_BG,
            activeforeground=theme.menu_fg,
            padx=10,
            pady=5,
            font=("Microsoft YaHei UI", 9),
            cursor="hand2",
        ).pack(side="right", padx=(8, 0))

        section_label(form, "提醒时间")
        time_row = tk.Frame(form, bg=theme.bubble_fill)
        time_row.pack(fill="x", pady=(0, 2))
        def make_time_box(parent, var):
            outer = tk.Frame(
                parent,
                bg=INPUT_FIELD_PANEL_BG,
                highlightthickness=0,
                bd=0,
                padx=9,
                pady=5,
            )
            entry = tk.Entry(
                outer,
                textvariable=var,
                width=4,
                relief="flat",
                bd=0,
                bg=INPUT_FIELD_PANEL_BG,
                fg=theme.bubble_text,
                insertbackground=INPUT_CARET_COLOR,
                justify="center",
                font=("Microsoft YaHei UI", 12, "bold"),
            )
            style_input_field(entry, bg=INPUT_FIELD_PANEL_BG, caret=INPUT_CARET_COLOR)
            entry.pack()
            return outer, entry

        hour_box, hour_entry = make_time_box(time_row, hour_var)
        hour_box.pack(side="left")
        tk.Label(
            time_row,
            text=":",
            bg=theme.bubble_fill,
            fg=theme.bubble_text,
            font=("Microsoft YaHei UI", 12, "bold"),
            padx=7,
        ).pack(side="left")
        minute_box, minute_entry = make_time_box(time_row, minute_var)
        minute_box.pack(side="left")
        tk.Label(
            time_row,
            text="可滚轮调整",
            bg=theme.bubble_fill,
            fg=theme.menu_fg,
            font=("Microsoft YaHei UI", 8),
            padx=10,
        ).pack(side="left")

        section_label(form, "提醒方式")
        repeat_row = tk.Frame(form, bg=theme.bubble_fill)
        repeat_row.pack(fill="x")
        repeat_buttons = {}

        def style_repeat_buttons():
            for label, button in repeat_buttons.items():
                active = repeat_var.get() == label
                button.configure(
                    bg=theme.menu_active_bg if active else BUTTON_FIELD_BG,
                    fg=theme.menu_active_fg if active else theme.menu_fg,
                    activebackground=theme.menu_active_bg if active else BUTTON_FIELD_HOVER_BG,
                    activeforeground=theme.menu_active_fg if active else theme.menu_fg,
                    highlightbackground=theme.menu_active_bg if active else "#e6cda8",
                    highlightthickness=1,
                )

        def selected_weekdays():
            days = [day for day, var in weekday_vars.items() if var.get()]
            return days or [datetime.now().isoweekday()]

        def format_preview():
            memo_text = self.markdown_plain_text(editor.get("1.0", "end-1c")) or "还没写内容"
            try:
                hour = int(hour_var.get() or 0) % 24
            except (TypeError, ValueError):
                hour = now.hour
            try:
                minute = int(minute_var.get() or 0) % 60
            except (TypeError, ValueError):
                minute = now.minute
            hour_var.set(f"{hour:02d}")
            minute_var.set(f"{minute:02d}")
            time_text = f"{hour:02d}:{minute:02d}"
            repeat = repeat_var.get()
            if repeat == "每周":
                labels = {1: "周一", 2: "周二", 3: "周三", 4: "周四", 5: "周五", 6: "周六", 7: "周日"}
                repeat_text = "每周 " + "、".join(labels[day] for day in selected_weekdays())
            elif repeat == "一次":
                repeat_text = f"一次 {date_var.get().strip() or now.strftime('%Y-%m-%d')}"
            else:
                repeat_text = "每天"
            email_hint = ""
            if email_enabled_var.get():
                targets = self.parse_email_targets(email_targets_var.get())
                if len(targets) > 1:
                    email_hint = f"，邮件通知到 {targets[0]} 等{len(targets)}个"
                elif len(targets) == 1:
                    email_hint = f"，邮件通知到 {targets[0]}"
                else:
                    email_hint = "，等待填写收件邮箱"
            file_hint = f"，{len(file_paths)} 个附件" if file_paths else ""
            html_hint = ""
            if email_enabled_var.get():
                html_hint = "，HTML 邮件" if email_html_enabled_var.get() else "，纯文本邮件"
            preview_var.set(f"{repeat_text} {time_text}{email_hint}{html_hint}{file_hint}：{memo_text}")
            self.render_markdown(preview_text, editor.get("1.0", "end-1c"))
            marked_images = set(self.markdown_image_paths(editor.get("1.0", "end-1c")))
            self.render_memo_images(
                preview_text,
                [path for path in file_paths if path not in marked_images and Path(path).suffix.lower() in MEMO_IMAGE_EXTS],
                max_width=280,
                max_height=170,
            )

        repeat_panel = tk.Frame(form, bg=theme.bubble_fill)
        repeat_panel.pack(fill="x", pady=(8, 0))

        weekday_panel = tk.Frame(repeat_panel, bg=theme.bubble_fill)
        date_panel = tk.Frame(repeat_panel, bg=theme.bubble_fill)
        weekday_buttons = {}

        def refresh_repeat_panels():
            style_repeat_buttons()
            mode = repeat_var.get()
            if mode == "每周":
                date_panel.pack_forget()
                weekday_panel.pack(fill="x", pady=(8, 0))
                helper_var.set("每周提醒可以勾选多个日期，至少会保留一天。")
            elif mode == "一次":
                weekday_panel.pack_forget()
                date_panel.pack(fill="x", pady=(8, 0))
                helper_var.set("一次提醒适合生日、会议或截止日期，日期格式为 YYYY-MM-DD。")
            else:
                weekday_panel.pack_forget()
                date_panel.pack_forget()
                helper_var.set("每天都会在这个时间提醒你一次。")
            format_preview()

        for label in ("一次", "每天", "每周"):
            button = tk.Button(
                repeat_row,
                text=label,
                command=lambda value=label: (repeat_var.set(value), refresh_repeat_panels()),
                relief="flat",
                bd=0,
                width=5,
                padx=14,
                pady=6,
                font=("Microsoft YaHei UI", 10),
                cursor="hand2",
            )
            button.pack(side="left", padx=(0, 8))
            repeat_buttons[label] = button

        email_box = tk.Frame(form, bg=theme.bubble_fill)
        email_box.pack(fill="x", pady=(10, 0))
        tk.Checkbutton(
            email_box,
            text="同时发送邮箱提醒",
            variable=email_enabled_var,
            onvalue=True,
            offvalue=False,
            bg=theme.bubble_fill,
            fg=theme.menu_fg,
            activebackground=theme.bubble_fill,
            activeforeground=theme.menu_fg,
            selectcolor=theme.menu_bg,
            font=("Microsoft YaHei UI", 9),
            anchor="w",
            relief="flat",
            bd=0,
            highlightthickness=0,
            command=lambda: refresh_email_fields(),
        ).pack(fill="x")
        email_html_check = tk.Checkbutton(
            email_box,
            text="发送 HTML 格式（把 Markdown 转成排版后的邮件）",
            variable=email_html_enabled_var,
            onvalue=True,
            offvalue=False,
            bg=theme.bubble_fill,
            fg=theme.menu_fg,
            activebackground=theme.bubble_fill,
            activeforeground=theme.menu_fg,
            selectcolor=theme.menu_bg,
            font=("Microsoft YaHei UI", 9),
            anchor="w",
            relief="flat",
            bd=0,
            highlightthickness=0,
            command=lambda: format_preview(),
        )
        tk.Label(
            email_box,
            text="发件邮箱可在“设置 -> 配置邮箱发送”中修改；未配置时不会发送邮件。",
            bg=theme.bubble_fill,
            fg=theme.menu_fg,
            font=("Microsoft YaHei UI", 9),
            anchor="w",
            justify="left",
            wraplength=360,
        ).pack(fill="x", pady=(2, 0))
        email_targets_row = tk.Frame(email_box, bg=theme.bubble_fill)
        tk.Label(
            email_targets_row,
            text="收件邮箱",
            bg=theme.bubble_fill,
            fg=theme.bubble_text,
            font=("Microsoft YaHei UI", 9, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(8, 4))
        email_targets_combo = ttk.Combobox(
            email_targets_row,
            textvariable=email_targets_var,
            values=email_history,
            state="normal",
            width=38,
            font=("Microsoft YaHei UI", 9),
        )
        try:
            ttk.Style(window).configure(
                "Warm.TCombobox",
                fieldbackground=INPUT_FIELD_BG,
                background=INPUT_FIELD_PANEL_BG,
                foreground=theme.menu_fg,
                borderwidth=0,
            )
            email_targets_combo.configure(style="Warm.TCombobox")
        except tk.TclError:
            pass
        email_targets_combo.pack(fill="x")
        add_email_row = tk.Frame(email_targets_row, bg=theme.bubble_fill)
        add_email_row.pack(fill="x", pady=(6, 0))
        single_email_entry = tk.Entry(
            add_email_row,
            textvariable=single_email_var,
            relief="flat",
            bd=0,
            bg=INPUT_FIELD_BG,
            fg=theme.menu_fg,
            insertbackground=INPUT_FIELD_BG,
            font=("Microsoft YaHei UI", 9),
        )
        style_input_field(single_email_entry, bg=INPUT_FIELD_BG, caret=INPUT_CARET_COLOR)
        single_email_entry.pack(side="left", fill="x", expand=True, ipady=6)

        def add_single_email():
            value = single_email_var.get().strip()
            if not value:
                helper_var.set("先输入一个收件邮箱，再点击添加。")
                single_email_entry.focus_set()
                return
            if ";" in value or "；" in value or "," in value or "，" in value:
                helper_var.set("单个添加一次只填一个邮箱；批量添加请直接在上方用 ; 隔开。")
                single_email_entry.focus_set()
                return
            if not self.is_valid_email(value):
                helper_var.set(f"邮箱格式不对：{value}")
                single_email_entry.focus_set()
                return
            current = self.parse_email_targets(email_targets_var.get())
            if value.lower() not in {item.lower() for item in current}:
                current.append(value)
            email_targets_var.set(";".join(current))
            single_email_var.set("")
            helper_var.set("已添加收件邮箱，保存时会再次校验格式。")
            format_preview()
            single_email_entry.focus_set()

        tk.Button(
            add_email_row,
            text="添加",
            command=add_single_email,
            relief="flat",
            bd=0,
            bg=theme.menu_active_bg,
            fg=theme.menu_active_fg,
            padx=12,
            pady=6,
            font=("Microsoft YaHei UI", 9, "bold"),
            cursor="hand2",
        ).pack(side="left", padx=(6, 0))
        tk.Label(
            email_targets_row,
            text="首选在下面一次添加一个邮箱；也可以在上方批量输入，用 ; 隔开。保存时会校验全部邮箱格式。",
            bg=theme.bubble_fill,
            fg=theme.menu_fg,
            font=("Microsoft YaHei UI", 8),
            justify="left",
            anchor="w",
            wraplength=320,
        ).pack(fill="x", pady=(4, 0))

        tk.Label(
            weekday_panel,
            text="选择提醒日",
            bg=theme.bubble_fill,
            fg=theme.bubble_text,
            font=("Microsoft YaHei UI", 9, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(0, 6))
        weekday_row = tk.Frame(weekday_panel, bg=theme.bubble_fill)
        weekday_row.pack(fill="x")
        weekday_labels = {1: "一", 2: "二", 3: "三", 4: "四", 5: "五", 6: "六", 7: "日"}

        def refresh_weekday_buttons():
            for day, button in weekday_buttons.items():
                active = weekday_vars[day].get()
                button.configure(
                    bg=theme.menu_active_bg if active else BUTTON_FIELD_BG,
                    fg=theme.menu_active_fg if active else theme.menu_fg,
                    activebackground=theme.menu_active_bg if active else BUTTON_FIELD_HOVER_BG,
                    activeforeground=theme.menu_active_fg if active else theme.menu_fg,
                )
            format_preview()

        def toggle_weekday(day):
            currently_selected = [key for key, var in weekday_vars.items() if var.get()]
            if weekday_vars[day].get() and len(currently_selected) == 1:
                helper_var.set("每周提醒至少要保留一天。")
                return
            weekday_vars[day].set(not weekday_vars[day].get())
            helper_var.set("每周提醒可以勾选多个日期，至少会保留一天。")
            refresh_weekday_buttons()

        for day in range(1, 8):
            button = tk.Button(
                weekday_row,
                text=weekday_labels[day],
                command=lambda value=day: toggle_weekday(value),
                relief="flat",
                bd=0,
                width=3,
                padx=0,
                pady=6,
                font=("Microsoft YaHei UI", 10, "bold"),
                cursor="hand2",
            )
            button.pack(side="left", padx=(0, 6))
            weekday_buttons[day] = button

        tk.Label(
            date_panel,
            text="提醒日期",
            bg=theme.bubble_fill,
            fg=theme.bubble_text,
            font=("Microsoft YaHei UI", 9, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(0, 6))
        once_row = tk.Frame(date_panel, bg=theme.bubble_fill)
        once_row.pack(fill="x")
        date_entry = tk.Entry(
            date_panel,
            textvariable=date_var,
            width=18,
            relief="flat",
            bd=0,
            bg=INPUT_FIELD_BG,
            fg=theme.menu_fg,
            insertbackground=INPUT_FIELD_BG,
            font=("Microsoft YaHei UI", 10),
            justify="left",
        )
        style_input_field(date_entry, bg=INPUT_FIELD_BG, caret=INPUT_CARET_COLOR)
        date_entry.pack(fill="x", ipady=7)

        helper = tk.Label(
            form,
            textvariable=helper_var,
            bg=theme.bubble_fill,
            fg=theme.menu_fg,
            font=("Microsoft YaHei UI", 9),
            justify="left",
            anchor="w",
            wraplength=360,
        )
        helper.pack(fill="x", pady=(10, 0))

        tk.Label(
            preview_box,
            text="提醒预览",
            bg=theme.menu_bg,
            fg=theme.bubble_text,
            font=("Microsoft YaHei UI", 9, "bold"),
            anchor="w",
        ).pack(fill="x")
        tk.Label(
            preview_box,
            textvariable=preview_var,
            bg=theme.menu_bg,
            fg=theme.menu_fg,
            font=("Microsoft YaHei UI", 9),
            justify="left",
            anchor="w",
            wraplength=300,
        ).pack(fill="x", pady=(6, 6))
        preview_wrap = tk.Frame(preview_box, bg=PREVIEW_FIELD_BG, height=370)
        preview_wrap.pack(fill="both", expand=True)
        preview_wrap.pack_propagate(False)
        preview_text = tk.Text(
            preview_wrap,
            width=38,
            height=14,
            wrap="word",
            relief="flat",
            bd=0,
            bg=PREVIEW_FIELD_BG,
            fg=theme.menu_fg,
            font=("Microsoft YaHei UI", 10),
            padx=10,
            pady=10,
            highlightthickness=0,
            takefocus=0,
            cursor="arrow",
        )
        style_preview_text(preview_text, bg=PREVIEW_FIELD_BG)
        preview_scroll = tk.Scrollbar(preview_wrap, orient="vertical", command=preview_text.yview)
        preview_text.configure(yscrollcommand=preview_scroll.set)
        preview_text.pack(side="left", fill="both", expand=True)
        preview_scroll.pack(side="right", fill="y")
        make_display_tree_passive(preview_box)

        buttons = tk.Frame(card, bg=theme.bubble_fill)
        buttons.pack(fill="x", pady=(14, 0))

        def submit():
            memo_text = editor.get("1.0", "end-1c").strip()
            if not memo_text and not file_paths:
                helper_var.set("先写下要提醒的内容，或者添加至少一个附件，再保存。")
                editor.focus_set()
                return
            stored_files = self.store_memo_files(
                self.unique_image_paths(self.markdown_image_paths(memo_text) + self.markdown_file_paths(memo_text) + file_paths)
            )
            memo = {
                "id": initial_memo.get("id") or str(int(time.time() * 1000)),
                "text": memo_text,
                "time": f"{int(hour_var.get() or 0) % 24:02d}:{int(minute_var.get() or 0) % 60:02d}",
                "repeat": repeat_var.get(),
                "enabled": initial_memo.get("enabled", True),
                "email_enabled": bool(email_enabled_var.get()),
                "email_html_enabled": bool(email_enabled_var.get() and email_html_enabled_var.get()),
            }
            if stored_files:
                memo["files"] = stored_files
                image_files = [path for path in stored_files if Path(path).suffix.lower() in MEMO_IMAGE_EXTS]
                if image_files:
                    memo["images"] = image_files
            if email_enabled_var.get():
                if not self.email_configured():
                    helper_var.set("还没有配置发件邮箱，请先到“设置 -> 配置邮箱发送”填写发件邮箱和授权码。")
                    return
                ok, targets, error = self.validate_email_targets(email_targets_var.get())
                if not ok:
                    helper_var.set(error)
                    email_targets_combo.focus_set()
                    return
                normalized_targets = self.normalize_email_targets(";".join(targets))
                memo["email_targets"] = normalized_targets
                self.remember_email_targets(normalized_targets)
            if repeat_var.get() == "每周":
                memo["weekdays"] = selected_weekdays()
            elif repeat_var.get() == "一次":
                try:
                    candidate = date_var.get().strip()
                    datetime.strptime(candidate, "%Y-%m-%d")
                except (TypeError, ValueError):
                    helper_var.set("日期格式不对，请写成 YYYY-MM-DD。")
                    date_entry.focus_set()
                    return
                memo["date"] = candidate
            result["memo"] = memo
            window.destroy()

        def cancel():
            window.destroy()

        tk.Button(
            buttons,
            text="保存提醒",
            command=submit,
            relief="flat",
            bd=0,
            bg=theme.menu_active_bg,
            fg=theme.menu_active_fg,
            padx=18,
            pady=8,
            font=("Microsoft YaHei UI", 10, "bold"),
            cursor="hand2",
        ).pack(side="right")
        tk.Button(
            buttons,
            text="取消",
            command=cancel,
            relief="flat",
            bd=0,
            bg=field_palette["button_bg"],
            fg=theme.menu_fg,
            padx=16,
            pady=8,
            font=("Microsoft YaHei UI", 10),
            cursor="hand2",
        ).pack(side="right", padx=(0, 8))

        def event_direction(event):
            direction = getattr(event, "delta", 0)
            if direction:
                return 1 if direction > 0 else -1
            return 1 if getattr(event, "num", 0) == 4 else -1

        def adjust_time_value(var, minimum, maximum, event):
            try:
                value = int(var.get() or minimum)
            except (TypeError, ValueError):
                value = minimum
            value += event_direction(event)
            if value > maximum:
                value = minimum
            elif value < minimum:
                value = maximum
            var.set(f"{value:02d}")
            format_preview()
            return "break"

        def adjust_date_value(event):
            try:
                current = datetime.strptime(date_var.get().strip(), "%Y-%m-%d")
            except (TypeError, ValueError):
                current = now
            current += timedelta(days=event_direction(event))
            date_var.set(current.strftime("%Y-%m-%d"))
            format_preview()
            return "break"

        def bind_wheel(widget, handler):
            widget.bind("<MouseWheel>", handler)
            widget.bind("<Button-4>", handler)
            widget.bind("<Button-5>", handler)

        bind_wheel(hour_box, lambda event: adjust_time_value(hour_var, 0, 23, event))
        bind_wheel(hour_entry, lambda event: adjust_time_value(hour_var, 0, 23, event))
        bind_wheel(minute_box, lambda event: adjust_time_value(minute_var, 0, 59, event))
        bind_wheel(minute_entry, lambda event: adjust_time_value(minute_var, 0, 59, event))
        bind_wheel(date_entry, adjust_date_value)
        hour_entry.bind("<KeyRelease>", lambda event: format_preview())
        hour_entry.bind("<FocusOut>", lambda event: format_preview())
        minute_entry.bind("<KeyRelease>", lambda event: format_preview())
        minute_entry.bind("<FocusOut>", lambda event: format_preview())
        date_entry.bind("<KeyRelease>", lambda event: format_preview())
        date_entry.bind("<FocusOut>", lambda event: format_preview())
        email_targets_combo.bind("<<ComboboxSelected>>", lambda event: format_preview())
        single_email_entry.bind("<Return>", lambda event: (add_single_email(), "break")[1])
        repeat_var.trace_add("write", lambda *_: refresh_repeat_panels())
        email_targets_var.trace_add("write", lambda *_: format_preview())
        date_var.trace_add("write", lambda *_: format_preview())

        def refresh_email_fields():
            if email_enabled_var.get():
                email_html_check.pack(fill="x", pady=(2, 0))
                email_targets_row.pack(fill="x", pady=(6, 0))
            else:
                email_html_check.pack_forget()
                email_targets_row.pack_forget()
            format_preview()

        def on_editor_change(event=None):
            if editor.edit_modified():
                format_preview()
                editor.edit_modified(False)

        editor.bind("<<Modified>>", on_editor_change)
        editor.bind("<Control-b>", lambda event: (self.wrap_text_selection(editor, "**", "**", "重点") or True) and "break")
        editor.bind("<Control-i>", lambda event: (self.wrap_text_selection(editor, "*", "*", "强调") or True) and "break")

        window.protocol("WM_DELETE_WINDOW", cancel)
        refresh_weekday_buttons()
        refresh_repeat_panels()
        refresh_email_fields()
        refresh_file_list()
        format_preview()
        use_arrow_cursor_outside_inputs(window)
        window.after_idle(lambda: (window.lift(), editor.focus_force()))
        self.root.wait_window(window)
        return result["memo"]

    def ask_time_with_wheel(self):
        field_palette = themed_field_palette(self.character.theme)
        input_bg = field_palette["input_bg"]
        caret = field_palette["caret"]
        window = tk.Toplevel(self.root)
        window.title("选择提醒时间")
        window.attributes("-topmost", True)
        window.resizable(False, False)
        window.transient(self.root)
        window.grab_set()
        suppress_display_caret_outside_entries(window)

        now = datetime.now()
        hour_var = tk.StringVar(value=f"{now.hour:02d}")
        minute_var = tk.StringVar(value=f"{now.minute:02d}")
        result = {"time": None}

        tk.Label(window, text="滚动鼠标滚轮调整时间").grid(
            row=0, column=0, columnspan=3, padx=12, pady=(12, 4)
        )
        hour_spin = tk.Spinbox(
            window,
            from_=0,
            to=23,
            wrap=True,
            width=4,
            textvariable=hour_var,
            format="%02.0f",
            justify="center",
            bg=input_bg,
            insertbackground=caret,
            insertwidth=2,
            relief="flat",
            bd=0,
        )
        minute_spin = tk.Spinbox(
            window,
            from_=0,
            to=59,
            wrap=True,
            width=4,
            textvariable=minute_var,
            format="%02.0f",
            justify="center",
            bg=input_bg,
            insertbackground=caret,
            insertwidth=2,
            relief="flat",
            bd=0,
        )
        style_input_field(hour_spin, bg=input_bg, caret=caret)
        style_input_field(minute_spin, bg=input_bg, caret=caret)
        hour_spin.grid(row=1, column=0, padx=(12, 4), pady=8)
        tk.Label(window, text=":").grid(row=1, column=1)
        minute_spin.grid(row=1, column=2, padx=(4, 12), pady=8)

        def normalize_time():
            try:
                hour = int(hour_var.get() or 0) % 24
                minute = int(minute_var.get() or 0) % 60
            except ValueError:
                hour = now.hour
                minute = now.minute
            return f"{hour:02d}:{minute:02d}"

        def apply_time():
            result["time"] = normalize_time()
            window.destroy()

        def cancel():
            window.destroy()

        def wheel_spin(spinbox, event):
            direction = getattr(event, "delta", 0)
            if not direction:
                direction = 1 if getattr(event, "num", 0) == 4 else -1
            spinbox.invoke("buttonup" if direction > 0 else "buttondown")
            return "break"

        for spinbox in (hour_spin, minute_spin):
            spinbox.bind("<MouseWheel>", lambda event, s=spinbox: wheel_spin(s, event))
            spinbox.bind("<Button-4>", lambda event, s=spinbox: wheel_spin(s, event))
            spinbox.bind("<Button-5>", lambda event, s=spinbox: wheel_spin(s, event))

        buttons = tk.Frame(window)
        buttons.grid(row=2, column=0, columnspan=3, pady=(0, 12))
        tk.Button(buttons, text="确定", command=apply_time, width=8).pack(side=tk.LEFT, padx=4)
        tk.Button(buttons, text="取消", command=cancel, width=8).pack(side=tk.LEFT, padx=4)

        window.protocol("WM_DELETE_WINDOW", cancel)
        window.after_idle(lambda: (window.lift(), hour_spin.focus_force()))
        self.root.wait_window(window)
        return result["time"]

    def parse_weekdays(self, value):
        weekdays = []
        for part in (value or "").replace("，", ",").split(","):
            part = part.strip()
            if part.isdigit():
                day = int(part)
                if 1 <= day <= 7:
                    weekdays.append(day)
        return weekdays or [datetime.now().isoweekday()]

    def show_memos(self):
        def sorted_visible_memos():
            def memo_time_key(memo):
                target = parse_hhmm(memo.get("time"))
                if target is None:
                    return (24, 0, str(memo.get("id", "")))
                return (target.hour, target.minute, str(memo.get("id", "")))

            return sorted(
                [memo for memo in self.settings.get("memos", []) if memo.get("enabled", True)],
                key=memo_time_key,
            )

        memos = sorted_visible_memos()
        if not memos:
            self.say("还没有备忘录", 1800)
            return
        window = tk.Toplevel(self.root)
        window.title("备忘录")
        window.attributes("-topmost", True)
        window.configure(bg=self.character.theme.menu_bg)
        window.resizable(False, False)
        make_display_widget_passive(window)
        suppress_display_caret(window)

        theme = self.character.theme
        field_palette = themed_field_palette(theme)
        PREVIEW_FIELD_BG = field_palette["preview_bg"]
        active_row_bg = field_palette["active_row_bg"]
        disabled_bg = field_palette["disabled_bg"]
        disabled_fg = field_palette["disabled_fg"]
        shell = tk.Frame(
            window,
            bg=theme.bubble_fill,
            highlightbackground=theme.bubble_outline,
            highlightthickness=1,
            bd=0,
            padx=12,
            pady=12,
        )
        shell.pack(padx=12, pady=12)

        content = tk.Frame(shell, bg=theme.bubble_fill)
        content.pack(fill="both")

        left = tk.Frame(content, bg=theme.bubble_fill)
        left.pack(side="left", fill="y")
        right = tk.Frame(content, bg=theme.menu_bg, padx=12, pady=12)
        right.pack(side="left", fill="both", expand=True, padx=(12, 0))

        tk.Label(
            left,
            text="备忘录列表",
            bg=theme.bubble_fill,
            fg=theme.bubble_text,
            font=("Microsoft YaHei UI", 10, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(0, 6))

        list_wrap = tk.Frame(left, bg=PREVIEW_FIELD_BG, height=420, width=280)
        list_wrap.pack(fill="both")
        list_wrap.pack_propagate(False)
        list_canvas = tk.Canvas(
            list_wrap,
            bg=PREVIEW_FIELD_BG,
            highlightthickness=0,
            bd=0,
        )
        list_rows = tk.Frame(list_canvas, bg=PREVIEW_FIELD_BG)
        list_scroll = tk.Scrollbar(list_wrap, orient="vertical", command=list_canvas.yview)
        rows_window = list_canvas.create_window((0, 0), window=list_rows, anchor="nw")
        list_canvas.configure(yscrollcommand=list_scroll.set)
        list_canvas.pack(side="left", fill="both", expand=True)
        list_scroll.pack(side="right", fill="y")

        def sync_list_scrollregion(event=None):
            list_canvas.configure(scrollregion=list_canvas.bbox("all"))

        def sync_rows_width(event):
            list_canvas.itemconfigure(rows_window, width=event.width)

        def on_memo_list_wheel(event):
            bbox = list_canvas.bbox("all")
            if not bbox or bbox[3] <= list_canvas.winfo_height():
                return "break"
            if getattr(event, "num", None) == 4:
                units = -3
            elif getattr(event, "num", None) == 5:
                units = 3
            else:
                delta = getattr(event, "delta", 0)
                units = -3 if delta > 0 else 3
            list_canvas.yview_scroll(units, "units")
            return "break"

        def bind_memo_list_wheel(widget):
            widget.bind("<MouseWheel>", on_memo_list_wheel)
            widget.bind("<Button-4>", on_memo_list_wheel)
            widget.bind("<Button-5>", on_memo_list_wheel)

        list_rows.bind("<Configure>", sync_list_scrollregion)
        list_canvas.bind("<Configure>", sync_rows_width)
        bind_memo_list_wheel(list_wrap)
        bind_memo_list_wheel(list_canvas)
        bind_memo_list_wheel(list_rows)
        bind_memo_list_wheel(list_scroll)

        tk.Label(
            right,
            text="内容详情",
            bg=theme.menu_bg,
            fg=theme.bubble_text,
            font=("Microsoft YaHei UI", 10, "bold"),
            anchor="w",
        ).pack(fill="x")
        meta_var = tk.StringVar()
        email_var = tk.StringVar()
        tk.Label(
            right,
            textvariable=meta_var,
            bg=theme.menu_bg,
            fg=theme.menu_fg,
            font=("Microsoft YaHei UI", 9),
            justify="left",
            anchor="w",
            wraplength=320,
        ).pack(fill="x", pady=(6, 2))
        tk.Label(
            right,
            textvariable=email_var,
            bg=theme.menu_bg,
            fg=theme.menu_fg,
            font=("Microsoft YaHei UI", 9),
            justify="left",
            anchor="w",
            wraplength=320,
        ).pack(fill="x", pady=(0, 8))

        preview_wrap = tk.Frame(right, bg=PREVIEW_FIELD_BG, height=320, width=360)
        preview_wrap.pack(fill="both", expand=True)
        preview_wrap.pack_propagate(False)
        preview_text = tk.Text(
            preview_wrap,
            width=42,
            height=14,
            wrap="word",
            relief="flat",
            bd=0,
            bg=PREVIEW_FIELD_BG,
            fg=theme.menu_fg,
            font=("Microsoft YaHei UI", 10),
            padx=10,
            pady=10,
            highlightthickness=0,
            takefocus=0,
            cursor="arrow",
        )
        style_preview_text(preview_text, bg=PREVIEW_FIELD_BG)
        preview_scroll = tk.Scrollbar(preview_wrap, orient="vertical", command=preview_text.yview)
        preview_text.configure(yscrollcommand=preview_scroll.set)
        preview_text.pack(side="left", fill="both", expand=True)
        preview_scroll.pack(side="right", fill="y")
        make_display_tree_passive(right)
        memo_check_vars = {}
        memo_row_widgets = []
        current_index = {"value": 0}
        edit_button_ref = {"widget": None}

        def render_selected(index):
            if index < 0 or index >= len(memos):
                return
            current_index["value"] = index
            refresh_row_styles()
            memo = memos[index]
            meta_var.set(f"时间：{self.format_memo_repeat_text(memo)}\n日期/时刻：{memo.get('time', '')}")
            targets = self.parse_email_targets(memo.get("email_targets", ""))
            if self.memo_email_enabled(memo) and targets:
                email_var.set("邮箱提醒：已启用\n收件人：" + "\n".join(targets))
            else:
                email_var.set("邮箱提醒：未启用")
            self.render_markdown(preview_text, memo.get("text", ""))
            self.render_memo_images(preview_text, self.memo_extra_image_paths(memo), max_width=320, max_height=190)

        def refresh_row_styles():
            for index, row in enumerate(memo_row_widgets):
                active = index == current_index["value"]
                memo_id = memos[index].get("id") if index < len(memos) else None
                checked = bool(memo_check_vars.get(memo_id) and memo_check_vars[memo_id].get())
                row_bg = theme.menu_active_bg if checked else (active_row_bg if active else PREVIEW_FIELD_BG)
                for child in row.winfo_children():
                    child.configure(bg=row_bg)
                    if isinstance(child, tk.Checkbutton):
                        child.configure(activebackground=row_bg, selectcolor=row_bg)
                row.configure(bg=row_bg)
            refresh_bulk_action_buttons()

        def refresh_bulk_action_buttons():
            button = edit_button_ref.get("widget")
            if button is None:
                return
            checked_count = len(checked_memo_ids())
            if checked_count == 1:
                button.configure(
                    state="normal",
                    bg=theme.menu_active_bg,
                    fg=theme.menu_active_fg,
                    cursor="hand2",
                )
            else:
                button.configure(
                    state="disabled",
                    bg=disabled_bg,
                    fg=disabled_fg,
                    cursor="arrow",
                )

        def checked_memo_ids():
            return {
                memo_id
                for memo_id, var in memo_check_vars.items()
                if var.get()
            }

        def set_all_memo_checks(value):
            for var in memo_check_vars.values():
                var.set(value)
            refresh_row_styles()

        def toggle_memo_check(index):
            if index < 0 or index >= len(memos):
                return
            memo_id = memos[index].get("id")
            var = memo_check_vars.get(memo_id)
            if var is not None:
                var.set(not var.get())
            render_selected(index)

        def build_memo_rows(checked_ids=None):
            checked_ids = checked_ids or set()
            memo_check_vars.clear()
            memo_row_widgets.clear()
            for child in list_rows.winfo_children():
                child.destroy()
            for index, memo in enumerate(memos):
                memo_id = memo.get("id")
                var = tk.BooleanVar(value=memo_id in checked_ids)
                var.trace_add("write", lambda *_: refresh_row_styles())
                memo_check_vars[memo_id] = var
                row = tk.Frame(list_rows, bg=PREVIEW_FIELD_BG)
                row.pack(fill="x", padx=4, pady=(3, 0))
                check = tk.Checkbutton(
                    row,
                    variable=var,
                    command=lambda value=index: render_selected(value),
                    bg=PREVIEW_FIELD_BG,
                    activebackground=theme.menu_active_bg,
                    selectcolor=theme.menu_bg,
                    relief="flat",
                    bd=0,
                    highlightthickness=0,
                    cursor="hand2",
                )
                check.pack(side="left", padx=(2, 2))
                memo_button = tk.Button(
                    row,
                    text=self.describe_memo(memo),
                    command=lambda value=index: render_selected(value),
                    relief="flat",
                    bd=0,
                    bg=PREVIEW_FIELD_BG,
                    fg=theme.menu_fg,
                    anchor="w",
                    justify="left",
                    wraplength=218,
                    font=("Microsoft YaHei UI", 9),
                    cursor="hand2",
                )
                memo_button.pack(side="left", fill="x", expand=True, padx=(0, 6), pady=8)
                bind_memo_list_wheel(row)
                bind_memo_list_wheel(check)
                bind_memo_list_wheel(memo_button)
                row.bind("<Button-1>", lambda event, value=index: render_selected(value))
                memo_row_widgets.append(row)
            sync_list_scrollregion()
            refresh_row_styles()
            make_display_tree_passive(shell)

        def refresh_memo_list(selected_id=None):
            checked_ids = checked_memo_ids()
            memos[:] = sorted_visible_memos()
            selected_index = 0
            for index, memo in enumerate(memos):
                if selected_id is not None and memo.get("id") == selected_id:
                    selected_index = index
            current_index["value"] = selected_index
            build_memo_rows(checked_ids)
            if memos:
                render_selected(selected_index)
            else:
                meta_var.set("")
                email_var.set("")
                self.render_markdown(preview_text, "")
                self.render_memo_images(preview_text, [], max_width=320, max_height=190)

        def edit_selected():
            target_ids = checked_memo_ids()
            if len(target_ids) != 1:
                self.say("只能勾选一条备忘录来修改", 1600)
                return
            target_id = next(iter(target_ids))
            target = next((memo for memo in memos if memo.get("id") == target_id), None)
            if target is None:
                return
            updated = self.open_memo_editor(target.copy(), parent=window)
            if not updated:
                return
            for index, memo in enumerate(self.settings.get("memos", [])):
                if memo.get("id") == target.get("id"):
                    self.settings["memos"][index] = updated
                    break
            save_settings(self.settings)
            refresh_memo_list(updated.get("id"))
            self.say("备忘录改好了", 1600)

        def delete_selected():
            target_ids = checked_memo_ids()
            if not target_ids:
                self.say("先勾选要删除的备忘录", 1600)
                return
            deleted_count = len(target_ids)
            next_index = min(int(current_index["value"]), max(0, len(memos) - deleted_count - 1))
            for memo in self.settings.get("memos", []):
                if memo.get("id") in target_ids:
                    memo["enabled"] = False
            save_settings(self.settings)
            current_index["value"] = next_index
            refresh_memo_list()
            if memos:
                render_selected(next_index)
            self.say(f"删掉了 {deleted_count} 条备忘录", 1600)

        buttons = tk.Frame(shell, bg=theme.bubble_fill)
        buttons.pack(fill="x", pady=(12, 0))
        tk.Button(
            buttons,
            text="全选",
            command=lambda: set_all_memo_checks(True),
            relief="flat",
            bd=0,
            bg=field_palette["button_bg"],
            fg=theme.menu_fg,
            padx=14,
            pady=8,
            font=("Microsoft YaHei UI", 9),
            cursor="hand2",
        ).pack(side="left")
        tk.Button(
            buttons,
            text="全不选",
            command=lambda: set_all_memo_checks(False),
            relief="flat",
            bd=0,
            bg=field_palette["button_bg"],
            fg=theme.menu_fg,
            padx=14,
            pady=8,
            font=("Microsoft YaHei UI", 9),
            cursor="hand2",
        ).pack(side="left", padx=(8, 0))
        tk.Button(
            buttons,
            text="删除选中",
            command=delete_selected,
            relief="flat",
            bd=0,
            bg=field_palette["button_hover_bg"],
            fg=theme.menu_fg,
            padx=14,
            pady=8,
            font=("Microsoft YaHei UI", 9, "bold"),
            cursor="hand2",
        ).pack(side="right")
        edit_button = tk.Button(
            buttons,
            text="修改选中",
            command=edit_selected,
            relief="flat",
            bd=0,
            bg=theme.menu_active_bg,
            fg=theme.menu_active_fg,
            padx=14,
            pady=8,
            font=("Microsoft YaHei UI", 9, "bold"),
            cursor="hand2",
        )
        edit_button.pack(side="right", padx=(0, 8))
        edit_button_ref["widget"] = edit_button
        tk.Button(
            buttons,
            text="关闭",
            command=window.destroy,
            relief="flat",
            bd=0,
            bg=field_palette["button_bg"],
            fg=theme.menu_fg,
            padx=14,
            pady=8,
            font=("Microsoft YaHei UI", 9),
            cursor="hand2",
        ).pack(side="right", padx=(0, 8))

        build_memo_rows()
        if memos:
            render_selected(0)
        use_arrow_cursor_outside_inputs(window)
        focus_without_visible_caret(window, theme.menu_bg)

    def describe_memo(self, memo):
        repeat = self.format_memo_repeat_text(memo)
        summary = self.markdown_plain_text(memo.get("text", "")) or "空白备忘录"
        targets = self.parse_email_targets(memo.get("email_targets", ""))
        file_count = len(self.memo_file_paths(memo))
        lines = [
            f"时间：{repeat} {memo.get('time', '')}".strip(),
            f"内容：{summary}",
            f"邮箱：{'已启用 ' + str(len(targets)) + ' 个收件人' if self.memo_email_enabled(memo) and targets else '未启用'}",
        ]
        if file_count:
            lines.append(f"附件：{file_count} 个")
        return "\n".join(lines)

    def maybe_memo_reminders(self):
        now = datetime.now()
        for memo in self.settings.get("memos", []):
            if not memo.get("enabled", True):
                continue
            target = parse_hhmm(memo.get("time"))
            if not target:
                continue
            if not self.memo_matches_today(memo, now):
                continue
            occurrence = (now.date().isoformat(), memo.get("id"))
            if occurrence in self.memo_reminded:
                continue
            target_dt = now.replace(hour=target.hour, minute=target.minute, second=0, microsecond=0)
            if target_dt <= now < target_dt + timedelta(minutes=3):
                self.memo_reminded.add(occurrence)
                self.start_memo_reminder(memo)
                return

    def memo_matches_today(self, memo, now):
        repeat = memo.get("repeat", "每天")
        if "一次" in repeat:
            return memo.get("date") == now.date().isoformat()
        if "每天" in repeat:
            return True
        if "周" in repeat:
            return now.isoweekday() in memo.get("weekdays", [])
        return True

    def start_memo_reminder(self, memo):
        reminder = memo.copy()
        reminder["_email_status_runtime"] = (
            "邮箱提醒未启用"
            if not self.memo_email_enabled(reminder)
            else "准备发送邮箱提醒..."
        )
        self.reminder_memos.append(reminder)
        self.reminder_index = len(self.reminder_memos) - 1
        self.active_reminder = reminder.get("id") or "memo"
        self.set_state("wink")
        self.reaction_until = time.time() + 999999
        self.vx = 0
        self.discard_bubble()
        self.send_memo_email_async(reminder)
        self.show_memo_reminder_window(reminder)

    def current_reminder_memo(self):
        if not self.reminder_memos:
            return None
        self.reminder_index = clamp(self.reminder_index, 0, len(self.reminder_memos) - 1)
        return self.reminder_memos[int(self.reminder_index)]

    def switch_reminder(self, delta):
        if not self.reminder_memos:
            return
        self.reminder_index = (int(self.reminder_index) + delta) % len(self.reminder_memos)
        memo = self.current_reminder_memo()
        self.active_reminder = memo.get("id") or "memo"
        self.show_memo_reminder_window(memo)

    def acknowledge_reminder(self):
        if self.reminder_window:
            try:
                self.reminder_window.destroy()
            except tk.TclError:
                pass
        self.reminder_window = None
        self.reminder_status_var = None
        if self.reminder_memos:
            del self.reminder_memos[int(clamp(self.reminder_index, 0, len(self.reminder_memos) - 1))]
        if self.reminder_memos:
            self.reminder_index = min(int(self.reminder_index), len(self.reminder_memos) - 1)
            memo = self.current_reminder_memo()
            self.active_reminder = memo.get("id") or "memo"
            self.show_memo_reminder_window(memo)
            return
        self.active_reminder = None
        self.reminder_index = 0
        self.reaction_until = time.time()
        self.discard_bubble()
        self.set_bubble_height(BUBBLE_HEIGHT)
        self.set_window_width(self.base_window_width)
        self.say(self.character.memo_ack_message, 1200)

    def show_memo_reminder_window(self, memo):
        theme = self.character.theme
        field_palette = themed_field_palette(theme)
        PREVIEW_FIELD_BG = field_palette["preview_bg"]
        if self.reminder_window:
            try:
                self.reminder_window.destroy()
            except tk.TclError:
                pass
        window = tk.Toplevel(self.root)
        self.reminder_window = window
        self.active_reminder = memo.get("id") or "memo"
        self.reminder_status_var = tk.StringVar(
            value=memo.get(
                "_email_status_runtime",
                "邮箱提醒未启用" if not self.memo_email_enabled(memo) else "准备发送邮箱提醒...",
            )
        )
        window.title("备忘提醒")
        window.attributes("-topmost", True)
        window.resizable(False, False)
        window.transient(self.root)
        window.configure(bg=theme.menu_bg)
        make_display_widget_passive(window)
        suppress_display_caret(window)

        card = tk.Frame(
            window,
            bg=theme.bubble_fill,
            highlightbackground=theme.bubble_outline,
            highlightthickness=1,
            bd=0,
            padx=16,
            pady=16,
        )
        card.pack(padx=12, pady=12)

        tk.Label(
            card,
            text="到提醒时间了",
            bg=theme.bubble_fill,
            fg=theme.bubble_text,
            font=("Microsoft YaHei UI", 13, "bold"),
            anchor="w",
        ).pack(fill="x")
        if len(self.reminder_memos) > 1:
            tk.Label(
                card,
                text=f"还有未确认提醒：当前第 {int(self.reminder_index) + 1} 条 / 共 {len(self.reminder_memos)} 条，可用下方按钮切换。",
                bg=theme.bubble_fill,
                fg="#9a3f2f",
                font=("Microsoft YaHei UI", 10, "bold"),
                anchor="w",
                justify="left",
                wraplength=360,
            ).pack(fill="x", pady=(4, 4))
        tk.Label(
            card,
            text=f"{self.format_memo_repeat_text(memo)}  {memo.get('time', '')}",
            bg=theme.bubble_fill,
            fg=theme.menu_fg,
            font=("Microsoft YaHei UI", 9),
            anchor="w",
        ).pack(fill="x", pady=(4, 10))
        tk.Label(
            card,
            text=(
                f"已向 {'; '.join(self.parse_email_targets(memo.get('email_targets', '')))} 发送邮箱提醒"
                if self.memo_email_enabled(memo) and self.parse_email_targets(memo.get("email_targets", ""))
                else "未启用邮箱提醒"
            ),
            bg=theme.bubble_fill,
            fg=theme.menu_fg,
            font=("Microsoft YaHei UI", 9),
            anchor="w",
        ).pack(fill="x", pady=(0, 10))
        tk.Label(
            card,
            textvariable=self.reminder_status_var,
            bg=theme.bubble_fill,
            fg=theme.menu_fg,
            font=("Microsoft YaHei UI", 9),
            anchor="w",
            justify="left",
            wraplength=360,
        ).pack(fill="x", pady=(0, 10))

        content_wrap = tk.Frame(card, bg=PREVIEW_FIELD_BG, height=208)
        content_wrap.pack(fill="x")
        content_wrap.pack_propagate(False)
        content = tk.Text(
            content_wrap,
            width=38,
            height=9,
            wrap="word",
            relief="flat",
            bd=0,
            bg=PREVIEW_FIELD_BG,
            fg=theme.menu_fg,
            font=("Microsoft YaHei UI", 10),
            padx=10,
            pady=10,
            highlightthickness=0,
            takefocus=0,
            cursor="arrow",
        )
        style_preview_text(content, bg=PREVIEW_FIELD_BG)
        content_scroll = tk.Scrollbar(content_wrap, orient="vertical", command=content.yview)
        content.configure(yscrollcommand=content_scroll.set)
        content.pack(side="left", fill="both", expand=True)
        content_scroll.pack(side="right", fill="y")
        make_display_tree_passive(content_wrap)
        self.render_markdown(content, memo.get("text", ""))
        self.render_memo_images(content, self.memo_extra_image_paths(memo), max_width=320, max_height=160)

        buttons = tk.Frame(card, bg=theme.bubble_fill)
        buttons.pack(fill="x", pady=(12, 0))
        if len(self.reminder_memos) > 1:
            tk.Button(
                buttons,
                text="上一条",
                command=lambda: self.switch_reminder(-1),
                relief="flat",
                bd=0,
                bg=field_palette["button_bg"],
                fg=theme.menu_fg,
                padx=14,
                pady=8,
                font=("Microsoft YaHei UI", 9),
                cursor="hand2",
            ).pack(side="left")
            tk.Button(
                buttons,
                text="下一条",
                command=lambda: self.switch_reminder(1),
                relief="flat",
                bd=0,
                bg=field_palette["button_bg"],
                fg=theme.menu_fg,
                padx=14,
                pady=8,
                font=("Microsoft YaHei UI", 9),
                cursor="hand2",
            ).pack(side="left", padx=(8, 0))
        tk.Button(
            buttons,
            text="知道了",
            command=self.acknowledge_reminder,
            relief="flat",
            bd=0,
            bg=theme.menu_active_bg,
            fg=theme.menu_active_fg,
            padx=16,
            pady=8,
            font=("Microsoft YaHei UI", 10, "bold"),
            cursor="hand2",
        ).pack(side="right")

        window.update_idletasks()
        left, top, right, bottom = self.work_area
        width = window.winfo_width()
        height = window.winfo_height()
        target_x = clamp(int(self.x + self.window_width / 2 - width / 2), left + 8, right - width - 8)
        target_y = int(self.y - height - 12)
        if target_y < top + 8:
            target_y = clamp(int(self.y + self.window_height + 12), top + 8, bottom - height - 8)
        window.geometry(geometry_offset(target_x, target_y))
        window.protocol("WM_DELETE_WINDOW", self.acknowledge_reminder)
        focus_without_visible_caret(window, theme.menu_bg)

    def spawn_food_effect(self, food_key):
        for item in self.food_items:
            self.canvas.delete(item)
        self.food_items = [
            self.canvas.create_image(self.mid_x(), self.ground_y() - 6, image=self.food_images[food_key]),
        ]
        self.root.after(1200, self.clear_food_effect)

    def clear_food_effect(self):
        for item in self.food_items:
            self.canvas.delete(item)
        self.food_items = []

    def update_zzz(self):
        if self.state != "sleep" and self.fun_event_name != "hide":
            self.clear_zzz()
            return

        for item in self.zzz_items:
            self.canvas.delete(item)
        self.zzz_items = []

        base_x = self.mid_x() + 20 * self.scale_ratio + math.sin(self.frame / 18) * 4
        base_y = self.base_bubble_height + 14 * self.scale_ratio
        for i, text in enumerate(["Z", "Z", "Z"]):
            phase = (self.frame + i * 18) % 72
            rise = phase / 72 * 32
            alpha_step = phase / 72
            size = 9 + i * 2
            color = "#7b8fb8" if alpha_step < 0.75 else "#aeb9d4"
            item = self.canvas.create_text(
                base_x + i * 10 + math.sin((self.frame + i * 9) / 7) * 3,
                base_y - rise,
                text=text,
                fill=color,
                font=("Microsoft YaHei UI", size, "bold"),
            )
            self.zzz_items.append(item)

    def clear_zzz(self):
        for item in self.zzz_items:
            self.canvas.delete(item)
        self.zzz_items = []

    def cheer(self, manual=False):
        self.set_state("happy", manual=manual)
        self.happy_until = time.time() + 1.6
        self.reaction_until = self.happy_until
        self.vx = 0
        self.say(self.character.random_cheer_text())

    def make_sound(self, manual=False):
        self.set_state("wink", manual=manual)
        self.reaction_until = time.time() + 1.25
        self.next_meow_time = time.time() + random.uniform(12, 26)
        self.vx = 0
        self.say(self.character.sound_message)

    def react_to_click(self):
        if self.record_pet_click():
            return
        now = time.time()
        if now - self.last_click_feedback_time < CLICK_FEEDBACK_MIN_INTERVAL:
            self.set_state("happy", manual=True)
            self.reaction_until = max(self.reaction_until, now + 0.8)
            return
        self.last_click_feedback_time = now
        if random.random() < 0.28:
            self.make_sound(manual=True)
            return
        self.set_state(random.choice(["happy", "wink", "idle"]), manual=True)
        self.reaction_until = time.time() + 1.6
        self.next_meow_time = time.time() + random.uniform(10, 24)
        self.vx = 0
        self.say(self.character.random_click_text())

    def record_pet_click(self):
        now = time.time()
        self.click_streak = self.click_streak + 1 if now - self.last_click_time <= 2.0 else 1
        self.last_click_time = now
        if self.click_streak <= 10:
            return False
        self.click_streak = 0
        self.trigger_click_surprise()
        return True

    def trigger_click_surprise(self):
        self.clear_surprise_effect()
        self.fun_event_name = "click_surprise"
        self.fun_event_until = time.time() + 4.6
        self.surprise_until = self.fun_event_until
        self.manual_until = max(self.manual_until, self.fun_event_until)
        self.reaction_until = self.fun_event_until
        self.speed_boost_until = time.time() + 12
        self.vx = 0
        self.set_state("love")
        self.say(self.character.surprise_message, 3600)
        self.spawn_surprise_effect()

    def spawn_surprise_effect(self):
        colors = ["#ff7aa8", "#ffd166", "#8ecae6", "#b8f2c8", "#f7aef8"]
        for index in range(18):
            x = random.randint(12, max(12, self.window_width - 12))
            y = random.randint(8, max(18, int(self.bubble_height + 36)))
            if index % 3 == 0:
                item = self.canvas.create_text(
                    x,
                    y,
                    text=random.choice(["★", "♥", "✦"]),
                    fill=random.choice(colors),
                    font=("Microsoft YaHei UI", random.randint(10, 16), "bold"),
                )
            else:
                radius = random.randint(2, 5)
                item = self.canvas.create_oval(
                    x - radius,
                    y - radius,
                    x + radius,
                    y + radius,
                    fill=random.choice(colors),
                    outline="",
                )
            self.surprise_items.append(item)

    def clear_surprise_effect(self):
        for item in self.surprise_items:
            self.canvas.delete(item)
        self.surprise_items = []

    def spawn_level_up_effect(self, levels=1):
        self.clear_level_up_effect()
        self.level_up_until = time.time() + 2.4
        center_x = self.mid_x()
        text = self.canvas.create_text(
            center_x,
            max(20, self.bubble_height + 6),
            text=f"LV UP!  +{levels}",
            fill="#ffd45e",
            font=("Microsoft YaHei UI", 12, "bold"),
        )
        self.level_up_items.append(text)
        star_colors = ["#fff5b8", "#ffe27a", "#ffd45e", "#fff0c9", "#ffe27a"]
        offsets = [(-28, 10), (-14, -2), (0, 12), (16, -4), (30, 8)]
        for index, (dx, dy) in enumerate(offsets):
            item = self.canvas.create_text(
                center_x + dx,
                self.bubble_height + 20 + dy,
                text="✦",
                fill=star_colors[index % len(star_colors)],
                font=("Microsoft YaHei UI", 14, "bold"),
            )
            self.level_up_items.append(item)
        self.say(self.character.level_up(self.pet_name, self.current_progress()["level"]), 2600)

    def update_level_up_effect(self):
        if not self.level_up_items:
            return
        if time.time() > self.level_up_until:
            self.clear_level_up_effect()
            return
        for index, item in enumerate(self.level_up_items):
            drift_x = math.sin((self.frame + index * 7) / 6) * (0.35 if index else 0.15)
            drift_y = -0.26 if self.frame % 2 == 0 else 0.02
            self.canvas.move(item, drift_x, drift_y)

    def clear_level_up_effect(self):
        for item in self.level_up_items:
            self.canvas.delete(item)
        self.level_up_items = []
        self.level_up_until = 0.0

    def trigger_fun_event(self, name=None):
        name = name or random.choice(FUN_EVENTS)
        self.fun_event_name = name
        self.fun_event_until = time.time() + random.uniform(1.6, 3.2)
        self.next_fun_event_time = time.time() + random.uniform(18, 38)
        self.manual_until = max(self.manual_until, self.fun_event_until)
        if name in {"groom", "daydream", "compliment"}:
            self.set_state("wink")
        elif name in {"stretch", "tail_chase"}:
            self.set_state("happy")
        elif name == "hide":
            self.set_state("sleep")
        else:
            self.set_state("idle")
        self.say(self.character.fun_event_text(name), 1400)

    def maybe_think_of_you(self):
        now = time.time()
        if now < self.next_think_of_you_time:
            return False
        self.next_think_of_you_time = now + random.uniform(300, 540)
        if random.random() > 0.35:
            return False
        self.set_state("wink")
        self.reaction_until = now + 1.8
        self.say(self.character.random_think_of_you_text(), 2400)
        return True

    def react_to_food(self, food):
        reaction = food["reaction"]
        self.manual_until = time.time() + 4.5
        self.reaction_until = time.time() + 2.2
        self.vx = 0
        if reaction == "love":
            self.set_state("love", manual=True)
            self.say(food["message"])
        elif reaction == "eat":
            self.set_state("eat", manual=True)
            self.say(food["message"])
        elif reaction == "sleep":
            self.set_state("eat", manual=True)
            self.say(food["message"])
            self.root.after(1600, lambda: self.set_state("sleep", manual=True))
        elif reaction == "spicy":
            self.set_state("spicy", manual=True)
            self.say(food["message"])
        elif reaction == "boost":
            self.speed_boost_until = time.time() + 10
            self.set_state("happy", manual=True)
            self.say(food["message"])
        elif reaction == "drink":
            self.set_state("wink", manual=True)
            self.say(food["message"])
        else:
            self.set_state("happy", manual=True)
            self.say(food["message"])

    def current_speed_factor(self):
        boost = 1.28 if time.time() < self.speed_boost_until else 1.0
        need_factor = min(self.hunger.speed_factor, self.thirst.speed_factor)
        size_factor = self.movement_scale()
        return min(1.35, need_factor * boost * size_factor)

    def maybe_remind_hungry(self):
        now = time.time()
        if now < self.next_hunger_reminder_time:
            return

        hunger = self.hunger.hunger
        if hunger >= 88:
            level = 3
            text = self.character.hungry_text(level, self.pet_name)
            cooldown = 28
        elif hunger >= 72:
            level = 2
            text = self.character.hungry_text(level, self.pet_name)
            cooldown = 42
        elif hunger >= 58:
            level = 1
            text = self.character.hungry_text(level, self.pet_name)
            cooldown = 58
        else:
            if hunger < 45:
                self.last_hunger_reminder_level = 0
            self.next_hunger_reminder_time = now + 10
            return

        if level > self.last_hunger_reminder_level or now >= self.next_hunger_reminder_time:
            self.last_hunger_reminder_level = level
            self.next_hunger_reminder_time = now + cooldown
            self.set_state("wink")
            self.reaction_until = now + 1.4
            self.say(text, 2200)

    def maybe_remind_thirsty(self):
        now = time.time()
        if now < self.next_thirst_reminder_time:
            return

        thirst = self.thirst.thirst
        if thirst >= 88:
            level = 3
            text = self.character.thirsty_text(level, self.pet_name)
            cooldown = 24
        elif thirst >= 72:
            level = 2
            text = self.character.thirsty_text(level, self.pet_name)
            cooldown = 38
        elif thirst >= 58:
            level = 1
            text = self.character.thirsty_text(level, self.pet_name)
            cooldown = 52
        else:
            if thirst < 45:
                self.last_thirst_reminder_level = 0
            self.next_thirst_reminder_time = now + 10
            return

        if level > self.last_thirst_reminder_level or now >= self.next_thirst_reminder_time:
            self.last_thirst_reminder_level = level
            self.next_thirst_reminder_time = now + cooldown
            self.set_state("wink")
            self.reaction_until = now + 1.4
            self.say(text, 2200)

    def maybe_schedule_reminders(self):
        now = datetime.now()
        schedule = self.settings.get("schedule", {})
        reminders = {
            "work_start": "上班时间到啦",
            "lunch_break": "午休时间到啦",
            "breakfast": "早饭时间到啦",
            "lunch": "中饭时间到啦",
            "dinner": "晚饭时间到啦",
            "sleep": "该睡觉啦",
        }

        for key, text in reminders.items():
            target = parse_hhmm(schedule.get(key))
            if target and self.should_fire_time_reminder(now, key, target):
                self.say(self.format_weather_message(text), 4200)
                if key == "sleep":
                    self.set_state("sleep")
                return

        weather_target = parse_hhmm(schedule.get("weather_after_work_start"))
        if weather_target and self.should_fire_time_reminder(now, "weather_after_work_start", weather_target):
            self.say_weather()
            return

        self.maybe_sunset_reminder(now)

    def should_fire_time_reminder(self, now, key, target_time):
        reminder_key = (now.date().isoformat(), key)
        if reminder_key in self.schedule_reminded:
            return False
        target = now.replace(
            hour=target_time.hour,
            minute=target_time.minute,
            second=0,
            microsecond=0,
        )
        if target <= now < target + timedelta(minutes=3):
            self.schedule_reminded.add(reminder_key)
            return True
        return False

    def maybe_sunset_reminder(self, now):
        location, weather, error, ready, refreshing = self.weather_service.snapshot()
        if not ready or not weather:
            return
        sunset_time = parse_sunset_time(weather.get("sunset"))
        if not sunset_time:
            return
        if self.sunset_reminded_date == now.date():
            return
        target = now.replace(
            hour=sunset_time.hour,
            minute=sunset_time.minute,
            second=0,
            microsecond=0,
        )
        if target <= now < target + timedelta(minutes=5):
            self.sunset_reminded_date = now.date()
            self.say(self.format_weather_message("太阳下山啦~"), 4200)

    def say_weather(self, use_cached=False):
        self.say(self.format_weather_message(use_cached=use_cached), 3600)

    def center(self):
        return self.x + self.mid_x(), self.y + self.window_height / 2

    def feet(self):
        return self.x + self.mid_x(), self.y + self.window_height - 10

    def choose_caret_target(self, rect):
        caret_left, caret_top, caret_right, caret_bottom = rect
        area = self.area_for_point((caret_left + caret_right) / 2, (caret_top + caret_bottom) / 2)
        left, top, right, bottom = area
        gap = 34

        target_x = caret_right + gap
        if target_x + self.window_width > right:
            target_x = caret_left - self.window_width - gap

        target_y = caret_bottom + 22
        if target_y + self.window_height > bottom:
            target_y = caret_top - self.window_height - 22

        return (
            clamp(target_x, left, right - self.window_width),
            clamp(target_y, top, bottom - self.window_height),
        )

    def choose_typing_fallback_target(self, mouse):
        mx, my = mouse
        area = self.area_for_point(mx, my)
        left, top, right, bottom = area
        target_x = mx + 42
        if target_x + self.window_width > right:
            target_x = mx - self.window_width - 42
        target_y = my + 36
        if target_y + self.window_height > bottom:
            target_y = my - self.window_height - 36
        return (
            clamp(target_x, left, right - self.window_width),
            clamp(target_y, top, bottom - self.window_height),
        )

    def choose_mouse_target(self, mouse):
        mx, my = mouse
        area = self.area_for_point(mx, my)
        left, top, right, bottom = area
        target_x = mx - self.window_width / 2
        target_y = my - self.window_height + 18
        return (
            clamp(target_x, left, right - self.window_width),
            clamp(target_y, top, bottom - self.window_height),
        )

    def choose_rest_target(self):
        now = time.time()
        center_x, center_y = self.center()
        area = self.area_for_point(center_x, center_y)
        left, top, right, bottom = area
        if self.rest_mode is None or now > self.rest_until:
            if self.hunger.is_very_hungry or self.thirst.is_very_thirsty or random.random() < 0.48:
                self.rest_mode = "corner_sleep"
            else:
                self.rest_mode = "bottom_patrol"
            self.rest_until = now + random.uniform(9, 18)

        if self.rest_mode == "corner_sleep":
            side = left + 20 if self.x < (left + right) / 2 else right - self.window_width - 20
            return (side, bottom - self.window_height - 18)
        return self.choose_wander_target()

    def maybe_start_rift(self, snapshot):
        if not ENABLE_RIFT_EVENT:
            return False
        now = time.time()
        if (
            now < self.next_rift_time
            or self.drag_start
            or snapshot.typing_active
            or now < self.manual_until
            or self.state in {"happy", "eat", "love", "spicy", "wink", "rift"}
        ):
            return False

        self.x, self.y = self.random_window_position_in_area(random.choice(self.work_areas))
        self.place_window()
        self.set_state("rift", manual=True)
        self.manual_until = now + 5.2
        self.reaction_until = now + 5.2
        self.rift_start = now
        self.next_rift_time = now + random.uniform(55, 120)
        self.vx = 0
        self.say(self.character.rift_enter_message, 900)
        return True

    def update_rift_visual(self):
        for item in self.rift_items:
            self.canvas.delete(item)
        self.rift_items = []

        elapsed = time.time() - self.rift_start
        if elapsed > 5.0:
            self.canvas.coords(self.image_item, self.mid_x(), self.image_y())
            self.clear_rift_visual()
            self.set_state("idle")
            self.say(self.character.rift_exit_message, 1200)
            return

        expand = min(1.0, elapsed / 0.8)
        size_scale = self.scale_ratio
        rx = (12 + 34 * expand) * size_scale
        ry = (4 + 10 * expand) * size_scale
        hole_y = self.ground_y() - max(4, int(round(8 * size_scale)))
        self.rift_items.append(
                self.canvas.create_oval(
                self.mid_x() - rx,
                hole_y - ry,
                self.mid_x() + rx,
                hole_y + ry,
                fill="#08080b",
                outline="#4b4b54",
                width=2,
            )
        )
        self.rift_items.append(
                self.canvas.create_oval(
                self.mid_x() - rx * 0.62,
                hole_y - ry * 0.55,
                self.mid_x() + rx * 0.62,
                hole_y + ry * 0.55,
                fill="#191923",
                outline="",
            )
        )
        if elapsed < 2.7:
            mask_top = hole_y + ry * 0.18
            self.rift_items.append(
                self.canvas.create_rectangle(
                    0,
                    mask_top,
                    self.window_width,
                    self.window_height,
                    fill=TRANSPARENT_COLOR,
                    outline="",
                )
            )
        for item in self.rift_items:
            if self.canvas.type(item) == "rectangle":
                self.canvas.tag_raise(item, self.image_item)
            else:
                self.canvas.tag_lower(item, self.image_item)

        if elapsed < 1.0:
            self.canvas.coords(self.image_item, self.mid_x(), self.image_y() + 34 * size_scale)
        elif elapsed < 2.7:
            progress = (elapsed - 1.0) / 1.7
            self.canvas.coords(
                self.image_item,
                self.mid_x(),
                self.image_y() + 34 * size_scale - progress * 34 * size_scale,
            )
        else:
            self.canvas.coords(
                self.image_item,
                self.mid_x() + math.sin(self.frame / 2) * 2 * size_scale,
                self.image_y(),
            )

    def clear_rift_visual(self):
        for item in self.rift_items:
            self.canvas.delete(item)
        self.rift_items = []

    def decide_behavior(self, snapshot):
        now = time.time()
        if self.drag_start:
            return None
        if self.outing_stage:
            return None
        if self.state == "rift":
            return None
        if self.fun_event_name and now > self.fun_event_until:
            if self.fun_event_name == "click_surprise":
                self.clear_surprise_effect()
            self.fun_event_name = None
            self.set_state("idle")
        elif self.fun_event_name:
            return None
        if self.state in {"happy", "eat", "love", "spicy", "wink"} and now > self.reaction_until:
            self.set_state("idle")
        elif self.state in {"happy", "eat", "love", "spicy", "wink"}:
            return None
        if self.maybe_start_rift(snapshot):
            return None
        if self.sleep_locked and self.state == "sleep":
            return None
        if snapshot.typing_active:
            self.rest_mode = None
            self.wander_target = None
            self.say_once("typing", self.character.typing_message, 1200)
            self.set_state("follow_caret")
            if snapshot.caret_rect:
                return self.choose_caret_target(snapshot.caret_rect)
            return self.choose_typing_fallback_target(snapshot.mouse)

        if now < self.manual_until:
            return None

        self.maybe_remind_hungry()
        self.maybe_remind_thirsty()

        mouse_target = self.choose_mouse_target(snapshot.mouse)
        feet_x, feet_y = self.feet()
        near_mouse = distance(feet_x, feet_y, snapshot.mouse[0], snapshot.mouse[1]) < 42
        if (
            snapshot.mouse_idle_seconds >= MOUSE_IDLE_FOLLOW_SECONDS
            and snapshot.mouse_idle_seconds < LONG_IDLE_SECONDS
            and not near_mouse
        ):
            self.rest_mode = None
            self.wander_target = None
            self.set_state("follow_mouse")
            self.last_behavior = "follow_mouse"
            return mouse_target

        if snapshot.mouse_idle_seconds >= LONG_IDLE_SECONDS:
            target = self.choose_rest_target()
            if self.rest_mode == "corner_sleep":
                self.set_state("go_sleep")
                self.last_behavior = "corner_sleep"
                return target
            self.set_state("patrol")
            self.last_behavior = "bottom_patrol"
            return target

        if self.state in {"sleep", "go_sleep"}:
            self.set_state("idle")
            self.wander_target = None
        if now > self.next_meow_time and random.random() < 0.03:
            self.make_sound()
            return None
        if self.maybe_think_of_you():
            return None
        if now > self.next_fun_event_time and random.random() < 0.05:
            self.trigger_fun_event()
            return None
        self.last_behavior = "idle"
        return None

    def move_towards(self, target, base_speed):
        tx, ty = target
        dx = tx - self.x
        dy = ty - self.y
        dist = math.hypot(dx, dy)
        if dist < 2:
            return True
        step = min(dist, base_speed * self.current_speed_factor())
        self.x += dx / dist * step
        self.y += dy / dist * step
        self.facing_left = dx < 0
        return dist < 8

    def update_motion(self, target):
        if self.drag_start:
            return
        if self.update_outing_motion():
            return
        if self.state == "rift":
            self.update_rift_visual()
            self.place_window()
            return
        left, top, right, bottom = self.work_area

        if self.fun_event_name:
            if self.fun_event_name == "click_surprise":
                self.y += math.sin(self.frame / 2.5) * 2.0
                for index, item in enumerate(self.surprise_items):
                    dx = math.sin((self.frame + index * 9) / 5) * 0.8
                    dy = -0.5 if self.frame % 2 == 0 else 0.2
                    self.canvas.move(item, dx, dy)
            elif self.fun_event_name == "tiny_patrol":
                if self.vx == 0:
                    self.vx = random.choice([-1, 1])
                self.x += self.vx * 1.2 * self.current_speed_factor()
                self.y += math.sin(self.frame / 5) * 0.8
                if self.frame % 24 == 0:
                    self.vx *= -1
                self.facing_left = self.vx < 0
            elif self.fun_event_name == "inspect_mouse" and self.last_snapshot:
                self.facing_left = self.last_snapshot.mouse[0] < self.x + self.mid_x()
            elif self.fun_event_name == "tail_chase":
                self.x += math.sin(self.frame / 2.5) * 2.4
                self.y += math.cos(self.frame / 3) * 1.8
            elif self.fun_event_name == "hide":
                self.y += (bottom - self.window_height + 34 - self.y) * 0.08
            elif self.fun_event_name == "keyboard_guard":
                guard_x = right - self.window_width - 24
                guard_y = bottom - self.window_height - 24
                self.move_towards((guard_x, guard_y), 1.8)
            elif self.fun_event_name in {"groom", "stretch", "sniff_food"}:
                self.y += math.sin(self.frame / 4) * 1.2
            self.place_window()
            return

        if target is not None:
            base = 3.3 if self.state == "follow_caret" else 2.2
            arrived = self.move_towards(target, base)
            if arrived and self.state == "go_sleep":
                self.set_state("sleep")
            elif arrived and self.state in {"follow_mouse", "follow_caret"}:
                self.set_state("idle")
            elif arrived and self.state == "patrol":
                self.wander_target = None
            self.place_window()
            return

        if self.state == "patrol":
            if self.vx == 0:
                self.vx = random.choice([-1, 1])
            self.x += self.vx * 2.0 * self.current_speed_factor()
            self.y += (bottom - self.window_height - 18 - self.y) * 0.08
            if self.x <= left + 8:
                self.vx = 1
                self.facing_left = False
            elif self.x >= right - self.window_width - 8:
                self.vx = -1
                self.facing_left = True
        elif self.state == "happy":
            self.y += math.sin(self.frame / 3) * 3.4

        self.place_window()

    def place_window(self, allow_offscreen=False):
        left, top, right, bottom = self.work_area
        if allow_offscreen:
            margin_x = self.window_width + 12
            margin_y = self.window_height + 12
            self.x = clamp(self.x, left - margin_x, right + margin_x)
            self.y = clamp(self.y, top - margin_y, bottom + margin_y)
        else:
            max_x = right - self.window_width
            self.x = left if max_x < left else clamp(self.x, left, max_x)
            max_y = bottom - self.window_height
            self.y = top if max_y < top else clamp(self.y, top, max_y)
        self.window_visible_y = self.y
        set_window_bounds(
            self.root,
            self.x,
            self.y,
            self.window_width,
            self.window_height,
            mode=self.window_layer,
            show=not self.is_closing,
        )

    def set_window_alpha(self, alpha):
        self.window_alpha = clamp(alpha, 0.0, 1.0)
        if sys.platform == "win32":
            self.root.attributes("-alpha", 1.0)
        else:
            self.root.attributes("-alpha", max(0.0, min(0.96, self.window_alpha * 0.96)))

    def cancel_window_animation(self):
        if self.window_anim_after is not None:
            try:
                self.root.after_cancel(self.window_anim_after)
            except tk.TclError:
                pass
            self.window_anim_after = None

    def animate_window(self, start_alpha, end_alpha, start_y, end_y, on_complete=None):
        self.cancel_window_animation()
        steps = max(1, WINDOW_ANIMATION_STEPS)
        delay = max(1, WINDOW_ANIMATION_MS // steps)

        def step(index=0):
            if not self.root.winfo_exists():
                return
            progress = index / steps
            fade_progress = 1 - (1 - progress) * (1 - progress)
            self.set_window_alpha(start_alpha + (end_alpha - start_alpha) * fade_progress)
            self.y = start_y + (end_y - start_y) * fade_progress
            self.place_window(allow_offscreen=True)
            if index >= steps:
                self.window_anim_after = None
                if on_complete:
                    on_complete()
                return
            self.window_anim_after = self.root.after(delay, lambda: step(index + 1))

        step()

    def play_enter_animation(self):
        base_y = self.window_visible_y if self.window_visible_y is not None else self.y
        start_y = base_y + WINDOW_ENTER_OFFSET
        overshoot_y = base_y - max(8, int(WINDOW_ENTER_OFFSET * 0.4))
        self.y = start_y
        self.place_window(allow_offscreen=True)
        self.cancel_window_animation()
        steps = max(1, WINDOW_ANIMATION_STEPS + 2)
        delay = max(1, WINDOW_ANIMATION_MS // steps)

        def step(index=0):
            if not self.root.winfo_exists():
                return
            progress = index / steps
            fade_progress = 1 - (1 - progress) * (1 - progress)
            if progress < 0.72:
                local_progress = progress / 0.72
                eased = 1 - (1 - local_progress) * (1 - local_progress)
                self.y = start_y + (overshoot_y - start_y) * eased
            else:
                local_progress = (progress - 0.72) / 0.28
                eased = 1 - (1 - local_progress) * (1 - local_progress)
                self.y = overshoot_y + (base_y - overshoot_y) * eased
            self.set_window_alpha(fade_progress)
            self.place_window(allow_offscreen=True)
            if index >= steps:
                self.window_anim_after = None
                self.y = base_y
                self.set_window_alpha(1.0)
                self.place_window()
                return
            self.window_anim_after = self.root.after(delay, lambda: step(index + 1))

        step()

    def finish_exit(self):
        self.stop_autoclicker("连点器已停止。")
        self.cancel_window_animation()
        if self.outing_offer_window:
            self.close_outing_offer()
        if self.reminder_window:
            try:
                self.reminder_window.destroy()
            except tk.TclError:
                pass
            self.reminder_window = None
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    def request_exit(self):
        if self.is_closing:
            return
        self.is_closing = True
        self.exit_requested = True
        self.close_outing_offer()
        self.clear_bubble()
        self.cancel_window_animation()
        base_y = self.window_visible_y if self.window_visible_y is not None else self.y
        self.animate_window(
            self.window_alpha,
            0.0,
            self.y,
            base_y + WINDOW_EXIT_OFFSET,
            on_complete=self.finish_exit,
        )

    def animate_sprite(self):
        direction = "_left" if self.facing_left else ""
        moving = self.state in {"patrol", "follow_mouse", "follow_caret", "go_sleep", "outing"}
        if moving:
            stride = max(4, int(8 / self.current_speed_factor()))
            key = f"walk{1 + (self.frame // stride) % 4}{direction}"
        elif self.state == "sleep":
            key = "sleep2" if (self.frame // 18) % 2 else "sleep"
        elif self.state in {"eat", "love", "spicy"}:
            key = self.state
        elif self.state == "wink":
            key = f"wink{direction}"
        elif self.state == "rift":
            key = f"dizzy{direction}" if time.time() - self.rift_start > 2.7 else f"walk{1 + (self.frame // 5) % 4}{direction}"
        elif self.fun_event_name == "tail_chase":
            self.facing_left = (self.frame // 6) % 2 == 0
            key = "happy"
        elif self.fun_event_name == "hide":
            key = "sleep"
        elif self.state == "happy":
            key = "happy"
        else:
            if self.frame % 70 in range(0, 7):
                key = "blink"
            else:
                idle_frames = [f"idle{direction}", "idle2", f"idle3{direction}"]
                key = idle_frames[(self.frame // 22) % len(idle_frames)]
        self.canvas.itemconfigure(self.image_item, image=self.images.get(key, self.images["idle"]))

    def tick(self):
        if self.is_closing:
            return
        self.frame += 1
        self.hunger.update()
        self.thirst.update()
        self.gain_time_progress()
        keep_window_visible(self.root, self.window_layer)
        self.refresh_display_layout()
        snapshot = self.input_monitor.poll()
        self.last_snapshot = snapshot
        if not self.outing_stage and not self.outing_offer_window:
            self.maybe_schedule_reminders()
            self.maybe_memo_reminders()
            self.maybe_day_event_reminders()
            self.maybe_holiday_daily_check()
        target = self.decide_behavior(snapshot)
        self.update_motion(target)
        self.animate_sprite()
        self.update_zzz()
        self.update_level_up_effect()
        self.root.after(TICK_MS, self.tick)

    def run(self):
        self.root.mainloop()


def main():
    parser = argparse.ArgumentParser(description="Windows desktop pet.")
    parser.add_argument("--make-assets", action="store_true", help="Generate pet PNG sprites and exit.")
    parser.add_argument("--force-assets", action="store_true", help="Regenerate sprites before running.")
    args = parser.parse_args()

    if args.make_assets:
        ensure_assets(force=True)
        print(f"Assets written to: {ASSET_DIR}")
        return

    if args.force_assets:
        ensure_assets(force=True)

    instance_guard = acquire_single_instance()
    if not instance_guard:
        if sys.platform == "win32":
            ctypes.windll.user32.MessageBoxW(None, "桌宠已经在运行了。", "77", 0x40)
        return

    try:
        DesktopPet().run()
    finally:
        instance_guard.release()
