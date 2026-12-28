# -*- coding: utf-8 -*-
"""
YaMusic Overlay v3.2 — универсальный игровой мини-плеер для Dota 2
Поддерживаемые сервисы:
- Яндекс Музыка, Spotify, ВК Музыка, YouTube Music, SoundCloud (приложения и браузеры)
Фишки:
- 60 FPS пиксельная бегущая строка (Pillow RGBA со сглаженным затуханием краёв)
- Удобная перемотка трека: широкая зона клика, перетаскивание ползунка с превью времени 01:24 / 02:58 + бинды ±5 сек
- Ссылка и авто-установка F_ckCensor в 1 клик с GitHub прямо из настроек
- Хамелеон (цвет под обложку), Призрачный режим (клики сквозь плеер + Ctrl), Push-to-Talk войс-приглушение, Dota 2 GSI
"""
import asyncio
import concurrent.futures
import ctypes
import datetime
import io
import json
import math
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
import webbrowser
from ctypes import wintypes
from tkinter import filedialog, messagebox

import psutil
from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageTk

from features import (
    APP_GITHUB_RELEASES_URL,
    BROWSER_EXE_LABELS,
    DEDICATED_MUSIC_CLIENT_EXES,
    NON_BROWSER_AUDIO_EXES,
    DotaGSIServer,
    check_app_update,
    detect_active_browser_audio,
    download_and_install_fckcensor,
    download_and_stage_app_update,
    ensure_dota_gsi_installed,
    export_vk_browser_addon,
    extract_cover_accent,
    fetch_synced_lyrics,
    is_browser_playing_music_only,
    is_dota_foreground,
    is_placeholder_media_title,
    is_voice_message_metadata,
    lookup_active_lyric_entry,
    lookup_lyric_line,
    open_app_github_page,
    open_fckcensor_download_page,
    read_browser_vk_or_web_track,
    spawn_self_replace_and_restart,
    trigger_background_like,
    trigger_browser_media_command,
)
from icons import (
    icon_clock,
    icon_gear,
    icon_heart,
    icon_play_pause,
    icon_skip,
    icon_volume,
    make_app_icon,
)

APP_NAME = "DotaOverlay"
APP_TITLE = "Dota Overlay"
APP_VERSION = "3.20"

YANDEX_EXE = "яндекс музыка.exe"
FCK_EXE = "f_ckcensor.exe"

KNOWN_WEB_AND_CLIENT_EXES = (
    "youtube music.exe",
    "youtube-music.exe",
    "ytmdesktop.exe",
    "pear-desktop.exe",
    "soundcloud.exe",
    "vkmusic.exe",
    "vk music.exe",
    "vk.exe",
    "vkplayer.exe",
    "moosic.exe",
    "meridian.exe",
    "firefox.exe",
    "chrome.exe",
    "chromium.exe",
    "browser.exe",
    "yandex.exe",
    "msedge.exe",
    "opera.exe",
    "opera_gx.exe",
    "brave.exe",
    "vivaldi.exe",
    "atom.exe",
    "amigo.exe",
    "uran.exe",
    "arc.exe",
    "thorium.exe",
    "supermium.exe",
    "centbrowser.exe",
    "maxthon.exe",
    "whale.exe",
    "duckduckgo.exe",
    "floorp.exe",
    "librewolf.exe",
    "waterfox.exe",
    "zen.exe",
)

EXCLUDED_GAME_EXES = {
    "dota2.exe", "cs2.exe", "discord.exe", "steam.exe",
    "steamwebhelper.exe", "telegram.exe", "ayugram.exe", "64gram.exe",
    "kotatogram.exe", "unigram.exe", "whatsapp.exe", "viber.exe",
    "obs64.exe", "vlc.exe", "potplayer64.exe", "potplayermini64.exe", "mpv.exe",
}

IGNORED_APPID_KEYWORDS = (
    "telegram",
    "ayugram",
    "64gram",
    "kotatogram",
    "unigram",
    "forkgram",
    "bgram",
    "nicegram",
    "tdesktop",
    "discord",
    "whatsapp",
    "viber",
    "skype",
    "zoom",
    "teams",
    "slack",
    "signal",
    "element",
    "dota",
    "steam",
    "cs2",
    "epicgames",
    "obs",
    "nvidia",
    "geforce",
    "xbox",
    "gamebar",
    "zunevideo",
    "microsoft.photos",
    "vlc",
    "potplayer",
    "mpc-hc",
    "mpc-be",
    "mpv",
    "kmplayer",
    "wmplayer",
    "antigravity",
    "vscode",
)

WEB_APPID_KEYWORDS = (
    "chrome",
    "firefox",
    "msedge",
    "edge",
    "opera",
    "brave",
    "vivaldi",
    "yandex",
    "browser",
    "atom",
    "amigo",
    "arc",
    "thorium",
    "supermium",
    "centbrowser",
    "maxthon",
    "floorp",
    "librewolf",
    "waterfox",
    "zen",
    "vk",
    "moosic",
    "meridian",
)

APPDATA_DIR = os.path.join(os.environ.get("APPDATA", "."), APP_NAME)
CONFIG_PATH = os.path.join(APPDATA_DIR, "config.json")
LOG_PATH = os.path.join(APPDATA_DIR, "log.txt")
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"

IS_WIN11 = sys.getwindowsversion().build >= 22000

ACCENT_PRESETS = [
    ("Яндекс Жёлтый", "#ffcc00"),
    ("Spotify Зелёный", "#1ed760"),
    ("ВК Синий", "#3b82f6"),
    ("YT / Dota Красный", "#ff5252"),
    ("SoundCloud Оранж", "#ff7700"),
    ("Cyber Cyan", "#22d3ee"),
    ("Neon Violet", "#a855f7"),
]

BG_PRESETS = [
    ("Графит", "#15161e", "#262837"),
    ("OLED Чёрный", "#0b0c10", "#1e202b"),
    ("Тёмный индиго", "#111726", "#232e48"),
    ("Обои", "#15161e", "#32384d"),
]

STYLE_MODES = [
    ("compact", "Компактный (с ползунком)"),
    ("mini", "Мини-пилюля (ультра-маленький)"),
    ("hud", "HUD-плашка (только инфо)"),
]

SOURCE_MODES = [
    ("auto", "Авто — все (ЯМ, Spotify, ВК, YT Music, SC)"),
    ("yandex", "Яндекс Музыка (приложение и браузер)"),
    ("spotify", "Spotify (приложение и браузер)"),
    ("web", "Все браузеры (ЯМ / ВК / YT Music / SoundCloud)"),
]

SOURCE_SHORT_NAMES = {
    "yandex": "ЯМ",
    "spotify": "Spotify",
    "ytm": "YT Music",
    "soundcloud": "SC",
    "web": "Плеер",
}

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN = 0x1, 0x2, 0x4, 0x8
MOD_NOREPEAT = 0x4000

DEFAULT_HOTKEYS = {
    "toggle": {"mods": MOD_CONTROL | MOD_SHIFT, "vk": 0x53},      # Ctrl+Shift+S
    "play": {"mods": MOD_CONTROL | MOD_SHIFT, "vk": 0x20},        # Ctrl+Shift+Space
    "prev": {"mods": MOD_CONTROL, "vk": 0x25},                    # Ctrl+Left
    "next": {"mods": MOD_CONTROL, "vk": 0x27},                    # Ctrl+Right
    "seek_back": {"mods": MOD_CONTROL | MOD_ALT, "vk": 0x25},     # Ctrl+Alt+Left (-5 сек)
    "seek_fwd": {"mods": MOD_CONTROL | MOD_ALT, "vk": 0x27},      # Ctrl+Alt+Right (+5 сек)
    "vol_up": {"mods": MOD_CONTROL, "vk": 0x26},                  # Ctrl+Up
    "vol_down": {"mods": MOD_CONTROL, "vk": 0x28},                # Ctrl+Down
    "like": {"mods": MOD_CONTROL | MOD_SHIFT, "vk": 0x4C},        # Ctrl+Shift+L
    "copy_track": {"mods": MOD_CONTROL | MOD_SHIFT, "vk": 0x43},  # Ctrl+Shift+C
    "ghost": {"mods": MOD_CONTROL | MOD_SHIFT, "vk": 0x47},       # Ctrl+Shift+G
    "lyrics": {"mods": MOD_CONTROL | MOD_ALT, "vk": 0x4B},        # Ctrl+Alt+K
    "history": {"mods": MOD_CONTROL | MOD_ALT, "vk": 0x48},       # Ctrl+Alt+H
    "settings": {"mods": MOD_CONTROL | MOD_SHIFT, "vk": 0x30},    # Ctrl+Shift+0
}

HOTKEY_LABELS = [
    ("toggle", "Показать / скрыть плеер"),
    ("play", "Пауза / Воспроизведение"),
    ("prev", "Предыдущий трек"),
    ("next", "Следующий трек"),
    ("seek_back", "Перемотка −5 сек"),
    ("seek_fwd", "Перемотка +5 сек"),
    ("vol_up", "Громкость плеера +"),
    ("vol_down", "Громкость плеера −"),
    ("like", "Лайк текущему треку (♥)"),
    ("copy_track", "Скопировать название трека"),
    ("ghost", "Призрачный режим (клики сквозь)"),
    ("lyrics", "Караоке-текст песни вкл/выкл"),
    ("history", "История последних треков"),
    ("settings", "Открыть настройки"),
]

POSITION_PRESETS = [
    ("top_left", "↖ Левый верх"),
    ("dota_score", "⬆ У счёта Доты"),
    ("top_right", "↗ Правый верх"),
    ("above_minimap", "↙ Над миникартой"),
    ("bottom_right", "↘ Правый низ"),
]

REPEATABLE_ACTIONS = {"vol_up", "vol_down", "seek_back", "seek_fwd"}

DEFAULTS = {
    "x": 24,
    "y": 24,
    "alpha": 0.93,
    "visible": True,
    "locked": False,
    "click_through": False,
    "style": "compact",
    "font_mode": "minecraft",
    "music_source": "auto",      # auto | yandex | spotify | web
    "accent": "#ffcc00",
    "chameleon": True,
    "bg_theme": "Обои",
    "custom_wallpaper": "",
    "wallpaper_dim": 24,
    "volume_step": 5,
    "intercept_vol_keys": True,
    "flash_seconds": 2.5,
    "ptt_enabled": False,
    "ptt_vk": 0x05,
    "ptt_duck_pct": 25,
    "gsi_enabled": True,
    "gsi_chill_vol": 65,
    "gsi_combat_vol": 30,
    "launch_yandex": True,
    "launch_fckcensor": True,
    "yandex_path": "",
    "fckcensor_path": "",
    "fckcensor_delay": 4,
    "auto_check_updates": True,
    "time_mode": "elapsed",
    "show_clock": True,
    "clock_seconds": False,
    "show_eq": True,
    "show_lyrics": True,
    "lyric_offset_ms": 320,
    "eco_mode": False,
    "history_enabled": True,
    "recent_tracks": [],
    "snap_edges": True,
    "dodge_enabled": True,
    "dodge_mode": "dota",
    "gsi_timers": True,
    "gsi_timer_lotus": True,
    "gsi_timer_wisdom": True,
    "gsi_timer_tormentor": True,
    "gsi_timer_power": False,
    "onboarding_dismissed": False,
    "hotkeys": DEFAULT_HOTKEYS,
}

FPS_MS = 15
MARQUEE_SPEED_PX_S = 32.0         # Пикселей в секунду для 60 FPS бегущей строки
SHOW_MS, HIDE_MS = 220, 170
SLIDE_PX = 12
TRACK_ANIM_MS = 260
SEEK_ZONE_H = 13                  # Высота удобной кликабельной зоны перемотки внизу карточки

# ---------------------------------------------------------------- WinAPI
user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
dwmapi = ctypes.windll.dwmapi

WM_HOTKEY = 0x0312
WM_APP_RELOAD_HK = 0x8001
WM_APP_PAUSE_HK = 0x8002

GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOPMOST = 0x00000008
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
HWND_TOPMOST = -1
SWP_NOMOVE, SWP_NOSIZE, SWP_NOZORDER, SWP_NOACTIVATE, SWP_FRAMECHANGED = 0x2, 0x1, 0x4, 0x10, 0x20
# Не ставим bAlpha = 0 (alpha = 0.0), иначе Windows 11 DWM переключает безрамочную Dota 2
# в Direct/Independent Flip и обратно, вызывая яркую вспышку гаммы на весь монитор.
# При alpha = 0.012 (bAlpha = 3/255 ≈ 1.1%) окно полностью невидимо глазу, но DWM не меняет режим экрана.
DODGE_HIDDEN_ALPHA = 0.012

VK_NAMES = {
    0x04: "Mouse3 (Колесо)", 0x05: "Mouse4 (Боковая 1)", 0x06: "Mouse5 (Боковая 2)",
    0x14: "CapsLock", 0x10: "Shift", 0x11: "Ctrl", 0x12: "Alt",
    0xA0: "LShift", 0xA1: "RShift", 0xA2: "LCtrl", 0xA3: "RCtrl", 0xA4: "LAlt", 0xA5: "RAlt",
    0x20: "Space", 0x09: "Tab", 0x0D: "Enter", 0x13: "Pause",
    0x21: "PgUp", 0x22: "PgDn", 0x23: "End", 0x24: "Home",
    0x25: "←", 0x26: "↑", 0x27: "→", 0x28: "↓",
    0x2D: "Ins", 0x2E: "Del",
    0x6A: "Num*", 0x6B: "Num+", 0x6D: "Num-", 0x6E: "Num.", 0x6F: "Num/",
    0xBA: ";", 0xBB: "=", 0xBC: ",", 0xBD: "-", 0xBE: ".", 0xBF: "/", 0xC0: "~ (`)",
    0xDB: "[", 0xDC: "\\", 0xDD: "]", 0xDE: "'",
    0xB0: "MediaNext", 0xB1: "MediaPrev", 0xB3: "MediaPlay",
}
for _i in range(10):
    VK_NAMES[0x30 + _i] = str(_i)
    VK_NAMES[0x60 + _i] = f"Num{_i}"
for _i in range(26):
    VK_NAMES[0x41 + _i] = chr(65 + _i)
for _i in range(1, 25):
    VK_NAMES[0x6F + _i] = f"F{_i}"

MODIFIER_VKS = {0x10, 0x11, 0x12, 0x5B, 0x5C, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5}


def fmt_mmss(sec):
    sec = max(0, int(round(sec)))
    m, s = divmod(sec, 60)
    if m >= 60:
        h, m = divmod(m, 60)
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def format_vk_single(vk):
    if not vk:
        return "Не выбрано"
    return VK_NAMES.get(int(vk), f"VK_{int(vk):02X}")


def format_hotkey(hk):
    if not hk or not hk.get("vk"):
        return "Не назначено"
    parts = []
    mods = int(hk.get("mods", 0))
    if mods & MOD_CONTROL:
        parts.append("Ctrl")
    if mods & MOD_ALT:
        parts.append("Alt")
    if mods & MOD_SHIFT:
        parts.append("Shift")
    if mods & MOD_WIN:
        parts.append("Win")
    vk = int(hk["vk"])
    parts.append(VK_NAMES.get(vk, f"VK_{vk:02X}"))
    return " + ".join(parts)


def ease_out(t):
    return 1.0 - (1.0 - t) ** 3


def ease_in(t):
    return t ** 3


def mix_hex(a, b, t):
    t = max(0.0, min(1.0, t))
    ra = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    rb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{int(x + (y - x) * t):02x}" for x, y in zip(ra, rb))


def hex_to_rgba_tuple(h, alpha=255):
    h = h.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha)


def hex_to_colorref(h):
    h = h.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return (b << 16) | (g << 8) | r


def apply_win11_corners(hwnd, border_hex="#262837", small=False):
    if not IS_WIN11:
        return
    try:
        pref = ctypes.c_int(3 if small else 2)
        dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(pref), 4)
        col = ctypes.c_int(hex_to_colorref(border_hex))
        dwmapi.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(col), 4)
    except Exception:
        pass


def get_theme_colors(cfg):
    name = cfg.get("bg_theme", "Графит")
    for n, bg, bg2 in BG_PRESETS:
        if n == name:
            return bg, bg2
    return BG_PRESETS[0][1], BG_PRESETS[0][2]


def is_wallpaper_mode(cfg):
    return cfg.get("bg_theme") == "Обои"


def resource_path(rel):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, rel)


def resolve_wallpaper_path(cfg):
    custom = (cfg.get("custom_wallpaper") or "").strip()
    if custom and os.path.isfile(custom):
        return custom
    p = resource_path(os.path.join("assets", "colt_bg.jpg"))
    return p if os.path.isfile(p) else None


def load_bundled_fonts():
    FR_PRIVATE = 0x10
    for fname in ("Monocraft.ttf", "Monocraft-SemiBold.ttf"):
        p = resource_path(os.path.join("fonts", fname))
        if os.path.isfile(p):
            try:
                ctypes.windll.gdi32.AddFontResourceExW(p, FR_PRIVATE, 0)
            except Exception:
                pass


def classify_appid(appid):
    """
    Классифицирует SMTC сессию:
      'yandex'     — приложение Яндекс Музыка
      'spotify'    — приложение Spotify (Desktop / Store)
      'ytm'        — десктопный клиент YouTube Music
      'soundcloud' — десктопный клиент SoundCloud
      'web'        — браузеры (ВК / YouTube Music / SoundCloud / Spotify Web) и клиенты ВК
      'ignored'    — мессенджеры (Telegram / Discord / WhatsApp), игры, видеоплееры и системные окна
    """
    a = (appid or "").lower().strip()
    if not a:
        return "ignored"
    if "ru.yandex.desktop.music" in a or "yandexmusic" in a or "яндекс музыка" in a:
        return "yandex"
    if "spotify" in a:
        return "spotify"
    if any(k in a for k in ("youtubemusic", "youtube-music", "youtube_music", "ytmdesktop", "pear-desktop", "th-ch")):
        return "ytm"
    if "soundcloud" in a:
        return "soundcloud"
    if any(k in a for k in IGNORED_APPID_KEYWORDS):
        return "ignored"
    if len(a) == 16 and all(c in "0123456789abcdef" for c in a):
        return "web"  # Firefox 16-hex AUMID
    if any(k in a for k in WEB_APPID_KEYWORDS):
        return "web"
    # Неизвестные AUMID (PWA ЯМ _crx_..., GUID браузеров, портативные сборки) считаем веб-плеером, не блокируем!
    return "web"


def map_appid_to_exes(appid):
    """Сопоставляет SMTC AppUserModelID с процессом в микшере громкости Windows."""
    a = (appid or "").lower()
    if a.endswith(".exe"):
        return (os.path.basename(a),)
    kind = classify_appid(a)
    if kind == "yandex":
        return ("яндекс музыка.exe", "yandexmusic.exe")
    if kind == "spotify":
        return ("spotify.exe",)
    if kind == "ytm":
        return ("youtube music.exe", "youtube-music.exe", "ytmdesktop.exe", "pear-desktop.exe")
    if kind == "soundcloud":
        return ("soundcloud.exe",)
    if "thorium" in a:
        return ("thorium.exe",)
    if "supermium" in a:
        return ("supermium.exe",)
    if "centbrowser" in a:
        return ("centbrowser.exe",)
    if "chrome" in a:
        return ("chrome.exe",)
    if "msedge" in a or "edge" in a:
        return ("msedge.exe",)
    if "opera" in a:
        return ("opera.exe",)
    if "brave" in a:
        return ("brave.exe",)
    if "vivaldi" in a:
        return ("vivaldi.exe",)
    if "atom" in a:
        return ("atom.exe",)
    if "amigo" in a:
        return ("amigo.exe",)
    if "arc" in a:
        return ("arc.exe",)
    if "maxthon" in a:
        return ("maxthon.exe",)
    if "floorp" in a:
        return ("floorp.exe",)
    if "librewolf" in a:
        return ("librewolf.exe",)
    if "waterfox" in a:
        return ("waterfox.exe",)
    if "zen" in a:
        return ("zen.exe",)
    if "yandex" in a or "browser" in a:
        return ("browser.exe",)
    if "vk" in a or "moosic" in a or "meridian" in a:
        return ("vkmusic.exe", "vk music.exe", "vk.exe", "vkplayer.exe", "moosic.exe", "meridian.exe")
    if "firefox" in a or (len(a) == 16 and all(c in "0123456789abcdef" for c in a)):
        return ("firefox.exe",)
    return KNOWN_WEB_AND_CLIENT_EXES


# ---------------------------------------------------------------- Конфиг и система
def write_log(msg):
    try:
        os.makedirs(APPDATA_DIR, exist_ok=True)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + str(msg) + "\n")
    except Exception:
        pass


def load_config():
    cfg = json.loads(json.dumps(DEFAULTS))
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            data = json.load(f)
        if data.get("music_source") == "vk":
            data["music_source"] = "web"
        hks = json.loads(json.dumps(DEFAULT_HOTKEYS))
        if isinstance(data.get("hotkeys"), dict):
            for k, v in data["hotkeys"].items():
                if k in hks:
                    hks[k] = v
        cfg.update(data)
        cfg["hotkeys"] = hks
    except Exception:
        pass
    return cfg


def save_config(cfg):
    try:
        os.makedirs(APPDATA_DIR, exist_ok=True)
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def install_target_dir():
    return os.path.join(os.environ.get("LOCALAPPDATA", APPDATA_DIR), "Programs", APP_NAME)


def install_target_exe():
    return os.path.join(install_target_dir(), f"{APP_NAME}.exe")


def is_installed_location():
    if not getattr(sys, "frozen", False):
        return False
    return os.path.normcase(os.path.abspath(sys.executable)) == os.path.normcase(
        os.path.abspath(install_target_exe())
    )


def self_command():
    if getattr(sys, "frozen", False):
        return f'"{os.path.abspath(sys.executable)}" --autostart'
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    if not os.path.isfile(pyw):
        pyw = sys.executable
    return f'"{pyw}" "{os.path.abspath(__file__)}" --autostart'


def autostart_enabled():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            val, _ = winreg.QueryValueEx(k, APP_NAME)
            return bool(val)
    except OSError:
        return False


def set_autostart(on, custom_exe=None):
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            cmd = f'"{custom_exe}" --autostart' if custom_exe else self_command()
            winreg.SetValueEx(k, APP_NAME, 0, winreg.REG_SZ, cmd)
        else:
            try:
                winreg.DeleteValue(k, APP_NAME)
            except OSError:
                pass


def install_to_system(enable_auto=True):
    if not getattr(sys, "frozen", False):
        return False, "Установка из одного файла работает в собранной .exe версии."
    dst_dir = install_target_dir()
    dst_exe = install_target_exe()
    os.makedirs(dst_dir, exist_ok=True)
    src_exe = os.path.abspath(sys.executable)
    if os.path.normcase(src_exe) != os.path.normcase(dst_exe):
        shutil.copy2(src_exe, dst_exe)

    ps = (
        "$sh = New-Object -ComObject WScript.Shell; "
        f"$exe = '{dst_exe}'; $dir = '{dst_dir}'; "
        f"foreach ($p in @(\"$env:APPDATA\\Microsoft\\Windows\\Start Menu\\Programs\\{APP_TITLE}.lnk\", "
        f"\"$env:USERPROFILE\\Desktop\\{APP_TITLE}.lnk\")) {{ "
        "$s = $sh.CreateShortcut($p); $s.TargetPath = $exe; $s.WorkingDirectory = $dir; "
        "$s.IconLocation = $exe; $s.Save() }"
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
        creationflags=0x08000000,
        check=False,
    )
    if enable_auto:
        set_autostart(True, custom_exe=dst_exe)
    ensure_dota_gsi_installed()
    return True, dst_exe


# ---------------------------------------------------------------- Автопоиск и запуск ЯМ + F_ckCensor
def is_running(exe_lower):
    for p in psutil.process_iter(["name"]):
        try:
            if (p.info["name"] or "").lower() == exe_lower:
                return True
        except Exception:
            pass
    return False


def resolve_yandex_path(cfg):
    custom = (cfg.get("yandex_path") or "").strip()
    if custom and os.path.isfile(custom):
        return custom
    local = os.environ.get("LOCALAPPDATA", "")
    cands = [
        os.path.join(local, "Programs", "YandexMusic", "Яндекс Музыка.exe"),
        os.path.join(local, "Programs", "YandexMusic", "YandexMusic.exe"),
    ]
    for p in psutil.process_iter(["name", "exe"]):
        try:
            if (p.info["name"] or "").lower() == YANDEX_EXE and p.info.get("exe"):
                cands.insert(0, p.info["exe"])
                break
        except Exception:
            pass
    return next((c for c in cands if c and os.path.isfile(c)), None)


def resolve_fckcensor_path(cfg):
    import winreg
    custom = (cfg.get("fckcensor_path") or "").strip()
    if custom and os.path.isfile(custom):
        return custom
    local = os.environ.get("LOCALAPPDATA", "")
    user = os.environ.get("USERPROFILE", "")
    app_dir = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
    cands = [
        os.path.join(local, "Programs", "F_ckCensor", "F_ckCensor.exe"),
        os.path.join(app_dir, "F_ckCensor.exe"),
        os.path.join(user, "Desktop", "F_ckCensor.exe"),
        os.path.join(user, "Downloads", "F_ckCensor.exe"),
    ]
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            val, _ = winreg.QueryValueEx(k, "F_ckCensor")
            if val:
                exe_part = val.split('"')[1] if '"' in val else val.split()[0]
                cands.insert(0, exe_part)
    except OSError:
        pass
    return next((c for c in cands if c and os.path.isfile(c)), None)


def launch_companion_apps(cfg, autostart=False):
    try:
        if cfg.get("gsi_enabled", True):
            ensure_dota_gsi_installed()
        if cfg.get("music_source") in ("web", "spotify"):
            return
        started_fck = False
        if cfg.get("launch_fckcensor", True):
            fck = resolve_fckcensor_path(cfg)
            if fck:
                if autostart:
                    for _ in range(12):
                        if is_running(FCK_EXE):
                            started_fck = True
                            break
                        time.sleep(0.5)
                if not is_running(FCK_EXE):
                    os.startfile(fck, "open", "--tray")
                    started_fck = True
        if started_fck and cfg.get("launch_yandex", True):
            time.sleep(max(0.5, float(cfg.get("fckcensor_delay", 4))))
        if cfg.get("launch_yandex", True) and not is_running(YANDEX_EXE):
            ym = resolve_yandex_path(cfg)
            if ym:
                os.startfile(ym)
    except Exception as e:
        write_log(f"launch_companion_apps: {e}")


# ---------------------------------------------------------------- Горячие клавиши
class HotkeyManager:
    def __init__(self, out_q, hotkeys_cfg):
        self.out = out_q
        self._lock = threading.Lock()
        self._cfg = dict(hotkeys_cfg)
        self._tid = None
        self._id_to_action = {}
        self.last_failed = []
        threading.Thread(target=self._run, daemon=True).start()

    def update(self, hotkeys_cfg):
        with self._lock:
            self._cfg = json.loads(json.dumps(hotkeys_cfg))
        if self._tid:
            user32.PostThreadMessageW(self._tid, WM_APP_RELOAD_HK, 0, 0)

    def pause(self):
        if self._tid:
            user32.PostThreadMessageW(self._tid, WM_APP_PAUSE_HK, 0, 0)

    def resume(self):
        if self._tid:
            user32.PostThreadMessageW(self._tid, WM_APP_RELOAD_HK, 0, 0)

    def _unregister_all(self):
        for hid in list(self._id_to_action.keys()):
            user32.UnregisterHotKey(None, hid)
        self._id_to_action.clear()

    def _register_current(self):
        self._unregister_all()
        with self._lock:
            cfg = dict(self._cfg)
        failed = []
        hid = 1
        for action, spec in cfg.items():
            if not spec or not spec.get("vk"):
                continue
            mods = int(spec.get("mods", 0))
            if action not in REPEATABLE_ACTIONS:
                mods |= MOD_NOREPEAT
            vk = int(spec["vk"])
            if user32.RegisterHotKey(None, hid, mods, vk):
                self._id_to_action[hid] = action
            else:
                failed.append(action)
            hid += 1
        self.last_failed = failed
        if failed:
            self.out.put(("hk_warn", failed))

    def _run(self):
        self._tid = kernel32.GetCurrentThreadId()
        self._register_current()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
            if msg.message == WM_HOTKEY and msg.wParam in self._id_to_action:
                self.out.put(("hotkey", self._id_to_action[msg.wParam]))
            elif msg.message == WM_APP_RELOAD_HK:
                self._register_current()
            elif msg.message == WM_APP_PAUSE_HK:
                self._unregister_all()


# ---------------------------------------------------------------- Перехват кнопок громкости наушников / клавиатуры
WH_KEYBOARD_LL = 13
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
WM_QUIT = 0x0012
VK_VOLUME_MUTE = 0xAD
VK_VOLUME_DOWN = 0xAE
VK_VOLUME_UP = 0xAF

_HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)


class _KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


try:
    user32.SetWindowsHookExW.argtypes = [ctypes.c_int, _HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
    user32.SetWindowsHookExW.restype = wintypes.HANDLE
    user32.CallNextHookEx.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
    user32.CallNextHookEx.restype = ctypes.c_ssize_t
    user32.UnhookWindowsHookEx.argtypes = [wintypes.HANDLE]
    user32.UnhookWindowsHookEx.restype = wintypes.BOOL
except Exception:
    pass


class VolumeKeyHook:
    """Низкоуровневый перехватчик WH_KEYBOARD_LL для VK_VOLUME_UP / DOWN / MUTE."""

    _VK_MAP = {
        VK_VOLUME_UP: "vol_up",
        VK_VOLUME_DOWN: "vol_down",
        VK_VOLUME_MUTE: "mute",
    }

    def __init__(self, out_q, enabled=False):
        self.out = out_q
        self._lock = threading.Lock()
        self._enabled = False
        self._tid = None
        self._hook = None
        self._thread = None
        self._proc = None
        if enabled:
            self.set_enabled(True)

    def set_enabled(self, enabled):
        want = bool(enabled)
        with self._lock:
            if want == self._enabled:
                return
            self._enabled = want
            if want:
                self._start_locked()
            else:
                self._stop_locked()

    def stop(self):
        with self._lock:
            self._enabled = False
            self._stop_locked()

    def _start_locked(self):
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _stop_locked(self):
        tid = self._tid
        self._tid = None
        if tid:
            try:
                user32.PostThreadMessageW(tid, WM_QUIT, 0, 0)
            except Exception:
                pass

    def _run(self):
        tid = kernel32.GetCurrentThreadId()
        with self._lock:
            if not self._enabled:
                return
            self._tid = tid

        def _callback(nCode, wParam, lParam):
            if nCode >= 0 and self._enabled:
                try:
                    kb = ctypes.cast(lParam, ctypes.POINTER(_KBDLLHOOKSTRUCT)).contents
                    action = self._VK_MAP.get(kb.vkCode)
                    if action is not None:
                        if wParam in (WM_KEYDOWN, WM_SYSKEYDOWN):
                            self.out.put(("hotkey", action))
                        if wParam in (WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP):
                            return 1
                except Exception:
                    pass
            return user32.CallNextHookEx(self._hook, nCode, wParam, lParam)

        self._proc = _HOOKPROC(_callback)
        self._hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._proc, None, 0)
        if not self._hook:
            write_log("VolumeKeyHook: SetWindowsHookExW failed")
            with self._lock:
                if self._tid == tid:
                    self._tid = None
            return

        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            try:
                if self._hook:
                    user32.UnhookWindowsHookEx(self._hook)
            except Exception:
                pass
            self._hook = None
            self._proc = None
            with self._lock:
                if self._tid == tid:
                    self._tid = None


# ---------------------------------------------------------------- Громкость активного плеера (с плавным 60 FPS аудио-фейдером!)
class AppVolume:
    def __init__(self):
        from pycaw.pycaw import AudioUtilities
        self._au = AudioUtilities
        self._lock = threading.Lock()
        self._targets = ("яндекс музыка.exe", "yandexmusic.exe")
        self._appid = ""
        self._mode = "auto"

        # Состояние плавного фейдера громкости (чтобы ни уши, ни UI не чувствовали резких ступенек)
        self._fade_evt = threading.Event()
        self._goal_vol = None
        self._cur_vol = None
        self._fade_speed = 16.0
        self._fading = False
        self._unmute_pending = False
        self._muted_cached = False
        self._last_cmd_ts = 0.0
        self._meter_evt = threading.Event()
        self._meter_wanted = False
        self._live_peak = 0.0
        threading.Thread(target=self._fader_loop, daemon=True, name="dota_vol_fader").start()
        threading.Thread(target=self._meter_loop, daemon=True, name="dota_vol_meter").start()

    def set_meter_active(self, active):
        want = bool(active)
        if want != self._meter_wanted:
            self._meter_wanted = want
            if want:
                self._meter_evt.set()
            else:
                self._meter_evt.clear()
                self._live_peak = 0.0

    def get_live_peak(self):
        return self._live_peak if self._meter_wanted else 0.0

    def current_targets(self):
        with self._lock:
            return tuple(self._targets)

    def set_target(self, appid, source_mode):
        with self._lock:
            new_appid = (appid or "").lower()
            changed = (new_appid != self._appid) or (source_mode != self._mode)
            self._mode = source_mode
            self._appid = new_appid
            if appid:
                self._targets = map_appid_to_exes(appid)
            elif source_mode == "spotify":
                self._targets = ("spotify.exe",)
            elif source_mode == "web":
                # Без подтверждённого музыкального браузера трогаем ТОЛЬКО выделенные музыкальные клиенты (НИКОГДА не браузер с YouTube!)
                self._targets = tuple(
                    DEDICATED_MUSIC_CLIENT_EXES - {"яндекс музыка.exe", "yandexmusic.exe", "spotify.exe"}
                )
            else:
                self._targets = ("яндекс музыка.exe", "yandexmusic.exe")
            if changed:
                self._goal_vol = None
                self._cur_vol = None
                self._fading = False

    def _session_objs(self):
        with self._lock:
            targets = self._targets
            mode = self._mode
            appid = self._appid
        res = []
        try:
            all_sessions = list(self._au.GetAllSessions())
        except Exception:
            return res

        for s in all_sessions:
            try:
                if s.Process and s.Process.name().lower() in targets:
                    res.append(s)
            except Exception:
                pass

        # Умный фолбэк по stem только когда MediaWatcher уже подтвердил конкретный музыкальный appid
        if not res and appid:
            for s in all_sessions:
                try:
                    if not s.Process:
                        continue
                    pname = s.Process.name().lower()
                    if pname in EXCLUDED_GAME_EXES or pname in NON_BROWSER_AUDIO_EXES:
                        continue
                    stem = pname[:-4] if pname.endswith(".exe") else pname
                    if len(stem) >= 3 and stem in appid:
                        res.append(s)
                except Exception:
                    pass

        # Фолбэк ТОЛЬКО на выделенные музыкальные программы (Spotify / клиенты YTM / ВК) — НИКОГДА не на браузер с обычным YouTube!
        if not res and not appid and mode in ("auto", "web"):
            safe_music_exes = set(DEDICATED_MUSIC_CLIENT_EXES)
            if mode == "web":
                safe_music_exes -= {"яндекс музыка.exe", "yandexmusic.exe", "spotify.exe"}
            for s in all_sessions:
                try:
                    if s.Process and s.Process.name().lower() in safe_music_exes:
                        res.append(s)
                except Exception:
                    pass
        return res

    def _sessions(self):
        return [s.SimpleAudioVolume for s in self._session_objs()]

    def _meter_loop(self):
        try:
            import comtypes
            from pycaw.pycaw import IAudioMeterInformation
            comtypes.CoInitialize()
        except Exception:
            return
        cached_meters = []
        cache_until = 0.0
        while True:
            self._meter_evt.wait()
            if not self._meter_wanted:
                self._live_peak = 0.0
                cached_meters = []
                cache_until = 0.0
                time.sleep(0.08)
                continue
            now_m = time.monotonic()
            if now_m >= cache_until or not cached_meters:
                meters = []
                try:
                    for s in self._session_objs():
                        try:
                            meters.append(s._ctl.QueryInterface(IAudioMeterInformation))
                        except Exception:
                            pass
                except Exception:
                    meters = []
                cached_meters = meters
                cache_until = now_m + 1.5
            pk = 0.0
            for m in cached_meters:
                try:
                    v = float(m.GetPeakValue())
                    if v > pk:
                        pk = v
                except Exception:
                    cache_until = 0.0
            self._live_peak = pk
            time.sleep(0.068)

    def _read_hw(self):
        ss = self._sessions()
        if not ss:
            return None, False
        try:
            vol = float(max(s.GetMasterVolume() for s in ss))
            muted = all(bool(s.GetMute()) for s in ss)
            return vol, muted
        except Exception:
            return None, False

    def _write_hw(self, val, unmute=False):
        ss = self._sessions()
        if not ss:
            return False, False
        v = min(1.0, max(0.0, float(val)))
        muted = False
        for s in ss:
            try:
                s.SetMasterVolume(v, None)
                if unmute and v > 0.0005:
                    s.SetMute(0, None)
                    muted = False
                else:
                    muted = bool(s.GetMute())
            except Exception:
                pass
        return True, muted

    def _fader_loop(self):
        try:
            import comtypes
            comtypes.CoInitialize()
        except Exception:
            pass
        last_t = time.perf_counter()
        while True:
            self._fade_evt.wait()
            now = time.perf_counter()
            dt = min(0.05, max(0.004, now - last_t))
            last_t = now

            with self._lock:
                goal = self._goal_vol
                cur = self._cur_vol
                speed = self._fade_speed
                unmute = self._unmute_pending
                self._unmute_pending = False

            if goal is None:
                with self._lock:
                    self._fading = False
                self._fade_evt.clear()
                continue

            if cur is None:
                hw_v, hw_m = self._read_hw()
                if hw_v is None:
                    with self._lock:
                        self._fading = False
                        self._goal_vol = None
                    self._fade_evt.clear()
                    continue
                cur = hw_v
                with self._lock:
                    self._muted_cached = hw_m

            diff = goal - cur
            if speed >= 90.0 or abs(diff) <= 0.0018:
                nxt = goal
                done = True
            else:
                k = 1.0 - math.exp(-dt * speed)
                nxt = cur + diff * k
                done = abs(goal - nxt) <= 0.0018
                if done:
                    nxt = goal

            ok, m_now = self._write_hw(nxt, unmute=unmute)
            with self._lock:
                if not ok:
                    self._fading = False
                    self._goal_vol = None
                    self._cur_vol = None
                    self._fade_evt.clear()
                    continue
                self._cur_vol = nxt
                self._muted_cached = m_now
                if done and self._goal_vol == goal:
                    self._fading = False
                    self._fade_evt.clear()

            if not done:
                time.sleep(0.014)
            else:
                last_t = time.perf_counter()

    def get(self):
        now = time.monotonic()
        with self._lock:
            if (self._fading or (now - self._last_cmd_ts) < 0.45) and self._goal_vol is not None:
                return self._goal_vol, self._muted_cached
        v, m = self._read_hw()
        with self._lock:
            if v is not None and not self._fading:
                self._cur_vol = v
                self._goal_vol = v
                self._muted_cached = m
        return v, m

    def set(self, value, unmute=True, smooth=True, speed=16.5):
        goal = min(1.0, max(0.0, float(value)))
        with self._lock:
            if self._cur_vol is None:
                # Проверяем наличие аудио-сессии один раз, если ещё не инициализирована
                pass
        if self._cur_vol is None:
            hw_v, hw_m = self._read_hw()
            if hw_v is None:
                return None, False
            with self._lock:
                self._cur_vol = hw_v
                self._muted_cached = hw_m

        with self._lock:
            self._goal_vol = goal
            self._fade_speed = float(speed) if smooth else 120.0
            self._fading = True
            self._last_cmd_ts = time.monotonic()
            if unmute and goal > 0.0005:
                self._unmute_pending = True
                self._muted_cached = False
            muted = self._muted_cached
        self._fade_evt.set()
        return goal, muted

    def change(self, delta, speed=16.5):
        with self._lock:
            base = self._goal_vol if self._goal_vol is not None else self._cur_vol
        if base is None:
            hw_v, hw_m = self._read_hw()
            if hw_v is None:
                return None, False
            with self._lock:
                self._cur_vol = hw_v
                self._goal_vol = hw_v
                self._muted_cached = hw_m
            base = hw_v
        return self.set(base + float(delta), unmute=True, smooth=True, speed=speed)

    def toggle_mute(self):
        ss = self._sessions()
        if not ss:
            return None, False
        cur, muted = self._read_hw()
        if cur is None:
            return None, False
        new_mute = 0 if muted else 1
        for s in ss:
            try:
                s.SetMute(new_mute, None)
            except Exception:
                pass
        with self._lock:
            self._muted_cached = bool(new_mute)
            self._cur_vol = cur
            if self._goal_vol is None:
                self._goal_vol = cur
        return cur, bool(new_mute)


# ---------------------------------------------------------------- SMTC (ЯМ + Spotify + ВК + YT Music + SoundCloud)
class MediaWatcher:
    def __init__(self, out_q, source_mode="auto"):
        self.out = out_q
        self.source_mode = source_mode
        self.loop = asyncio.new_event_loop()
        # Отдельный однопоточный пул для всех COM/pycaw/UIAutomation вызовов,
        # чтобы никогда не ломать COM MTA модель в WinRT asyncio потоке!
        self._com_pool = concurrent.futures.ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="dota_com"
        )
        self.manager = None
        self.session = None
        self._last_key = None
        self._last_has_thumb = False
        self._last_thumb_retry = 0.0
        self._last_valid_meta = {}
        self._prop_fail_streak = 0
        self._last_appid = None
        self._last_playing_appid = ""
        self._last_playing_ts = 0.0
        self._empty_meta_since = 0.0
        self._direct_browser_exe = None
        self._start_sec = 0.0
        self._dur_sec = 0.0
        self._pos_sec = 0.0
        threading.Thread(target=self._run, daemon=True).start()

    def set_source_mode(self, mode):
        self.source_mode = mode
        self._last_key = None
        self._last_has_thumb = False
        self._last_playing_appid = ""
        self._direct_browser_exe = None

    def _run(self):
        asyncio.set_event_loop(self.loop)
        self.loop.run_until_complete(self._main())

    @staticmethod
    async def _await_winrt(coro, timeout=1.6):
        """
        Безопасное ожидание WinRT IAsyncOperation без вечного дедлока pywinrt 4.x:
        в pywinrt 4.x одиночный task.cancel() внутри asyncio.wait_for ждёт op.completed вечно,
        поэтому при таймауте посылаем двойной cancel() (abandoned=True) через asyncio.wait.
        """
        task = asyncio.ensure_future(coro)
        done, _ = await asyncio.wait((task,), timeout=timeout)
        if done:
            return task.result()
        task.cancel()
        done2, _ = await asyncio.wait((task,), timeout=0.06)
        if not done2:
            task.cancel()
            await asyncio.wait((task,), timeout=0.04)
        raise TimeoutError("WinRT async operation timed out")

    async def _run_com_safe(self, fn, *args, timeout=1.4, default=None):
        try:
            fut = self.loop.run_in_executor(self._com_pool, fn, *args)
            done, _ = await asyncio.wait((fut,), timeout=timeout)
            if done:
                return fut.result()
            return default
        except Exception:
            return default

    def _matches_mode(self, appid):
        kind = classify_appid(appid)
        if kind == "ignored":
            return False
        mode = self.source_mode
        if mode == "yandex":
            # Разрешаем и десктопное приложение ЯМ, и Яндекс Музыку в любом браузере!
            return kind in ("yandex", "web")
        if mode == "spotify":
            return kind in ("spotify", "web")
        if mode == "web":
            return kind in ("web", "ytm", "soundcloud")
        return True

    async def _is_web_session_music(self, s, force_fresh=False):
        """Отсекает обычный YouTube, Twitch, кино и не-музыкальные сайты в браузере."""
        appid = s.source_app_user_model_id or ""
        kind = classify_appid(appid)
        if kind != "web":
            return True
        exes = map_appid_to_exes(appid)
        b_exe = exes[0] if len(exes) == 1 else None
        if b_exe and b_exe.lower() in DEDICATED_MUSIC_CLIENT_EXES:
            return True

        st, sa = "", ""
        try:
            pr = await self._await_winrt(s.try_get_media_properties_async(), timeout=1.1)
            if pr:
                st, sa = (pr.title or ""), (pr.artist or "")
        except Exception:
            pass
        if is_voice_message_metadata(st, sa):
            return False

        if not b_exe:
            b_res = await self._run_com_safe(
                detect_active_browser_audio, KNOWN_WEB_AND_CLIENT_EXES, timeout=0.9, default=(None, False)
            )
            if b_res and b_res[0]:
                b_exe = b_res[0]
        if not b_exe:
            return False

        return bool(
            await self._run_com_safe(
                is_browser_playing_music_only, b_exe, st, sa, force_fresh, timeout=1.1, default=False
            )
        )

    async def _pick_session(self):
        sessions = []
        if self.manager is not None:
            try:
                sessions = list(self.manager.get_sessions())
            except Exception:
                self._prop_fail_streak += 2
                sessions = []

        now = time.monotonic()
        raw_candidates = [s for s in sessions if self._matches_mode(s.source_app_user_model_id)]

        # Быстрый путь: если уже играет выделенный десктопный музыкальный клиент (ЯМ / Spotify / YTM / SC),
        # выбираем его мгновенно, не опрашивая фоновые вкладки браузеров каждые 0.35 сек!
        native_playing = []
        native_any = []
        for s in raw_candidates:
            k = classify_appid(s.source_app_user_model_id or "")
            if k in ("yandex", "spotify", "ytm", "soundcloud"):
                native_any.append(s)
                try:
                    if int(s.get_playback_info().playback_status) == 4:
                        native_playing.append(s)
                except Exception:
                    pass

        if native_playing and self.source_mode != "web":
            pool = native_playing
            if self.source_mode == "yandex":
                ym_p = [s for s in pool if classify_appid(s.source_app_user_model_id) == "yandex"]
                if ym_p:
                    pool = ym_p
            elif self.source_mode == "spotify":
                sp_p = [s for s in pool if classify_appid(s.source_app_user_model_id) == "spotify"]
                if sp_p:
                    pool = sp_p
            chosen = pool[0]
            if len(pool) > 1 and self._last_playing_appid:
                for s in pool:
                    if (s.source_app_user_model_id or "") == self._last_playing_appid:
                        chosen = s
                        break
            self._last_playing_appid = chosen.source_app_user_model_id or ""
            self._last_playing_ts = now
            self._direct_browser_exe = None
            return chosen

        filtered = []
        for s in raw_candidates:
            aid = s.source_app_user_model_id or ""
            k = classify_appid(aid)
            if k != "web":
                filtered.append(s)
                continue
            # Если открыт родной десктопный плеер (на паузе), не дёргаем стоящие на паузе вкладки браузера
            if native_any and self.source_mode != "web":
                try:
                    is_pl = int(s.get_playback_info().playback_status) == 4
                except Exception:
                    is_pl = False
                if not is_pl and aid != self._last_playing_appid:
                    continue
            if await self._is_web_session_music(s):
                filtered.append(s)

        # Если выбран режим "yandex" или "spotify" и запущен именно родной десктоп-клиент (и он играет) — он в приоритете
        playing_list = []
        for s in filtered:
            try:
                if int(s.get_playback_info().playback_status) == 4:
                    playing_list.append(s)
            except Exception:
                pass

        cur = None
        if self.manager is not None:
            try:
                cur = self.manager.get_current_session()
            except Exception:
                pass
        cur_id = (cur.source_app_user_model_id or "") if cur else ""

        if playing_list:
            if self.source_mode == "yandex":
                ym_playing = [s for s in playing_list if classify_appid(s.source_app_user_model_id) == "yandex"]
                if ym_playing:
                    playing_list = ym_playing
            elif self.source_mode == "spotify":
                sp_playing = [s for s in playing_list if classify_appid(s.source_app_user_model_id) == "spotify"]
                if sp_playing:
                    playing_list = sp_playing

            chosen = playing_list[0]
            if len(playing_list) > 1:
                kept = None
                if self._last_playing_appid:
                    for s in playing_list:
                        if (s.source_app_user_model_id or "") == self._last_playing_appid:
                            kept = s
                            break
                if kept is not None:
                    chosen = kept
                else:
                    for s in playing_list:
                        if (s.source_app_user_model_id or "") == cur_id:
                            chosen = s
                            break
            self._last_playing_appid = chosen.source_app_user_model_id or ""
            self._last_playing_ts = now
            self._direct_browser_exe = None
            return chosen

        # Удерживаем предыдущий активный плеер до 2.2 сек при переключении трека, чтобы не прыгали источники
        if self._last_playing_appid and (now - self._last_playing_ts) < 2.2:
            for s in filtered:
                if (s.source_app_user_model_id or "") == self._last_playing_appid:
                    self._direct_browser_exe = None
                    return s

        # Проверяем реальный звук браузера через WASAPI — ТОЛЬКО если в нём открыта и играет МУЗЫКА (не обычный YouTube!)
        b_res = await self._run_com_safe(
            detect_active_browser_audio, KNOWN_WEB_AND_CLIENT_EXES, timeout=1.0, default=(None, False)
        )
        b_exe, b_playing = b_res if b_res else (None, False)
        if b_playing and b_exe:
            is_mus = await self._run_com_safe(
                is_browser_playing_music_only, b_exe, "", "", timeout=1.1, default=False
            )
            if is_mus:
                for s in filtered:
                    if b_exe in map_appid_to_exes(s.source_app_user_model_id or ""):
                        self._direct_browser_exe = None
                        return s
                self._direct_browser_exe = b_exe
                return None

        self._direct_browser_exe = None
        if not filtered:
            return None
        if len(filtered) == 1:
            return filtered[0]

        if self._last_appid:
            for s in filtered:
                if (s.source_app_user_model_id or "") == self._last_appid:
                    return s
        for s in filtered:
            if (s.source_app_user_model_id or "") == cur_id:
                return s
        return filtered[0]

    @staticmethod
    def _clean_metadata(title, artist, kind):
        title = (title or "").strip()
        artist = (artist or "").strip()

        for suf in (" - Topic", " — Topic", " – Topic"):
            if artist.endswith(suf):
                artist = artist[: -len(suf)].strip()

        generic_artists = {
            "", "вконтакте", "vk", "музыка вконтакте", "vk music",
            "soundcloud", "youtube", "youtube music",
        }
        if kind in ("web", "ytm", "soundcloud") and artist.lower() in generic_artists:
            for sep in (" — ", " – ", " - "):
                if sep in title:
                    a, t = title.split(sep, 1)
                    if a.strip() and t.strip():
                        return t.strip(), a.strip()
        return title, artist

    async def _read_thumb(self, ref):
        if ref is None:
            return None
        try:
            from winrt.windows.storage.streams import DataReader
            stream = await self._await_winrt(ref.open_read_async(), timeout=1.8)
            size = int(stream.size)
            if size <= 0 or size > 12_000_000:
                return None
            reader = DataReader(stream)
            await self._await_winrt(reader.load_async(size), timeout=1.8)
            buf = bytearray(size)
            reader.read_bytes(buf)
            return bytes(buf)
        except Exception:
            return None

    async def _main(self):
        Mgr = None
        try:
            from winrt.windows.media.control import (
                GlobalSystemMediaTransportControlsSessionManager as _Mgr,
            )
            Mgr = _Mgr
            self.manager = await self._await_winrt(Mgr.request_async(), timeout=4.0)
        except Exception as e:
            write_log(f"SMTC init fallback (using direct WASAPI): {e}")
            self.manager = None

        last_mgr_retry = time.monotonic()
        while True:
            try:
                now_loop = time.monotonic()
                need_reinit = (
                    (self.manager is None and (now_loop - last_mgr_retry) >= 6.0)
                    or (self._prop_fail_streak >= 3 and (now_loop - last_mgr_retry) >= 4.0)
                )
                if Mgr is not None and need_reinit:
                    last_mgr_retry = now_loop
                    self._prop_fail_streak = 0
                    try:
                        self.manager = await self._await_winrt(Mgr.request_async(), timeout=2.8)
                    except Exception:
                        self.manager = None

                s = await self._pick_session()
                self.session = s
                if s is None and self._direct_browser_exe:
                    b_exe = self._direct_browser_exe
                    if b_exe != self._last_appid:
                        self._last_appid = b_exe
                        self.out.put(("source", (b_exe, self.source_mode)))
                    vk_meta = await self._run_com_safe(
                        read_browser_vk_or_web_track, b_exe, timeout=1.4, default=None
                    )
                    if not vk_meta:
                        await asyncio.sleep(0.35)
                        continue
                    title = vk_meta.get("title") or "ВК Музыка"
                    artist = vk_meta.get("artist") or "Браузер"
                    if not is_voice_message_metadata(title, artist):
                        key = ("direct:" + b_exe, title, artist)
                        if key != self._last_key:
                            self._last_key = key
                            self._last_has_thumb = False
                            self.out.put(("track", {
                                "title": title,
                                "artist": artist,
                                "thumb": None,
                                "source": "web",
                            }))
                        self.out.put(("playing", True))
                        self._dur_sec = 0.0
                        self._pos_sec = 0.0
                        self.out.put(("progress", (0.0, 0.0, 0.0)))
                elif s is None:
                    if self._last_key != "none":
                        self._last_key = "none"
                        self._last_has_thumb = False
                        self._last_appid = None
                        self.out.put(("source", (None, self.source_mode)))
                        self.out.put(("track", None))
                        self.out.put(("playing", False))
                        self.out.put(("progress", (0.0, 0.0, 0.0)))
                else:
                    appid = s.source_app_user_model_id or ""
                    kind = classify_appid(appid)
                    try:
                        props = await self._await_winrt(s.try_get_media_properties_async(), timeout=1.6)
                        self._prop_fail_streak = 0
                    except Exception:
                        props = None
                        self._prop_fail_streak += 1

                    try:
                        info = s.get_playback_info()
                        playing = bool(info and int(info.playback_status) == 4)
                    except Exception:
                        playing = False

                    title, artist = self._clean_metadata(
                        props.title if props else "", props.artist if props else "", kind
                    )

                    # Игнорируем голосовые сообщения из веб-версии ТГ / ВК Мессенджера
                    if kind == "web" and is_voice_message_metadata(title, artist):
                        await asyncio.sleep(0.35)
                        continue

                    # Отсекаем стартовую заглушку Яндекс Музыки до загрузки трека
                    if kind == "yandex" and not artist and is_placeholder_media_title(title, artist):
                        title, artist = "", ""

                    if appid != self._last_appid:
                        self._last_appid = appid
                        self.out.put(("source", (appid, self.source_mode)))

                    # Если браузер прислал пустую заглушку ("Firefox воспроизводит медиа" / "Яндекс Музыка" / "ВКонтакте"),
                    # читаем вкладку ЯМ Web / ВК в изолированном COM-потоке
                    if kind == "web" and is_placeholder_media_title(title, artist):
                        exes = map_appid_to_exes(appid)
                        target_b_exe = exes[0] if len(exes) == 1 else None
                        if not target_b_exe:
                            b_res2 = await self._run_com_safe(
                                detect_active_browser_audio, KNOWN_WEB_AND_CLIENT_EXES, timeout=0.9, default=(None, False)
                            )
                            if b_res2 and b_res2[0]:
                                target_b_exe = b_res2[0]
                        if target_b_exe:
                            vk_meta = await self._run_com_safe(
                                read_browser_vk_or_web_track, target_b_exe, timeout=1.4, default=None
                            )
                            if vk_meta and not is_placeholder_media_title(vk_meta.get("title", "")):
                                title = vk_meta["title"]
                                artist = vk_meta.get("artist") or artist

                    # Яндекс Музыка (Electron) через ~12 сек после паузы очищает SMTC-поля в ("", ""):
                    # НИКОГДА не затираем реальный трек на экране пустой строкой «Без названия»!
                    now_m = time.monotonic()
                    cached_meta = self._last_valid_meta.get(appid)
                    if not title and not artist:
                        self.out.put(("playing", playing))
                        if cached_meta:
                            title, artist, cached_thumb = cached_meta
                            key = (appid, title, artist)
                            if key != self._last_key:
                                self._last_key = key
                                self._last_has_thumb = bool(cached_thumb)
                                self.out.put(("track", {
                                    "title": title,
                                    "artist": artist,
                                    "thumb": cached_thumb,
                                    "source": kind,
                                }))
                        await asyncio.sleep(0.35)
                        continue
                    self._empty_meta_since = 0.0

                    # Считываем реальную длительность и позицию ДО отправки события track,
                    # чтобы поиск текста никогда не брал старую длительность от прошлого трека!
                    dur = 0.0
                    cur_pos = 0.0
                    has_tl = False
                    try:
                        tl = s.get_timeline_properties()
                        st_s = tl.start_time.total_seconds()
                        end_s = tl.end_time.total_seconds()
                        dur = max(0.0, end_s - st_s)
                        pos = max(0.0, tl.position.total_seconds() - st_s)
                        if playing and dur > 0 and tl.last_updated_time:
                            now = datetime.datetime.now(datetime.timezone.utc)
                            dt = (now - tl.last_updated_time).total_seconds()
                            if -2.0 <= dt <= max(dur + 60.0, 14400.0):
                                pos += max(0.0, dt)
                        self._start_sec = st_s
                        self._dur_sec = dur
                        self._pos_sec = min(dur, max(0.0, pos)) if dur > 0 else 0.0
                        cur_pos = self._pos_sec
                        has_tl = True
                    except Exception:
                        pass

                    key = (appid, title, artist)
                    if key != self._last_key:
                        self._last_key = key
                        self._last_has_thumb = False
                        await asyncio.sleep(0.22)
                        try:
                            props2 = await self._await_winrt(s.try_get_media_properties_async(), timeout=1.6)
                        except Exception:
                            props2 = None
                        if props2:
                            t2, a2 = self._clean_metadata(props2.title, props2.artist, kind)
                            if (t2 or a2) and not is_voice_message_metadata(t2, a2):
                                if not (is_placeholder_media_title(t2, a2) and (kind == "web" or not a2)):
                                    title, artist = t2, a2
                            props = props2
                        # Повторно берём свежий таймлайн после 0.22с ожидания, когда плеер уже обновил end_time
                        try:
                            tl2 = s.get_timeline_properties()
                            st2 = tl2.start_time.total_seconds()
                            end2 = tl2.end_time.total_seconds()
                            dur2 = max(0.0, end2 - st2)
                            pos2 = max(0.0, tl2.position.total_seconds() - st2)
                            if playing and dur2 > 0 and tl2.last_updated_time:
                                now2 = datetime.datetime.now(datetime.timezone.utc)
                                dt2 = (now2 - tl2.last_updated_time).total_seconds()
                                if -2.0 <= dt2 <= max(dur2 + 60.0, 14400.0):
                                    pos2 += max(0.0, dt2)
                            self._start_sec = st2
                            self._dur_sec = dur2
                            self._pos_sec = min(dur2, max(0.0, pos2)) if dur2 > 0 else 0.0
                            dur = dur2
                            cur_pos = self._pos_sec
                            has_tl = True
                        except Exception:
                            pass
                        thumb = await self._read_thumb(props.thumbnail if props else None)
                        self._last_key = (appid, title, artist)
                        self._last_has_thumb = bool(thumb)
                        self._last_thumb_retry = time.monotonic()
                        self._last_valid_meta[appid] = (title, artist, thumb)
                        self.out.put(("track", {
                            "title": title,
                            "artist": artist,
                            "thumb": thumb,
                            "source": kind,
                            "duration": dur,
                            "pos": cur_pos,
                        }))
                    elif not self._last_has_thumb and (now_m - self._last_thumb_retry) >= 0.85:
                        # Догружаем обложку трека, если Яндекс Музыка / браузер подтянул её чуть позже заголовка!
                        self._last_thumb_retry = now_m
                        if props and props.thumbnail:
                            thumb = await self._read_thumb(props.thumbnail)
                            if thumb:
                                self._last_has_thumb = True
                                self._last_valid_meta[appid] = (title, artist, thumb)
                                self.out.put(("track", {
                                    "title": title,
                                    "artist": artist,
                                    "thumb": thumb,
                                    "source": kind,
                                    "duration": dur,
                                    "pos": cur_pos,
                                }))
                    self.out.put(("playing", playing))

                    if has_tl:
                        if dur > 0:
                            self.out.put(("progress", (min(1.0, max(0.0, cur_pos / dur)), cur_pos, dur)))
                        else:
                            self.out.put(("progress", (0.0, 0.0, 0.0)))
            except Exception as e:
                write_log(f"SMTC: {e}")
            await asyncio.sleep(0.35)

    def command(self, name, arg=None):
        async def do():
            s = self.session
            # Живая проверка прямо в момент нажатия: если браузер переключился на YouTube/видео — сбрасываем его!
            if s is not None and classify_appid(s.source_app_user_model_id or "") == "web":
                if not (await self._is_web_session_music(s, force_fresh=True)):
                    self.session = None
                    s = None

            if s is None:
                s = await self._pick_session()
                if s is not None and classify_appid(s.source_app_user_model_id or "") == "web":
                    if not (await self._is_web_session_music(s, force_fresh=True)):
                        s = None

            if s is None:
                # Без SMTC управляем ТОЛЬКО подтверждённым музыкальным браузером (НИКОГДА не веером по всем браузерам с YouTube!)
                if name in ("next", "prev", "play") and self._direct_browser_exe:
                    b_exe = self._direct_browser_exe
                    ok_mus = await self._run_com_safe(
                        is_browser_playing_music_only, b_exe, "", "", True, timeout=1.0, default=False
                    )
                    if ok_mus:
                        threading.Thread(
                            target=trigger_browser_media_command, args=(name, (b_exe,)), daemon=True
                        ).start()
                return

            appid = s.source_app_user_model_id or ""
            is_web = classify_appid(appid) == "web"
            ok = True
            try:
                if name == "next":
                    ok = bool(await self._await_winrt(s.try_skip_next_async(), timeout=1.5))
                elif name == "prev":
                    ok = bool(await self._await_winrt(s.try_skip_previous_async(), timeout=1.5))
                elif name == "play":
                    ok = bool(await self._await_winrt(s.try_toggle_play_pause_async(), timeout=1.5))
                elif name == "seek" and arg is not None:
                    target_abs = max(0.0, self._start_sec + float(arg))
                    await self._await_winrt(
                        s.try_change_playback_position_async(int(target_abs * 10_000_000)), timeout=1.5
                    )
                elif name == "seek_rel" and arg is not None:
                    if self._dur_sec <= 0:
                        return
                    new_rel = min(self._dur_sec, max(0.0, self._pos_sec + float(arg)))
                    self._pos_sec = new_rel
                    target_abs = max(0.0, self._start_sec + new_rel)
                    await self._await_winrt(
                        s.try_change_playback_position_async(int(target_abs * 10_000_000)), timeout=1.5
                    )
            except Exception:
                ok = False

            if not ok and is_web and name in ("next", "prev", "play"):
                exes = map_appid_to_exes(appid)
                if len(exes) == 1:
                    threading.Thread(
                        target=trigger_browser_media_command,
                        args=(name, exes),
                        daemon=True,
                    ).start()
        asyncio.run_coroutine_threadsafe(do(), self.loop)


# ---------------------------------------------------------------- Окно настроек (простой и понятный интерфейс)
class SettingsDialog:
    MAIN_HOTKEY_KEYS = ("toggle", "play", "next", "prev", "vol_up", "vol_down")

    def __init__(self, app):
        self.app = app
        self.win = None
        self._recording_action = None
        self._recording_ptt = False
        self._ptt_poll_job = None
        self._rec_buttons = {}
        self._downloading_fck = False
        self._active_tab = "look"
        self._tab_canvases = {}
        self._switch_widgets = []
        self._pill_groups = []
        self._chip_Refreshers = []
        self._slider_refreshers = []
        self._flow_frames = []
        self._sw_img_on = None
        self._sw_img_off = None
        self._dpi_k = 1.0

    @staticmethod
    def _make_switch_pair(acc_hex):
        w, h, ss = 38, 20, 4
        W, H = w * ss, h * ss
        pad = 2 * ss
        d = H - pad * 2

        img_off = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        dr_off = ImageDraw.Draw(img_off)
        dr_off.rounded_rectangle((0, 0, W - 1, H - 1), H // 2, fill="#2b2e42", outline="#383c54", width=ss)
        dr_off.ellipse((pad, pad, pad + d, pad + d), fill="#aeb2c6")

        img_on = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        dr_on = ImageDraw.Draw(img_on)
        dr_on.rounded_rectangle((0, 0, W - 1, H - 1), H // 2, fill=acc_hex)
        kx = W - pad - d
        dr_on.ellipse((kx, pad, kx + d, pad + d), fill="#14151e")

        return (
            ImageTk.PhotoImage(img_on.resize((w, h), Image.LANCZOS)),
            ImageTk.PhotoImage(img_off.resize((w, h), Image.LANCZOS)),
        )

    def _rebuild_switch_images(self, acc_hex):
        self._sw_img_on, self._sw_img_off = self._make_switch_pair(acc_hex)
        for var, lbl in list(self._switch_widgets):
            if lbl.winfo_exists():
                lbl.configure(image=self._sw_img_on if var.get() else self._sw_img_off)

    def _refresh_accent_ui(self):
        if not (self.win and self.win.winfo_exists()):
            return
        acc = self.app.current_accent()
        bg2, fg, dim = "#222433", "#f2f3f7", "#9497ab"
        self._hdr_icon = ImageTk.PhotoImage(make_app_icon(28, acc))
        if hasattr(self, "_hdr_icon_lbl") and self._hdr_icon_lbl.winfo_exists():
            self._hdr_icon_lbl.configure(image=self._hdr_icon)
        self._rebuild_switch_images(acc)
        for k, b in self._tab_btns.items():
            if b.winfo_exists():
                if k == self._active_tab:
                    b.configure(bg=acc, fg="#14151e")
                else:
                    b.configure(bg=bg2, fg=dim)
        if hasattr(self, "_close_btn") and self._close_btn.winfo_exists():
            self._close_btn.configure(bg=acc)
        if hasattr(self, "_dl_fck_btn") and self._dl_fck_btn.winfo_exists() and not self._downloading_fck:
            self._dl_fck_btn.configure(bg=acc)
        if hasattr(self, "_ly_off_lbl") and self._ly_off_lbl.winfo_exists():
            self._ly_off_lbl.configure(fg=acc)
        if hasattr(self, "_delay_val_lbl") and self._delay_val_lbl.winfo_exists():
            self._delay_val_lbl.configure(fg=acc)
        for refresh_fn in list(self._pill_groups):
            refresh_fn(acc)
        for refresh_fn in list(self._chip_Refreshers):
            refresh_fn(acc)
        for refresh_fn in list(self._slider_refreshers):
            refresh_fn(acc)

    @staticmethod
    def _bind_dynamic_wrap(lbl, watch_widget, pad=24, min_wrap=180):
        def _upd(ev):
            if ev.width > 60 and lbl.winfo_exists():
                nw = max(min_wrap, ev.width - pad)
                if int(lbl.cget("wraplength")) != nw:
                    lbl.configure(wraplength=nw)
        watch_widget.bind("<Configure>", _upd, add="+")

    def _make_flow_frame(self, parent, bg, hgap=5, vgap=5, hint_w=540):
        """Контейнер, который сам переносит плашки на следующую строку, чтобы ни одна кнопка не обрезалась."""
        flow = tk.Frame(parent, bg=bg, height=28)
        flow._hint_w = hint_w
        flow._last_w = 0
        flow._last_h = 0

        def _relayout(avail_w=None):
            if not flow.winfo_exists():
                return
            items = flow.winfo_children()
            if not items:
                return
            if avail_w is None or avail_w <= 40:
                cur_w = flow.winfo_width()
                avail_w = cur_w if cur_w > 40 else flow._hint_w
            cx, cy, row_h = 0, 0, 0
            for ch in items:
                bw = max(8, ch.winfo_reqwidth())
                bh = max(8, ch.winfo_reqheight())
                if cx > 0 and (cx + bw) > avail_w:
                    cx = 0
                    cy += row_h + vgap
                    row_h = 0
                ch.place(x=cx, y=cy)
                cx += bw + hgap
                if bh > row_h:
                    row_h = bh
            total_h = max(1, cy + row_h)
            if total_h != flow._last_h:
                flow._last_h = total_h
                flow.configure(height=total_h)
                if self.win and self.win.winfo_exists():
                    self.win.after_idle(self._update_active_scroll)

        def _on_cfg(ev):
            if ev.width > 40 and ev.width != flow._last_w:
                flow._last_w = ev.width
                _relayout(ev.width)

        flow.bind("<Configure>", _on_cfg)
        flow.relayout = _relayout
        self._flow_frames.append(_relayout)
        return flow

    def _make_slider(self, parent, min_v, max_v, init_v, on_change, card, bg2, acc, suffix="%", width=176):
        """Контрастный кастомный ползунок с яркой шкалой акцента и белым бегунком (вместо слепого tk.Scale)."""
        wrap = tk.Frame(parent, bg=card)
        state = {"val": max(min_v, min(max_v, int(round(init_v))))}
        W = int(round(width * min(1.35, max(1.0, self._dpi_k))))
        H = 22
        pad_x = 9
        cy = H // 2

        val_lbl = tk.Label(
            wrap, text=f"{state['val']}{suffix}", bg=bg2, fg=acc,
            font=("Segoe UI Semibold", 8), width=5, pady=2,
        )
        val_lbl.pack(side="right", padx=(7, 0))

        cv = tk.Canvas(wrap, width=W, height=H, bg=card, highlightthickness=0, bd=0, cursor="hand2")
        cv.pack(side="right")

        cv.create_line(pad_x, cy, W - pad_x, cy, width=6, capstyle="round", fill="#2e334d")
        fill_id = cv.create_line(pad_x, cy, pad_x + 1, cy, width=6, capstyle="round", fill=acc)
        knob_id = cv.create_oval(0, 0, 0, 0, fill="#ffffff", outline=acc, width=2)

        def _redraw(acc_now=None):
            if not cv.winfo_exists():
                return
            ac = acc_now or self.app.current_accent()
            span = max(1, max_v - min_v)
            ratio = min(1.0, max(0.0, (state["val"] - min_v) / span))
            kx = pad_x + (W - 2 * pad_x) * ratio
            if kx > pad_x + 1.0:
                cv.coords(fill_id, pad_x, cy, kx, cy)
                cv.itemconfigure(fill_id, fill=ac, state="normal")
            else:
                cv.itemconfigure(fill_id, state="hidden")
            r = 6.0
            cv.coords(knob_id, kx - r, cy - r, kx + r, cy + r)
            cv.itemconfigure(knob_id, outline=ac)
            if val_lbl.winfo_exists():
                val_lbl.configure(text=f"{state['val']}{suffix}", fg=ac)

        def _from_mouse(ex):
            ratio = min(1.0, max(0.0, (ex - pad_x) / max(1, W - 2 * pad_x)))
            nv = int(round(min_v + ratio * (max_v - min_v)))
            if nv != state["val"]:
                state["val"] = nv
                _redraw()
                if on_change:
                    on_change(nv)

        cv.bind("<Button-1>", lambda e: _from_mouse(e.x))
        cv.bind("<B1-Motion>", lambda e: _from_mouse(e.x))
        _redraw(acc)

        wrap.get = lambda: state["val"]
        wrap.set = lambda v: (
            state.__setitem__("val", max(min_v, min(max_v, int(round(v))))),
            _redraw(),
        )
        self._slider_refreshers.append(_redraw)
        return wrap

    def open(self):
        if self.win is not None and self.win.winfo_exists():
            self.win.lift()
            self.win.focus_force()
            return

        bg, bg2 = "#15161e", "#222433"
        card = "#1b1d28"
        fg = "#f2f3f7"
        dim = "#9497ab"
        acc = self.app.current_accent()

        self._switch_widgets.clear()
        self._pill_groups.clear()
        self._chip_Refreshers.clear()
        self._slider_refreshers.clear()
        self._flow_frames.clear()
        self._tab_canvases.clear()
        self._sw_img_on, self._sw_img_off = self._make_switch_pair(acc)

        w = tk.Toplevel(self.app.root)
        self.win = w
        w.title(f"{APP_TITLE} — Настройки")
        w.configure(bg=bg)
        w.resizable(True, True)
        w.attributes("-topmost", True)
        w.protocol("WM_DELETE_WINDOW", self._close)

        try:
            self._dpi_k = max(1.0, min(1.75, float(w.winfo_fpixels("1i")) / 96.0))
        except Exception:
            self._dpi_k = 1.0

        sw_scr = max(800, w.winfo_screenwidth())
        sh_scr = max(600, w.winfo_screenheight())
        W = min(int(round(636 * self._dpi_k)), sw_scr - 44)
        H = min(int(round(750 * self._dpi_k)), max(560, sh_scr - 64))
        w.minsize(min(560, sw_scr - 60), min(500, sh_scr - 80))
        sx = max(10, (sw_scr - W) // 2)
        sy = max(14, (sh_scr - H) // 2)
        w.geometry(f"{W}x{H}+{sx}+{sy}")

        # ---- Шапка (сначала упаковываем правые кнопки, чтобы их НИКОГДА не перекрывало!)
        hdr = tk.Frame(w, bg=bg, padx=18, pady=11)
        hdr.pack(fill="x")

        hdr_r = tk.Frame(hdr, bg=bg)
        hdr_r.pack(side="right", padx=(10, 0))
        self._upd_btn = tk.Label(
            hdr_r, text="🔄 Обновления", bg=bg2, fg=fg,
            font=("Segoe UI Semibold", 8), padx=9, pady=4, cursor="hand2",
        )
        self._upd_btn.pack(side="right")
        self._upd_btn.bind("<Button-1>", lambda e: self._on_upd_btn_click())

        gh_repo_btn = tk.Label(
            hdr_r, text="🌐 GitHub", bg=bg2, fg="#38bdf8",
            font=("Segoe UI Semibold", 8), padx=8, pady=4, cursor="hand2",
        )
        gh_repo_btn.pack(side="right", padx=(0, 5))
        gh_repo_btn.bind("<Button-1>", lambda e: open_app_github_page())

        self._help_btn = tk.Label(
            hdr_r, text="❓ Шпаргалка", bg=bg2, fg="#fbbf24",
            font=("Segoe UI Semibold", 8), padx=8, pady=4, cursor="hand2",
        )
        self._help_btn.pack(side="right", padx=(0, 5))
        self._help_btn.bind("<Button-1>", lambda e: self._toggle_onboarding_banner())
        self.refresh_update_badge()

        self._hdr_icon = ImageTk.PhotoImage(make_app_icon(28, acc))
        self._hdr_icon_lbl = tk.Label(hdr, image=self._hdr_icon, bg=bg)
        self._hdr_icon_lbl.pack(side="left", padx=(0, 10))
        th = tk.Frame(hdr, bg=bg)
        th.pack(side="left", fill="x", expand=True)
        hdr_family = "Monocraft" if self.app.has_monocraft else "Segoe UI Semibold"
        tk.Label(th, text=APP_TITLE, bg=bg, fg=fg, font=(hdr_family, 11, "bold"), anchor="w").pack(anchor="w")
        hdr_sub = tk.Label(
            th, text="Мини-плеер поверх Dota 2 и рабочего стола",
            bg=bg, fg=dim, font=("Segoe UI", 8), anchor="w", justify="left",
        )
        hdr_sub.pack(anchor="w", fill="x")
        self._bind_dynamic_wrap(hdr_sub, th, pad=8, min_wrap=140)

        # ---- Понятная карточка-шпаргалка для тех, кто зашёл впервые
        self._tip_wrap = tk.Frame(w, bg=bg, padx=18)
        self._tip_card = tk.Frame(
            self._tip_wrap, bg="#1e2233", padx=12, pady=8,
            highlightthickness=1, highlightbackground="#333956",
        )
        self._tip_card.pack(fill="x", pady=(0, 8))
        tip_top = tk.Frame(self._tip_card, bg="#1e2233")
        tip_top.pack(fill="x")
        tip_hide = tk.Label(
            tip_top, text="Понятно ✕", bg="#2a2f47", fg=fg,
            font=("Segoe UI Semibold", 8), padx=8, pady=2, cursor="hand2",
        )
        tip_hide.pack(side="right", padx=(8, 0))
        tip_hide.bind("<Button-1>", lambda e: self._dismiss_onboarding())
        tk.Label(
            tip_top, text="👋 Впервые тут? Всё уже настроено и работает само:",
            bg="#1e2233", fg="#fbbf24", font=("Segoe UI Semibold", 8), anchor="w",
        ).pack(side="left", fill="x", expand=True)

        for line in (
            "• Включи музыку где угодно (Яндекс Музыка, Spotify, ВК, браузер) — громкость меняется только у музыки.",
            "• Прямо в катке:  Ctrl + ←/→ переключает треки,  Ctrl + ↑/↓ меняет громкость,  Ctrl + Shift + S прячет плеер.",
            "• Мышке в Доте не мешает: при наведении курсора плеер сам пропускает клики (с зажатым Ctrl — можно кликать).",
        ):
            bl = tk.Label(
                self._tip_card, text=line, bg="#1e2233", fg="#d5d8e8",
                font=("Segoe UI", 8), anchor="w", justify="left", wraplength=max(320, W - 76),
            )
            bl.pack(anchor="w", fill="x", pady=(2, 0))
            self._bind_dynamic_wrap(bl, self._tip_card, pad=26, min_wrap=220)

        # ---- Вкладки (с авто-переносом, чтобы все 4 вкладки всегда были видны на любом масштабе DPI)
        self._tab_bar_wrap = tk.Frame(w, bg=bg, padx=18)
        self._tab_bar_wrap.pack(fill="x")
        self._tab_bar = self._make_flow_frame(self._tab_bar_wrap, bg, hgap=5, vgap=5, hint_w=max(420, W - 36))
        self._tab_bar.pack(fill="x")
        if not self.app.cfg.get("onboarding_dismissed", False):
            self._tip_wrap.pack(fill="x", before=self._tab_bar_wrap)

        # ---- Нижняя панель (упаковываем до body со side="bottom", чтобы футер никогда не вытеснялся!)
        ftr = tk.Frame(w, bg=bg, padx=18, pady=9)
        ftr.pack(fill="x", side="bottom")

        self._close_btn = tk.Label(
            ftr, text="Готово", bg=acc, fg="#14151e",
            font=("Segoe UI Semibold", 9), padx=18, pady=5, cursor="hand2",
        )
        self._close_btn.pack(side="right")
        self._close_btn.bind("<Button-1>", lambda e: self._close())

        rst_all_btn = tk.Label(
            ftr, text="↺ Сброс", bg=bg2, fg=dim,
            font=("Segoe UI", 8), padx=9, pady=5, cursor="hand2",
        )
        rst_all_btn.pack(side="right", padx=(0, 8))
        rst_all_btn.bind("<Button-1>", lambda e: self._reset_all_settings())

        tk.Label(
            ftr, text=f"v{APP_VERSION}  •  Нижнюю полоску плеера можно тянуть мышкой",
            bg=bg, fg=dim, font=("Segoe UI", 8), anchor="w",
        ).pack(side="left", fill="x", expand=True)

        self._tabs = {}
        self._tab_btns = {}
        body = tk.Frame(w, bg=bg, padx=18, pady=8)
        body.pack(fill="both", expand=True)

        tabs_spec = [
            ("look", "🎨 Вид плеера"),
            ("dota", "🎮 В игре (Dota 2)"),
            ("keys", "⌨ Клавиши"),
            ("sys", "⚙ Запуск и музыка"),
        ]
        for key, title in tabs_spec:
            b = tk.Label(
                self._tab_bar, text=title, bg=bg2, fg=dim,
                font=("Segoe UI Semibold", 9), padx=11, pady=6, cursor="hand2",
            )
            b.bind("<Button-1>", lambda e, k=key: self._switch_tab(k))
            self._tab_btns[key] = b

            outer, inner, cv = self._create_scrollable_tab(body, bg)
            self._tabs[key] = outer
            self._tab_canvases[key] = (cv, inner)
        self._tab_bar.relayout()

        self._build_look_tab(self._tab_canvases["look"][1], card, bg2, fg, dim, acc)
        self._build_dota_tab(self._tab_canvases["dota"][1], card, bg2, fg, dim, acc)
        self._build_keys_tab(self._tab_canvases["keys"][1], card, bg2, fg, dim, acc)
        self._build_sys_tab(self._tab_canvases["sys"][1], card, bg2, fg, dim, acc)

        w.bind("<KeyPress>", self._on_key_press)
        w.bind("<MouseWheel>", self._on_mousewheel)
        self._switch_tab("look")
        w.update_idletasks()
        for relayout_fn in list(self._flow_frames):
            relayout_fn()
        w.update_idletasks()
        self._update_active_scroll()
        apply_win11_corners(user32.GetParent(w.winfo_id()) or w.winfo_id(), bg2)

    def _toggle_onboarding_banner(self):
        if not (self.win and self.win.winfo_exists()):
            return
        if self._tip_wrap.winfo_ismapped():
            self._dismiss_onboarding()
        else:
            self.app.cfg["onboarding_dismissed"] = False
            save_config(self.app.cfg)
            self._tip_wrap.pack(fill="x", before=self._tab_bar_wrap)
            self._update_active_scroll()

    def _dismiss_onboarding(self):
        self.app.cfg["onboarding_dismissed"] = True
        save_config(self.app.cfg)
        if hasattr(self, "_tip_wrap") and self._tip_wrap.winfo_exists():
            self._tip_wrap.pack_forget()
            self._update_active_scroll()

    def _create_scrollable_tab(self, parent, bg):
        outer = tk.Frame(parent, bg=bg)
        cv = tk.Canvas(outer, bg=bg, highlightthickness=0, bd=0)
        sb = tk.Canvas(outer, width=8, bg="#191b26", highlightthickness=0, bd=0, cursor="hand2")
        thumb_id = sb.create_line(4, 6, 4, 40, width=5, capstyle="round", fill="#3d4363")
        sb_state = {"first": 0.0, "last": 1.0, "drag_y": None, "drag_first": 0.0, "hover": False}

        def _redraw_sb(_ev=None):
            if not sb.winfo_exists():
                return
            sh = max(24, sb.winfo_height())
            pad = 4
            usable = max(12, sh - pad * 2)
            f0 = max(0.0, min(1.0, sb_state["first"]))
            f1 = max(f0 + 0.05, min(1.0, sb_state["last"]))
            y0 = pad + usable * f0
            y1 = max(y0 + 18, min(sh - pad, pad + usable * f1))
            col = self.app.current_accent() if (sb_state["drag_y"] is not None or sb_state["hover"]) else "#3d4363"
            sb.coords(thumb_id, 4, y0, 4, y1)
            sb.itemconfigure(thumb_id, fill=col)

        def _on_yscroll(first, last):
            sb_state["first"] = float(first)
            sb_state["last"] = float(last)
            _redraw_sb()

        def _sb_press(ev):
            sh = max(24, sb.winfo_height())
            pad = 4
            usable = max(12, sh - pad * 2)
            y0 = pad + usable * sb_state["first"]
            y1 = max(y0 + 18, pad + usable * sb_state["last"])
            if not (y0 <= ev.y <= y1):
                span = max(0.05, sb_state["last"] - sb_state["first"])
                target = ((ev.y - pad) / usable) - span / 2.0
                cv.yview_moveto(max(0.0, min(1.0 - span, target)))
            sb_state["drag_y"] = ev.y
            sb_state["drag_first"] = sb_state["first"]
            _redraw_sb()

        def _sb_drag(ev):
            if sb_state["drag_y"] is None:
                return
            usable = max(12, max(24, sb.winfo_height()) - 8)
            cv.yview_moveto(max(0.0, min(1.0, sb_state["drag_first"] + (ev.y - sb_state["drag_y"]) / usable)))

        def _sb_release(_ev):
            sb_state["drag_y"] = None
            _redraw_sb()

        sb.bind("<Configure>", _redraw_sb)
        sb.bind("<Enter>", lambda e: (sb_state.__setitem__("hover", True), _redraw_sb()))
        sb.bind("<Leave>", lambda e: (sb_state.__setitem__("hover", False), _redraw_sb()))
        sb.bind("<Button-1>", _sb_press)
        sb.bind("<B1-Motion>", _sb_drag)
        sb.bind("<ButtonRelease-1>", _sb_release)

        inner = tk.Frame(cv, bg=bg)
        win_id = cv.create_window((0, 0), window=inner, anchor="nw")
        cv.pack(side="left", fill="both", expand=True)

        def _sync_scroll(_event=None):
            if not cv.winfo_exists():
                return
            cv.update_idletasks()
            req_h = inner.winfo_reqheight()
            vis_h = max(1, cv.winfo_height())
            if req_h > vis_h + 4:
                if not sb.winfo_ismapped():
                    sb.pack(side="right", fill="y", padx=(6, 0), before=cv)
                    cv.update_idletasks()
                    req_h = inner.winfo_reqheight()
                    vis_h = max(1, cv.winfo_height())
            else:
                if sb.winfo_ismapped():
                    sb.pack_forget()
                    cv.update_idletasks()
                cv.yview_moveto(0.0)
            cv.configure(scrollregion=(0, 0, max(1, cv.winfo_width()), max(req_h, vis_h)))
            _redraw_sb()

        def _on_cv_cfg(ev):
            cv.itemconfigure(win_id, width=ev.width)
            _sync_scroll()

        inner.bind("<Configure>", _sync_scroll)
        cv.bind("<Configure>", _on_cv_cfg)
        cv.configure(yscrollcommand=_on_yscroll)
        outer._sync_scroll = _sync_scroll
        return outer, inner, cv

    def _update_active_scroll(self):
        outer = self._tabs.get(self._active_tab)
        if outer and hasattr(outer, "_sync_scroll"):
            outer._sync_scroll()

    def _reveal_widget_in_active_tab(self, target):
        """Если пользователь раскрыл нижний спойлер настроек — мягко прокручиваем вниз, чтобы все его пункты сразу были видны."""
        if not (self.win and self.win.winfo_exists() and target.winfo_exists()):
            return
        self.win.update_idletasks()
        for relayout_fn in list(self._flow_frames):
            relayout_fn()
        self.win.update_idletasks()
        self._update_active_scroll()
        pair = self._tab_canvases.get(self._active_tab)
        if not pair:
            return
        cv, inner = pair
        total_h = max(1, inner.winfo_reqheight())
        vis_h = max(1, cv.winfo_height())
        if total_h <= vis_h + 4:
            return
        w_top = target.winfo_rooty() - inner.winfo_rooty()
        w_bot = w_top + target.winfo_height()
        cur_top = cv.yview()[0] * total_h
        if w_bot > cur_top + vis_h - 6:
            goal_top = min(max(0, w_top - 8), max(cur_top, w_bot - vis_h + 14))
            cv.yview_moveto(max(0.0, min(1.0, goal_top / total_h)))

    def _on_mousewheel(self, event):
        if not (self.win and self.win.winfo_exists()):
            return
        pair = self._tab_canvases.get(self._active_tab)
        if not pair:
            return
        cv, inner = pair
        if inner.winfo_reqheight() <= cv.winfo_height() + 4:
            return
        steps = -1 * int(event.delta / 120) if event.delta else 0
        if steps:
            cv.yview_scroll(steps, "units")

    def _switch_tab(self, active_key):
        self._cancel_recording()
        self._stop_ptt_rec()
        self._active_tab = active_key
        acc = self.app.current_accent()
        bg2, dim = "#222433", "#9497ab"
        for k, f in self._tabs.items():
            f.pack_forget()
            b = self._tab_btns[k]
            if k == active_key:
                b.configure(bg=acc, fg="#14151e")
            else:
                b.configure(bg=bg2, fg=dim)
        self._tabs[active_key].pack(fill="both", expand=True)

        def _after_tab():
            if not (self.win and self.win.winfo_exists()):
                return
            self.win.update_idletasks()
            for relayout_fn in list(self._flow_frames):
                relayout_fn()
            self._update_active_scroll()

        self.win.after(10, _after_tab)

    def _section(self, parent, title, card, fg, subtitle=None, dim="#9497ab"):
        box = tk.Frame(
            parent, bg=card, padx=12, pady=8,
            highlightthickness=1, highlightbackground="#26293a",
        )
        box.pack(fill="x", pady=(0, 7))
        tk.Label(box, text=title, bg=card, fg=fg, font=("Segoe UI Semibold", 9), anchor="w").pack(anchor="w")
        if subtitle:
            sub_lbl = tk.Label(
                box, text=subtitle, bg=card, fg=dim,
                font=("Segoe UI", 8), anchor="w", justify="left", wraplength=540,
            )
            sub_lbl.pack(anchor="w", fill="x", pady=(1, 5))
            self._bind_dynamic_wrap(sub_lbl, box, pad=26, min_wrap=200)
        else:
            tk.Frame(box, bg=card, height=4).pack(fill="x")
        return box

    def _toggle_row(self, parent, title, subtitle, var, on_change, card, fg, dim, pad_top=3):
        row = tk.Frame(parent, bg=card)
        row.pack(fill="x", pady=(pad_top, 2))
        sw_lbl = tk.Label(
            row, image=self._sw_img_on if var.get() else self._sw_img_off,
            bg=card, cursor="hand2",
        )
        sw_lbl.pack(side="right", padx=(10, 0), anchor="n", pady=(2, 0))

        txt_col = tk.Frame(row, bg=card)
        txt_col.pack(side="left", fill="x", expand=True)
        t_lbl = tk.Label(
            txt_col, text=title, bg=card, fg=fg,
            font=("Segoe UI Semibold", 8), anchor="w", justify="left", cursor="hand2",
        )
        t_lbl.pack(anchor="w", fill="x")
        self._bind_dynamic_wrap(t_lbl, txt_col, pad=8, min_wrap=160)
        if subtitle:
            s_lbl = tk.Label(
                txt_col, text=subtitle, bg=card, fg=dim,
                font=("Segoe UI", 8), anchor="w", justify="left", wraplength=480, cursor="hand2",
            )
            s_lbl.pack(anchor="w", fill="x")
            self._bind_dynamic_wrap(s_lbl, txt_col, pad=8, min_wrap=160)
        else:
            s_lbl = None

        def _refresh_img(*_args):
            if sw_lbl.winfo_exists():
                sw_lbl.configure(image=self._sw_img_on if var.get() else self._sw_img_off)

        def _on_click(_e=None):
            var.set(not bool(var.get()))
            _refresh_img()
            if on_change:
                on_change()

        var.trace_add("write", _refresh_img)
        self._switch_widgets.append((var, sw_lbl))
        for wdg in (sw_lbl, t_lbl, s_lbl):
            if wdg is not None:
                wdg.bind("<Button-1>", _on_click)
        return row

    def _pill_selector(self, parent, var, options, on_change, card, bg2, fg, container=None, hint_w=500):
        wrap = container if container is not None else self._make_flow_frame(parent, card, hgap=5, vgap=5, hint_w=hint_w)
        btns = {}

        def _refresh(acc_now=None):
            ac = acc_now or self.app.current_accent()
            cur = var.get()
            for val, b in btns.items():
                if not b.winfo_exists():
                    continue
                if val == cur:
                    b.configure(bg=ac, fg="#14151e")
                else:
                    b.configure(bg=bg2, fg=fg)

        def _pick(val):
            var.set(val)
            _refresh()
            if on_change:
                on_change()

        for val, text in options:
            b = tk.Label(
                wrap, text=text, bg=bg2, fg=fg,
                font=("Segoe UI Semibold", 8), padx=9, pady=4, cursor="hand2",
            )
            b.bind("<Button-1>", lambda e, v=val: _pick(v))
            btns[val] = b

        _refresh()
        if hasattr(wrap, "relayout"):
            wrap.relayout()
        self._pill_groups.append(_refresh)
        return wrap

    def _collapsible(self, parent, title_closed, title_open, card, bg2, fg, dim):
        holder = tk.Frame(parent, bg=parent.cget("bg"))
        holder.pack(fill="x", pady=(1, 6))
        hdr_btn = tk.Label(
            holder, text=f"▸  {title_closed}", bg=bg2, fg=dim,
            font=("Segoe UI Semibold", 8), padx=11, pady=6, anchor="w", justify="left", cursor="hand2",
        )
        hdr_btn.pack(fill="x")
        self._bind_dynamic_wrap(hdr_btn, holder, pad=24, min_wrap=200)
        content = tk.Frame(
            holder, bg=card, padx=12, pady=8,
            highlightthickness=1, highlightbackground="#26293a",
        )
        state = {"open": False}

        def _toggle(_e=None):
            state["open"] = not state["open"]
            if state["open"]:
                hdr_btn.configure(text=f"▾  {title_open}", fg=fg)
                content.pack(fill="x", pady=(3, 0))
                self.win.after(15, lambda: self._reveal_widget_in_active_tab(holder))
            else:
                hdr_btn.configure(text=f"▸  {title_closed}", fg=dim)
                content.pack_forget()
                self._update_active_scroll()

        hdr_btn.bind("<Button-1>", _toggle)
        return content

    # ---- Вкладка 1: Вид плеера
    def _build_look_tab(self, parent, card, bg2, fg, dim, acc):
        cfg = self.app.cfg

        s1 = self._section(
            parent, "Размер и расположение плеера", card, fg,
            subtitle="Выбери удобный размер или перетащи сам плеер мышкой в любое место экрана.",
            dim=dim,
        )
        self._style_var = tk.StringVar(value=cfg.get("style", "compact"))
        st_pills = self._pill_selector(
            s1, self._style_var,
            [
                ("compact", "Стандартный (с кнопками)"),
                ("mini", "Мини-полоска"),
                ("hud", "Только трек"),
            ],
            self._apply_look, card, bg2, fg,
        )
        st_pills.pack(fill="x", pady=(0, 7))

        tk.Label(
            s1, text="Быстро поставить на экран:", bg=card, fg=dim, font=("Segoe UI", 8), anchor="w",
        ).pack(anchor="w", pady=(0, 3))
        pos_flow = self._make_flow_frame(s1, card, hgap=5, vgap=5, hint_w=540)
        pos_flow.pack(fill="x")
        for pcode, plbl in POSITION_PRESETS:
            pb = tk.Label(
                pos_flow, text=plbl, bg=bg2, fg=fg, font=("Segoe UI", 8),
                padx=8, pady=4, cursor="hand2",
            )
            pb.bind("<Button-1>", lambda e, c=pcode: self.app.apply_position_preset(c))
            pb.bind("<Enter>", lambda e, b=pb: b.configure(bg="#2d3045"))
            pb.bind("<Leave>", lambda e, b=pb: b.configure(bg=bg2))
        pos_flow.relayout()

        s2 = self._section(parent, "Цвета, фон и шрифт", card, fg, dim=dim)
        sw_row = tk.Frame(s2, bg=card)
        sw_row.pack(fill="x", pady=(0, 6))
        tk.Label(sw_row, text="Цвет:", bg=card, fg=dim, font=("Segoe UI", 8), width=8, anchor="w").pack(
            side="left", anchor="n", pady=(3, 0)
        )
        sw_flow = self._make_flow_frame(sw_row, card, hgap=6, vgap=5, hint_w=460)
        sw_flow.pack(side="left", fill="x", expand=True)

        is_cham = bool(cfg.get("chameleon", True))
        self._cham_btn = tk.Label(
            sw_flow, text="🌈 Под обложку",
            bg=acc if is_cham else bg2,
            fg="#14151e" if is_cham else fg,
            font=("Segoe UI Semibold", 8), padx=9, pady=3, cursor="hand2",
        )
        self._cham_btn.bind("<Button-1>", lambda e: self._enable_chameleon(card))

        self._swatches = {}
        for _name, hex_c in ACCENT_PRESETS:
            c = tk.Canvas(sw_flow, width=22, height=22, bg=card, highlightthickness=0, cursor="hand2")
            ring = "#ffffff" if (not is_cham and hex_c.lower() == cfg.get("accent", "").lower()) else card
            c.create_oval(2, 2, 20, 20, fill=hex_c, outline=ring, width=2, tags="dot")
            c.bind("<Button-1>", lambda e, hc=hex_c: self._pick_accent(hc, card))
            self._swatches[hex_c.lower()] = c
        sw_flow.relayout()

        bg_row = tk.Frame(s2, bg=card)
        bg_row.pack(fill="x", pady=(0, 6))
        tk.Label(bg_row, text="Фон:", bg=card, fg=dim, font=("Segoe UI", 8), width=8, anchor="w").pack(
            side="left", anchor="n", pady=(4, 0)
        )
        bg_flow = self._make_flow_frame(bg_row, card, hgap=5, vgap=5, hint_w=460)
        bg_flow.pack(side="left", fill="x", expand=True)
        self._bg_var = tk.StringVar(value=cfg.get("bg_theme", "Обои"))
        self._pill_selector(
            bg_row, self._bg_var,
            [
                ("Обои", "Картинка"),
                ("Графит", "Тёмный"),
                ("OLED Чёрный", "Чёрный"),
                ("Тёмный индиго", "Синий"),
            ],
            self._apply_look, card, bg2, fg, container=bg_flow,
        )
        wp_pick = tk.Label(bg_flow, text="🖼 Своя…", bg=bg2, fg=fg, font=("Segoe UI", 8), padx=8, pady=4, cursor="hand2")
        wp_pick.bind("<Button-1>", lambda e: self._pick_wallpaper())
        wp_def = tk.Label(bg_flow, text="Стандартная", bg=bg2, fg=dim, font=("Segoe UI", 8), padx=8, pady=4, cursor="hand2")
        wp_def.bind("<Button-1>", lambda e: self._reset_wallpaper())
        bg_flow.relayout()

        fnt_row = tk.Frame(s2, bg=card)
        fnt_row.pack(fill="x")
        tk.Label(fnt_row, text="Шрифт:", bg=card, fg=dim, font=("Segoe UI", 8), width=8, anchor="w").pack(
            side="left", anchor="n", pady=(4, 0)
        )
        self._font_var = tk.StringVar(value=cfg.get("font_mode", "minecraft"))
        fnt_pills = self._pill_selector(
            fnt_row, self._font_var,
            [("minecraft", "Пиксельный (Minecraft)"), ("modern", "Обычный гладкий")],
            self._apply_look, card, bg2, fg, hint_w=460,
        )
        fnt_pills.pack(side="left", fill="x", expand=True)

        s_widgets = self._section(
            parent, "Что показывать на плеере", card, fg,
            subtitle="Всё лишнее можно выключить в один клик — плеер станет ещё минималистичнее.",
            dim=dim,
        )
        self._lyrics_var = tk.BooleanVar(value=bool(cfg.get("show_lyrics", True)))
        self._toggle_row(
            s_widgets, "🎤 Живой текст песни (караоке)",
            "Слова трека плавно появляются прямо на плеере в такт музыке",
            self._lyrics_var, lambda: self.app.set_show_lyrics(self._lyrics_var.get(), notify=False),
            card, fg, dim, pad_top=0,
        )

        self._eq_var = tk.BooleanVar(value=bool(cfg.get("show_eq", True)))
        self._toggle_row(
            s_widgets, "📊 Эквалайзер",
            "Анимированные полоски справа от названия прыгают под бит",
            self._eq_var, lambda: self.app.set_show_eq(self._eq_var.get(), notify=False),
            card, fg, dim,
        )

        self._clock_var = tk.BooleanVar(value=bool(cfg.get("show_clock", True)))
        self._toggle_row(
            s_widgets, "🕒 Текущее время (часы)",
            "Показывает реальное время на карточке (клик по часам включает секунды)",
            self._clock_var, lambda: self.app.set_show_clock(self._clock_var.get(), notify=False),
            card, fg, dim,
        )

        self._hist_var = tk.BooleanVar(value=bool(cfg.get("history_enabled", True)))
        self._toggle_row(
            s_widgets, "🕘 История треков по клику на обложку",
            "Нажми на обложку альбома, чтобы посмотреть последние 15 песен",
            self._hist_var, lambda: self.app.set_history_enabled(self._hist_var.get(), notify=False),
            card, fg, dim,
        )

        self._eco_var = tk.BooleanVar(value=bool(cfg.get("eco_mode", False)))
        self._toggle_row(
            s_widgets, "⚡ Эко-режим (слабый ПК)",
            "Снижает нагрузку на видеокарту и процессор (~15 FPS, облегчённые эффекты)",
            self._eco_var, lambda: self.app.set_eco_mode(self._eco_var.get(), notify=False),
            card, fg, dim,
        )

        adv = self._collapsible(
            parent,
            "Тонкая настройка вида (прозрачность, подгон текста, закрепление…)",
            "Тонкая настройка вида",
            card, bg2, fg, dim,
        )

        r_alpha = tk.Frame(adv, bg=card)
        r_alpha.pack(fill="x", pady=(0, 6))
        self._alpha_scale = self._make_slider(
            r_alpha, 45, 100, int(round(cfg.get("alpha", 0.93) * 100)),
            self._on_alpha_slide, card, bg2, acc, suffix="%",
        )
        self._alpha_scale.pack(side="right")
        tk.Label(
            r_alpha, text="Непрозрачность окна:", bg=card, fg=fg, font=("Segoe UI", 8), anchor="w",
        ).pack(side="left", fill="x", expand=True)

        ly_row = tk.Frame(adv, bg=card)
        ly_row.pack(fill="x", pady=(2, 6))

        def _fmt_off(ms):
            return f"{int(ms) / 1000.0:+.2f}с"

        ly_ctrls = tk.Frame(ly_row, bg=card)
        ly_ctrls.pack(side="right", padx=(8, 0))

        self._ly_off_lbl = tk.Label(
            ly_ctrls, text=_fmt_off(cfg.get("lyric_offset_ms", 320)),
            bg=card, fg=acc, font=("Segoe UI Semibold", 8), width=7,
        )

        def _shift_ly_off(delta_ms=None, reset=False):
            if reset:
                cur_ms = 320
            else:
                cur_ms = max(-1500, min(1500, int(self.app.cfg.get("lyric_offset_ms", 320)) + int(delta_ms or 0)))
            self.app.set_lyric_offset_ms(cur_ms)
            if hasattr(self, "_ly_off_lbl") and self._ly_off_lbl.winfo_exists():
                self._ly_off_lbl.configure(text=_fmt_off(cur_ms))

        minus_ly = tk.Label(ly_ctrls, text="−0.1с", bg=bg2, fg=fg, font=("Segoe UI", 8), padx=7, pady=3, cursor="hand2")
        minus_ly.pack(side="left")
        minus_ly.bind("<Button-1>", lambda e: _shift_ly_off(-100))

        self._ly_off_lbl.pack(side="left", padx=2)

        plus_ly = tk.Label(ly_ctrls, text="+0.1с", bg=bg2, fg=fg, font=("Segoe UI", 8), padx=7, pady=3, cursor="hand2")
        plus_ly.pack(side="left", padx=(0, 4))
        plus_ly.bind("<Button-1>", lambda e: _shift_ly_off(100))

        rst_ly = tk.Label(ly_ctrls, text="Сброс", bg=bg2, fg=dim, font=("Segoe UI", 8), padx=7, pady=3, cursor="hand2")
        rst_ly.pack(side="left")
        rst_ly.bind("<Button-1>", lambda e: _shift_ly_off(reset=True))

        ly_txt = tk.Label(
            ly_row, text="Подгон текста караоке (если спешит / отстаёт):",
            bg=card, fg=fg, font=("Segoe UI", 8), anchor="w", justify="left",
        )
        ly_txt.pack(side="left", fill="x", expand=True)
        self._bind_dynamic_wrap(ly_txt, ly_row, pad=210, min_wrap=140)

        r_step = tk.Frame(adv, bg=card)
        r_step.pack(fill="x", pady=(2, 6))
        tk.Label(r_step, text="Шаг изменения громкости:", bg=card, fg=fg, font=("Segoe UI", 8)).pack(
            side="left", anchor="n", pady=(4, 0), padx=(0, 10)
        )
        self._step_var = tk.IntVar(value=int(cfg.get("volume_step", 5)))
        self._pill_selector(
            r_step, self._step_var, [(2, "2%"), (5, "5%"), (10, "10%")],
            self._apply_behavior, card, bg2, fg, hint_w=300,
        ).pack(side="left", fill="x", expand=True)

        r_flash = tk.Frame(adv, bg=card)
        r_flash.pack(fill="x", pady=(0, 6))
        tk.Label(r_flash, text="Показ при новом треке (когда скрыт):", bg=card, fg=fg, font=("Segoe UI", 8)).pack(
            side="left", anchor="n", pady=(4, 0), padx=(0, 10)
        )
        self._flash_var = tk.DoubleVar(value=float(cfg.get("flash_seconds", 2.5)))
        self._pill_selector(
            r_flash, self._flash_var,
            [(0.0, "Выкл"), (1.5, "1.5 с"), (2.5, "2.5 с"), (4.0, "4 с")],
            self._apply_behavior, card, bg2, fg, hint_w=300,
        ).pack(side="left", fill="x", expand=True)

        self._snap_var = tk.BooleanVar(value=bool(cfg.get("snap_edges", True)))
        self._toggle_row(
            adv, "Примагничивать к краям экрана",
            "Помогает ровно прижать плеер к углу или границе монитора при перетаскивании",
            self._snap_var, self._apply_behavior, card, fg, dim,
        )

        self._lock_var = tk.BooleanVar(value=bool(cfg.get("locked", False)))
        self._toggle_row(
            adv, "Закрепить плеер на месте",
            "Защищает от случайного сдвига мышкой",
            self._lock_var, self._apply_behavior, card, fg, dim,
        )

    # ---- Вкладка 2: В игре (Dota 2)
    def _build_dota_tab(self, parent, card, bg2, fg, dim, acc):
        cfg = self.app.cfg

        s1 = self._section(parent, "Защита от случайных кликов в катке", card, fg, dim=dim)
        self._dodge_var = tk.BooleanVar(value=bool(cfg.get("dodge_enabled", True)))
        self._toggle_row(
            s1, "🖱 Не мешать мышке в игре (Уворот от курсора)",
            "Когда наводишь мышку на плеер в Dota 2, он становится почти прозрачным и пропускает все клики в игру. Зажми Ctrl, если хочешь нажать кнопку на самом плеере.",
            self._dodge_var, self._save_dota_tab, card, fg, dim, pad_top=0,
        )

        s3 = self._section(parent, "Умная громкость во время матча", card, fg, dim=dim)
        self._gsi_var = tk.BooleanVar(value=bool(cfg.get("gsi_enabled", True)))
        self._toggle_row(
            s3, "🔉 Сама делает тише в бою и громче в таверне",
            "В главном меню, на паузе и пока герой мёртв — музыка играет громче. Когда ты живой на карте — убавляется, чтобы слышать игру.",
            self._gsi_var, self._save_dota_tab, card, fg, dim, pad_top=0,
        )

        r_chill = tk.Frame(s3, bg=card)
        r_chill.pack(fill="x", pady=(6, 4))
        self._chill_scale = self._make_slider(
            r_chill, 10, 100, int(cfg.get("gsi_chill_vol", 65)),
            lambda _v: self._save_dota_tab(), card, bg2, acc, suffix="%",
        )
        self._chill_scale.pack(side="right")
        tk.Label(
            r_chill, text="Громкость в меню и таверне:", bg=card, fg=dim,
            font=("Segoe UI", 8), anchor="w",
        ).pack(side="left", fill="x", expand=True)

        r_combat = tk.Frame(s3, bg=card)
        r_combat.pack(fill="x", pady=(0, 4))
        self._combat_scale = self._make_slider(
            r_combat, 5, 100, int(cfg.get("gsi_combat_vol", 30)),
            lambda _v: self._save_dota_tab(), card, bg2, acc, suffix="%",
        )
        self._combat_scale.pack(side="right")
        tk.Label(
            r_combat, text="Громкость в бою, когда живой:", bg=card, fg=dim,
            font=("Segoe UI", 8), anchor="w",
        ).pack(side="left", fill="x", expand=True)

        ok_gsi, info_gsi = ensure_dota_gsi_installed()
        st_txt = (
            f"✓ Автоматически подключено к Dota 2 ({self.app.gsi_status_label()})"
            if ok_gsi else f"Папка Dota 2 пока не найдена: {info_gsi}"
        )
        gsi_lbl = tk.Label(
            s3, text=st_txt, bg=card, fg="#10b981" if ok_gsi else dim,
            font=("Segoe UI", 8), anchor="w", justify="left", wraplength=520,
        )
        gsi_lbl.pack(anchor="w", fill="x", pady=(2, 0))
        self._bind_dynamic_wrap(gsi_lbl, s3, pad=26, min_wrap=200)

        s_tm = self._section(parent, "Напоминалки по таймингам карты", card, fg, dim=dim)
        self._gtimers_var = tk.BooleanVar(value=bool(cfg.get("gsi_timers", True)))
        self._toggle_row(
            s_tm, "⏰ Напоминать о рунах, лотосах и торменторе",
            "За 15–20 секунд до появления объекта покажет короткую подсказку на карточке плеера.",
            self._gtimers_var, self._save_dota_tab, card, fg, dim, pad_top=0,
        )

        tm_flow = self._make_flow_frame(s_tm, card, hgap=5, vgap=5, hint_w=540)
        tm_flow.pack(fill="x", pady=(5, 0))
        self._tm_lotus_var = tk.BooleanVar(value=bool(cfg.get("gsi_timer_lotus", True)))
        self._tm_wisdom_var = tk.BooleanVar(value=bool(cfg.get("gsi_timer_wisdom", True)))
        self._tm_torm_var = tk.BooleanVar(value=bool(cfg.get("gsi_timer_tormentor", True)))
        self._tm_power_var = tk.BooleanVar(value=bool(cfg.get("gsi_timer_power", False)))

        chip_specs = [
            (self._tm_lotus_var, "🌸 Лотос 3:00"),
            (self._tm_wisdom_var, "📘 Мудрость 7:00"),
            (self._tm_torm_var, "🛡 Торментор 20:00"),
            (self._tm_power_var, "💧 Руна 2:00"),
        ]
        chip_btns = []
        for var, txt in chip_specs:
            cb = tk.Label(tm_flow, text=txt, font=("Segoe UI Semibold", 8), padx=9, pady=4, cursor="hand2")
            chip_btns.append((var, cb))

        def _refresh_chips(acc_now=None):
            ac = acc_now or self.app.current_accent()
            for v, b in chip_btns:
                if not b.winfo_exists():
                    continue
                if v.get():
                    b.configure(bg=ac, fg="#14151e")
                else:
                    b.configure(bg=bg2, fg=dim)

        for var, cb in chip_btns:
            def _toggle_chip(_e=None, v=var):
                v.set(not bool(v.get()))
                _refresh_chips()
                self._save_dota_tab()
            cb.bind("<Button-1>", _toggle_chip)

        _refresh_chips()
        tm_flow.relayout()
        self._chip_Refreshers.append(_refresh_chips)

        s2 = self._section(parent, "Приглушение музыки, когда говоришь в войс", card, fg, dim=dim)
        self._ptt_var = tk.BooleanVar(value=bool(cfg.get("ptt_enabled", False)))
        self._toggle_row(
            s2, "🎙 Убавлять музыку при зажатии кнопки микрофона",
            "Пока держишь кнопку голосового чата, музыка плавно притихает, чтобы тиммейтов и тебя было лучше слышно.",
            self._ptt_var, self._save_dota_tab, card, fg, dim, pad_top=0,
        )

        ptt_row = tk.Frame(s2, bg=card)
        ptt_row.pack(fill="x", pady=(5, 6))
        self._ptt_btn = tk.Label(
            ptt_row, text=format_vk_single(cfg.get("ptt_vk", 0x05)),
            bg=bg2, fg=fg, font=("Segoe UI Semibold", 8), width=20, pady=3, cursor="hand2",
        )
        self._ptt_btn.pack(side="right", padx=(8, 0))
        self._ptt_btn.bind("<Button-1>", lambda e: self._start_ptt_rec(self.app.current_accent(), bg2, fg))
        tk.Label(
            ptt_row, text="Кнопка микрофона (нажми справа, чтобы сменить):", bg=card, fg=dim,
            font=("Segoe UI", 8), anchor="w",
        ).pack(side="left", fill="x", expand=True)

        duck_row = tk.Frame(s2, bg=card)
        duck_row.pack(fill="x")
        tk.Label(duck_row, text="Насколько делать тише:", bg=card, fg=dim, font=("Segoe UI", 8)).pack(
            side="left", anchor="n", pady=(4, 0), padx=(0, 8)
        )
        self._duck_var = tk.IntVar(value=int(cfg.get("ptt_duck_pct", 25)))
        self._pill_selector(
            duck_row, self._duck_var,
            [(15, "Сильно (до 15%)"), (25, "Средне (до 25%)"), (45, "Слегка (до 45%)")],
            self._save_dota_tab, card, bg2, fg, hint_w=380,
        ).pack(side="left", fill="x", expand=True)

        adv_dota = self._collapsible(
            parent,
            "Дополнительно (режим пропуска кликов вне игры)",
            "Дополнительно: пропуск кликов",
            card, bg2, fg, dim,
        )
        dg_row = tk.Frame(adv_dota, bg=card)
        dg_row.pack(fill="x", pady=(0, 6))
        tk.Label(dg_row, text="Где работает уворот от курсора:", bg=card, fg=fg, font=("Segoe UI", 8)).pack(
            side="left", anchor="n", pady=(4, 0), padx=(0, 8)
        )
        self._dodge_mode_var = tk.StringVar(value=cfg.get("dodge_mode", "dota"))
        self._pill_selector(
            dg_row, self._dodge_mode_var,
            [("dota", "Только в Dota 2"), ("always", "Везде (Ctrl = клик)")],
            self._save_dota_tab, card, bg2, fg, hint_w=340,
        ).pack(side="left", fill="x", expand=True)

        self._ghost_var = tk.BooleanVar(value=bool(cfg.get("click_through", False)))
        self._toggle_row(
            adv_dota, "👻 Вечный призрачный режим",
            "Всегда пропускать клики сквозь плеер без наведения мыши (нажать на плеер можно только с зажатым Ctrl).",
            self._ghost_var, lambda: self.app.set_click_through(self._ghost_var.get()),
            card, fg, dim,
        )

    def _start_ptt_rec(self, acc, bg2, fg):
        self._cancel_recording()
        self._recording_ptt = True
        self._ptt_btn.configure(text="Нажми кнопку...", bg=acc, fg="#14151e")
        self._ptt_rec_t0 = time.monotonic()
        self._poll_ptt_key(bg2, fg)

    def _poll_ptt_key(self, bg2, fg):
        if not self._recording_ptt or not self.win or not self.win.winfo_exists():
            return
        if time.monotonic() - self._ptt_rec_t0 > 0.20:
            if user32.GetAsyncKeyState(0x1B) & 0x8000:
                self._stop_ptt_rec()
                return
            for vk in list(range(0x04, 0x07)) + list(range(0x08, 0xFE)):
                if vk in (0x1B, 0x5B, 0x5C):
                    continue
                if user32.GetAsyncKeyState(vk) & 0x8000:
                    if vk in (0xA0, 0xA1):
                        vk = 0x10
                    elif vk in (0xA2, 0xA3):
                        vk = 0x11
                    elif vk in (0xA4, 0xA5):
                        vk = 0x12
                    self.app.cfg["ptt_vk"] = vk
                    save_config(self.app.cfg)
                    self._stop_ptt_rec()
                    return
        self._ptt_poll_job = self.win.after(35, self._poll_ptt_key, bg2, fg)

    def _stop_ptt_rec(self):
        self._recording_ptt = False
        if self._ptt_poll_job and self.win and self.win.winfo_exists():
            try:
                self.win.after_cancel(self._ptt_poll_job)
            except Exception:
                pass
        self._ptt_poll_job = None
        if hasattr(self, "_ptt_btn") and self._ptt_btn.winfo_exists():
            self._ptt_btn.configure(
                text=format_vk_single(self.app.cfg.get("ptt_vk", 0x05)),
                bg="#222433", fg="#f2f3f7",
            )

    def _save_dota_tab(self):
        self.app.cfg["dodge_enabled"] = bool(self._dodge_var.get())
        self.app.cfg["dodge_mode"] = self._dodge_mode_var.get()
        self.app.cfg["gsi_timers"] = bool(self._gtimers_var.get())
        self.app.cfg["gsi_timer_lotus"] = bool(self._tm_lotus_var.get())
        self.app.cfg["gsi_timer_wisdom"] = bool(self._tm_wisdom_var.get())
        self.app.cfg["gsi_timer_tormentor"] = bool(self._tm_torm_var.get())
        self.app.cfg["gsi_timer_power"] = bool(self._tm_power_var.get())
        self.app.cfg["ptt_enabled"] = bool(self._ptt_var.get())
        self.app.cfg["ptt_duck_pct"] = int(self._duck_var.get())
        self.app.cfg["gsi_enabled"] = bool(self._gsi_var.get())
        self.app.cfg["gsi_chill_vol"] = int(self._chill_scale.get())
        self.app.cfg["gsi_combat_vol"] = int(self._combat_scale.get())
        save_config(self.app.cfg)
        self.app.apply_gsi_now()

    def _pick_wallpaper(self):
        path = filedialog.askopenfilename(
            parent=self.win, title="Выбери картинку на фон плеера",
            filetypes=[("Изображения", "*.jpg *.jpeg *.png *.webp *.bmp")],
        )
        if path:
            self.app.cfg["custom_wallpaper"] = path
            self._bg_var.set("Обои")
            self._apply_look()
            self._refresh_accent_ui()

    def _reset_wallpaper(self):
        self.app.cfg["custom_wallpaper"] = ""
        self._bg_var.set("Обои")
        self._apply_look()
        self._refresh_accent_ui()

    def _enable_chameleon(self, card_bg):
        self.app.cfg["chameleon"] = True
        for cv in self._swatches.values():
            cv.itemconfigure("dot", outline=card_bg)
        self.app.recompute_chameleon()
        self._cham_btn.configure(bg=self.app.current_accent(), fg="#14151e")
        self._apply_look()
        self._refresh_accent_ui()

    def _pick_accent(self, hex_c, card_bg):
        self.app.cfg["chameleon"] = False
        self.app.cfg["accent"] = hex_c
        for k, cv in self._swatches.items():
            cv.itemconfigure("dot", outline="#ffffff" if k == hex_c.lower() else card_bg)
        if hasattr(self, "_cham_btn"):
            self._cham_btn.configure(bg="#222433", fg="#f2f3f7")
        self._apply_look()
        self._refresh_accent_ui()

    def _on_alpha_slide(self, val):
        self.app.set_alpha(val / 100.0)

    def _apply_look(self):
        self.app.cfg["style"] = self._style_var.get()
        self.app.cfg["bg_theme"] = self._bg_var.get()
        self.app.cfg["font_mode"] = self._font_var.get()
        save_config(self.app.cfg)
        self.app.rebuild_ui()

    def _apply_behavior(self):
        self.app.cfg["volume_step"] = int(self._step_var.get())
        self.app.cfg["flash_seconds"] = float(self._flash_var.get())
        self.app.cfg["locked"] = bool(self._lock_var.get())
        if hasattr(self, "_snap_var"):
            self.app.cfg["snap_edges"] = bool(self._snap_var.get())
        save_config(self.app.cfg)

    # ---- Вкладка 3: Клавиши
    def _add_hotkey_row(self, parent, action, label, hks, card, bg2, fg, dim):
        row = tk.Frame(parent, bg=card)
        row.pack(fill="x", pady=2)

        clr = tk.Label(row, text="✕", bg=bg2, fg=dim, font=("Segoe UI", 8), padx=7, pady=3, cursor="hand2")
        clr.pack(side="right", padx=(4, 0))
        clr.bind("<Button-1>", lambda e, a=action: self._clear_bind(a, bg2, fg))

        btn = tk.Label(
            row, text=format_hotkey(hks.get(action)), bg=bg2, fg=fg,
            font=("Segoe UI Semibold", 8), width=20, pady=3, cursor="hand2",
        )
        btn.pack(side="right", padx=(8, 0))
        btn.bind("<Button-1>", lambda e, a=action: self._start_recording(a, self.app.current_accent(), bg2, fg))
        self._rec_buttons[action] = btn

        tk.Label(row, text=label, bg=card, fg=fg, font=("Segoe UI", 8), anchor="w").pack(
            side="left", fill="x", expand=True
        )

    def _build_keys_tab(self, parent, card, bg2, fg, dim, acc):
        s_main = self._section(
            parent, "⭐ Основные клавиши (работают прямо в игре)", card, fg,
            subtitle="Кликни по кнопке справа и нажми нужное сочетание клавиш. Esc — отмена, крестик ✕ — отключить.",
            dim=dim,
        )
        self._rec_buttons.clear()
        hks = self.app.cfg.get("hotkeys", DEFAULT_HOTKEYS)
        lbl_map = dict(HOTKEY_LABELS)

        for action in self.MAIN_HOTKEY_KEYS:
            if action in lbl_map:
                self._add_hotkey_row(s_main, action, lbl_map[action], hks, card, bg2, fg, dim)

        self._vol_hook_var = tk.BooleanVar(value=bool(self.app.cfg.get("intercept_vol_keys", True)))
        self._toggle_row(
            s_main,
            "🎧 Кнопки громкости наушников → громкость плеера",
            "Перехватывает системные кнопки + / − / Mute на наушниках и клавиатуре, чтобы менять громкость только плеера, а не общий звук Windows.",
            self._vol_hook_var, self._toggle_vol_hook, card, fg, dim, pad_top=8,
        )

        adv_keys = self._collapsible(
            parent,
            "Дополнительные клавиши (перемотка, лайк, караоке, история…)",
            "Дополнительные клавиши",
            card, bg2, fg, dim,
        )
        for action, label in HOTKEY_LABELS:
            if action not in self.MAIN_HOTKEY_KEYS:
                self._add_hotkey_row(adv_keys, action, label, hks, card, bg2, fg, dim)

        rst_row = tk.Frame(parent, bg=parent.cget("bg"))
        rst_row.pack(fill="x", pady=(4, 0))
        rst = tk.Label(
            rst_row, text="↺ Вернуть стандартные клавиши", bg=bg2, fg=fg,
            font=("Segoe UI Semibold", 8), padx=11, pady=5, cursor="hand2",
        )
        rst.pack(side="left")
        rst.bind("<Button-1>", lambda e: self._reset_binds(bg2, fg))

    def _toggle_vol_hook(self):
        enabled = bool(self._vol_hook_var.get())
        self.app.cfg["intercept_vol_keys"] = enabled
        save_config(self.app.cfg)
        if getattr(self.app, "vol_hook", None) is not None:
            self.app.vol_hook.set_enabled(enabled)

    def _start_recording(self, action, acc, bg2, fg):
        self._stop_ptt_rec()
        self._cancel_recording()
        self._recording_action = action
        self.app.hotkeys.pause()
        b = self._rec_buttons[action]
        b.configure(text="Нажми клавиши...", bg=acc, fg="#14151e")
        self.win.focus_force()

    def _cancel_recording(self):
        if not self._recording_action:
            return
        act = self._recording_action
        self._recording_action = None
        if act in self._rec_buttons:
            hk = self.app.cfg["hotkeys"].get(act)
            self._rec_buttons[act].configure(text=format_hotkey(hk), bg="#222433", fg="#f2f3f7")
        self.app.hotkeys.resume()

    def _clear_bind(self, action, bg2, fg):
        self._cancel_recording()
        self.app.cfg["hotkeys"][action] = None
        save_config(self.app.cfg)
        self._rec_buttons[action].configure(text="Не назначено", bg=bg2, fg=fg)
        self.app.hotkeys.update(self.app.cfg["hotkeys"])

    def _reset_binds(self, bg2, fg):
        self._cancel_recording()
        self.app.cfg["hotkeys"] = json.loads(json.dumps(DEFAULT_HOTKEYS))
        save_config(self.app.cfg)
        for act, b in self._rec_buttons.items():
            b.configure(text=format_hotkey(self.app.cfg["hotkeys"].get(act)), bg=bg2, fg=fg)
        self.app.hotkeys.update(self.app.cfg["hotkeys"])

    def _on_key_press(self, event):
        if not self._recording_action:
            return
        vk = event.keycode
        if vk == 0x1B:
            self._cancel_recording()
            return
        if vk in (0x08, 0x2E) and not (
            (user32.GetAsyncKeyState(0x11) & 0x8000)
            or (user32.GetAsyncKeyState(0x12) & 0x8000)
            or (user32.GetAsyncKeyState(0x10) & 0x8000)
        ):
            self._clear_bind(self._recording_action, "#222433", "#f2f3f7")
            return

        mods = 0
        if user32.GetAsyncKeyState(0x11) & 0x8000:
            mods |= MOD_CONTROL
        if user32.GetAsyncKeyState(0x12) & 0x8000:
            mods |= MOD_ALT
        if user32.GetAsyncKeyState(0x10) & 0x8000:
            mods |= MOD_SHIFT
        if (user32.GetAsyncKeyState(0x5B) & 0x8000) or (user32.GetAsyncKeyState(0x5C) & 0x8000):
            mods |= MOD_WIN

        if vk in MODIFIER_VKS:
            preview = []
            if mods & MOD_CONTROL:
                preview.append("Ctrl")
            if mods & MOD_ALT:
                preview.append("Alt")
            if mods & MOD_SHIFT:
                preview.append("Shift")
            if mods & MOD_WIN:
                preview.append("Win")
            if preview:
                self._rec_buttons[self._recording_action].configure(text=" + ".join(preview) + " + ...")
            return

        act = self._recording_action
        self._recording_action = None
        spec = {"mods": mods, "vk": vk}
        self.app.cfg["hotkeys"][act] = spec
        save_config(self.app.cfg)
        self._rec_buttons[act].configure(text=format_hotkey(spec), bg="#222433", fg="#f2f3f7")
        self.app.hotkeys.update(self.app.cfg["hotkeys"])

    # ---- Вкладка 4: Запуск и музыка
    def _build_sys_tab(self, parent, card, bg2, fg, dim, acc):
        cfg = self.app.cfg

        s0 = self._section(
            parent, "🎵 Откуда брать музыку", card, fg,
            subtitle="Оставь «Авто», чтобы плеер сам подхватывал Яндекс Музыку, Spotify, ВК, YouTube Music и SoundCloud. Обычные видео на Ютубе и голосовые в Телеграме он не трогает.",
            dim=dim,
        )
        self._src_var = tk.StringVar(value=cfg.get("music_source", "auto"))
        src_pills = self._pill_selector(
            s0, self._src_var,
            [
                ("auto", "Авто (всё сразу)"),
                ("yandex", "Только ЯМ"),
                ("spotify", "Только Spotify"),
                ("web", "Только браузер"),
            ],
            lambda: self.app.set_music_source(self._src_var.get()),
            card, bg2, fg,
        )
        src_pills.pack(fill="x", pady=(0, 7))

        vk_btn = tk.Label(
            s0,
            text="🌐 Слушаешь ВК в браузере? Включить обложки и перемотку в 1 клик",
            bg=bg2, fg="#38bdf8", font=("Segoe UI Semibold", 8),
            padx=10, pady=5, anchor="w", justify="left", cursor="hand2",
        )
        vk_btn.pack(anchor="w", fill="x")
        self._bind_dynamic_wrap(vk_btn, s0, pad=46, min_wrap=200)
        vk_btn.bind("<Button-1>", lambda e: self._install_vk_addon())

        s1 = self._section(parent, "🚀 Автозапуск и установка на ПК", card, fg, dim=dim)
        self._auto_var = tk.BooleanVar(value=autostart_enabled())
        self._toggle_row(
            s1, f"Запускать {APP_TITLE} вместе с Windows",
            "Плеер сам тихо включится при старте компьютера",
            self._auto_var, lambda: set_autostart(self._auto_var.get()),
            card, fg, dim, pad_top=0,
        )

        self._autoupd_var = tk.BooleanVar(value=bool(cfg.get("auto_check_updates", True)))
        self._toggle_row(
            s1, "Проверять новые версии при запуске",
            "Если выйдет обновление, сверху в настройках загорится зелёная кнопка",
            self._autoupd_var, self._save_sys, card, fg, dim,
        )

        installed = is_installed_location()
        status_txt = (
            "✓ Плеер уже установлен на этот ПК и подключён к Dota 2"
            if installed
            else "Сейчас запущен как скачанный файл — можно установить на ПК в 1 клик:"
        )
        self._inst_lbl = tk.Label(
            s1, text=status_txt, bg=card,
            fg="#10b981" if installed else dim, font=("Segoe UI", 8),
            anchor="w", justify="left",
        )
        self._inst_lbl.pack(anchor="w", fill="x", pady=(4, 4))
        self._bind_dynamic_wrap(self._inst_lbl, s1, pad=26, min_wrap=200)

        inst_btn = tk.Label(
            s1,
            text="📦 Установить на ПК в 1 клик (папка + ярлык на рабочем столе + Dota 2)",
            bg=bg2, fg=fg, font=("Segoe UI Semibold", 8),
            padx=10, pady=5, anchor="w", justify="left", cursor="hand2",
        )
        inst_btn.pack(anchor="w", fill="x")
        self._bind_dynamic_wrap(inst_btn, s1, pad=46, min_wrap=200)
        inst_btn.bind("<Button-1>", lambda e: self._do_install())

        s2 = self._section(
            parent, "💛 Яндекс Музыка и обход блокировок (F_ckCensor)", card, fg,
            subtitle="Если пользуешься приложением Яндекс Музыки, плеер может запускать его за тебя вместе с разблокировщиком недоступных треков.",
            dim=dim,
        )
        self._lym_var = tk.BooleanVar(value=bool(cfg.get("launch_yandex", True)))
        self._toggle_row(
            s2, "Открывать Яндекс Музыку вместе с плеером",
            "Если приложение Яндекс Музыки установлено на компьютере",
            self._lym_var, self._save_sys, card, fg, dim, pad_top=0,
        )

        self._lfck_var = tk.BooleanVar(value=bool(cfg.get("launch_fckcensor", True)))
        self._toggle_row(
            s2, "Запускать F_ckCensor перед Яндекс Музыкой",
            "Разблокирует серые зарубежные треки в приложении Яндекс Музыки",
            self._lfck_var, self._save_sys, card, fg, dim,
        )

        fck_detected = resolve_fckcensor_path(cfg) or ""
        fck_ok = bool(fck_detected and os.path.isfile(fck_detected))
        fck_status_txt = (
            f"✓ F_ckCensor найден: {self._short_path(fck_detected, 46)}"
            if fck_ok else "F_ckCensor пока не установлен (можно поставить кнопкой ниже)"
        )
        self._fck_lbl = tk.Label(
            s2, text=fck_status_txt,
            bg=card, fg="#10b981" if fck_ok else dim, font=("Segoe UI", 8),
            anchor="w", justify="left",
        )
        self._fck_lbl.pack(anchor="w", fill="x", pady=(4, 5))
        self._bind_dynamic_wrap(self._fck_lbl, s2, pad=26, min_wrap=200)

        self._fck_links_flow = self._make_flow_frame(s2, card, hgap=6, vgap=5, hint_w=540)
        self._fck_links_flow.pack(fill="x")
        self._dl_fck_btn = tk.Label(
            self._fck_links_flow, text="⬇ Скачать и поставить F_ckCensor в 1 клик",
            bg=acc, fg="#14151e", font=("Segoe UI Semibold", 8), padx=10, pady=5, cursor="hand2",
        )
        self._dl_fck_btn.bind("<Button-1>", lambda e: self._auto_download_fck())

        gh_btn = tk.Label(
            self._fck_links_flow, text="🌐 Открыть на GitHub",
            bg=bg2, fg="#38bdf8", font=("Segoe UI Semibold", 8), padx=10, pady=5, cursor="hand2",
        )
        gh_btn.bind("<Button-1>", lambda e: open_fckcensor_download_page())
        self._fck_links_flow.relayout()

        adv_sys = self._collapsible(
            parent,
            "Пути к программам вручную (если стоят в нестандартной папке)",
            "Пути к программам и пауза запуска",
            card, bg2, fg, dim,
        )
        ym_detected = resolve_yandex_path(cfg) or "Не найдена автоматически"
        ym_row = tk.Frame(adv_sys, bg=card)
        ym_row.pack(fill="x", pady=(0, 6))
        ym_btn = tk.Label(ym_row, text="Выбрать .exe…", bg=bg2, fg=fg,
                          font=("Segoe UI", 8), padx=9, pady=3, cursor="hand2")
        ym_btn.pack(side="right", padx=(8, 0))
        ym_btn.bind("<Button-1>", lambda e: self._pick_exe("yandex_path", self._ym_lbl, "Путь ЯМ"))
        self._ym_lbl = tk.Label(
            ym_row, text=f"Путь ЯМ: {self._short_path(ym_detected, 44)}",
            bg=card, fg=dim, font=("Segoe UI", 8), anchor="w",
        )
        self._ym_lbl.pack(side="left", fill="x", expand=True)

        fck_p_row = tk.Frame(adv_sys, bg=card)
        fck_p_row.pack(fill="x", pady=(0, 6))
        fck_btn = tk.Label(fck_p_row, text="Выбрать .exe…", bg=bg2, fg=fg,
                           font=("Segoe UI", 8), padx=9, pady=3, cursor="hand2")
        fck_btn.pack(side="right", padx=(8, 0))
        fck_btn.bind("<Button-1>", lambda e: self._pick_exe("fckcensor_path", self._fck_path_adv_lbl, "Путь F_ckCensor"))
        self._fck_path_adv_lbl = tk.Label(
            fck_p_row, text=f"Путь F_ckCensor: {self._short_path(fck_detected or 'Не указан', 40)}",
            bg=card, fg=dim, font=("Segoe UI", 8), anchor="w",
        )
        self._fck_path_adv_lbl.pack(side="left", fill="x", expand=True)

        delay_row = tk.Frame(adv_sys, bg=card)
        delay_row.pack(fill="x")
        self._delay_var = tk.IntVar(value=max(1, min(15, int(cfg.get("fckcensor_delay", 4)))))
        d_ctrls = tk.Frame(delay_row, bg=card)
        d_ctrls.pack(side="right", padx=(8, 0))

        self._delay_val_lbl = tk.Label(
            d_ctrls, text=f"{self._delay_var.get()} сек",
            bg=card, fg=acc, font=("Segoe UI Semibold", 8), width=6,
        )

        def _shift_delay(delta):
            nv = max(1, min(15, self._delay_var.get() + delta))
            self._delay_var.set(nv)
            if self._delay_val_lbl.winfo_exists():
                self._delay_val_lbl.configure(text=f"{nv} сек")
            self._save_sys()

        d_minus = tk.Label(d_ctrls, text="−", bg=bg2, fg=fg, font=("Segoe UI Semibold", 8), padx=9, pady=2, cursor="hand2")
        d_minus.pack(side="left")
        d_minus.bind("<Button-1>", lambda e: _shift_delay(-1))

        self._delay_val_lbl.pack(side="left", padx=3)

        d_plus = tk.Label(d_ctrls, text="+", bg=bg2, fg=fg, font=("Segoe UI Semibold", 8), padx=9, pady=2, cursor="hand2")
        d_plus.pack(side="left")
        d_plus.bind("<Button-1>", lambda e: _shift_delay(1))

        tk.Label(
            delay_row, text="Пауза между F_ckCensor и запуском Яндекс Музыки:",
            bg=card, fg=dim, font=("Segoe UI", 8), anchor="w",
        ).pack(side="left", fill="x", expand=True)

    def _reset_all_settings(self):
        if not messagebox.askyesno(
            f"{APP_TITLE} — Сброс настроек",
            "Вернуть все настройки плеера, оформление и горячие клавиши к стандартным?\n\n"
            "(Позиция окна на экране и история треков сохранятся.)",
            parent=self.win,
        ):
            return
        keep_x = self.app.cfg.get("x", 24)
        keep_y = self.app.cfg.get("y", 24)
        keep_hist = list(self.app.cfg.get("recent_tracks", []))
        fresh = json.loads(json.dumps(DEFAULTS))
        fresh["x"] = keep_x
        fresh["y"] = keep_y
        fresh["recent_tracks"] = keep_hist
        fresh["onboarding_dismissed"] = False
        self.app.cfg.clear()
        self.app.cfg.update(fresh)
        save_config(self.app.cfg)

        self.app.hotkeys.update(self.app.cfg["hotkeys"])
        self.app.set_music_source(self.app.cfg["music_source"])
        self.app.set_alpha(self.app.cfg["alpha"])
        if self.app.cfg.get("click_through"):
            self.app.set_click_through(False)
        else:
            self.app._sync_ghost_style(force=True)
        self.app.recompute_chameleon()
        self.app.apply_gsi_now()
        self.app.rebuild_ui()

        cur_tab = self._active_tab
        self._close()
        self.open()
        if self.win and self.win.winfo_exists():
            self._switch_tab(cur_tab)

    def _auto_download_fck(self):
        if self._downloading_fck:
            return
        self._downloading_fck = True
        self._dl_fck_btn.configure(text="⏳ Скачиваю…")
        if hasattr(self, "_fck_links_flow"):
            self._fck_links_flow.relayout()

        def update_ui(msg):
            if self.win and self.win.winfo_exists():
                self.win.after(0, lambda: (
                    self._dl_fck_btn.configure(text=msg),
                    self._fck_links_flow.relayout() if hasattr(self, "_fck_links_flow") else None,
                ))

        def worker():
            ok, info = download_and_install_fckcensor(progress_cb=update_ui)
            self._downloading_fck = False
            if not (self.win and self.win.winfo_exists()):
                return
            if ok:
                self.app.cfg["fckcensor_path"] = ""
                save_config(self.app.cfg)
                self.win.after(0, lambda: (
                    self._dl_fck_btn.configure(text="✓ Установлен и запущен!"),
                    self._fck_lbl.configure(text=f"✓ F_ckCensor найден: {self._short_path(info, 46)}", fg="#10b981"),
                    self._fck_links_flow.relayout() if hasattr(self, "_fck_links_flow") else None,
                ))
            else:
                self.win.after(0, lambda: (
                    self._dl_fck_btn.configure(text="Открыт GitHub в браузере"),
                    self._fck_links_flow.relayout() if hasattr(self, "_fck_links_flow") else None,
                    open_fckcensor_download_page(),
                ))

        threading.Thread(target=worker, daemon=True).start()

    @staticmethod
    def _short_path(p, lim=52):
        return p if len(p) <= lim else "..." + p[-(lim - 3):]

    def _pick_exe(self, key, lbl, prefix):
        path = filedialog.askopenfilename(
            parent=self.win, title="Выбери .exe файл",
            filetypes=[("Программы (*.exe)", "*.exe")],
        )
        if path:
            self.app.cfg[key] = path
            save_config(self.app.cfg)
            lbl.configure(text=f"{prefix}: {self._short_path(path, 46)}", fg="#10b981")
            if key == "fckcensor_path" and hasattr(self, "_fck_lbl") and self._fck_lbl.winfo_exists():
                self._fck_lbl.configure(text=f"✓ F_ckCensor найден: {self._short_path(path, 46)}", fg="#10b981")

    def refresh_update_badge(self, custom_text=None, custom_bg=None, custom_fg=None):
        if not (self.win and self.win.winfo_exists() and hasattr(self, "_upd_btn")):
            return
        if custom_text is not None:
            self._upd_btn.configure(
                text=custom_text,
                bg=custom_bg or "#222433",
                fg=custom_fg or "#f2f3f7",
            )
            return
        upd = self.app.pending_update
        if upd and upd.get("has_update"):
            self._upd_btn.configure(
                text=f"⬇ Обновить до {upd['tag']}",
                bg="#10b981",
                fg="#0b0c10",
            )
        else:
            self._upd_btn.configure(text="🔄 Обновления", bg="#222433", fg="#f2f3f7")

    def _on_upd_btn_click(self):
        if self.app._updating_now or self.app._checking_update:
            return
        upd = self.app.pending_update
        if upd and upd.get("has_update"):
            self.app.start_one_click_update(upd)
        else:
            self.refresh_update_badge("⏳ Проверка…", "#222433", "#38bdf8")
            self.app.check_updates_async(manual=True)

    def _save_sys(self):
        self.app.cfg["launch_yandex"] = bool(self._lym_var.get())
        self.app.cfg["launch_fckcensor"] = bool(self._lfck_var.get())
        if hasattr(self, "_autoupd_var"):
            self.app.cfg["auto_check_updates"] = bool(self._autoupd_var.get())
        if hasattr(self, "_delay_var"):
            try:
                self.app.cfg["fckcensor_delay"] = max(1, min(15, int(self._delay_var.get())))
            except (ValueError, tk.TclError):
                pass
        save_config(self.app.cfg)

    def _install_vk_addon(self):
        addon_src = resource_path(os.path.join("assets", "vk_addon"))
        dst = export_vk_browser_addon(addon_src)
        try:
            self.win.clipboard_clear()
            self.win.clipboard_append(dst)
            self.win.update_idletasks()
        except Exception:
            pass
        messagebox.showinfo(
            f"{APP_TITLE} — Мост для ВК Музыки в браузере",
            f"Папка с мини-расширением открыта и скопирована в буфер обмена:\n{dst}\n\n"
            "• Chrome / Яндекс Браузер / Edge / Opera:\n"
            "  Открой «Расширения» → включи «Режим разработчика» → нажми «Загрузить распакованное» и выбери открывшуюся папку.\n\n"
            "• Firefox (или любой браузер с Tampermonkey / Violentmonkey):\n"
            "  Перетащи файл vk_mediasession.user.js в окно с установленным Tampermonkey/Violentmonkey → Установить, затем обнови вкладку ВК.",
            parent=self.win,
        )

    def _do_install(self):
        ok, info = install_to_system(enable_auto=True)
        if ok:
            self._auto_var.set(True)
            self._inst_lbl.configure(text=f"✓ Установлено: {self._short_path(info, 46)}", fg="#10b981")
            messagebox.showinfo(
                APP_TITLE,
                f"Приложение установлено в:\n{info}\n\n"
                "Созданы ярлыки, включён автозапуск с Windows и прописан конфиг интеграции с Dota 2.",
                parent=self.win,
            )
        else:
            messagebox.showinfo(APP_TITLE, info, parent=self.win)

    def _close(self):
        self._cancel_recording()
        self._stop_ptt_rec()
        try:
            self._save_sys()
        except Exception:
            pass
        if self.win:
            self.win.destroy()
            self.win = None


# ---------------------------------------------------------------- Основной оверлей
class Overlay:
    def __init__(self, autostart=False):
        self.cfg = load_config()
        self.q = queue.Queue()

        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title(APP_TITLE)
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.attributes("-alpha", 0.0)
        self.has_monocraft = "Monocraft" in tkfont.families()

        self._dynamic_accent = self.cfg.get("accent", "#ffcc00")
        try:
            self._tk_icon = ImageTk.PhotoImage(make_app_icon(32, self.current_accent()))
            self.root.iconphoto(True, self._tk_icon)
        except Exception:
            pass

        self.alpha = float(self.cfg.get("alpha", 0.93))
        # При ручном запуске (.exe / ярлык) плеер ВСЕГДА показывается на экране;
        # скрытый старт в трей работает только с ключом автозапуска --autostart.
        if not autostart and not self.cfg.get("visible", True):
            self.cfg["visible"] = True
            save_config(self.cfg)
        self.visible = bool(self.cfg.get("visible", True)) if autostart else True
        self.shown = False
        self.playing = False
        self.muted = False
        self.vol_target = 0.0
        self.vol_shown = 0.0
        self.vol_known = False
        self.base_user_vol = None
        self.ptt_ducking = False
        self.ptt_release_ts = 0.0
        self.gsi_state = "inactive"
        self._ghost_applied = False
        self._dodge_active = False
        self._shown_alpha = float(self.cfg.get("alpha", 0.93))
        self._eq_heights = [2.0, 2.0, 2.0, 2.0]
        self._cur_lyrics = []
        self._lyrics_track_key = None
        self._lyrics_fetched_dur = 0.0
        self._last_lyric_shown = None
        self._karaoke_visible = False
        self._lyric_line_id = None
        self._lyric_cam_x = 0.0
        self._lyric_layout_cache = None
        self._lyric_masks_w = 0
        self._lyric_mask_r = None
        self._lyric_mask_lr = None
        self._lyric_last_ts = time.perf_counter()
        self._pos_anchor_sec = 0.0
        self._pos_anchor_ts = time.perf_counter()
        self._beat_baseline = 0.0
        self._beat_pulse = 0.0
        self.history_win = None
        raw_hist = self.cfg.get("recent_tracks", [])
        self.track_history = list(raw_hist[:15]) if isinstance(raw_hist, list) else []

        # Таймлайн и перемотка + ползунок громкости
        self.progress = 0.0
        self.pos_sec = 0.0
        self.duration = 0.0
        self._prog_hover = False
        self._scrubbing = False
        self._vol_hover = False
        self._vol_dragging = False
        self._vol_focus_k = 0.0
        self._vol_active_until = 0.0
        self._vol_last_ts = time.perf_counter()
        self._last_vol_sig = None
        self.vol_x0 = 0
        self.vol_w = 0
        self.vol_y0 = 0
        self._seek_lock_until = 0.0
        self._last_seek_rpc = 0.0

        self.active_source_kind = "yandex"
        self.liked_keys = set()
        self.pending_update = None
        self._checking_update = False
        self._updating_now = False

        # 60 FPS пиксельная бегущая строка (Pillow RGBA)
        self.raw_title = "Плеер готов"
        self._marquee_active = False
        self._marquee_strip = None
        self._marquee_loop_w = 1
        self._marquee_px = 0.0
        self._marquee_hold_until = 0.0
        self._marquee_last_ts = time.perf_counter()
        self._marquee_last_key = None
        self._fade_mask_hold = None
        self._fade_mask_move = None
        self._eq_last_ih = [0, 0, 0, 0]
        self._lyric_last_key = None

        self.last_track = None
        self.cover_pil = None
        self.flash_job = None
        self.anim_job = None
        self.track_job = None
        self.toast_job = None
        self._toast_active = False
        self._img_refs = {}

        self.settings_dlg = SettingsDialog(self)
        self.canvas = None
        self._build()

        self.base_x, self.base_y = self._clamp_to_screen(
            int(self.cfg.get("x", 24)), int(self.cfg.get("y", 24))
        )
        self.root.geometry(f"{self.card_w}x{self.card_h}+{self.base_x}+{self.base_y}")

        self.volume = None
        self.media = None
        self.hotkeys = None
        self.vol_hook = None
        self.gsi = None
        self.tray = None

        self.root.update_idletasks()
        self._setup_hwnd()
        if self.visible:
            # Начальное окно появляется мгновенно (без ожидания фоновых сервисов и долгого фейда)
            self.shown = True
            self.root.attributes("-alpha", self.alpha)
            self.root.deiconify()
            self._raise_top()

        self.root.after(10, lambda: self._deferred_init(autostart))
        self.root.after(25, self._poll)
        self.root.after(16, self._tick_marquee_60fps)
        self.root.after(16, self._tick_karaoke_60fps)
        ptt_on = bool(self.cfg.get("ptt_enabled", False))
        fast_dodge = self.shown and bool(self.cfg.get("dodge_enabled", True))
        interval_ms = 16 if fast_dodge else (45 if ptt_on else 95)
        self.root.after(interval_ms, self._tick_ptt_and_ghost)
        self.root.after(500, self._tick_clock)
        self.root.after(2000, self._keep_on_top)
        if self.cfg.get("auto_check_updates", True):
            self.root.after(4500, lambda: self.check_updates_async(manual=False))

    def _clamp_to_screen(self, x, y):
        try:
            vx = user32.GetSystemMetrics(76)
            vy = user32.GetSystemMetrics(77)
            vw = max(320, user32.GetSystemMetrics(78) or self.root.winfo_screenwidth())
            vh = max(240, user32.GetSystemMetrics(79) or self.root.winfo_screenheight())
            x = max(vx, min(vx + vw - self.card_w, x))
            y = max(vy, min(vy + vh - self.card_h, y))
        except Exception:
            pass
        return x, y

    def _deferred_init(self, autostart):
        """Запуск тяжёлых фоновых подсистем уже ПОСЛЕ отрисовки карточки на экране."""
        self.volume = AppVolume()
        self.volume.set_target(None, self.cfg.get("music_source", "auto"))
        self.media = MediaWatcher(self.q, self.cfg.get("music_source", "auto"))
        self.hotkeys = HotkeyManager(self.q, self.cfg["hotkeys"])
        self.vol_hook = VolumeKeyHook(self.q, enabled=bool(self.cfg.get("intercept_vol_keys", True)))
        self.gsi = DotaGSIServer(
            lambda st: self.q.put(("gsi", st)),
            on_clock_event=lambda kind, msg: self.q.put(("gsi_timer", (kind, msg))),
        )

        threading.Thread(target=launch_companion_apps, args=(self.cfg, autostart), daemon=True).start()
        threading.Thread(target=self._watch_wake_event, daemon=True).start()
        self._start_tray()
        self._refresh_volume()
        self.root.after(FPS_MS, self._vol_anim)

    def _watch_wake_event(self):
        ev = kernel32.CreateEventW(None, False, False, "Local\\YaMusicOverlay_wake")
        if not ev:
            return
        while True:
            rc = kernel32.WaitForSingleObject(ev, 0xFFFFFFFF)
            if rc == 0:
                self.q.put(("wake", None))
            else:
                time.sleep(0.5)

    def current_accent(self):
        if self.cfg.get("chameleon", True) and self._dynamic_accent:
            return self._dynamic_accent
        return self.cfg.get("accent", "#ffcc00")

    def recompute_chameleon(self):
        if self.last_track and self.last_track.get("thumb"):
            try:
                im = Image.open(io.BytesIO(self.last_track["thumb"]))
                self._dynamic_accent = extract_cover_accent(im, self.cfg.get("accent", "#ffcc00"))
                return
            except Exception:
                pass
        self._dynamic_accent = self.cfg.get("accent", "#ffcc00")

    def gsi_status_label(self):
        names = {
            "inactive": "ожидание запуска матча",
            "chill": "меню / пауза / таверна",
            "combat": "в бою",
        }
        return names.get(self.gsi_state, self.gsi_state)

    def set_click_through(self, enabled):
        self.cfg["click_through"] = bool(enabled)
        save_config(self.cfg)
        dlg = getattr(self, "settings_dlg", None)
        if dlg and dlg.win and dlg.win.winfo_exists() and hasattr(dlg, "_ghost_var"):
            dlg._ghost_var.set(bool(enabled))
        self._sync_ghost_style(force=True)
        msg = "Призрак ВКЛ (Ctrl = клик)" if enabled else "Призрак ВЫКЛ"
        self._show_toast(msg)

    def set_show_clock(self, enabled, notify=True):
        self.cfg["show_clock"] = bool(enabled)
        save_config(self.cfg)
        dlg = getattr(self, "settings_dlg", None)
        if dlg and dlg.win and dlg.win.winfo_exists() and hasattr(dlg, "_clock_var"):
            dlg._clock_var.set(bool(enabled))
        self.rebuild_ui()
        if notify:
            self._show_toast("Часы в плеере ВКЛ" if enabled else "Часы в плеере ВЫКЛ")

    def set_show_eq(self, enabled, notify=True):
        self.cfg["show_eq"] = bool(enabled)
        save_config(self.cfg)
        dlg = getattr(self, "settings_dlg", None)
        if dlg and dlg.win and dlg.win.winfo_exists() and hasattr(dlg, "_eq_var"):
            dlg._eq_var.set(bool(enabled))
        if self.volume is not None and not enabled:
            self.volume.set_meter_active(False)
        self.rebuild_ui()
        if notify:
            self._show_toast("Эквалайзер ВКЛ" if enabled else "Эквалайзер ВЫКЛ")

    def set_show_lyrics(self, enabled, notify=True):
        self.cfg["show_lyrics"] = bool(enabled)
        save_config(self.cfg)
        dlg = getattr(self, "settings_dlg", None)
        if dlg and dlg.win and dlg.win.winfo_exists() and hasattr(dlg, "_lyrics_var"):
            dlg._lyrics_var.set(bool(enabled))
        self._last_lyric_shown = None
        if enabled and self.last_track and not self._cur_lyrics:
            self._start_lyrics_fetch(self.last_track)
        if not self._toast_active and not self._prog_hover:
            self._refresh_subtitle_line()
        if notify:
            self._show_toast("Караоке-текст ВКЛ" if enabled else "Караоке-текст ВЫКЛ")

    def set_lyric_offset_ms(self, offset_ms):
        self.cfg["lyric_offset_ms"] = max(-1500, min(1500, int(offset_ms)))
        save_config(self.cfg)
        self._last_lyric_shown = None
        if not self._toast_active and not self._prog_hover:
            self._refresh_subtitle_line()

    def _eco_on(self):
        return bool(self.cfg.get("eco_mode", False))

    def _put_canvas_pil_img(self, key, item_id, pil_img):
        """Обновляет ImageTk.PhotoImage на месте (paste) без пересоздания Tk-дескриптора."""
        if not self.canvas or not item_id or pil_img is None:
            return
        cur = self._img_refs.get(key)
        sz = pil_img.size
        if cur is not None and getattr(cur, "_cached_size", None) == sz:
            try:
                cur.paste(pil_img)
                return
            except Exception:
                pass
        photo = ImageTk.PhotoImage(pil_img)
        photo._cached_size = sz
        self._img_refs[key] = photo
        self.canvas.itemconfigure(item_id, image=photo)

    def set_eco_mode(self, enabled, notify=True):
        self.cfg["eco_mode"] = bool(enabled)
        save_config(self.cfg)
        dlg = getattr(self, "settings_dlg", None)
        if dlg and dlg.win and dlg.win.winfo_exists() and hasattr(dlg, "_eco_var"):
            dlg._eco_var.set(bool(enabled))
        self._marquee_last_key = None
        self._lyric_last_key = None
        if notify:
            self._show_toast("Эко-режим ВКЛ (~15 FPS)" if enabled else "Эко-режим ВЫКЛ (~30 FPS)")

    def set_history_enabled(self, enabled, notify=True):
        self.cfg["history_enabled"] = bool(enabled)
        save_config(self.cfg)
        dlg = getattr(self, "settings_dlg", None)
        if dlg and dlg.win and dlg.win.winfo_exists() and hasattr(dlg, "_hist_var"):
            dlg._hist_var.set(bool(enabled))
        if not enabled:
            self._close_history_popup()
        if notify:
            self._show_toast("История по обложке ВКЛ" if enabled else "История по обложке ВЫКЛ")

    def apply_position_preset(self, code):
        sw = max(640, self.root.winfo_screenwidth())
        sh = max(480, self.root.winfo_screenheight())
        if code == "top_left":
            nx, ny = 18, 18
        elif code == "dota_score":
            nx, ny = max(16, sw // 2 - self.card_w - 236), 8
        elif code == "top_right":
            nx, ny = sw - self.card_w - 18, 18
        elif code == "above_minimap":
            nx, ny = 10, sh - self.card_h - int(sh * 0.255)
        elif code == "bottom_right":
            nx, ny = sw - self.card_w - 16, sh - self.card_h - int(sh * 0.215)
        else:
            return
        self.base_x, self.base_y = self._clamp_to_screen(nx, ny)
        self.cfg["x"], self.cfg["y"] = self.base_x, self.base_y
        save_config(self.cfg)
        self.root.geometry(f"{self.card_w}x{self.card_h}+{self.base_x}+{self.base_y}")
        if self.history_win and self.history_win.winfo_exists():
            self._reposition_history_popup()

    def set_music_source(self, mode):
        self.cfg["music_source"] = mode
        save_config(self.cfg)
        self.media.set_source_mode(mode)
        self.volume.set_target(None, mode)
        self._refresh_volume_now()

    def _card_dims(self):
        st = self.cfg.get("style", "compact")
        if st == "compact":
            return 268, 80, 46
        if st == "mini":
            return 248, 50, 32
        if self.cfg.get("show_clock", True):
            return 236, 52, 34
        return 216, 52, 34

    def _player_font(self, size, bold=False):
        if self.cfg.get("font_mode", "minecraft") == "minecraft" and self.has_monocraft:
            return ("Monocraft", size, "bold") if bold else ("Monocraft", size)
        return ("Segoe UI Semibold", size + 1) if bold else ("Segoe UI", size + 1)

    def _pil_title_font(self):
        if self.cfg.get("font_mode", "minecraft") == "minecraft":
            p = resource_path(os.path.join("fonts", "Monocraft-SemiBold.ttf"))
            if os.path.isfile(p):
                try:
                    return ImageFont.truetype(p, 11)
                except Exception:
                    pass
        win_fonts = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
        for fn in ("seguisb.ttf", "segoeui.ttf", "arialbd.ttf", "arial.ttf"):
            fp = os.path.join(win_fonts, fn)
            if os.path.isfile(fp):
                try:
                    return ImageFont.truetype(fp, 12)
                except Exception:
                    pass
        return ImageFont.load_default()

    def _pil_lyric_font(self):
        if self.cfg.get("font_mode", "minecraft") == "minecraft":
            p = resource_path(os.path.join("fonts", "Monocraft.ttf"))
            if os.path.isfile(p):
                try:
                    return ImageFont.truetype(p, 9)
                except Exception:
                    pass
        win_fonts = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
        for fn in ("seguisb.ttf", "segoeui.ttf", "arial.ttf"):
            fp = os.path.join(win_fonts, fn)
            if os.path.isfile(fp):
                try:
                    return ImageFont.truetype(fp, 11)
                except Exception:
                    pass
        return ImageFont.load_default()

    def _build_fade_masks(self, w, h):
        """Маски плавного затухания краёв для пиксельной бегущей строки."""
        m_hold = Image.new("L", (w, h), 255)
        m_move = Image.new("L", (w, h), 255)
        dh = ImageDraw.Draw(m_hold)
        dm = ImageDraw.Draw(m_move)
        fade_r = 12
        fade_l = 8
        for i in range(fade_r):
            a = int(255 * (i / fade_r))
            x = w - 1 - i
            dh.line((x, 0, x, h), fill=a)
            dm.line((x, 0, x, h), fill=a)
        for i in range(fade_l):
            a = int(255 * (i / fade_l))
            dm.line((i, 0, i, h), fill=a)
        self._fade_mask_hold = m_hold
        self._fade_mask_move = m_move

    def _set_raw_title(self, text):
        """Рендерит заголовок трека в RGBA: статично либо как бесшовную ленту для 60 FPS скролла."""
        self.raw_title = (text or "Без названия").strip()
        W = self._title_max_px
        H = 16
        if not self._fade_mask_hold or self._fade_mask_hold.size != (W, H):
            self._build_fade_masks(W, H)

        fnt = self._pil_title_font()
        wp = is_wallpaper_mode(self.cfg)
        fg_rgba = hex_to_rgba_tuple(self._fg_color, 255)
        draw_sh = wp or self.cfg.get("font_mode", "minecraft") == "minecraft"
        sh_rgba = (7, 8, 13, 235) if wp else (9, 10, 16, 220)

        tw = int(round(fnt.getlength(self.raw_title)))
        if tw <= W:
            self._marquee_active = False
            self._marquee_last_key = None
            im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            if draw_sh:
                d.text((1, 2), self.raw_title, font=fnt, fill=sh_rgba)
            d.text((0, 1), self.raw_title, font=fnt, fill=fg_rgba)
            self._put_canvas_pil_img("title_cur", self.id_title_img, im)
            return

        loop_text = self.raw_title + "    •    "
        loop_w = max(16, int(round(fnt.getlength(loop_text))))
        full_text = loop_text + self.raw_title
        strip = Image.new("RGBA", (loop_w + W + 12, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(strip)
        if draw_sh:
            d.text((1, 2), full_text, font=fnt, fill=sh_rgba)
        d.text((0, 1), full_text, font=fnt, fill=fg_rgba)

        self._marquee_strip = strip
        self._marquee_loop_w = loop_w
        self._marquee_px = 0.0
        self._marquee_last_key = None
        now = time.perf_counter()
        self._marquee_hold_until = now + 1.6
        self._marquee_last_ts = now
        self._marquee_active = True
        self._render_marquee_frame(at_start=True)

    def _render_marquee_frame(self, at_start=False):
        if not self._marquee_strip or not self.canvas:
            return
        W = self._title_max_px
        ix = int(self._marquee_px)
        key = (id(self._marquee_strip), W, ix, bool(at_start))
        if key == self._marquee_last_key:
            return
        self._marquee_last_key = key
        crop = self._marquee_strip.crop((ix, 0, ix + W, 16))
        mask = self._fade_mask_hold if at_start else self._fade_mask_move
        r, g, b, a = crop.split()
        crop = Image.merge("RGBA", (r, g, b, ImageChops.multiply(a, mask)))
        self._put_canvas_pil_img("title_cur", self.id_title_img, crop)

    def _tick_marquee_60fps(self):
        now = time.perf_counter()
        dt = min(0.12, max(0.0, now - self._marquee_last_ts))
        self._marquee_last_ts = now
        eco = self._eco_on()
        if self.shown and self._marquee_active and self._marquee_strip:
            if now >= self._marquee_hold_until:
                self._marquee_px += dt * MARQUEE_SPEED_PX_S
                if self._marquee_px >= self._marquee_loop_w:
                    self._marquee_px = 0.0
                    self._marquee_hold_until = now + 1.6
                    self._render_marquee_frame(at_start=True)
                else:
                    self._render_marquee_frame(at_start=False)
            # При скорости 32 px/s достаточно ~30 FPS (или ~16 FPS в эко-режиме): плавно и в 2–4x меньше нагрузки на GPU
            delay = 65 if (eco or not self.playing) else 33
            self.root.after(delay, self._tick_marquee_60fps)
        else:
            self.root.after(260 if eco else 180, self._tick_marquee_60fps)

    def _fit_text(self, text, font_spec, max_px):
        if not text:
            return ""
        f = tkfont.Font(font=font_spec)
        if f.measure(text) <= max_px:
            return text
        lo, hi = 0, len(text)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if f.measure(text[:mid].rstrip() + "…") <= max_px:
                lo = mid
            else:
                hi = mid - 1
        return (text[:lo].rstrip() + "…") if lo > 0 else "…"

    def rebuild_ui(self):
        if self.track_job:
            self.root.after_cancel(self.track_job)
            self.track_job = None
        self._prog_hover = False
        self._scrubbing = False
        self._vol_hover = False
        self._vol_dragging = False
        self._last_vol_sig = None
        if self.canvas is not None:
            self.canvas.destroy()
        self._build()
        if self.last_track is not None:
            self._apply_track_instant(self.last_track)
        else:
            self._set_raw_title("Плеер готов")
        self._update_play_icon()
        self._update_vol_icon()
        self._update_heart_icon()
        self._update_clock_label(force=True)
        self._draw_progress_bar()
        self._render_vol_slider()
        self.base_x, self.base_y = self._clamp_to_screen(self.base_x, self.base_y)
        self.root.geometry(f"{self.card_w}x{self.card_h}+{self.base_x}+{self.base_y}")
        self.root.update_idletasks()
        self._setup_hwnd()

    def _refresh_accent_visuals(self):
        acc = self.current_accent()
        self._update_play_icon()
        self._update_heart_icon()
        self._update_clock_visuals()
        self._update_eq_colors()
        self._draw_progress_bar()
        self._last_vol_sig = None
        self._render_vol_slider()
        if self.cfg.get("style") == "hud" and self.id_vol_txt:
            self.canvas.itemconfigure(self.id_vol_txt, fill=acc)

    def _make_bg_photo(self, w, h):
        if is_wallpaper_mode(self.cfg):
            wp_path = resolve_wallpaper_path(self.cfg)
            if wp_path:
                try:
                    im = Image.open(wp_path).convert("RGB").resize((w, h), Image.LANCZOS)
                    dim_k = max(0.0, min(0.75, float(self.cfg.get("wallpaper_dim", 24)) / 100.0))
                    if dim_k > 0:
                        im = Image.blend(im, Image.new("RGB", (w, h), (10, 12, 18)), dim_k)
                    return ImageTk.PhotoImage(im)
                except Exception as e:
                    write_log(f"wallpaper: {e}")
        return None

    def _set_canvas_text(self, main_id, shadow_id, text, color=None):
        if shadow_id:
            self.canvas.itemconfigure(shadow_id, text=text)
        self.canvas.itemconfigure(main_id, text=text)
        if color:
            self.canvas.itemconfigure(main_id, fill=color)

    def _create_shadow_text(self, x, y, text, font, fill, anchor="nw", tag="drag"):
        wp = is_wallpaper_mode(self.cfg)
        sh_id = None
        if wp or self.cfg.get("font_mode", "minecraft") == "minecraft":
            sh_col = "#07080d" if wp else "#090a10"
            sh_id = self.canvas.create_text(x + 1, y + 1, text=text, font=font,
                                            fill=sh_col, anchor=anchor, tags=(tag,))
        m_id = self.canvas.create_text(x, y, text=text, font=font,
                                       fill=fill, anchor=anchor, tags=(tag,))
        return m_id, sh_id

    def _build(self):
        bg, bg2 = get_theme_colors(self.cfg)
        acc = self.current_accent()
        wp = is_wallpaper_mode(self.cfg)
        fg = "#ffffff" if wp else "#f2f3f7"
        dim = "#e0e4f2" if wp else "#9295a8"
        track_bg = "#1b1e2b" if wp else bg2
        style = self.cfg.get("style", "compact")

        self.card_w, self.card_h, cov = self._card_dims()
        self._fg_color = fg
        self._dim_color = dim
        self._track_bg = track_bg

        self.root.configure(bg=bg)
        c = tk.Canvas(
            self.root, width=self.card_w, height=self.card_h, bg=bg,
            highlightthickness=0 if IS_WIN11 else 1, highlightbackground=bg2, bd=0,
        )
        c.pack(fill="both", expand=True)
        self.canvas = c

        bg_photo = self._make_bg_photo(self.card_w, self.card_h)
        if bg_photo:
            self._img_refs["bg"] = bg_photo
            c.create_image(0, 0, anchor="nw", image=bg_photo, tags=("drag",))
        else:
            c.create_rectangle(0, 0, self.card_w, self.card_h, fill=bg, width=0, tags=("drag",))

        self.cover_pil = self._placeholder_pil(cov, acc)
        self._img_refs["cover"] = ImageTk.PhotoImage(self.cover_pil)

        self.id_vol_track = None
        self.id_vol_bar = None
        self.id_vol_knob = None
        self.id_vol_img = None
        self.id_vol_txt = None
        self.id_vol_sh = None
        self.id_vol_icon = None
        self.id_prev = None
        self.id_play = None
        self.id_next = None
        self.id_heart = None
        self.id_time_txt = None
        self.id_time_sh = None
        self._last_time_txt = None
        self.id_clock_txt = None
        self.id_clock_sh = None
        self.id_clock_icon = None
        self._clock_right_x = 0
        self._clock_y = 0
        self._clock_icon_sz = 10
        self._clock_hover_on = False
        self._last_clock_str = None
        self._clock_font = self._player_font(7, bold=False)
        self.id_eq_bars = []
        self.id_lyric_img = None
        self._karaoke_visible = False
        self._lyric_layout_cache = None
        self._eq_base_y = 21
        self._eq_max_h = 10
        self._eq_xs = []
        self.vol_x0, self.vol_w, self.vol_y0 = 0, 0, 0

        show_clk = bool(self.cfg.get("show_clock", True))
        clk_sec = bool(self.cfg.get("clock_seconds", False))
        show_eq = bool(self.cfg.get("show_eq", True))
        idle_sub = "ЯМ / Spotify / ВК / YTM / SC"

        if style == "compact":
            self._artist_font = self._player_font(7, bold=False)
            self._vol_font = self._player_font(7, bold=False)
            self._title_max_px = 138 if show_eq else 154
            self._artist_max_px = (124 if clk_sec else 142) if show_clk else 190

            self.id_cover = c.create_image(9, 7, anchor="nw", image=self._img_refs["cover"], tags=("drag", "cover_hit"))
            # Переключаемое время под обложкой (клик: прошло → осталось → длительность)
            self.id_time_txt, self.id_time_sh = self._create_shadow_text(
                32, 61, "--:--", self._vol_font, dim, anchor="center", tag="time_toggle"
            )
            c.tag_bind("time_toggle", "<Button-1>", self._cycle_time_mode)
            c.tag_bind("time_toggle", "<Enter>", lambda e: self._time_hover(True))
            c.tag_bind("time_toggle", "<Leave>", lambda e: self._time_hover(False))
            self.id_title_img = c.create_image(68, 8, anchor="nw", tags=("drag",))
            self.id_artist, self.id_artist_sh = self._create_shadow_text(
                68, 26, self._fit_text(idle_sub, self._artist_font, self._artist_max_px),
                self._artist_font, dim, anchor="nw"
            )
            self.id_lyric_img = c.create_image(68, 24, anchor="nw", tags=("drag",), state="hidden")
            if show_eq:
                self._add_eq_items(x_left=211, y_bottom=21, max_h=10)
            if show_clk:
                self._add_clock_items(260, 31, 10)
            self.id_heart = self._add_heart_item(235, 16, 13, wp)
            self.id_gear = self._add_gear_item(253, 16, 14, acc, wp)

            yc = 52
            self.id_prev = self._add_skip_item(77, yc, "prev", 20, bg2, fg, acc, wp)
            self.id_play = self._add_play_item(103, yc, 24)
            self.id_next = self._add_skip_item(129, yc, "next", 20, bg2, fg, acc, wp)

            self.id_vol_icon = c.create_image(153, yc, anchor="center")
            c.tag_bind(self.id_vol_icon, "<Button-1>", lambda e: self._action("mute"))

            self.vol_x0, self.vol_w, self.vol_y0 = 166, 54, yc - 2
            self.id_vol_img = c.create_image(self.vol_x0 - 5, yc, anchor="w")
            self.id_vol_track = self.id_vol_img
            self._last_vol_sig = None

            self.id_vol_txt, self.id_vol_sh = self._create_shadow_text(
                260, yc, "--%", self._vol_font, dim, anchor="e"
            )

        elif style == "mini":
            self._artist_font = self._player_font(7, bold=False)
            self._title_max_px = 92 if show_eq else 108
            self._artist_max_px = 108

            self.id_cover = c.create_image(7, 5, anchor="nw", image=self._img_refs["cover"], tags=("drag", "cover_hit"))
            self.id_title_img = c.create_image(46, 6, anchor="nw", tags=("drag",))
            if show_eq:
                self._add_eq_items(x_left=142, y_bottom=19, max_h=9)
            self.id_artist, self.id_artist_sh = self._create_shadow_text(
                46, 23, "Ожидание…", self._artist_font, dim, anchor="nw"
            )
            self.id_lyric_img = c.create_image(46, 21, anchor="nw", tags=("drag",), state="hidden")
            yc = 16 if show_clk else 21
            skip_sz = 17 if show_clk else 18
            play_sz = 20 if show_clk else 22
            self.id_heart = self._add_heart_item(165, yc, 12, wp)
            self.id_prev = self._add_skip_item(182, yc, "prev", skip_sz, bg2, fg, acc, wp)
            self.id_play = self._add_play_item(202, yc, play_sz)
            self.id_next = self._add_skip_item(222, yc, "next", skip_sz, bg2, fg, acc, wp)
            self.id_gear = self._add_gear_item(238, yc, 13, acc, wp)
            if show_clk:
                self._add_clock_items(242, 35, 9)

        else:  # hud
            self._artist_font = self._player_font(7, bold=False)
            self._vol_font = self._player_font(7, bold=True)
            if show_clk:
                self._title_max_px = 126 if show_eq else 142
                self._artist_max_px = 80 if clk_sec else 96
                eq_x, hx, gx, vx, clk_x = 180, 206, 222, 228, 194
            else:
                self._title_max_px = 106 if show_eq else 122
                self._artist_max_px = 116
                eq_x, hx, gx, vx, clk_x = 160, 186, 202, 208, 194

            self.id_cover = c.create_image(8, 5, anchor="nw", image=self._img_refs["cover"], tags=("drag", "cover_hit"))
            self.id_title_img = c.create_image(49, 6, anchor="nw", tags=("drag",))
            if show_eq:
                self._add_eq_items(x_left=eq_x, y_bottom=18, max_h=9)
            self.id_heart = self._add_heart_item(hx, 13, 12, wp)
            self.id_gear = self._add_gear_item(gx, 13, 13, acc, wp)
            self.id_artist, self.id_artist_sh = self._create_shadow_text(
                49, 24, "Ожидание…", self._artist_font, dim, anchor="nw"
            )
            self.id_lyric_img = c.create_image(49, 22, anchor="nw", tags=("drag",), state="hidden")
            if show_clk:
                self._add_clock_items(clk_x, 30, 9)
            self.id_vol_txt, self.id_vol_sh = self._create_shadow_text(
                vx, 30, "--%", self._vol_font, acc, anchor="e"
            )

        self._set_raw_title(self.raw_title)

        # Интерактивная полоска перемотки (отступ от нижнего DWM-края + ползунок при наведении)
        self.prog_x0 = 9
        self.prog_x1 = self.card_w - 9
        self.id_prog_bg = c.create_rectangle(0, 0, 0, 0, fill=track_bg,
                                             outline="#0c0e14" if wp else "", width=1 if wp else 0)
        self.id_prog_bar = c.create_rectangle(0, 0, 0, 0, fill=acc, width=0)
        self.id_prog_knob = c.create_oval(0, 0, 0, 0, fill="#ffffff", outline=acc, width=1, state="hidden")
        self._draw_progress_bar()

        self._update_play_icon()
        self._update_vol_icon()
        self._update_heart_icon()

        c.bind("<MouseWheel>", lambda e: self._action("vol_up" if e.delta > 0 else "vol_down"))
        c.bind("<Button-3>", self._open_context_menu)
        c.bind("<Motion>", self._on_canvas_motion)
        c.bind("<Leave>", self._on_canvas_leave)
        c.bind("<Button-1>", self._on_canvas_press, add="+")
        c.bind("<B1-Motion>", self._on_canvas_drag, add="+")
        c.bind("<ButtonRelease-1>", self._on_canvas_release, add="+")

        c.tag_bind("drag", "<Button-1>", self._drag_start)
        c.tag_bind("drag", "<B1-Motion>", self._drag_move)
        c.tag_bind("drag", "<ButtonRelease-1>", self._drag_end)

        self._build_context_menu(bg, bg2, "#f2f3f7", acc)

    # ---- Полоски перемотки (Seek) и громкости (Volume) без залипаний
    def _in_seek_zone(self, y):
        return y >= (self.card_h - SEEK_ZONE_H)

    def _in_vol_zone(self, x, y):
        if not self.id_vol_track or self.vol_w <= 0 or self._in_seek_zone(y):
            return False
        return (self.vol_x0 - 5 <= x <= self.vol_x0 + self.vol_w + 5) and (
            self.vol_y0 - 7 <= y <= self.vol_y0 + 11
        )

    def _x_to_ratio(self, x):
        span = max(1, self.prog_x1 - self.prog_x0)
        return min(1.0, max(0.0, (x - self.prog_x0) / span))

    def _x_to_vol_ratio(self, x):
        if self.vol_w <= 0:
            return 0.0
        return min(1.0, max(0.0, (x - self.vol_x0) / self.vol_w))

    def _draw_progress_bar(self):
        if not self.canvas:
            return
        acc = self.current_accent()
        active = (self._prog_hover or self._scrubbing) and self.duration > 0
        y1 = self.card_h - 5
        y0 = y1 - (5 if active else 3)
        span = max(1, self.prog_x1 - self.prog_x0)
        ratio = min(1.0, max(0.0, self.progress)) if self.duration > 0 else 0.0
        px = self.prog_x0 + int(round(span * ratio))

        self.canvas.coords(self.id_prog_bg, self.prog_x0, y0, self.prog_x1, y1)
        if px > self.prog_x0:
            self.canvas.coords(self.id_prog_bar, self.prog_x0, y0, px, y1)
            self.canvas.itemconfigure(self.id_prog_bar, fill=acc, state="normal")
        else:
            self.canvas.itemconfigure(self.id_prog_bar, state="hidden")

        if active:
            yc = (y0 + y1) / 2.0
            r = 3.5
            kx = min(self.prog_x1 - 2.5, max(self.prog_x0 + 2.5, float(px)))
            self.canvas.coords(self.id_prog_knob, kx - r, yc - r, kx + r, yc + r)
            self.canvas.itemconfigure(self.id_prog_knob, outline=acc, state="normal")
        else:
            self.canvas.itemconfigure(self.id_prog_knob, state="hidden")
        self._update_time_label()

    # ---- Переключаемое время под обложкой (прошло / осталось / длительность)
    TIME_MODES = ("elapsed", "remaining", "total")
    TIME_MODE_LABELS = {"elapsed": "прошло", "remaining": "осталось", "total": "длительность"}

    def _update_time_label(self):
        tid = getattr(self, "id_time_txt", None)
        if not tid or not self.canvas:
            return
        mode = self.cfg.get("time_mode", "elapsed")
        if self.duration <= 0:
            txt = "--:--"
        else:
            pos = min(self.duration, max(0.0, self.pos_sec))
            if mode == "remaining":
                txt = "-" + fmt_mmss(self.duration - pos)
            elif mode == "total":
                txt = fmt_mmss(self.duration)
            else:
                txt = fmt_mmss(pos)
        if txt != getattr(self, "_last_time_txt", None):
            self._last_time_txt = txt
            self._set_canvas_text(tid, self.id_time_sh, txt)

    def _cycle_time_mode(self, e=None):
        cur = self.cfg.get("time_mode", "elapsed")
        modes = self.TIME_MODES
        nxt = modes[(modes.index(cur) + 1) % len(modes)] if cur in modes else "remaining"
        self.cfg["time_mode"] = nxt
        save_config(self.cfg)
        self._last_time_txt = None
        self._update_time_label()
        self._show_toast(f"⏱ Время: {self.TIME_MODE_LABELS[nxt]}")

    def _time_hover(self, on):
        tid = getattr(self, "id_time_txt", None)
        if not tid:
            return
        self.canvas.itemconfigure(tid, fill=self.current_accent() if on else self._dim_color)
        self.canvas.configure(cursor="hand2" if on else "")

    # ---- Реальное время (системные часы в самом плеере + клик ЧЧ:ММ ↔ ЧЧ:ММ:СС)
    def _clock_text_color(self, hover=False):
        acc = self.current_accent()
        if hover:
            return acc
        return mix_hex(self._fg_color, acc, 0.25)

    def _add_clock_items(self, right_x, cy, icon_sz=10):
        self._clock_right_x = right_x
        self._clock_y = cy
        self._clock_icon_sz = icon_sz
        fmt = "%H:%M:%S" if self.cfg.get("clock_seconds", False) else "%H:%M"
        now_s = time.strftime(fmt)
        self._last_clock_str = now_s
        self.id_clock_txt, self.id_clock_sh = self._create_shadow_text(
            right_x, cy, now_s, self._clock_font, self._clock_text_color(False),
            anchor="e", tag="clock_toggle"
        )
        self.id_clock_icon = self.canvas.create_image(right_x - 36, cy, anchor="center", tags=("clock_toggle",))
        self._update_clock_visuals()
        self._position_clock_icon(now_s)
        self.canvas.tag_bind("clock_toggle", "<Button-1>", self._toggle_clock_seconds)
        self.canvas.tag_bind("clock_toggle", "<Enter>", lambda e: self._clock_hover(True))
        self.canvas.tag_bind("clock_toggle", "<Leave>", lambda e: self._clock_hover(False))

    def _position_clock_icon(self, txt):
        if not self.id_clock_icon or not self.canvas:
            return
        tw = tkfont.Font(font=self._clock_font).measure(txt)
        ix = self._clock_right_x - tw - (self._clock_icon_sz // 2) - 3
        self.canvas.coords(self.id_clock_icon, ix, self._clock_y)

    def _update_clock_visuals(self):
        if not self.id_clock_txt or not self.canvas:
            return
        acc = self.current_accent()
        wp = is_wallpaper_mode(self.cfg)
        self.canvas.itemconfigure(self.id_clock_txt, fill=self._clock_text_color(self._clock_hover_on))
        if self.id_clock_icon:
            ic_col = acc if self._clock_hover_on else mix_hex(self._dim_color, acc, 0.65)
            img = ImageTk.PhotoImage(icon_clock(self._clock_icon_sz, color=ic_col, bg=None, shadow=wp))
            self._img_refs["clock_ic"] = img
            self.canvas.itemconfigure(self.id_clock_icon, image=img)

    def _update_clock_label(self, force=False):
        if not self.id_clock_txt or not self.canvas or not self.cfg.get("show_clock", True):
            return
        fmt = "%H:%M:%S" if self.cfg.get("clock_seconds", False) else "%H:%M"
        now_s = time.strftime(fmt)
        if force or now_s != self._last_clock_str:
            prev_len = len(self._last_clock_str or "")
            self._last_clock_str = now_s
            self._set_canvas_text(self.id_clock_txt, self.id_clock_sh, now_s)
            if force or len(now_s) != prev_len:
                self._position_clock_icon(now_s)

    def _tick_clock(self):
        try:
            if self.shown and self.cfg.get("show_clock", True):
                self._update_clock_label()
        except Exception:
            pass
        self.root.after(500, self._tick_clock)

    def _toggle_clock_seconds(self, e=None):
        sec = not bool(self.cfg.get("clock_seconds", False))
        self.cfg["clock_seconds"] = sec
        save_config(self.cfg)
        st = self.cfg.get("style", "compact")
        if st == "compact":
            self._artist_max_px = 124 if sec else 142
        elif st == "hud":
            self._artist_max_px = 80 if sec else 96
        self._update_clock_label(force=True)
        self._show_toast("Часы: ЧЧ:ММ:СС" if sec else "Часы: ЧЧ:ММ")

    def _clock_hover(self, on):
        self._clock_hover_on = bool(on)
        self._update_clock_visuals()
        if self.canvas:
            self.canvas.configure(cursor="hand2" if on else "")

    # ---- Живой пиксельный эквалайзер (WASAPI Peak Meter активного музыкального плеера)
    def _add_eq_items(self, x_left, y_bottom, max_h=10):
        self.id_eq_bars = []
        self._eq_base_y = y_bottom
        self._eq_max_h = max_h
        self._eq_xs = []
        self._eq_last_ih = [0, 0, 0, 0]
        acc = self.current_accent()
        for i in range(4):
            bx = x_left + i * 3
            self._eq_xs.append(bx)
            bid = self.canvas.create_rectangle(
                bx, y_bottom - 2, bx + 2, y_bottom, fill=acc, width=0, tags=("drag",)
            )
            self.id_eq_bars.append(bid)

    def _update_eq_colors(self):
        if not self.id_eq_bars or not self.canvas:
            return
        acc = self.current_accent()
        col = "#6d7085" if self.muted else acc
        for bid in self.id_eq_bars:
            self.canvas.itemconfigure(bid, fill=col)

    def _step_eq_bars(self, now, dt):
        want_karaoke_beat = bool(self.cfg.get("show_lyrics", True) and self._cur_lyrics)
        want_meter = bool(
            self.shown and self.playing and not self.muted
            and (self.cfg.get("show_eq", True) or want_karaoke_beat)
        )
        if self.volume is not None:
            self.volume.set_meter_active(want_meter)
        raw_pk = self.volume.get_live_peak() if (want_meter and self.volume is not None) else 0.0
        self._update_beat_pulse(raw_pk, dt)
        if not self.id_eq_bars or not self.canvas:
            return False
        # Если плеер играет, но WASAPI-пик ещё не прогрелся, даём лёгкое дыхание, иначе — реальный бит!
        energy = min(1.0, (raw_pk * 2.35) ** 0.68) if raw_pk > 0.004 else (0.18 if want_meter else 0.0)
        yb = self._eq_base_y
        mh = self._eq_max_h
        moving = False
        phases = (0.0, 1.85, 0.92, 2.75)
        freqs = (8.8, 12.4, 10.2, 14.1)
        weights = (0.88, 1.00, 0.94, 0.78)
        for i, bid in enumerate(self.id_eq_bars):
            if energy <= 0.005:
                target_h = 2.0
            else:
                wave = 0.52 + 0.48 * math.sin(now * freqs[i] + phases[i])
                target_h = 2.0 + (mh - 2.0) * min(1.0, energy * weights[i] * (0.48 + 0.68 * wave))
            cur_h = self._eq_heights[i]
            spd = 22.0 if target_h > cur_h else 11.5
            nh = cur_h + (target_h - cur_h) * (1.0 - math.exp(-dt * spd))
            if abs(target_h - nh) > 0.08:
                moving = True
            else:
                nh = target_h
            self._eq_heights[i] = nh
            bx = self._eq_xs[i]
            ih = max(2, int(round(nh)))
            if ih != self._eq_last_ih[i]:
                self._eq_last_ih[i] = ih
                self.canvas.coords(bid, bx, yb - ih, bx + 2, yb)
        return moving or want_meter

    def _preview_seek_time(self, ratio):
        if self.duration <= 0:
            return
        self._set_karaoke_layer_visible(False)
        sec = ratio * self.duration
        txt = f"⏱ {fmt_mmss(sec)} / {fmt_mmss(self.duration)}"
        self._set_canvas_text(self.id_artist, self.id_artist_sh, txt, self.current_accent())

    def _apply_vol_from_x(self, x):
        if not self.id_vol_track or self.vol_w <= 0:
            return
        target = self._x_to_vol_ratio(x)
        v, m = self.volume.set(target, unmute=True, smooth=False)
        if v is not None:
            self.base_user_vol = v
            self._set_vol_target(v, m)
            self.vol_shown = v
            self._vol_active_until = time.perf_counter() + 0.75
            self._render_vol_slider()

    def _on_canvas_motion(self, e):
        if self._scrubbing or self._vol_dragging:
            return
        in_seek = self._in_seek_zone(e.y) and self.duration > 0
        in_vol = (not in_seek) and self._in_vol_zone(e.x, e.y)

        if in_vol != self._vol_hover:
            self._vol_hover = in_vol
            self._render_vol_slider()

        if in_seek != self._prog_hover:
            self._prog_hover = in_seek
            self._draw_progress_bar()
            if not in_seek and not self._toast_active:
                self._restore_artist_after_toast()

        if in_seek or in_vol:
            self.canvas.configure(cursor="hand2")
        elif self.canvas.cget("cursor") == "hand2":
            # Сбрасываем курсор только если мы не над кнопками
            cur_items = self.canvas.find_withtag("current")
            btn_ids = {
                self.id_prev, self.id_play, self.id_next, self.id_heart, getattr(self, "id_gear", None),
                getattr(self, "id_time_txt", None), getattr(self, "id_time_sh", None),
                getattr(self, "id_clock_txt", None), getattr(self, "id_clock_sh", None),
                getattr(self, "id_clock_icon", None),
            }
            if not (set(cur_items) & btn_ids):
                self.canvas.configure(cursor="")

        if in_seek:
            self._preview_seek_time(self._x_to_ratio(e.x))

    def _on_canvas_leave(self, e):
        if self._scrubbing or self._vol_dragging:
            return
        changed = False
        if self._prog_hover:
            self._prog_hover = False
            self._draw_progress_bar()
            if not self._toast_active:
                self._restore_artist_after_toast()
            changed = True
        if self._vol_hover:
            self._vol_hover = False
            self._render_vol_slider()
            changed = True
        if changed:
            self.canvas.configure(cursor="")

    def _on_canvas_press(self, e):
        if self._in_seek_zone(e.y) and self.duration > 0:
            self._scrubbing = True
            self._prog_hover = True
            ratio = self._x_to_ratio(e.x)
            self.progress = ratio
            self.pos_sec = ratio * self.duration
            self._sync_pos_anchor(self.pos_sec, snap=True)
            self._draw_progress_bar()
            self._preview_seek_time(ratio)
            self._seek_lock_until = time.monotonic() + 1.0
            self.media.command("seek", self.pos_sec)
            self._last_seek_rpc = time.monotonic()
        elif self._in_vol_zone(e.x, e.y):
            self._vol_dragging = True
            self._vol_hover = True
            self._apply_vol_from_x(e.x)

    def _on_canvas_drag(self, e):
        if self._scrubbing and self.duration > 0:
            ratio = self._x_to_ratio(e.x)
            self.progress = ratio
            self.pos_sec = ratio * self.duration
            self._sync_pos_anchor(self.pos_sec, snap=True)
            self._draw_progress_bar()
            self._preview_seek_time(ratio)
            now = time.monotonic()
            self._seek_lock_until = now + 1.0
            if now - self._last_seek_rpc >= 0.12:
                self.media.command("seek", self.pos_sec)
                self._last_seek_rpc = now
        elif self._vol_dragging:
            self._apply_vol_from_x(e.x)

    def _on_canvas_release(self, e):
        if self._scrubbing:
            self._scrubbing = False
            if self.duration > 0:
                ratio = self._x_to_ratio(e.x)
                self.progress = ratio
                self.pos_sec = ratio * self.duration
                self._seek_lock_until = time.monotonic() + 0.9
                self.media.command("seek", self.pos_sec)
            self._prog_hover = self._in_seek_zone(e.y) and (0 <= e.x <= self.card_w) and self.duration > 0
            self._draw_progress_bar()
            if not self._prog_hover and not self._toast_active:
                self._restore_artist_after_toast()
        if self._vol_dragging:
            self._vol_dragging = False
            self._vol_hover = self._in_vol_zone(e.x, e.y) and (0 <= e.x <= self.card_w)
            self._render_vol_slider()

    def _verify_slider_cursor_states(self):
        """
        Страховка для WS_EX_NOACTIVATE окна поверх Dota 2: если мышь ушла за пределы окна
        или отпустила ЛКМ вне оверлея (когда Tkinter теряет <Leave> / <ButtonRelease-1>),
        принудительно сбрасываем залипший ползунок и таймкод за ≤45 мс.
        """
        if not (self._prog_hover or self._scrubbing or self._vol_hover or self._vol_dragging):
            return
        pt = wintypes.POINT()
        if not user32.GetCursorPos(ctypes.byref(pt)):
            return
        lmb_down = bool(user32.GetAsyncKeyState(0x01) & 0x8000)
        rx = pt.x - self.base_x
        ry = pt.y - self.base_y
        inside_card = self.shown and (0 <= rx <= self.card_w) and (0 <= ry <= self.card_h)

        if self._scrubbing and not lmb_down:
            self._scrubbing = False
            self._prog_hover = inside_card and self._in_seek_zone(ry) and self.duration > 0
            self._draw_progress_bar()
            if not self._prog_hover and not self._toast_active:
                self._restore_artist_after_toast()
        elif self._prog_hover and not self._scrubbing:
            if not (inside_card and self._in_seek_zone(ry) and self.duration > 0):
                self._prog_hover = False
                self._draw_progress_bar()
                if not self._toast_active:
                    self._restore_artist_after_toast()

        if self._vol_dragging and not lmb_down:
            self._vol_dragging = False
            self._vol_hover = inside_card and self._in_vol_zone(rx, ry)
            self._render_vol_slider()
        elif self._vol_hover and not self._vol_dragging:
            if not (inside_card and self._in_vol_zone(rx, ry)):
                self._vol_hover = False
                self._render_vol_slider()

    def _add_skip_item(self, cx, cy, direction, size, bg2, fg, acc, wp):
        norm = ImageTk.PhotoImage(icon_skip(size, direction, color=fg, bg=None, shadow=wp))
        self._img_refs[f"{direction}_n"] = norm
        iid = self.canvas.create_image(cx, cy, anchor="center", image=norm)

        def on_enter(e):
            hov = ImageTk.PhotoImage(icon_skip(size, direction, color=self.current_accent(),
                                               bg=None, hover_bg=bg2, shadow=wp))
            self._img_refs[f"{direction}_h"] = hov
            self.canvas.itemconfigure(iid, image=hov)
            self.canvas.configure(cursor="hand2")

        self.canvas.tag_bind(iid, "<Enter>", on_enter)
        self.canvas.tag_bind(iid, "<Leave>", lambda e: (
            self.canvas.itemconfigure(iid, image=norm), self.canvas.configure(cursor="")
        ))
        self.canvas.tag_bind(iid, "<Button-1>", lambda e: self._action(direction))
        return iid

    def _add_play_item(self, cx, cy, size):
        self._play_size = size
        iid = self.canvas.create_image(cx, cy, anchor="center")
        self.canvas.tag_bind(iid, "<Enter>", lambda e: (
            self._update_play_icon(hover=True), self.canvas.configure(cursor="hand2")
        ))
        self.canvas.tag_bind(iid, "<Leave>", lambda e: (
            self._update_play_icon(hover=False), self.canvas.configure(cursor="")
        ))
        self.canvas.tag_bind(iid, "<Button-1>", lambda e: self._action("play"))
        return iid

    def _add_heart_item(self, cx, cy, size, wp):
        self._heart_size = size
        iid = self.canvas.create_image(cx, cy, anchor="center")
        self.canvas.tag_bind(iid, "<Enter>", lambda e: (
            self._update_heart_icon(hover=True), self.canvas.configure(cursor="hand2")
        ))
        self.canvas.tag_bind(iid, "<Leave>", lambda e: (
            self._update_heart_icon(hover=False), self.canvas.configure(cursor="")
        ))
        self.canvas.tag_bind(iid, "<Button-1>", lambda e: self._action("like"))
        return iid

    def _add_gear_item(self, cx, cy, size, acc, wp):
        base_col = "#d8dce8" if wp else "#6d7085"
        norm = ImageTk.PhotoImage(icon_gear(size, color=base_col, bg=None, shadow=wp))
        self._img_refs["gear_n"] = norm
        iid = self.canvas.create_image(cx, cy, anchor="center", image=norm)

        def on_enter(e):
            hov = ImageTk.PhotoImage(icon_gear(size, color=self.current_accent(), bg=None, shadow=wp))
            self._img_refs["gear_h"] = hov
            self.canvas.itemconfigure(iid, image=hov)
            self.canvas.configure(cursor="hand2")

        self.canvas.tag_bind(iid, "<Enter>", on_enter)
        self.canvas.tag_bind(iid, "<Leave>", lambda e: (
            self.canvas.itemconfigure(iid, image=norm), self.canvas.configure(cursor="")
        ))
        self.canvas.tag_bind(iid, "<Button-1>", lambda e: self.settings_dlg.open())
        return iid

    def _is_current_liked(self):
        if not self.last_track:
            return False
        k = (self.last_track.get("title") or "", self.last_track.get("artist") or "")
        return k in self.liked_keys

    def _update_heart_icon(self, hover=False):
        if not self.id_heart:
            return
        wp = is_wallpaper_mode(self.cfg)
        liked = self._is_current_liked()
        base_col = "#ffffff" if hover else ("#e0e4f2" if wp else "#80849a")
        sz = getattr(self, "_heart_size", 13)
        img = ImageTk.PhotoImage(icon_heart(sz, liked=liked, color=base_col,
                                            liked_color="#ff4769", bg=None, shadow=wp))
        self._img_refs["heart_cur"] = img
        self.canvas.itemconfigure(self.id_heart, image=img)

    def _update_play_icon(self, hover=False):
        if not self.id_play:
            return
        acc = self.current_accent()
        pill = mix_hex(acc, "#ffffff", 0.22) if hover else acc
        sz = getattr(self, "_play_size", 24)
        wp = is_wallpaper_mode(self.cfg)
        img = ImageTk.PhotoImage(icon_play_pause(sz, self.playing, fg="#14151e", pill=pill, bg=None, shadow=wp))
        self._img_refs["play_cur"] = img
        self.canvas.itemconfigure(self.id_play, image=img)

    def _update_vol_icon(self):
        if not self.id_vol_icon:
            return
        wp = is_wallpaper_mode(self.cfg)
        col = "#ff5252" if self.muted else ("#e4e7f5" if wp else "#9295a8")
        img = ImageTk.PhotoImage(icon_volume(15, level=self.vol_target, muted=self.muted, color=col, bg=None, shadow=wp))
        self._img_refs["vol_cur"] = img
        self.canvas.itemconfigure(self.id_vol_icon, image=img)

    def _build_context_menu(self, bg, bg2, fg, acc):
        m = tk.Menu(self.root, tearoff=0, bg=bg, fg=fg, activebackground=bg2,
                    activeforeground=acc, bd=0, font=("Segoe UI", 9))
        m.add_command(label="⚙  Настройки…", command=self.settings_dlg.open)
        m.add_command(label="🕘 История последних треков…", command=self.toggle_history_popup)
        m.add_command(label="♥  Лайк треку", command=lambda: self._action("like"))
        m.add_command(label="📋 Скопировать название", command=lambda: self._action("copy_track"))
        m.add_separator()

        dodge_lbl = "✓ Не мешать мышке в Доте" if self.cfg.get("dodge_enabled", True) else "   Не мешать мышке в Доте"
        m.add_command(label=dodge_lbl, command=self._toggle_dodge_quick)
        lyr_lbl = "✓ Живой текст песни (караоке)" if self.cfg.get("show_lyrics", True) else "   Живой текст песни (караоке)"
        m.add_command(label=lyr_lbl, command=lambda: self.set_show_lyrics(not self.cfg.get("show_lyrics", True)))
        eq_lbl = "✓ Эквалайзер" if self.cfg.get("show_eq", True) else "   Эквалайзер"
        m.add_command(label=eq_lbl, command=lambda: self.set_show_eq(not self.cfg.get("show_eq", True)))
        clk_lbl = "✓ Часы" if self.cfg.get("show_clock", True) else "   Часы"
        m.add_command(label=clk_lbl, command=lambda: self.set_show_clock(not self.cfg.get("show_clock", True)))
        lock_lbl = "✓ Закрепить на месте" if self.cfg.get("locked") else "   Закрепить на месте"
        m.add_command(label=lock_lbl, command=self._toggle_lock)

        m.add_separator()
        pos_menu = tk.Menu(m, tearoff=0, bg=bg, fg=fg, activebackground=bg2, activeforeground=acc, bd=0, font=("Segoe UI", 9))
        for pcode, plbl in POSITION_PRESETS:
            pos_menu.add_command(label=plbl, command=lambda c=pcode: self.apply_position_preset(c))
        m.add_cascade(label="📍 Куда поставить на экране", menu=pos_menu)

        style_menu = tk.Menu(m, tearoff=0, bg=bg, fg=fg, activebackground=bg2, activeforeground=acc, bd=0, font=("Segoe UI", 9))
        for code, lbl in [
            ("compact", "Стандартный (с кнопками)"),
            ("mini", "Мини-полоска"),
            ("hud", "Только трек"),
        ]:
            mark = "• " if self.cfg.get("style") == code else "   "
            style_menu.add_command(label=f"{mark}{lbl}", command=lambda c=code: self._set_style(c))
        m.add_cascade(label="📐 Размер плеера", menu=style_menu)

        bg_menu = tk.Menu(m, tearoff=0, bg=bg, fg=fg, activebackground=bg2, activeforeground=acc, bd=0, font=("Segoe UI", 9))
        for name, _, _ in BG_PRESETS:
            mark = "• " if self.cfg.get("bg_theme") == name else "   "
            bg_menu.add_command(label=f"{mark}{name}", command=lambda n=name: self._set_bg_theme(n))
        m.add_cascade(label="🎨 Фон карточки", menu=bg_menu)

        src_menu = tk.Menu(m, tearoff=0, bg=bg, fg=fg, activebackground=bg2, activeforeground=acc, bd=0, font=("Segoe UI", 9))
        for code, lbl in SOURCE_MODES:
            mark = "• " if self.cfg.get("music_source", "auto") == code else "   "
            src_menu.add_command(label=f"{mark}{lbl}", command=lambda c=code: self.set_music_source(c))
        m.add_cascade(label="🎵 Откуда брать музыку", menu=src_menu)

        m.add_separator()
        upd_lbl = (
            f"⬇ Обновить до {self.pending_update['tag']}…"
            if (self.pending_update and self.pending_update.get("has_update"))
            else "🔄 Проверить обновления…"
        )
        m.add_command(
            label=upd_lbl,
            command=lambda: (
                self.start_one_click_update(self.pending_update)
                if (self.pending_update and self.pending_update.get("has_update"))
                else self.check_updates_async(manual=True)
            ),
        )
        m.add_command(label="Спрятать плеер", command=self._toggle)
        m.add_command(label="Выход", command=self._quit)
        self.menu = m

    def _set_bg_theme(self, name):
        self.cfg["bg_theme"] = name
        save_config(self.cfg)
        self.rebuild_ui()

    def _set_style(self, code):
        self.cfg["style"] = code
        save_config(self.cfg)
        self.rebuild_ui()

    def _toggle_lock(self):
        self.cfg["locked"] = not self.cfg.get("locked", False)
        save_config(self.cfg)

    def _toggle_dodge_quick(self):
        en = not bool(self.cfg.get("dodge_enabled", True))
        self.cfg["dodge_enabled"] = en
        save_config(self.cfg)
        dlg = getattr(self, "settings_dlg", None)
        if dlg and dlg.win and dlg.win.winfo_exists() and hasattr(dlg, "_dodge_var"):
            dlg._dodge_var.set(en)
        self._show_toast("Уворот от курсора ВКЛ" if en else "Уворот от курсора ВЫКЛ")

    def _placeholder_pil(self, size, acc):
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        rad = max(5, size // 6)
        fill_rgba = (22, 24, 34, 215) if is_wallpaper_mode(self.cfg) else (38, 40, 55, 255)
        ImageDraw.Draw(img).rounded_rectangle((0, 0, size - 1, size - 1), rad, fill=fill_rgba)
        badge_sz = max(16, int(size * 0.62))
        note = make_app_icon(badge_sz, acc)
        img.paste(note, ((size - badge_sz) // 2, (size - badge_sz) // 2), note)
        return img

    def _rounded(self, img):
        _, _, size = self._card_dims()
        img = img.convert("RGB")
        w, h = img.size
        side = min(w, h)
        img = img.crop(((w - side) // 2, (h - side) // 2, (w + side) // 2, (h + side) // 2))
        img = img.resize((size, size), Image.LANCZOS).convert("RGBA")
        rad = max(5, size // 6)
        mask = Image.new("L", (size, size), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, size - 1, size - 1), rad, fill=255)
        img.putalpha(mask)
        return img

    # ---- Win32 поверх игры + Призрачный режим
    def _hwnd(self):
        return user32.GetParent(self.root.winfo_id()) or self.root.winfo_id()

    def _setup_hwnd(self):
        hwnd = self._hwnd()
        style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        base = style | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_TOPMOST | WS_EX_LAYERED
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, base)
        self._sync_ghost_style(force=True)
        _, bg2 = get_theme_colors(self.cfg)
        apply_win11_corners(hwnd, bg2, small=(self.cfg.get("style") == "mini"))

    def _is_dodge_context(self, ctrl_held):
        if not self.shown or not self.cfg.get("dodge_enabled", True) or ctrl_held:
            return False
        if self._scrubbing or self._vol_dragging:
            return False
        if self.history_win and self.history_win.winfo_exists():
            return False
        if self.settings_dlg.win and self.settings_dlg.win.winfo_exists():
            return False
        if self.cfg.get("dodge_mode", "dota") != "always" and not is_dota_foreground():
            return False
        return True

    def _compute_dodge_wanted(self, ctrl_held, dodge_ctx=None):
        if dodge_ctx is None:
            dodge_ctx = self._is_dodge_context(ctrl_held)
        if not dodge_ctx:
            return False
        pt = wintypes.POINT()
        if not user32.GetCursorPos(ctypes.byref(pt)):
            return False
        # Небольшой гистерезис (14 px на вход, 24 px на выход), чтобы карточка не мигала на границе
        pad = 24 if self._dodge_active else 14
        return (self.base_x - pad <= pt.x <= self.base_x + self.card_w + pad) and (
            self.base_y - pad <= pt.y <= self.base_y + self.card_h + pad
        )

    def _set_win11_border_visible(self, visible):
        if not IS_WIN11:
            return
        try:
            hwnd = self._hwnd()
            if visible:
                _, bg2 = get_theme_colors(self.cfg)
                col = ctypes.c_uint(hex_to_colorref(bg2))
            else:
                col = ctypes.c_uint(0xFFFFFFFE)  # DWMWA_COLOR_NONE
            dwmapi.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(col), 4)
        except Exception:
            pass

    def _reset_canvas_hover_cursor(self):
        if not self.canvas:
            return
        try:
            if self.canvas.cget("cursor") != "":
                self.canvas.configure(cursor="")
            if self._prog_hover:
                self._prog_hover = False
                self._draw_progress_bar()
                if not self._toast_active:
                    self._restore_artist_after_toast()
            if self._vol_hover:
                self._vol_hover = False
                self._render_vol_slider()
        except Exception:
            pass

    def _sync_ghost_style(self, force=False):
        ctrl_held = bool(user32.GetAsyncKeyState(0x11) & 0x8000)
        dodge_ctx = self._is_dodge_context(ctrl_held)
        dodge_now = self._compute_dodge_wanted(ctrl_held, dodge_ctx=dodge_ctx)
        prev_dodge = self._dodge_active
        self._dodge_active = dodge_now

        # Держим WS_EX_TRANSPARENT включённым всё время, пока активна Dota 2 (и не зажат Ctrl),
        # чтобы окно никогда не перехватывало курсор (белую руку hand2) и случайные клики в первые миллисекунды наведения.
        want_transparent = (bool(self.cfg.get("click_through", False)) and not ctrl_held) or dodge_ctx
        if force or want_transparent != self._ghost_applied:
            self._ghost_applied = want_transparent
            if want_transparent:
                self._reset_canvas_hover_cursor()
            hwnd = self._hwnd()
            style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            if want_transparent:
                new_style = style | WS_EX_LAYERED | WS_EX_TRANSPARENT
            else:
                new_style = (style | WS_EX_LAYERED) & ~WS_EX_TRANSPARENT
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, new_style)
            user32.SetWindowPos(
                hwnd, 0, 0, 0, 0, 0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED,
            )

        if force or dodge_now != prev_dodge:
            self._set_win11_border_visible(not dodge_now)

        # Мгновенное исчезание карточки без bAlpha=0 (чтобы DWM не мигал всем экраном) и плавное возвращение
        if self.shown and not self.anim_job:
            if dodge_now:
                if abs(self._shown_alpha - DODGE_HIDDEN_ALPHA) > 0.001:
                    self._shown_alpha = DODGE_HIDDEN_ALPHA
                    self.root.attributes("-alpha", DODGE_HIDDEN_ALPHA)
            else:
                goal_a = self.alpha
                if abs(goal_a - self._shown_alpha) > 0.008:
                    self._shown_alpha += (goal_a - self._shown_alpha) * 0.42
                    if abs(goal_a - self._shown_alpha) <= 0.01:
                        self._shown_alpha = goal_a
                    self.root.attributes("-alpha", max(DODGE_HIDDEN_ALPHA, self._shown_alpha))

    def _raise_top(self):
        user32.SetWindowPos(self._hwnd(), HWND_TOPMOST, 0, 0, 0, 0,
                            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)

    def _keep_on_top(self):
        if self.shown:
            self._raise_top()
        self.root.after(2000, self._keep_on_top)

    def _tick_ptt_and_ghost(self):
        try:
            if self.shown:
                self._sync_ghost_style()
            self._verify_slider_cursor_states()

            if self.volume is None:
                pass
            elif self.cfg.get("ptt_enabled", False):
                vk = int(self.cfg.get("ptt_vk", 0x05))
                rec_busy = bool(self.settings_dlg.win and self.settings_dlg._recording_ptt)
                held = (not rec_busy) and bool(user32.GetAsyncKeyState(vk) & 0x8000)
                now = time.monotonic()
                if held:
                    self.ptt_release_ts = now + 0.25
                    if not self.ptt_ducking:
                        cur, m = self.volume.get()
                        if cur is not None and not m:
                            self.base_user_vol = cur
                            self.ptt_ducking = True
                            ratio = max(0.05, min(0.90, int(self.cfg.get("ptt_duck_pct", 25)) / 100.0))
                            v, m2 = self.volume.set(cur * ratio, unmute=False, smooth=True, speed=11.0)
                            self._set_vol_target(v, m2)
                elif self.ptt_ducking and now >= self.ptt_release_ts:
                    self.ptt_ducking = False
                    if self.base_user_vol is not None:
                        v, m2 = self.volume.set(self.base_user_vol, unmute=False, smooth=True, speed=8.0)
                        self._set_vol_target(v, m2)
            elif self.ptt_ducking:
                self.ptt_ducking = False
                if self.base_user_vol is not None:
                    v, m2 = self.volume.set(self.base_user_vol, unmute=False, smooth=True, speed=8.0)
                    self._set_vol_target(v, m2)
        except Exception:
            pass
        ptt_on = bool(self.cfg.get("ptt_enabled", False))
        fast_dodge = self.shown and bool(self.cfg.get("dodge_enabled", True))
        interval_ms = 16 if fast_dodge else (45 if ptt_on else 95)
        self.root.after(interval_ms, self._tick_ptt_and_ghost)

    def apply_gsi_now(self):
        if self.volume is None or not self.cfg.get("gsi_enabled", True) or self.gsi_state == "inactive":
            return
        pct = self.cfg.get("gsi_combat_vol", 30) if self.gsi_state == "combat" else self.cfg.get("gsi_chill_vol", 65)
        target = max(0.0, min(1.0, int(pct) / 100.0))
        self.base_user_vol = target
        if self.ptt_ducking:
            ratio = max(0.05, min(0.90, int(self.cfg.get("ptt_duck_pct", 25)) / 100.0))
            target *= ratio
        v, m = self.volume.set(target, unmute=False, smooth=True, speed=6.5)
        self._set_vol_target(v, m)

    # ---- Анимации окна
    def _animate(self, show):
        if self.anim_job:
            self.root.after_cancel(self.anim_job)
            self.anim_job = None
        start_a = float(self.root.attributes("-alpha"))
        end_a = self.alpha if show else 0.0
        dur = SHOW_MS if show else HIDE_MS
        if show and not self.shown:
            start_a = 0.0
            self.root.attributes("-alpha", 0.0)
            self.root.geometry(f"{self.card_w}x{self.card_h}+{self.base_x}+{self.base_y + SLIDE_PX}")
            self.root.deiconify()
            self._setup_hwnd()
            self._raise_top()
        self.shown = show or self.shown
        t0 = time.perf_counter()

        def step():
            t = min(1.0, (time.perf_counter() - t0) * 1000 / dur)
            k = ease_out(t) if show else ease_in(t)
            a = start_a + (end_a - start_a) * k
            self.root.attributes("-alpha", max(0.0, a))
            off = SLIDE_PX * (1 - k) if show else SLIDE_PX * k
            self.root.geometry(f"{self.card_w}x{self.card_h}+{self.base_x}+{int(self.base_y + off)}")
            if t < 1.0:
                self.anim_job = self.root.after(FPS_MS, step)
            else:
                self.anim_job = None
                self._shown_alpha = end_a
                if not show:
                    self._close_history_popup()
                    self.root.withdraw()
                    self.root.geometry(f"{self.card_w}x{self.card_h}+{self.base_x}+{self.base_y}")
                    self.shown = False
        step()

    def _show(self):
        self._animate(True)

    def _hide_anim(self):
        if self.shown:
            self._animate(False)

    def _toggle(self):
        if self.flash_job:
            self.root.after_cancel(self.flash_job)
            self.flash_job = None
        self.visible = not self.visible
        self.cfg["visible"] = self.visible
        save_config(self.cfg)
        if self.visible:
            self._show()
        else:
            self._hide_anim()

    def _flash(self):
        sec = float(self.cfg.get("flash_seconds", 2.5))
        if self.visible or sec <= 0:
            return
        if not self.shown or self.anim_job:
            self._show()
        if self.flash_job:
            self.root.after_cancel(self.flash_job)
        self.flash_job = self.root.after(int(sec * 1000), self._flash_end)

    def _flash_end(self):
        self.flash_job = None
        if not self.visible:
            self._hide_anim()

    def _show_toast(self, text, color=None):
        self._toast_active = True
        self._set_karaoke_layer_visible(False)
        col = color or self.current_accent()
        self._set_canvas_text(
            self.id_artist, self.id_artist_sh,
            self._fit_text(text, self._artist_font, self._artist_max_px), col,
        )
        if self.toast_job:
            self.root.after_cancel(self.toast_job)
        self.toast_job = self.root.after(1250, self._restore_artist_after_toast)

    def _default_artist_fallback(self, t):
        if not t:
            return "Ожидание…" if self.cfg.get("style") in ("mini", "hud") else "ЯМ / Spotify / ВК / YTM / SC"
        a = (t.get("artist") or "").strip()
        if a:
            return a
        return SOURCE_SHORT_NAMES.get(t.get("source", "web"), "Плеер")

    def _restore_artist_after_toast(self):
        self.toast_job = None
        self._toast_active = False
        self._last_lyric_shown = None
        self._refresh_subtitle_line()

    # ---- Караоке-строка текста песни (60 FPS пословное появление в такт музыке без задержки!) и история
    def _sync_pos_anchor(self, pos_s, snap=False):
        now = time.perf_counter()
        if snap or not self.playing:
            self._pos_anchor_sec = float(pos_s)
            self._pos_anchor_ts = now
            return
        est = self._pos_anchor_sec + max(0.0, now - self._pos_anchor_ts)
        err = float(pos_s) - est
        if abs(err) > 0.28:
            self._pos_anchor_sec = float(pos_s)
            self._pos_anchor_ts = now
        elif err > 0.03:
            # Если реальный плеер ушёл вперёд — догоняем быстро (82%), чтобы караоке НИКОГДА не отставало!
            self._pos_anchor_sec = est + err * 0.82
            self._pos_anchor_ts = now
        else:
            # Лёгкий джиттер назад сглаживаем мягко без рывков слов
            self._pos_anchor_sec = est + err * 0.28
            self._pos_anchor_ts = now

    def _live_pos_sec(self):
        if not self.playing or self._scrubbing:
            return self.pos_sec
        est = self._pos_anchor_sec + max(0.0, time.perf_counter() - self._pos_anchor_ts)
        if self.duration > 0:
            return min(self.duration, max(0.0, est))
        return max(0.0, est)

    def _synced_lyric_pos_sec(self):
        off_s = float(self.cfg.get("lyric_offset_ms", 320)) / 1000.0
        return max(0.0, self._live_pos_sec() + off_s)

    def _update_beat_pulse(self, raw_pk, dt):
        pk = max(0.0, float(raw_pk))
        base_k = 1.0 - math.exp(-dt * 2.8)
        self._beat_baseline += (pk - self._beat_baseline) * base_k
        transient = pk - self._beat_baseline
        if transient > 0.036:
            hit = min(1.0, transient * 5.4)
            if hit > self._beat_pulse:
                self._beat_pulse = hit
        self._beat_pulse *= math.exp(-dt * 8.5)
        if self._beat_pulse < 0.005:
            self._beat_pulse = 0.0

    def _set_karaoke_layer_visible(self, on):
        if not self.canvas or not getattr(self, "id_lyric_img", None):
            return
        want = bool(on)
        if want == self._karaoke_visible:
            return
        self._karaoke_visible = want
        if want:
            self.canvas.itemconfigure(self.id_artist, state="hidden")
            if self.id_artist_sh:
                self.canvas.itemconfigure(self.id_artist_sh, state="hidden")
            self.canvas.itemconfigure(self.id_lyric_img, state="normal")
        else:
            self.canvas.itemconfigure(self.id_lyric_img, state="hidden")
            self.canvas.itemconfigure(self.id_artist, state="normal")
            if self.id_artist_sh:
                self.canvas.itemconfigure(self.id_artist_sh, state="normal")

    def _ensure_lyric_masks(self, w, h=15):
        if self._lyric_masks_w == w and self._lyric_mask_r is not None:
            return
        self._lyric_masks_w = w
        mr = Image.new("L", (w, h), 255)
        mlr = Image.new("L", (w, h), 255)
        dr = ImageDraw.Draw(mr)
        dlr = ImageDraw.Draw(mlr)
        fr, fl = 11, 8
        for i in range(min(fr, w)):
            a = int(255 * (i / fr))
            x = w - 1 - i
            dr.line((x, 0, x, h), fill=a)
            dlr.line((x, 0, x, h), fill=a)
        for i in range(min(fl, w)):
            a = int(255 * (i / fl))
            dlr.line((i, 0, i, h), fill=a)
        self._lyric_mask_r = mr
        self._lyric_mask_lr = mlr

    def _get_lyric_word_layout(self, entry, fnt):
        fm = self.cfg.get("font_mode", "minecraft")
        ckey = (entry["start"], entry["text"], fm)
        if self._lyric_layout_cache and self._lyric_layout_cache[0] == ckey:
            return self._lyric_layout_cache[1], self._lyric_layout_cache[2], self._lyric_layout_cache[3]
        note_str = "♪ "
        note_w = float(fnt.getlength(note_str))
        space_w = max(3.5, float(fnt.getlength(" ")))
        cur_x = note_w
        items = []
        for ws, we, tok in entry["words"]:
            ww = max(2.0, float(fnt.getlength(tok)))
            items.append((ws, we, tok, cur_x, ww))
            cur_x += ww + space_w
        total_w = max(note_w, cur_x - space_w)
        self._lyric_layout_cache = (ckey, note_w, total_w, items)
        return note_w, total_w, items

    def _render_karaoke_frame(self, entry, t_pos, dt):
        if not self.canvas or not self.id_lyric_img:
            return
        W = max(40, int(self._artist_max_px))
        H = 15
        self._ensure_lyric_masks(W, H)
        fnt = self._pil_lyric_font()
        note_w, total_w, items = self._get_lyric_word_layout(entry, fnt)

        if entry["start"] != self._lyric_line_id:
            self._lyric_line_id = entry["start"]
            self._lyric_cam_x = 0.0

        # Лёгкий импульс от реального бита музыки (WASAPI) + быстрый отклик на атаку слога
        beat = self._beat_pulse
        is_exact = bool(entry.get("exact_words"))
        t_eff = t_pos + (0.038 if is_exact else 0.055) * beat

        # Слово начинает мягко выплывать за 0.12с ДО атаки вокала и достигает 100% чёткости ровно В ТАКТ голосу!
        lead_in = 0.115 if is_exact else 0.13
        active_rx = note_w
        for ws, we, _tok, wx, ww in items:
            if t_eff <= (ws - lead_in):
                break
            dur_appear = min(0.155, max(0.068, (we - ws) * 0.62))
            p = min(1.0, max(0.0, (t_eff - (ws - lead_in)) / dur_appear))
            active_rx = wx + ww * ease_out(p)

        max_cam = max(0.0, total_w - W + 4.0)
        goal_cam = min(max_cam, max(0.0, active_rx - W * 0.66))
        if abs(goal_cam - self._lyric_cam_x) > 0.15:
            self._lyric_cam_x += (goal_cam - self._lyric_cam_x) * (1.0 - math.exp(-dt * 12.5))
        else:
            self._lyric_cam_x = goal_cam
        cam_x = self._lyric_cam_x

        # Мягкое угасание готовой строки за 0.11 сек до смены на следующую
        rem = entry["end"] - t_pos
        line_fade = min(1.0, max(0.0, rem / 0.11)) if rem < 0.11 else 1.0

        wp = is_wallpaper_mode(self.cfg)
        draw_sh = wp or self.cfg.get("font_mode", "minecraft") == "minecraft"
        acc_hex = self.current_accent()
        sung_hex = self._fg_color
        glow_boost_hex = mix_hex(acc_hex, "#ffffff", 0.25 * beat)

        im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)

        # Нота в начале строки слегка пульсирует в такт биту
        nx = int(round(-cam_x))
        if nx + note_w > -2:
            na = int(round(255 * line_fade))
            note_col = hex_to_rgba_tuple(mix_hex(acc_hex, "#ffffff", 0.35 * beat), na)
            if draw_sh:
                d.text((nx + 1, 3), "♪", font=fnt, fill=(7, 8, 13, int(na * 0.88)))
            d.text((nx, 2), "♪", font=fnt, fill=note_col)

        for ws, we, tok, wx, ww in items:
            if t_eff <= (ws - lead_in):
                # Будущие слова ещё не появились — строка рождается по слову ровно в такт!
                break
            dx_f = wx - cam_x
            if dx_f > W + 2:
                break
            if dx_f + ww < -4:
                continue

            dur_appear = min(0.155, max(0.068, (we - ws) * 0.62))
            p_in = min(1.0, max(0.0, (t_eff - (ws - lead_in)) / dur_appear))
            k_in = ease_out(p_in)

            # Плавный всплывающий подъём слова снизу вверх + свечение текущего поющегося слова
            y_off = (1.0 - k_in) * 2.2
            if t_eff <= we:
                glow = 1.0
            else:
                glow = max(0.0, 1.0 - (t_eff - we) / 0.24)
            word_hex = mix_hex(sung_hex, glow_boost_hex, glow * (0.78 + 0.22 * beat))
            alpha = int(round(255 * k_in * line_fade))
            if alpha <= 2:
                continue

            ix = int(round(dx_f))
            iy = int(round(2.0 + y_off))

            if p_in >= 0.995 or self._eco_on():
                if draw_sh:
                    d.text((ix + 1, iy + 1), tok, font=fnt, fill=(7, 8, 13, int(alpha * 0.88)))
                d.text((ix, iy), tok, font=fnt, fill=hex_to_rgba_tuple(word_hex, alpha))
            else:
                # Субсловное мягкое раскрытие слева направо (перо 9px) на появляющемся слове
                tw_i = max(4, int(math.ceil(ww)) + 4)
                w_im = Image.new("RGBA", (tw_i, H), (0, 0, 0, 0))
                wd = ImageDraw.Draw(w_im)
                if draw_sh:
                    wd.text((1, iy + 1), tok, font=fnt, fill=(7, 8, 13, int(alpha * 0.88)))
                wd.text((0, iy), tok, font=fnt, fill=hex_to_rgba_tuple(word_hex, alpha))

                w_mask = Image.new("L", (tw_i, H), 0)
                md = ImageDraw.Draw(w_mask)
                feather = 9.0
                front = (ww + feather) * k_in
                for px in range(tw_i):
                    if px <= front - feather:
                        ma = 255
                    elif px >= front:
                        ma = 0
                    else:
                        ma = int(255 * ((front - px) / feather))
                    if ma > 0:
                        md.line((px, 0, px, H), fill=ma)
                wr, wg, wb, wa = w_im.split()
                w_im = Image.merge("RGBA", (wr, wg, wb, ImageChops.multiply(wa, w_mask)))
                im.alpha_composite(w_im, (max(0, ix), 0) if ix >= 0 else (0, 0), (0 if ix >= 0 else -ix, 0))

        if cam_x > 1.0 or (total_w - cam_x) > W:
            mask = self._lyric_mask_lr if cam_x > 1.0 else self._lyric_mask_r
            r, g, b, a = im.split()
            im = Image.merge("RGBA", (r, g, b, ImageChops.multiply(a, mask)))

        self._put_canvas_pil_img("lyric_cur", self.id_lyric_img, im)
        self._set_karaoke_layer_visible(True)

    def _tick_karaoke_60fps(self):
        now = time.perf_counter()
        dt = min(0.12, max(0.001, now - self._lyric_last_ts))
        self._lyric_last_ts = now
        eco = self._eco_on()

        can_karaoke = bool(
            self.shown
            and self.canvas
            and not self._toast_active
            and not self._prog_hover
            and not self._scrubbing
            and self.cfg.get("show_lyrics", True)
            and self._cur_lyrics
            and self.last_track
        )
        if can_karaoke:
            t_pos = self._synced_lyric_pos_sec()
            ent = lookup_active_lyric_entry(self._cur_lyrics, t_pos)
            if ent is not None:
                self._last_lyric_shown = "__karaoke__"
                # В паузе или если строка уже целиком раскрыта — не гоняем GPU впустую
                k_sig = (
                    ent["start"],
                    round(t_pos, 2) if self.playing else -1.0,
                    round(self._beat_pulse, 2) if (self.playing and not eco) else 0.0,
                    eco,
                    self._artist_max_px,
                    self._fg_color,
                )
                if k_sig != self._lyric_last_key:
                    self._lyric_last_key = k_sig
                    self._render_karaoke_frame(ent, t_pos, dt)
                elif not self._karaoke_visible:
                    self._set_karaoke_layer_visible(True)
                delay = 65 if (eco or not self.playing) else 33
                self.root.after(delay, self._tick_karaoke_60fps)
                return
            elif self._karaoke_visible:
                self._lyric_last_key = None
                self._last_lyric_shown = None
                self._refresh_subtitle_line()

        self.root.after(140 if (self.shown and self._cur_lyrics) else (280 if eco else 220), self._tick_karaoke_60fps)

    def _start_lyrics_fetch(self, t, force_dur=None):
        if not t:
            self._cur_lyrics = []
            self._lyrics_track_key = None
            self._lyrics_fetched_dur = 0.0
            return
        title = (t.get("title") or "").strip()
        artist = (t.get("artist") or "").strip()
        if not title or is_placeholder_media_title(title, artist):
            self._cur_lyrics = []
            self._lyrics_track_key = None
            self._lyrics_fetched_dur = 0.0
            return
        tkey = (title.lower(), artist.lower())
        dur = float(force_dur if force_dur is not None else (t.get("duration") or self.duration or 0.0))
        same_key = (tkey == self._lyrics_track_key)
        if same_key and self._cur_lyrics:
            # Перезапрашиваем только если раньше длительность была неизвестна (<=15с), а теперь пришла реальная!
            if dur <= 15.0 or (self._lyrics_fetched_dur > 15.0 and abs(dur - self._lyrics_fetched_dur) <= 5.0):
                return
        if not same_key:
            self._cur_lyrics = []
            self._lyric_line_id = None
            self._lyric_layout_cache = None
            self._last_lyric_shown = None
        self._lyrics_track_key = tkey
        self._lyrics_fetched_dur = dur
        if not self.cfg.get("show_lyrics", True):
            return

        def worker():
            lines = fetch_synced_lyrics(title, artist, dur)
            self.q.put(("lyrics_loaded", (tkey, dur, lines)))

        threading.Thread(target=worker, daemon=True).start()

    def _refresh_subtitle_line(self):
        if not self.canvas or self._toast_active or self._prog_hover or self._scrubbing:
            return
        if self.cfg.get("show_lyrics", True) and self._cur_lyrics and self.last_track:
            t_pos = self._synced_lyric_pos_sec()
            ent = lookup_active_lyric_entry(self._cur_lyrics, t_pos)
            if ent is not None:
                self._last_lyric_shown = "__karaoke__"
                self._render_karaoke_frame(ent, t_pos, 0.016)
                return
        self._set_karaoke_layer_visible(False)
        artist = self._default_artist_fallback(self.last_track)
        if artist != self._last_lyric_shown:
            self._last_lyric_shown = artist
            self._set_canvas_text(
                self.id_artist, self.id_artist_sh,
                self._fit_text(artist, self._artist_font, self._artist_max_px),
                self._dim_color,
            )

    def _record_track_history(self, t):
        if not t:
            return
        title = (t.get("title") or "").strip()
        artist = (t.get("artist") or "").strip()
        if not title or is_placeholder_media_title(title, artist) or is_voice_message_metadata(title, artist):
            return
        if self.track_history:
            top = self.track_history[0]
            if top.get("title") == title and top.get("artist") == artist:
                return
        entry = {
            "time": time.strftime("%H:%M"),
            "title": title,
            "artist": artist,
            "source": SOURCE_SHORT_NAMES.get(t.get("source", "web"), "Плеер"),
        }
        self.track_history.insert(0, entry)
        self.track_history = self.track_history[:15]
        self.cfg["recent_tracks"] = self.track_history
        save_config(self.cfg)
        if self.history_win and self.history_win.winfo_exists():
            self._rebuild_history_rows()

    def _close_history_popup(self):
        if self.history_win and self.history_win.winfo_exists():
            try:
                self.history_win.destroy()
            except Exception:
                pass
        self.history_win = None

    def _reposition_history_popup(self):
        if not (self.history_win and self.history_win.winfo_exists()):
            return
        W = max(258, self.card_w)
        rows = max(1, min(8, len(self.track_history)))
        H = 32 + rows * 23
        sh = max(480, self.root.winfo_screenheight())
        px = self.base_x
        py = self.base_y + self.card_h + 6
        if py + H > sh - 16:
            py = max(8, self.base_y - H - 6)
        self.history_win.geometry(f"{W}x{H}+{px}+{py}")

    def _rebuild_history_rows(self):
        if not (self.history_win and self.history_win.winfo_exists() and hasattr(self, "_hist_body")):
            return
        for ch in self._hist_body.winfo_children():
            ch.destroy()
        bg, bg2 = get_theme_colors(self.cfg)
        fg = "#f2f3f7"
        dim = "#9497ab"
        acc = self.current_accent()

        if not self.track_history:
            tk.Label(
                self._hist_body, text="Пока нет сыгранных треков за сессию",
                bg=bg, fg=dim, font=("Segoe UI", 8), pady=5,
            ).pack(fill="x", padx=8)
            self._reposition_history_popup()
            return

        for it in self.track_history[:8]:
            row = tk.Frame(self._hist_body, bg=bg, padx=8, pady=2, cursor="hand2")
            row.pack(fill="x")
            tm_lbl = tk.Label(row, text=it.get("time", ""), bg=bg, fg=dim, font=("Segoe UI", 7), width=5, anchor="w")
            tm_lbl.pack(side="left")
            full = f"{it['artist']} — {it['title']}" if it.get("artist") else it["title"]
            short = full if len(full) <= 34 else (full[:33].rstrip() + "…")
            tx_lbl = tk.Label(row, text=short, bg=bg, fg=fg, font=("Segoe UI", 8), anchor="w")
            tx_lbl.pack(side="left", fill="x", expand=True)

            def copy_it(e=None, text=full):
                try:
                    self.root.clipboard_clear()
                    self.root.clipboard_append(text)
                    self.root.update_idletasks()
                    self._show_toast("✓ Из истории скопировано!")
                except Exception:
                    pass
                self._close_history_popup()

            for wg in (row, tm_lbl, tx_lbl):
                wg.bind("<Button-1>", copy_it)
                wg.bind("<Enter>", lambda e, r=row, a=tm_lbl, b=tx_lbl: (
                    r.configure(bg=bg2), a.configure(bg=bg2), b.configure(bg=bg2, fg=acc)
                ))
                wg.bind("<Leave>", lambda e, r=row, a=tm_lbl, b=tx_lbl: (
                    r.configure(bg=bg), a.configure(bg=bg), b.configure(bg=bg, fg=fg)
                ))
        self._reposition_history_popup()

    def toggle_history_popup(self):
        if self.history_win and self.history_win.winfo_exists():
            self._close_history_popup()
            return
        bg, bg2 = get_theme_colors(self.cfg)
        fg = "#f2f3f7"
        dim = "#9497ab"
        acc = self.current_accent()

        hw = tk.Toplevel(self.root)
        self.history_win = hw
        hw.overrideredirect(True)
        hw.attributes("-topmost", True)
        hw.attributes("-alpha", min(0.97, max(0.85, self.alpha)))
        hw.configure(bg=bg, highlightthickness=1, highlightbackground=bg2)

        hdr = tk.Frame(hw, bg=bg2, padx=8, pady=4)
        hdr.pack(fill="x")
        tk.Label(hdr, text="🕘 История треков (клик = копировать)", bg=bg2, fg=acc,
                 font=("Segoe UI Semibold", 8)).pack(side="left")
        cls_btn = tk.Label(hdr, text="✕", bg=bg2, fg=dim, font=("Segoe UI", 8), padx=4, cursor="hand2")
        cls_btn.pack(side="right")
        cls_btn.bind("<Button-1>", lambda e: self._close_history_popup())

        if self.track_history:
            clr_btn = tk.Label(hdr, text="Очистить", bg=bg2, fg=dim, font=("Segoe UI", 7), padx=5, cursor="hand2")
            clr_btn.pack(side="right")
            clr_btn.bind("<Button-1>", lambda e: (
                self.track_history.clear(),
                self.cfg.__setitem__("recent_tracks", []),
                save_config(self.cfg),
                self._rebuild_history_rows(),
            ))

        self._hist_body = tk.Frame(hw, bg=bg, pady=2)
        self._hist_body.pack(fill="both", expand=True)
        self._rebuild_history_rows()
        hw.update_idletasks()
        hwnd = user32.GetParent(hw.winfo_id()) or hw.winfo_id()
        st = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, st | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_TOPMOST)
        apply_win11_corners(hwnd, bg2, small=True)

    # ---- Действия
    def _action(self, name):
        if name == "toggle":
            self._toggle()
        elif name == "settings":
            self.settings_dlg.open()
        elif name == "ghost":
            self.set_click_through(not self.cfg.get("click_through", False))
            self._flash()
        elif name == "lyrics":
            self.set_show_lyrics(not self.cfg.get("show_lyrics", True))
            self._flash()
        elif name == "history":
            if not self.shown:
                self._show()
            self.toggle_history_popup()
        elif name == "copy_track":
            self._copy_current_track()
            self._flash()
        elif name == "like":
            self._like_current_track()
            self._flash()
        elif name in ("seek_back", "seek_fwd"):
            if self.duration > 0:
                delta = -5.0 if name == "seek_back" else 5.0
                self.pos_sec = min(self.duration, max(0.0, self.pos_sec + delta))
                self._sync_pos_anchor(self.pos_sec, snap=True)
                self.progress = self.pos_sec / self.duration
                self._seek_lock_until = time.monotonic() + 0.9
                self._draw_progress_bar()
                self.media.command("seek", self.pos_sec)
                self._show_toast(f"⏱ {fmt_mmss(self.pos_sec)} / {fmt_mmss(self.duration)}")
                self._flash()
        elif name in ("next", "prev", "play"):
            self.media.command(name)
            self._flash()
        elif name == "mute":
            v, m = self.volume.toggle_mute()
            self._vol_active_until = time.perf_counter() + 0.9
            self._set_vol_target(v, m)
        elif name in ("vol_up", "vol_down"):
            step = max(1, int(self.cfg.get("volume_step", 5))) / 100.0
            v, m = self.volume.change(step if name == "vol_up" else -step, speed=16.5)
            self._vol_active_until = time.perf_counter() + 0.9
            if v is not None:
                self.base_user_vol = v
                if self.cfg.get("gsi_enabled") and self.gsi_state in ("chill", "combat") and not self.ptt_ducking:
                    key = "gsi_combat_vol" if self.gsi_state == "combat" else "gsi_chill_vol"
                    self.cfg[key] = int(round(v * 100))
                    save_config(self.cfg)
            self._set_vol_target(v, m)
            if self.cfg.get("style") == "mini" and v is not None:
                tag = SOURCE_SHORT_NAMES.get(self.active_source_kind, "Звук")
                self._show_toast(f"{tag}: {int(round(v * 100))}%")
            self._flash()

    def _copy_current_track(self):
        if not self.last_track or not (self.last_track.get("title") or self.last_track.get("artist")):
            self._show_toast("Нет активного трека")
            return
        t = (self.last_track.get("title") or "").strip()
        a = (self.last_track.get("artist") or "").strip()
        full = f"{a} — {t}" if (a and t) else (t or a)
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(full)
            self.root.update_idletasks()
            self._show_toast("✓ Скопировано!")
        except Exception:
            pass

    def _like_current_track(self):
        if not self.last_track:
            self._show_toast("Нет активного трека")
            return
        k = (self.last_track.get("title") or "", self.last_track.get("artist") or "")
        if k in self.liked_keys:
            self.liked_keys.discard(k)
            self._show_toast("♡ Лайк снят", "#e0e4f2")
        else:
            self.liked_keys.add(k)
            self._show_toast("♥ В любимых!", "#ff4769")
        self._update_heart_icon()
        src = self.active_source_kind
        targets = self.volume.current_targets()
        threading.Thread(target=trigger_background_like, args=(src, targets), daemon=True).start()

    def _set_vol_target(self, v, muted=False):
        prev_muted = self.muted
        prev_bucket = int(self.vol_target * 2)
        self.muted = muted
        if v is None:
            self.vol_known = False
            self.vol_target = 0.0
            self.vol_shown = 0.0
        else:
            v_clamped = min(1.0, max(0.0, float(v)))
            if not self.vol_known:
                self.vol_shown = v_clamped
            self.vol_known = True
            self.vol_target = v_clamped
        if prev_muted != self.muted or prev_bucket != int(self.vol_target * 2):
            self._update_vol_icon()

    def _render_vol_slider(self):
        if not self.canvas:
            return
        acc = self.current_accent()
        shown = min(1.0, max(0.0, self.vol_shown))
        fk = min(1.0, max(0.0, self._vol_focus_k))

        if self.id_vol_img and self.vol_w > 0:
            fill_hex = "#6d7085" if self.muted else ("#22d3ee" if self.ptt_ducking else acc)
            wp = is_wallpaper_mode(self.cfg)
            sig = (round(shown, 4), round(fk, 3), fill_hex, self.vol_known, self.muted, wp, self._track_bg)
            if sig != self._last_vol_sig:
                self._last_vol_sig = sig
                S = 4  # 4x supersampling для идеально плавного субпиксельного скольжения ползунка
                pad = 5
                W, H = self.vol_w + pad * 2, 14
                im = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
                d = ImageDraw.Draw(im)

                cy = (H * S) / 2.0
                bar_h = (3.8 + 1.6 * fk) * S
                rad = bar_h / 2.0
                x0 = pad * S
                x1 = (pad + self.vol_w) * S

                if wp:
                    d.rounded_rectangle(
                        (x0 - 2, cy - rad - 2, x1 + 2, cy + rad + 2),
                        rad + 2,
                        fill=(10, 12, 18, 175),
                    )
                t_rgba = hex_to_rgba_tuple(self._track_bg, 235 if wp else 255)
                d.rounded_rectangle((x0, cy - rad, x1, cy + rad), rad, fill=t_rgba)

                if self.vol_known and shown > 0.002:
                    fx = x0 + (x1 - x0) * shown
                    fx_draw = max(x0 + bar_h * 0.65, fx)
                    f_rgba = hex_to_rgba_tuple(fill_hex, 255)
                    d.rounded_rectangle((x0, cy - rad, fx_draw, cy + rad), rad, fill=f_rgba)

                if self.vol_known and fk > 0.02:
                    kx = x0 + (x1 - x0) * shown
                    kr = (2.2 + 1.8 * fk) * S
                    ka = int(255 * fk)
                    # Мягкая тень и аккуратный белый кружок с цветной обводкой
                    d.ellipse(
                        (kx - kr - 2, cy - kr, kx + kr + 2, cy + kr + 4),
                        fill=(7, 8, 13, int(130 * fk)),
                    )
                    ring_rgba = hex_to_rgba_tuple(fill_hex, ka)
                    d.ellipse((kx - kr, cy - kr, kx + kr, cy + kr), fill=(255, 255, 255, ka), outline=ring_rgba, width=3)

                out = im.resize((W, H), Image.BILINEAR)
                self._put_canvas_pil_img("vol_pill", self.id_vol_img, out)

        if self.id_vol_txt:
            if not self.vol_known:
                txt = "--%"
            elif self.muted:
                txt = "MUTE"
            else:
                pct = f"{int(round(shown * 100))}%"
                txt = f"🎙{pct}" if self.ptt_ducking else pct
            self._set_canvas_text(self.id_vol_txt, self.id_vol_sh, txt)

    def _vol_anim(self):
        now = time.perf_counter()
        dt = min(0.06, max(0.001, now - self._vol_last_ts))
        self._vol_last_ts = now

        if self._vol_dragging:
            self.vol_shown = self.vol_target
        else:
            diff = self.vol_target - self.vol_shown
            if abs(diff) > 0.0004:
                self.vol_shown += diff * (1.0 - math.exp(-dt * 12.5))
            else:
                self.vol_shown = self.vol_target

        want_fk = 1.0 if ((self._vol_hover or self._vol_dragging or now < self._vol_active_until) and self.vol_known) else 0.0
        fdiff = want_fk - self._vol_focus_k
        if abs(fdiff) > 0.004:
            self._vol_focus_k += fdiff * (1.0 - math.exp(-dt * 14.0))
        else:
            self._vol_focus_k = want_fk

        self._render_vol_slider()
        eq_busy = self._step_eq_bars(now, dt)
        eco = self._eco_on()
        vol_busy = (
            abs(self.vol_target - self.vol_shown) > 0.0004
            or abs(want_fk - self._vol_focus_k) > 0.004
            or now < self._vol_active_until
        )
        if vol_busy:
            delay = 24 if eco else 16
        elif eq_busy:
            delay = 66 if eco else 33
        else:
            delay = 250 if eco else 180
        self.root.after(delay, self._vol_anim)

    def _refresh_volume_now(self):
        if self._vol_dragging:
            return
        v, m = self.volume.get()
        if v is not None and not self.ptt_ducking:
            self.base_user_vol = v
        self._set_vol_target(v, m)

    def _refresh_volume(self):
        if not self.ptt_ducking and not self._vol_dragging:
            self._refresh_volume_now()
        self.root.after(1200, self._refresh_volume)

    def set_alpha(self, a):
        self.alpha = max(0.35, min(1.0, float(a)))
        self._shown_alpha = self.alpha
        if self.shown and not self._dodge_active:
            self.root.attributes("-alpha", self.alpha)
        self.cfg["alpha"] = self.alpha
        save_config(self.cfg)

    def _snap_coords(self, x, y):
        if not self.cfg.get("snap_edges", True) or (user32.GetAsyncKeyState(0x12) & 0x8000):
            return x, y
        try:
            vx = user32.GetSystemMetrics(76)
            vy = user32.GetSystemMetrics(77)
            vw = max(320, user32.GetSystemMetrics(78) or self.root.winfo_screenwidth())
            vh = max(240, user32.GetSystemMetrics(79) or self.root.winfo_screenheight())
            thr = 13
            for tx in (vx, vx + 8, vx + vw - self.card_w - 8, vx + vw - self.card_w):
                if abs(x - tx) <= thr:
                    x = tx
                    break
            for ty in (vy, vy + 8, vy + vh - self.card_h - 8, vy + vh - self.card_h):
                if abs(y - ty) <= thr:
                    y = ty
                    break
        except Exception:
            pass
        return x, y

    # ---- Перетаскивание окна (игнорирует нижнюю зону перемотки и ползунок громкости!)
    def _drag_start(self, e):
        self._press_xr = e.x_root
        self._press_yr = e.y_root
        cur_items = self.canvas.find_withtag("current") if self.canvas else ()
        self._pressed_cover = bool(getattr(self, "id_cover", None) in cur_items)
        if self.cfg.get("locked") or self._in_seek_zone(e.y) or self._in_vol_zone(e.x, e.y):
            self._dragging_win = False
            return
        self._dragging_win = True
        self._dx = e.x_root - self.root.winfo_x()
        self._dy = e.y_root - self.root.winfo_y()

    def _drag_move(self, e):
        if self.cfg.get("locked") or not getattr(self, "_dragging_win", False):
            return
        nx, ny = self._snap_coords(e.x_root - self._dx, e.y_root - self._dy)
        self.base_x, self.base_y = nx, ny
        self.root.geometry(f"{self.card_w}x{self.card_h}+{self.base_x}+{self.base_y}")
        if self.history_win and self.history_win.winfo_exists():
            self._reposition_history_popup()

    def _drag_end(self, e):
        moved = abs(e.x_root - getattr(self, "_press_xr", e.x_root)) + abs(
            e.y_root - getattr(self, "_press_yr", e.y_root)
        )
        was_cover = getattr(self, "_pressed_cover", False)
        self._pressed_cover = False
        if getattr(self, "_dragging_win", False):
            self._dragging_win = False
            self.cfg["x"], self.cfg["y"] = self.base_x, self.base_y
            save_config(self.cfg)
        if was_cover and moved <= 5 and self.cfg.get("history_enabled", True):
            self.toggle_history_popup()

    def _open_context_menu(self, e):
        ctrl_held = bool(user32.GetAsyncKeyState(0x11) & 0x8000)
        if not ctrl_held and self._is_dodge_context(False):
            self._sync_ghost_style(force=True)
            return
        bg, bg2 = get_theme_colors(self.cfg)
        self._build_context_menu(bg, bg2, "#f2f3f7", self.current_accent())
        self.menu.tk_popup(e.x_root, e.y_root)

    # ---- Системный трей
    def _start_tray(self):
        try:
            import pystray
        except Exception:
            self.tray = None
            return
        post = lambda name: (lambda icon, item: self.q.put(("tray", name)))

        def toggle_auto(icon, item):
            set_autostart(not autostart_enabled())

        menu = pystray.Menu(
            pystray.MenuItem("Показать / скрыть плеер", post("toggle"), default=True),
            pystray.MenuItem("Настройки…", post("settings")),
            pystray.MenuItem("Призрачный режим (клики сквозь)", post("ghost"),
                             checked=lambda item: bool(self.cfg.get("click_through", False))),
            pystray.MenuItem("Уворот от курсора (в Доте)", post("dodge"),
                             checked=lambda item: bool(self.cfg.get("dodge_enabled", True))),
            pystray.MenuItem("Показывать реальное время", post("clock"),
                             checked=lambda item: bool(self.cfg.get("show_clock", True))),
            pystray.MenuItem("Живой эквалайзер", post("eq"),
                             checked=lambda item: bool(self.cfg.get("show_eq", True))),
            pystray.MenuItem("Караоке-текст песни", post("lyrics"),
                             checked=lambda item: bool(self.cfg.get("show_lyrics", True))),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Источник: Авто (все сервисы)", post("src_auto"),
                             checked=lambda item: self.cfg.get("music_source", "auto") == "auto"),
            pystray.MenuItem("Источник: Яндекс Музыка", post("src_yandex"),
                             checked=lambda item: self.cfg.get("music_source") == "yandex"),
            pystray.MenuItem("Источник: Spotify", post("src_spotify"),
                             checked=lambda item: self.cfg.get("music_source") == "spotify"),
            pystray.MenuItem("Источник: ВК / YT Music / SC", post("src_web"),
                             checked=lambda item: self.cfg.get("music_source") == "web"),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Компактный режим", post("style_compact"),
                             checked=lambda item: self.cfg.get("style") == "compact"),
            pystray.MenuItem("Мини-пилюля", post("style_mini"),
                             checked=lambda item: self.cfg.get("style") == "mini"),
            pystray.MenuItem("HUD-плашка", post("style_hud"),
                             checked=lambda item: self.cfg.get("style") == "hud"),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Запуск вместе с Windows", toggle_auto,
                             checked=lambda item: autostart_enabled()),
            pystray.MenuItem("Проверить обновления (GitHub)…", post("check_upd")),
            pystray.MenuItem("Открыть папку настроек", post("open_cfg")),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Выход", post("quit")),
        )
        icon_img = make_app_icon(64, self.current_accent())
        self.tray = pystray.Icon(APP_NAME, icon_img, APP_TITLE, menu)
        threading.Thread(target=self.tray.run, daemon=True).start()

    def check_updates_async(self, manual=False):
        if self._checking_update or self._updating_now:
            return
        self._checking_update = True
        if manual:
            self._show_toast("⏳ Проверяю GitHub…", "#38bdf8")

        def worker():
            res = check_app_update(APP_VERSION)
            self.q.put(("update_check", (manual, res)))

        threading.Thread(target=worker, daemon=True).start()

    def start_one_click_update(self, upd_info=None):
        upd = upd_info or self.pending_update
        if not upd or self._updating_now:
            return
        dl_url = upd.get("download_url")
        tag = upd.get("tag", "новая версия")
        if not dl_url:
            webbrowser.open(upd.get("html_url") or APP_GITHUB_RELEASES_URL)
            return

        parent = self.settings_dlg.win if (self.settings_dlg.win and self.settings_dlg.win.winfo_exists()) else self.root
        notes = (upd.get("notes") or "").strip()
        extra = f"\n\nЧто нового:\n{notes[:260]}" if notes else ""
        if not messagebox.askyesno(
            f"{APP_TITLE} — Обновление {tag}",
            f"Доступна новая версия {APP_TITLE} {tag} (сейчас v{APP_VERSION}).{extra}\n\n"
            "Скачать с GitHub и перезапустить плеер автоматически?",
            parent=parent,
        ):
            return

        self._updating_now = True
        self.settings_dlg.refresh_update_badge("⏳ Скачивание… 0%", "#222433", "#38bdf8")
        self._show_toast(f"⬇ Скачиваю {tag}…", "#38bdf8")

        def prog(txt):
            self.q.put(("update_progress", txt))

        def worker():
            ok, payload = download_and_stage_app_update(dl_url, progress_cb=prog)
            self.q.put(("update_ready", (ok, payload, upd)))

        threading.Thread(target=worker, daemon=True).start()

    def _quit(self):
        if self.ptt_ducking and self.base_user_vol is not None:
            try:
                self.volume.set(self.base_user_vol, unmute=False)
            except Exception:
                pass
        save_config(self.cfg)
        try:
            if getattr(self, "vol_hook", None) is not None:
                self.vol_hook.stop()
        except Exception:
            pass
        try:
            if self.tray:
                self.tray.stop()
        except Exception:
            pass
        self.root.destroy()
        os._exit(0)

    # ---- Очередь событий
    def _poll(self):
        try:
            while True:
                kind, data = self.q.get_nowait()
                if kind == "wake":
                    if self.flash_job:
                        self.root.after_cancel(self.flash_job)
                        self.flash_job = None
                    self.base_x, self.base_y = self._clamp_to_screen(self.base_x, self.base_y)
                    self.visible = True
                    self.cfg["visible"] = True
                    save_config(self.cfg)
                    if not self.shown:
                        self._show()
                    else:
                        self.root.geometry(f"{self.card_w}x{self.card_h}+{self.base_x}+{self.base_y}")
                        self._raise_top()
                elif kind == "hotkey":
                    self._action(data)
                elif kind == "gsi":
                    self.gsi_state = data
                    self.apply_gsi_now()
                elif kind == "gsi_timer":
                    tm_kind, tm_msg = data
                    if self.cfg.get("gsi_timers", True):
                        key_map = {
                            "lotus": "gsi_timer_lotus",
                            "wisdom": "gsi_timer_wisdom",
                            "tormentor": "gsi_timer_tormentor",
                            "power": "gsi_timer_power",
                        }
                        cfg_k = key_map.get(tm_kind)
                        if not cfg_k or self.cfg.get(cfg_k, False):
                            self._show_toast(tm_msg, "#22d3ee")
                            if self.toast_job:
                                self.root.after_cancel(self.toast_job)
                            self.toast_job = self.root.after(3200, self._restore_artist_after_toast)
                            self._flash()
                elif kind == "lyrics_loaded":
                    tkey, loaded_dur, lines = data
                    if tkey == self._lyrics_track_key:
                        # Не даём старому запросу с dur=0 перезаписать уже найденный точный ответ с dur>15!
                        if not (loaded_dur <= 15.0 and self._lyrics_fetched_dur > 15.0 and self._cur_lyrics):
                            if lines or not self._cur_lyrics:
                                self._cur_lyrics = lines or []
                                self._lyric_line_id = None
                                self._lyric_layout_cache = None
                                self._last_lyric_shown = None
                                self._refresh_subtitle_line()
                elif kind == "source":
                    appid, mode = data
                    self.active_source_kind = classify_appid(appid) if appid else mode
                    self.volume.set_target(appid, mode)
                    self._refresh_volume_now()
                elif kind == "track":
                    prev_t = self.last_track
                    same_song = bool(
                        prev_t and data
                        and prev_t.get("title") == data.get("title")
                        and prev_t.get("artist") == data.get("artist")
                    )
                    self.last_track = data
                    if data:
                        self.active_source_kind = data.get("source", "yandex")
                        write_log(f"[{self.active_source_kind}] {data['title']} - {data['artist']} (cover: {bool(data.get('thumb'))})")
                    self._on_track(data, cover_only=same_song)
                elif kind == "playing":
                    if bool(data) != self.playing:
                        self.playing = bool(data)
                        self._sync_pos_anchor(self.pos_sec, snap=True)
                        self._update_play_icon()
                elif kind == "progress":
                    ratio, pos_s, dur = data
                    self.duration = dur
                    if (
                        dur > 15.0
                        and self.last_track
                        and self.cfg.get("show_lyrics", True)
                        and self._lyrics_track_key
                        and (self._lyrics_fetched_dur <= 15.0 or abs(dur - self._lyrics_fetched_dur) > 6.0)
                    ):
                        self._start_lyrics_fetch(self.last_track, force_dur=dur)
                    if not self._scrubbing and time.monotonic() >= self._seek_lock_until:
                        self.progress = ratio
                        self.pos_sec = pos_s
                        self._sync_pos_anchor(pos_s, snap=False)
                        self._draw_progress_bar()
                        if not self._karaoke_visible:
                            self._refresh_subtitle_line()
                elif kind == "tray":
                    if data == "toggle":
                        self._toggle()
                    elif data == "settings":
                        self.settings_dlg.open()
                    elif data == "ghost":
                        self.set_click_through(not self.cfg.get("click_through", False))
                    elif data == "dodge":
                        self._toggle_dodge_quick()
                    elif data == "clock":
                        self.set_show_clock(not self.cfg.get("show_clock", True))
                    elif data == "eq":
                        self.set_show_eq(not self.cfg.get("show_eq", True))
                    elif data == "lyrics":
                        self.set_show_lyrics(not self.cfg.get("show_lyrics", True))
                    elif data.startswith("style_"):
                        self._set_style(data.split("_", 1)[1])
                    elif data.startswith("src_"):
                        self.set_music_source(data.split("_", 1)[1])
                    elif data == "check_upd":
                        if self.pending_update and self.pending_update.get("has_update"):
                            self.start_one_click_update(self.pending_update)
                        else:
                            self.check_updates_async(manual=True)
                    elif data == "open_cfg":
                        save_config(self.cfg)
                        os.startfile(APPDATA_DIR)
                    elif data == "quit":
                        self._quit()
                elif kind == "update_check":
                    manual, res = data
                    self._checking_update = False
                    if res.get("ok") and res.get("has_update"):
                        self.pending_update = res
                        self.settings_dlg.refresh_update_badge()
                        self._show_toast(f"⬆ Доступна {res['tag']} (в ⚙)", "#10b981")
                        self._flash()
                        if manual:
                            self.start_one_click_update(res)
                    elif manual:
                        if res.get("ok"):
                            self.settings_dlg.refresh_update_badge(
                                f"✓ Актуально (v{APP_VERSION})", "#222433", "#10b981"
                            )
                            self._show_toast(f"✓ Актуально (v{APP_VERSION})", "#10b981")
                        else:
                            self.settings_dlg.refresh_update_badge(
                                "⚠ GitHub недоступен", "#222433", "#ff5252"
                            )
                            self._show_toast("Ошибка проверки GitHub", "#ff5252")
                elif kind == "update_progress":
                    self.settings_dlg.refresh_update_badge(f"⏳ {data}", "#222433", "#38bdf8")
                elif kind == "update_ready":
                    ok, payload, upd = data
                    self._updating_now = False
                    if ok:
                        primary_exe, staging_exe, extra_exe = payload
                        self.settings_dlg.refresh_update_badge("✓ Перезапуск…", "#10b981", "#0b0c10")
                        self._show_toast("✓ Обновлено! Перезапуск…", "#10b981")
                        write_log(f"Applying GitHub update {upd.get('tag')} -> {primary_exe}")
                        spawn_self_replace_and_restart(primary_exe, staging_exe, extra_exe)
                        self.root.after(200, self._quit)
                    else:
                        self.settings_dlg.refresh_update_badge("⚠ Ошибка загрузки", "#222433", "#ff5252")
                        write_log(f"Update failed: {payload}")
                        parent = (
                            self.settings_dlg.win
                            if (self.settings_dlg.win and self.settings_dlg.win.winfo_exists())
                            else self.root
                        )
                        messagebox.showwarning(
                            f"{APP_TITLE} — Ошибка автообновления",
                            f"Не удалось скачать обновление автоматически:\n{payload}\n\n"
                            "Открываю страницу релиза на GitHub в браузере.",
                            parent=parent,
                        )
                        webbrowser.open(upd.get("html_url") or APP_GITHUB_RELEASES_URL)
                elif kind == "hk_warn":
                    write_log("Не удалось занять клавиши: " + ", ".join(data))
        except queue.Empty:
            pass
        self.root.after(50, self._poll)

    def _apply_track_instant(self, t):
        acc = self.current_accent()
        _, _, cov = self._card_dims()
        if t is None:
            self._set_raw_title("Плеер готов")
            idle_a = self._fit_text(self._default_artist_fallback(None), self._artist_font, self._artist_max_px)
            self._set_canvas_text(self.id_artist, self.id_artist_sh, idle_a)
            pil = self._placeholder_pil(cov, acc)
        else:
            raw_img = None
            pil = None
            if t.get("thumb"):
                try:
                    raw_img = Image.open(io.BytesIO(t["thumb"]))
                    pil = self._rounded(raw_img)
                except Exception:
                    pass
            if self.cfg.get("chameleon", True) and raw_img is not None:
                self._dynamic_accent = extract_cover_accent(raw_img, self.cfg.get("accent", "#ffcc00"))
                self._refresh_accent_visuals()
            self._set_raw_title(t["title"] or "Без названия")
            self._last_lyric_shown = None
            self._refresh_subtitle_line()
            pil = pil or self._placeholder_pil(cov, self.current_accent())
        self.cover_pil = pil
        self._img_refs["cover"] = ImageTk.PhotoImage(pil)
        self.canvas.itemconfigure(self.id_cover, image=self._img_refs["cover"])
        self._update_heart_icon()

    def _on_track(self, t, cover_only=False):
        _, _, cov = self._card_dims()
        if not cover_only and not self._scrubbing:
            new_dur = float((t or {}).get("duration") or 0.0)
            new_pos = float((t or {}).get("pos") or 0.0)
            self.duration = new_dur
            self.pos_sec = min(new_dur, max(0.0, new_pos)) if new_dur > 0 else 0.0
            self.progress = (self.pos_sec / new_dur) if new_dur > 0 else 0.0
            self._sync_pos_anchor(self.pos_sec, snap=True)
            self._draw_progress_bar()
        if t is None:
            self._cur_lyrics = []
            self._lyrics_track_key = None
            self._lyrics_fetched_dur = 0.0
            self._last_lyric_shown = None
            raw_title = "Плеер готов"
            artist = self._fit_text(self._default_artist_fallback(None), self._artist_font, self._artist_max_px)
            new_pil = self._placeholder_pil(cov, self.current_accent())
        else:
            if not cover_only:
                self._record_track_history(t)
                self._start_lyrics_fetch(t)
            raw_title = t["title"] or "Без названия"
            artist = self._fit_text(self._default_artist_fallback(t), self._artist_font, self._artist_max_px)
            new_pil = None
            raw_img = None
            if t.get("thumb"):
                try:
                    raw_img = Image.open(io.BytesIO(t["thumb"]))
                    new_pil = self._rounded(raw_img)
                except Exception:
                    pass
            if self.cfg.get("chameleon", True):
                if raw_img is not None:
                    self._dynamic_accent = extract_cover_accent(raw_img, self.cfg.get("accent", "#ffcc00"))
                else:
                    self._dynamic_accent = self.cfg.get("accent", "#ffcc00")
                self._refresh_accent_visuals()
            new_pil = new_pil or self._placeholder_pil(cov, self.current_accent())
            if not cover_only:
                self._flash()
        self._update_heart_icon()
        self._animate_track(raw_title, artist, new_pil, cover_only=cover_only)

    def _animate_track(self, raw_title, artist, new_pil, cover_only=False):
        if self.track_job:
            self.root.after_cancel(self.track_job)
            self.track_job = None
        old_pil = self.cover_pil.convert("RGBA")
        new_pil = new_pil.convert("RGBA")
        if old_pil.size != new_pil.size:
            old_pil = old_pil.resize(new_pil.size, Image.LANCZOS)
        t0 = time.perf_counter()
        swapped = [bool(cover_only)]

        def step():
            t = min(1.0, (time.perf_counter() - t0) * 1000 / TRACK_ANIM_MS)
            k = ease_out(t)
            img = Image.blend(old_pil, new_pil, k)
            self._img_refs["cover"] = ImageTk.PhotoImage(img)
            self.canvas.itemconfigure(self.id_cover, image=self._img_refs["cover"])
            if t >= 0.45 and not swapped[0]:
                swapped[0] = True
                self._set_raw_title(raw_title)
                self._last_lyric_shown = None
                if not self._toast_active and not self._prog_hover:
                    self._refresh_subtitle_line()
            if t < 1.0:
                self.track_job = self.root.after(FPS_MS, step)
            else:
                self.track_job = None
                self.cover_pil = new_pil
        step()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    mutex = kernel32.CreateMutexW(None, False, "YaMusicOverlay_single")
    if kernel32.GetLastError() == 183:
        # Уже запущен (например, скрыт в трее) — будим и показываем окно на экране!
        try:
            ev = kernel32.CreateEventW(None, False, False, "Local\\YaMusicOverlay_wake")
            if ev:
                kernel32.SetEvent(ev)
                kernel32.CloseHandle(ev)
        except Exception:
            pass
        raise SystemExit(0)
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    load_bundled_fonts()
    Overlay(autostart="--autostart" in sys.argv).run()
