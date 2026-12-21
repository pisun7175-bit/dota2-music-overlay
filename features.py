# -*- coding: utf-8 -*-
"""
Дополнительные игровые модули для YaMusic Overlay:
1. Адаптивный цвет акцента под обложку трека («Хамелеон»)
2. Официальная интеграция с Dota 2 (Game State Integration: авто-конфиг + HTTP-сервер)
3. Авто-приглушение музыки при удержании кнопки войса (Push-to-Talk, клавиатура + боковые кнопки мыши)
4. Фоновый лайк трека в Яндекс Музыке и ВК без потери фокуса игры
"""
import bisect
import colorsys
import ctypes
import http.server
import json
import os
import re
import ssl
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from ctypes import wintypes
import psutil
from PIL import Image


def _https_ctx():
    """Надёжный SSL-контекст с встроенным бандлом корневых сертификатов certifi."""
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()

APP_GITHUB_REPO = "pisun7175-bit/dota2-music-overlay"
APP_GITHUB_URL = f"https://github.com/{APP_GITHUB_REPO}"
APP_GITHUB_RELEASES_URL = f"https://github.com/{APP_GITHUB_REPO}/releases/latest"
APP_GITHUB_API_LATEST = f"https://api.github.com/repos/{APP_GITHUB_REPO}/releases/latest"

FCKCENSOR_GITHUB_URL = "https://github.com/S4YN3X/F_ckCensor/releases/latest"
FCKCENSOR_API_LATEST = "https://api.github.com/repos/S4YN3X/F_ckCensor/releases/latest"


def open_app_github_page():
    """Открывает репозиторий проекта на GitHub в браузере."""
    webbrowser.open(APP_GITHUB_URL)


def parse_version_tuple(v_str):
    """Преобразует 'v3.3' или '3.3.1' в кортеж чисел (3, 3) для сравнения версий."""
    nums = [int(x) for x in re.findall(r"\d+", str(v_str or ""))]
    while len(nums) > 1 and nums[-1] == 0:
        nums.pop()
    return tuple(nums)


def check_app_update(current_version):
    """Проверяет последний релиз на GitHub (pisun7175-bit/dota2-music-overlay)."""
    try:
        req = urllib.request.Request(
            APP_GITHUB_API_LATEST,
            headers={
                "User-Agent": f"DotaOverlay/{current_version}",
                "Accept": "application/vnd.github+json",
            },
        )
        with urllib.request.urlopen(req, timeout=10, context=_https_ctx()) as resp:
            rel = json.loads(resp.read().decode("utf-8", errors="ignore"))

        tag = (rel.get("tag_name") or "").strip()
        remote_v = parse_version_tuple(tag)
        local_v = parse_version_tuple(current_version)
        has_update = bool(remote_v and local_v and remote_v > local_v)

        dl_url = None
        fallback_url = None
        for asset in rel.get("assets", []):
            nm = (asset.get("name") or "").lower()
            burl = asset.get("browser_download_url")
            if nm.endswith(".exe") and burl:
                if "dota" in nm or "overlay" in nm:
                    dl_url = burl
                    break
                if fallback_url is None:
                    fallback_url = burl
        dl_url = dl_url or fallback_url

        return {
            "ok": True,
            "has_update": has_update,
            "tag": tag or f"v{current_version}",
            "latest_ver": ".".join(map(str, remote_v)) if remote_v else tag,
            "download_url": dl_url,
            "html_url": rel.get("html_url") or APP_GITHUB_RELEASES_URL,
            "notes": (rel.get("body") or "").strip(),
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}


def download_and_stage_app_update(download_url, progress_cb=None):
    """
    Скачивает новый DotaOverlay.exe с GitHub Releases во временный файл рядом с целевым .exe
    и проверяет целостность PE-заголовка ('MZ').
    """
    try:
        installed_exe = os.path.join(
            os.environ.get("LOCALAPPDATA", "."), "Programs", "DotaOverlay", "DotaOverlay.exe"
        )
        if getattr(sys, "frozen", False):
            primary_exe = os.path.abspath(sys.executable)
        else:
            os.makedirs(os.path.dirname(installed_exe), exist_ok=True)
            primary_exe = installed_exe

        os.makedirs(os.path.dirname(primary_exe), exist_ok=True)
        staging_exe = primary_exe + ".new"

        if progress_cb:
            progress_cb("Скачивание… 0%")

        req = urllib.request.Request(
            download_url, headers={"User-Agent": "DotaOverlay-Updater/3.11"}
        )
        with urllib.request.urlopen(req, timeout=90, context=_https_ctx()) as resp:
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            with open(staging_exe, "wb") as f:
                while True:
                    buf = resp.read(65536)
                    if not buf:
                        break
                    f.write(buf)
                    done += len(buf)
                    if progress_cb and total > 0:
                        progress_cb(f"Скачивание… {int(done * 100 / total)}%")

        if not os.path.isfile(staging_exe) or os.path.getsize(staging_exe) < 1_000_000:
            try:
                os.remove(staging_exe)
            except Exception:
                pass
            return False, "Файл обновления слишком мал или не скачался"

        with open(staging_exe, "rb") as f:
            magic = f.read(2)
        if magic != b"MZ":
            try:
                os.remove(staging_exe)
            except Exception:
                pass
            return False, "Скачанный файл не является исполняемым (.exe)"

        extra_exe = ""
        if os.path.isfile(installed_exe) and (
            os.path.normcase(os.path.abspath(installed_exe))
            != os.path.normcase(os.path.abspath(primary_exe))
        ):
            extra_exe = os.path.abspath(installed_exe)

        return True, (primary_exe, staging_exe, extra_exe)
    except Exception as e:
        return False, str(e)


def spawn_self_replace_and_restart(primary_exe, staging_exe, extra_exe=""):
    """
    Запускает скрытый фоновый PowerShell-процесс, который ждёт закрытия текущего
    DotaOverlay.exe, атомарно заменяет его новой версией и сразу перезапускает плеер.
    """
    ps_cmd = (
        "for ($i = 0; $i -lt 50; $i++) { "
        "  Start-Sleep -Milliseconds 300; "
        "  try { "
        "    Move-Item -LiteralPath $env:DOTA_OVL_UPD_STG -Destination $env:DOTA_OVL_UPD_DST -Force -ErrorAction Stop; "
        "    break "
        "  } catch {} "
        "} "
        "if ($env:DOTA_OVL_UPD_EXTRA -and (Test-Path -LiteralPath $env:DOTA_OVL_UPD_EXTRA)) { "
        "  try { Copy-Item -LiteralPath $env:DOTA_OVL_UPD_DST -Destination $env:DOTA_OVL_UPD_EXTRA -Force } catch {} "
        "} "
        "Start-Process -FilePath $env:DOTA_OVL_UPD_DST"
    )
    env = os.environ.copy()
    env["DOTA_OVL_UPD_STG"] = staging_exe
    env["DOTA_OVL_UPD_DST"] = primary_exe
    env["DOTA_OVL_UPD_EXTRA"] = extra_exe or ""
    subprocess.Popen(
        ["powershell.exe", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_cmd],
        env=env,
        creationflags=0x08000000,  # CREATE_NO_WINDOW
        close_fds=True,
    )


def open_fckcensor_download_page():
    """Открывает официальную страницу релиза F_ckCensor на GitHub в браузере."""
    webbrowser.open(FCKCENSOR_GITHUB_URL)


def download_and_install_fckcensor(progress_cb=None):
    """
    Скачивает последний F_ckCensor.exe напрямую с GitHub Releases в
    %LOCALAPPDATA%\\Programs\\F_ckCensor\\F_ckCensor.exe и запускает в трее.
    """
    try:
        if progress_cb:
            progress_cb("Поиск релиза на GitHub…")
        req = urllib.request.Request(
            FCKCENSOR_API_LATEST,
            headers={"User-Agent": "YaMusicOverlay/3.1", "Accept": "application/vnd.github+json"},
        )
        with urllib.request.urlopen(req, timeout=12, context=_https_ctx()) as resp:
            rel = json.loads(resp.read().decode("utf-8", errors="ignore"))

        dl_url = None
        for asset in rel.get("assets", []):
            nm = (asset.get("name") or "").lower()
            if nm.endswith(".exe") and "censor" in nm:
                dl_url = asset.get("browser_download_url")
                break
        if not dl_url:
            return False, "Не найден .exe в последнем релизе — открываю страницу GitHub"

        dst_dir = os.path.join(os.environ.get("LOCALAPPDATA", "."), "Programs", "F_ckCensor")
        os.makedirs(dst_dir, exist_ok=True)
        dst_exe = os.path.join(dst_dir, "F_ckCensor.exe")

        req_dl = urllib.request.Request(dl_url, headers={"User-Agent": "YaMusicOverlay/3.1"})
        with urllib.request.urlopen(req_dl, timeout=60, context=_https_ctx()) as resp:
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            chunks = []
            while True:
                buf = resp.read(65536)
                if not buf:
                    break
                chunks.append(buf)
                done += len(buf)
                if progress_cb and total > 0:
                    progress_cb(f"Скачивание… {int(done * 100 / total)}%")

        with open(dst_exe, "wb") as f:
            for ch in chunks:
                f.write(ch)

        try:
            os.startfile(dst_exe, "open", "--tray")
        except Exception:
            pass
        return True, dst_exe
    except Exception as e:
        return False, str(e)

user32 = ctypes.windll.user32


# ---------------------------------------------------------------- 1. Хамелеон (цвет обложки)
def extract_cover_accent(pil_img, fallback="#ffcc00"):
    """Извлекает сочный читаемый цвет акцента из обложки трека."""
    if pil_img is None:
        return fallback
    try:
        small = pil_img.convert("RGB").resize((24, 24), Image.BILINEAR)
        buckets = {}
        for r, g, b in small.getdata():
            h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
            if v < 0.22 or s < 0.20:
                continue
            hb = int(h * 18) % 18
            weight = s * (0.4 + 0.6 * v)
            cur = buckets.get(hb)
            if cur is None:
                buckets[hb] = [weight, h * weight, s * weight, v * weight]
            else:
                cur[0] += weight
                cur[1] += h * weight
                cur[2] += s * weight
                cur[3] += v * weight

        if not buckets:
            return fallback
        best = max(buckets.values(), key=lambda x: x[0])
        w = best[0]
        h = (best[1] / w) % 1.0
        s = min(0.95, max(0.58, best[2] / w))
        v = min(1.00, max(0.84, best[3] / w))
        rf, gf, bf = colorsys.hsv_to_rgb(h, s, v)
        return f"#{int(rf * 255):02x}{int(gf * 255):02x}{int(bf * 255):02x}"
    except Exception:
        return fallback


# ---------------------------------------------------------------- 2. Dota 2 Game State Integration
GSI_PORT = 43851
GSI_CFG_NAME = "gamestate_integration_yamusic.cfg"
GSI_CFG_CONTENT = f""""YaMusic Overlay Integration"
{{
    "uri"           "http://127.0.0.1:{GSI_PORT}"
    "timeout"       "5.0"
    "buffer"        "0.2"
    "throttle"      "0.5"
    "heartbeat"     "3.0"
    "data"
    {{
        "provider"  "1"
        "map"       "1"
        "player"    "1"
        "hero"      "1"
    }}
}}
"""


def find_dota_cfg_dirs():
    """Автоматически находит папку cfg Dota 2 во всех библиотеках Steam на любом ПК."""
    import winreg
    steam_paths = []
    for root, sub in [
        (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam"),
    ]:
        try:
            with winreg.OpenKey(root, sub) as k:
                val, _ = winreg.QueryValueEx(k, "SteamPath")
                if val and os.path.isdir(val):
                    steam_paths.append(os.path.normpath(val))
        except OSError:
            pass

    for default_p in (r"C:\Program Files (x86)\Steam", r"C:\Program Files\Steam", r"D:\Steam"):
        if os.path.isdir(default_p) and os.path.normpath(default_p) not in steam_paths:
            steam_paths.append(os.path.normpath(default_p))

    lib_roots = list(steam_paths)
    for sp in steam_paths:
        vdf = os.path.join(sp, "steamapps", "libraryfolders.vdf")
        if os.path.isfile(vdf):
            try:
                with open(vdf, encoding="utf-8", errors="ignore") as f:
                    for m in re.findall(r'"path"\s+"([^"]+)"', f.read()):
                        p = os.path.normpath(m.replace("\\\\", "\\"))
                        if os.path.isdir(p) and p not in lib_roots:
                            lib_roots.append(p)
            except Exception:
                pass

    found = []
    seen = set()
    for lib in lib_roots:
        dota_cfg = os.path.join(lib, "steamapps", "common", "dota 2 beta", "game", "dota", "cfg")
        nc = os.path.normcase(os.path.abspath(dota_cfg))
        if os.path.isdir(dota_cfg) and nc not in seen:
            seen.add(nc)
            found.append(dota_cfg)
    return found


def ensure_dota_gsi_installed():
    """Создаёт gamestate_integration_yamusic.cfg в папке Dota 2. Возвращает (успех, путь_или_описание)."""
    dirs = find_dota_cfg_dirs()
    if not dirs:
        return False, "Папка Dota 2 не найдена"
    installed_path = None
    for d in dirs:
        gsi_dir = os.path.join(d, "gamestate_integration")
        try:
            os.makedirs(gsi_dir, exist_ok=True)
            cfg_p = os.path.join(gsi_dir, GSI_CFG_NAME)
            if not os.path.isfile(cfg_p):
                with open(cfg_p, "w", encoding="utf-8") as f:
                    f.write(GSI_CFG_CONTENT)
            installed_path = cfg_p
        except Exception as e:
            return False, str(e)
    return True, installed_path


class DotaGSIServer:
    """
    Локальный приёмник состояния Dota 2 (127.0.0.1:43851).
    Определяет состояние игрока ('inactive' | 'chill' | 'combat')
    и отслеживает игровые часы матча (clock_time) для напоминаний о лотосах, рунах мудрости и торменторе.
    """
    def __init__(self, on_state_change, on_clock_event=None):
        self.on_state_change = on_state_change
        self.on_clock_event = on_clock_event
        self.last_packet_ts = 0.0
        self.state = "inactive"
        self.clock_time = None
        self._fired_events = set()
        self._server = None
        threading.Thread(target=self._serve, daemon=True).start()
        threading.Thread(target=self._watchdog, daemon=True).start()

    def _set_state(self, new_state):
        if new_state != self.state:
            self.state = new_state
            self.on_state_change(new_state)

    def _check_match_timers(self, sec):
        if not self.on_clock_event or sec < 60:
            return
        if sec < 90 and len(self._fired_events) > 3:
            self._fired_events.clear()

        # (тип, период_сек, первый_спавн_сек, за_сколько_сек_предупредить, текст)
        specs = (
            ("lotus", 180, 180, 15, "Лотос через 15 сек! (3:00)"),
            ("wisdom", 420, 420, 20, "Руна мудрости через 20с!"),
            ("tormentor", 0, 1200, 20, "Торментор через 20с! (20:00)"),
            ("power", 120, 360, 15, "Руна на реке через 15с!"),
        )
        for kind, period, first_sp, lead, label in specs:
            if period == 0:
                spawn = first_sp
            else:
                k = max(1, (sec + lead + 4) // period)
                spawn = k * period
                if spawn < first_sp:
                    continue
            trig = spawn - lead
            if (trig - 2) <= sec <= (trig + 3):
                ev_key = (kind, spawn)
                if ev_key not in self._fired_events:
                    self._fired_events.add(ev_key)
                    m, s = divmod(spawn, 60)
                    msg = label if "(" in label else f"{label} ({m}:{s:02d})"
                    try:
                        self.on_clock_event(kind, msg)
                    except Exception:
                        pass

    def _parse_payload(self, data):
        self.last_packet_ts = time.monotonic()
        mp = data.get("map")
        hero = data.get("hero")
        if not isinstance(mp, dict):
            # В главном меню Доты блок map отсутствует
            self.clock_time = None
            self._set_state("chill")
            return
        gstate = mp.get("game_state", "")
        paused = bool(mp.get("paused", False))
        ct = mp.get("clock_time")
        if isinstance(ct, (int, float)):
            self.clock_time = int(ct)
            if self.clock_time < 30 and self._fired_events:
                self._fired_events.clear()
            if gstate == "DOTA_GAMERULES_STATE_GAME_IN_PROGRESS" and not paused:
                self._check_match_timers(self.clock_time)

        if paused:
            self._set_state("chill")
            return
        if gstate in ("DOTA_GAMERULES_STATE_GAME_IN_PROGRESS", "DOTA_GAMERULES_STATE_PRE_GAME"):
            if isinstance(hero, dict) and hero.get("id", 0) > 0:
                alive = bool(hero.get("alive", True))
                self._set_state("combat" if alive else "chill")
            else:
                # Наблюдатель / тренер
                self._set_state("chill")
        else:
            # Драфт / загрузка / послематчевый экран
            self._set_state("chill")

    def _serve(self):
        parent = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                try:
                    ln = int(self.headers.get("Content-Length", "0"))
                    raw = self.rfile.read(ln) if ln > 0 else b"{}"
                    payload = json.loads(raw.decode("utf-8", errors="ignore"))
                    parent._parse_payload(payload)
                except Exception:
                    pass
                self.send_response(200)
                self.end_headers()

            def log_message(self, fmt, *args):
                return

        try:
            self._server = http.server.ThreadingHTTPServer(("127.0.0.1", GSI_PORT), Handler)
            self._server.serve_forever()
        except Exception:
            pass

    def _watchdog(self):
        while True:
            time.sleep(3.0)
            if self.state != "inactive" and (time.monotonic() - self.last_packet_ts) > 12.0:
                self._set_state("inactive")


# ---------------------------------------------------------------- 3. Фоновый лайк трека (ЯМ / ВК)
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
VK_F = 0x46


def _try_uia_like(target_exes):
    """Пытается тихо нажать кнопку 'Нравится' через Windows UIAutomation без активации окна."""
    try:
        import comtypes
        import comtypes.client
        comtypes.CoInitialize()
        mod = comtypes.client.GetModule("UIAutomationCore.dll")
        uia = comtypes.client.CreateObject(mod.CUIAutomation, interface=mod.IUIAutomation)

        pids = set()
        for p in psutil.process_iter(["name"]):
            try:
                if (p.info["name"] or "").lower() in target_exes:
                    pids.add(p.pid)
            except Exception:
                pass
        if not pids:
            return False

        u = ctypes.windll.user32
        u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        hwnds = []

        @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
        def cb(h, _):
            pid = wintypes.DWORD()
            u.GetWindowThreadProcessId(h, ctypes.byref(pid))
            if pid.value in pids:
                cls = ctypes.create_unicode_buffer(128)
                u.GetClassNameW(h, cls, 128)
                if "Chrome_WidgetWin" in cls.value or "MozillaWindowClass" in cls.value:
                    hwnds.append(h)
            return True

        u.EnumWindows(cb, 0)

        like_words = (
            "нравится",
            "добавить в мою музыку",
            "добавить в аудио",
            "добавить в любимые",
            "мне нравится",
            "save to your liked",
            "add to liked",
            "like",
        )
        bad_words = ("не нравится", "дизлайк", "dislike", "удалить", "remove", "unlike")

        bcond = uia.CreatePropertyCondition(30003, 50000)  # UIA_ButtonControlTypeId
        for h in hwnds:
            try:
                el = uia.ElementFromHandle(h)
                btns = el.FindAll(4, bcond)
                for i in range(btns.Length):
                    btn = btns.GetElement(i)
                    nm = (btn.CurrentName or "").strip().lower()
                    if not nm or any(bw in nm for bw in bad_words):
                        continue
                    if any(lw in nm for lw in like_words):
                        inv = btn.GetCurrentPattern(10000)  # UIA_InvokePatternId
                        if inv:
                            inv_pat = inv.QueryInterface(mod.IUIAutomationInvokePattern)
                            inv_pat.Invoke()
                            return True
            except Exception:
                pass
    except Exception:
        pass
    return False


def _try_post_key_f_yandex():
    """Фолбэк для Яндекс Музыки: отправка клавиши F напрямую рендер-окну без перехвата фокуса."""
    try:
        pids = set()
        for p in psutil.process_iter(["name"]):
            try:
                if (p.info["name"] or "").lower() in ("яндекс музыка.exe", "yandexmusic.exe"):
                    pids.add(p.pid)
            except Exception:
                pass
        if not pids:
            return False

        u = ctypes.windll.user32
        u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        sent = [False]

        @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
        def child_cb(ch, _):
            cls = ctypes.create_unicode_buffer(128)
            u.GetClassNameW(ch, cls, 128)
            if "Chrome_RenderWidgetHostHWND" in cls.value:
                u.PostMessageW(ch, WM_KEYDOWN, VK_F, 0x00210001)
                u.PostMessageW(ch, WM_KEYUP, VK_F, 0xC0210001)
                sent[0] = True
            return True

        @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
        def top_cb(h, _):
            pid = wintypes.DWORD()
            u.GetWindowThreadProcessId(h, ctypes.byref(pid))
            if pid.value in pids:
                cls = ctypes.create_unicode_buffer(128)
                u.GetClassNameW(h, cls, 128)
                if "Chrome_WidgetWin" in cls.value:
                    u.EnumChildWindows(h, child_cb, 0)
                    if not sent[0]:
                        u.PostMessageW(h, WM_KEYDOWN, VK_F, 0x00210001)
                        u.PostMessageW(h, WM_KEYUP, VK_F, 0xC0210001)
                        sent[0] = True
            return True

        u.EnumWindows(top_cb, 0)
        return sent[0]
    except Exception:
        return False


def trigger_background_like(source_kind, target_exes):
    """Ставит лайк текущему треку в фоне (UIA + фолбэк клавиши F для ЯМ)."""
    if _try_uia_like(target_exes):
        return True
    if source_kind == "yandex" and _try_post_key_f_yandex():
        return True
    return False


# ---------------------------------------------------------------- 5. Прямой перехват ВК и веб-плееров в браузерах (без SMTC)
BROWSER_EXE_LABELS = {
    "firefox.exe": "Firefox",
    "chrome.exe": "Chrome",
    "chromium.exe": "Chromium",
    "browser.exe": "Яндекс Браузер",
    "yandex.exe": "Яндекс Браузер",
    "msedge.exe": "Edge",
    "opera.exe": "Opera",
    "opera_gx.exe": "Opera GX",
    "brave.exe": "Brave",
    "vivaldi.exe": "Vivaldi",
    "atom.exe": "Atom (VK)",
    "amigo.exe": "Amigo",
    "uran.exe": "Uran",
    "zen.exe": "Zen",
    "waterfox.exe": "Waterfox",
    "floorp.exe": "Floorp",
    "librewolf.exe": "LibreWolf",
    "thorium.exe": "Thorium",
    "supermium.exe": "Supermium",
    "centbrowser.exe": "CentBrowser",
    "maxthon.exe": "Maxthon",
    "arc.exe": "Arc",
    "whale.exe": "Naver Whale",
    "duckduckgo.exe": "DuckDuckGo",
    "vkmusic.exe": "VK Music",
    "vk music.exe": "VK Music",
    "vk.exe": "VK",
    "moosic.exe": "Moosic",
    "meridian.exe": "Meridian",
}

NON_BROWSER_AUDIO_EXES = {
    "dota2.exe", "cs2.exe", "steam.exe", "steamwebhelper.exe",
    "discord.exe", "telegram.exe", "ayugram.exe", "64gram.exe",
    "kotatogram.exe", "unigram.exe", "whatsapp.exe", "viber.exe",
    "obs64.exe", "vlc.exe", "mpv.exe", "potplayer64.exe", "potplayermini64.exe",
    "яндекс музыка.exe", "yandexmusic.exe", "spotify.exe",
    "explorer.exe", "audiodg.exe", "antigravity.exe", "code.exe",
    "f_ckcensor.exe", "dotaoverlay.exe", "dotamusicoverlay.exe", "yamusicoverlay.exe",
}

SITE_BRAND_SUFFIXES = (
    " — Яндекс Музыка",
    " — Яндекс\xa0Музыка",
    " — Яндекс.Музыка",
    " - Яндекс Музыка",
    " | Яндекс Музыка",
    ". Слушать онлайн на Яндекс Музыке",
    " — слушать онлайн на Яндекс Музыке",
    " — Yandex Music",
    " - Yandex Music",
    " - YouTube Music",
    " — YouTube Music",
    " | ВКонтакте",
    " — ВКонтакте",
)

BROWSER_TITLE_SUFFIXES = (
    " — Mozilla Firefox",
    " - Mozilla Firefox",
    " — Яндекс\xa0Браузер",
    " — Яндекс Браузер",
    " - Яндекс\xa0Браузер",
    " - Яндекс Браузер",
    " - Google Chrome",
    " — Google Chrome",
    " - Microsoft\u200b Edge",
    " - Microsoft Edge",
    " — Microsoft Edge",
    " - Opera",
    " — Opera",
    " - Opera GX",
    " — Opera GX",
    " - Brave",
    " — Brave",
    " - Vivaldi",
    " — Vivaldi",
    " - Atom",
    " — Atom",
    " — Zen Browser",
    " - Zen Browser",
    " - Waterfox",
    " - LibreWolf",
    " - Floorp",
    " - Thorium",
)

PLACEHOLDER_MEDIA_TITLES = {
    "",
    "без названия",
    "firefox воспроизводит медиа",
    "firefox is playing media",
    "chrome воспроизводит медиа",
    "воспроизводится медиа",
    "playing media",
    "яндекс музыка",
    "яндекс\xa0музыка",
    "яндекс.музыка",
    "yandex music",
    "моя волна",
    "моя волна — яндекс музыка",
    "коллекция",
    "коллекция — яндекс музыка",
    "главная — яндекс музыка",
    "подкасты и книги — яндекс музыка",
    "яндекс музыка — собираем музыку для вас",
    "вконтакте",
    "музыка вконтакте",
    "моя музыка",
    "музыка",
    "vk музыка",
    "vk music",
    "vk",
    "vk.com",
    "vk.ru",
    "новости",
    "мессенджер",
    "лента",
    "сообщения",
    "друзья",
    "сообщества",
    "добро пожаловать | вконтакте",
}

GENERIC_PAGE_PREFIXES = (
    "новости",
    "мессенджер",
    "моя страница",
    "друзья",
    "сообщества",
    "фотографии",
    "видео",
    "музыка вконтакте",
    "моя музыка",
    "вконтакте",
    "яндекс музыка",
    "яндекс.музыка",
    "моя волна",
    "коллекция",
    "новая вкладка",
    "new tab",
)

_BROWSER_AUDIO_HOLD = {}  # exe -> last_audible_monotonic_ts
_UIA_LOCAL = threading.local()
_BROWSER_META_CACHE = {"exe": "", "ts": 0.0, "result": None}


_VOICE_MSG_RE = re.compile(
    r"^(?:"
    r"(?:сегодня|вчера|today|yesterday)\s+(?:в|at)\s+\d{1,2}:\d{2}"
    r"|\d{1,2}\s+(?:янв|фев|мар|апр|мая|май|июн|июл|авг|сен|окт|ноя|дек)[а-я]*\s+в\s+\d{1,2}:\d{2}"
    r"|голосовое\s+сообщение"
    r"|видеосообщение"
    r"|voice\s+message"
    r"|video\s+message"
    r")",
    re.IGNORECASE,
)


def is_voice_message_metadata(title, artist=""):
    """Определяет голосовые и кружки из Telegram / веб-мессенджеров (например 'сегодня в 2:33')."""
    t = (title or "").strip()
    if not t:
        return False
    if _VOICE_MSG_RE.search(t):
        return True
    tl = t.lower()
    if tl.endswith((".ogg", ".oga", ".opus")) or ("@dota2" in tl and tl.endswith(".mp4")):
        return True
    return False


def is_placeholder_media_title(title, artist=""):
    """Проверяет, прислал ли браузер пустую заглушку вместо реального названия трека."""
    t = (title or "").strip().lower()
    t = re.sub(r"^\(\d+\)\s*", "", t).strip()
    if not t or t in PLACEHOLDER_MEDIA_TITLES:
        return True
    if "воспроизводит медиа" in t or "is playing media" in t or "собираем музыку для вас" in t:
        return True
    return False


def _pid_owns_browser_window(proc_obj):
    """Проверяет, принадлежит ли процесс (или его родитель) видимому окну браузера Chromium/Gecko."""
    pids = set()
    cur = proc_obj
    for _ in range(3):
        if cur is None:
            break
        try:
            pids.add(cur.pid)
            cur = cur.parent()
        except Exception:
            break
    if not pids:
        return False

    u = ctypes.windll.user32
    u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    found = [False]

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def cb(h, _):
        if not u.IsWindowVisible(h):
            return True
        pid = wintypes.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value in pids:
            cls = ctypes.create_unicode_buffer(128)
            u.GetClassNameW(h, cls, 128)
            if "Chrome_WidgetWin" in cls.value or "MozillaWindowClass" in cls.value:
                found[0] = True
                return False
        return True

    try:
        u.EnumWindows(cb, 0)
    except Exception:
        pass
    return found[0]


def detect_active_browser_audio(allowed_exes):
    """
    Проверяет через Windows WASAPI (pycaw + IAudioMeterInformation), играет ли сейчас звук
    в ЛЮБОМ браузере (Яндекс Музыка Web / ВК / YT Music / SoundCloud и др.) или клиенте ВК,
    даже если браузер нестандартный или в нём отключён системный SMTC.
    Возвращает (exe_name, is_playing) или (None, False).
    """
    try:
        from pycaw.pycaw import AudioUtilities, IAudioMeterInformation
    except Exception:
        return None, False

    now = time.monotonic()
    allowed = {e.lower() for e in allowed_exes}
    best_exe = None
    best_peak = -1.0
    active_state_exe = None

    try:
        sessions = list(AudioUtilities.GetAllSessions())
    except Exception:
        return None, False

    for s in sessions:
        try:
            if not s.Process:
                continue
            pname = (s.Process.name() or "").lower()
            if not pname or pname in NON_BROWSER_AUDIO_EXES:
                continue
            if pname not in allowed:
                if not _pid_owns_browser_window(s.Process):
                    continue
                allowed.add(pname)

            state = int(s.State)  # 1 == AudioSessionStateActive
            peak = 0.0
            try:
                meter = s._ctl.QueryInterface(IAudioMeterInformation)
                peak = float(meter.GetPeakValue() or 0.0)
            except Exception:
                pass

            if peak > 0.00005:
                _BROWSER_AUDIO_HOLD[pname] = now
                if peak > best_peak:
                    best_peak = peak
                    best_exe = pname
            elif state == 1:
                if active_state_exe is None:
                    active_state_exe = pname
        except Exception:
            pass

    if best_exe:
        return best_exe, True

    # Удерживаем сессию до 3.2 сек во время тихих пауз в треке, ТОЛЬКО если до этого реально был звук
    if active_state_exe:
        last_ts = _BROWSER_AUDIO_HOLD.get(active_state_exe, 0.0)
        if last_ts > 0.0 and (now - last_ts) <= 3.2:
            return active_state_exe, True

    for exe_nm, ts in list(_BROWSER_AUDIO_HOLD.items()):
        if ts > 0.0 and (now - ts) <= 2.2:
            return exe_nm, True

    return None, False


DEDICATED_MUSIC_CLIENT_EXES = {
    "яндекс музыка.exe", "yandexmusic.exe", "spotify.exe",
    "youtube music.exe", "youtube-music.exe", "ytmdesktop.exe", "pear-desktop.exe",
    "soundcloud.exe", "vkmusic.exe", "vk music.exe", "vk.exe", "vkplayer.exe",
    "moosic.exe", "meridian.exe",
}

NON_MUSIC_SITE_KEYWORDS = (
    "twitch",
    "rutube",
    "vk видео",
    "видео вконтакте",
    "vk клипы",
    "клипы вконтакте",
    "vk play",
    "кинопоиск",
    "kinopoisk",
    "tiktok",
    " — kick",
    " - kick",
    "kick.com",
    "trovo",
    "netflix",
    "смотреть онлайн",
    "jut.su",
    "animego",
    "hdrezka",
    "rezka",
    "filmix",
    "будильник",
    "будилки",
    "vnpocket",
)

MUSIC_SITE_KEYWORDS = (
    "яндекс музыка",
    "яндекс\xa0музыка",
    "яндекс.музыка",
    "yandex music",
    "моя волна",
    "music.yandex",
    "youtube music",
    "soundcloud",
    "open.spotify",
    "spotify – web player",
    "spotify - web player",
    "• spotify",
    "| spotify",
    "apple music",
    "deezer",
    "мтс музыка",
    "музыка вконтакте",
    "моя музыка",
    "vk музыка",
    "vk music",
)

VK_GENERAL_TAB_KEYWORDS = (
    "вконтакте",
    "vk.com",
    "vk.ru",
)

TAB_AUDIO_BADGES = (
    " - Воспроизводится звук",
    " — Воспроизводится звук",
    " - Audio playing",
    " — Audio playing",
    " - Playing audio",
)

_MUSIC_CHECK_CACHE = {"key": None, "ts": 0.0, "val": False}


def _strip_tab_audio_badge(raw_tab_name):
    t = (raw_tab_name or "").strip()
    had_audio = False
    low = t.lower()
    for b in TAB_AUDIO_BADGES:
        if low.endswith(b.lower()):
            t = t[: -len(b)].strip()
            had_audio = True
            break
    if "🔊" in t:
        had_audio = True
        t = t.replace("🔊", "").strip()
    return _strip_browser_suffix(t), had_audio


def _classify_web_tab(clean_tab_title):
    """
    Классифицирует вкладку браузера:
      'non_music' — обычный YouTube (не YouTube Music!), Twitch, фильмы, сериалы, игры, будильники и т.д.
      'music'     — Яндекс Музыка, YouTube Music, ВК Музыка, SoundCloud, Spotify Web, Apple Music, Deezer
      'vk_page'   — страница ВК (лента/мессенджер), где может играть верхний мини-плеер музыки ВК
      'other'     — любой другой обычный сайт
    """
    low = (clean_tab_title or "").strip().lower()
    if not low:
        return "other"

    # 1. Явно отсекаем обычный YouTube (но НЕ YouTube Music!)
    if "youtube music" not in low:
        if low == "youtube" or low.endswith(("- youtube", "— youtube", "| youtube", "· youtube")):
            return "non_music"

    # 2. Явно отсекаем видеохостинги, стримы, кинотеатры, игры
    if any(k in low for k in NON_MUSIC_SITE_KEYWORDS):
        return "non_music"

    # 3. Явные музыкальные сервисы
    if any(k in low for k in MUSIC_SITE_KEYWORDS):
        return "music"

    # 4. Общие вкладки ВК (кроме VK Видео, уже отсечённого выше)
    if any(k in low for k in VK_GENERAL_TAB_KEYWORDS):
        return "vk_page"

    return "other"


def _firefox_tab_has_mute_button(uia, tab_el):
    """В Firefox играющая вкладка содержит дочернюю кнопку 'Отключить звук вкладки' / 'Mute tab'."""
    try:
        bcond = uia.CreatePropertyCondition(30003, 50000)  # Button
        btns = tab_el.FindAll(4, bcond)
        for i in range(min(btns.Length, 5)):
            bnm = (btns.GetElement(i).CurrentName or "").strip().lower()
            if any(k in bnm for k in ("отключить звук", "mute tab", "playing", "воспроизвед")):
                return True
    except Exception:
        pass
    return False


def _norm_spaces(s):
    return re.sub(r"\s+", " ", (s or "").strip().lower())


def is_browser_playing_music_only(exe_name, smtc_title="", smtc_artist="", force_fresh=False):
    """
    Строго проверяет, играет ли в браузере именно МУЗЫКАЛЬНЫЙ сервис
    (Яндекс Музыка, ВК Музыка, YouTube Music, SoundCloud, Spotify Web),
    а НЕ обычный YouTube, Twitch, кино, аниме или браузерная игра.
    """
    exe_low = (exe_name or "").lower().strip()
    if not exe_low:
        return False
    if exe_low in DEDICATED_MUSIC_CLIENT_EXES:
        return True

    st_clean = (smtc_title or "").strip()
    sa_clean = (smtc_artist or "").strip()
    if is_voice_message_metadata(st_clean, sa_clean):
        return False

    st_norm = _norm_spaces(st_clean)
    cache_key = (exe_low, st_norm, _norm_spaces(sa_clean))
    now = time.monotonic()
    if (not force_fresh) and _MUSIC_CHECK_CACHE["key"] == cache_key and (now - _MUSIC_CHECK_CACHE["ts"]) < 0.9:
        return _MUSIC_CHECK_CACHE["val"]

    hwnds = _enum_browser_hwnds((exe_low,))
    if not hwnds:
        _MUSIC_CHECK_CACHE.update({"key": cache_key, "ts": now, "val": False})
        return False

    has_st = len(st_norm) >= 3 and not is_placeholder_media_title(st_clean, sa_clean)
    st_prefix = st_norm[:24] if len(st_norm) >= 24 else st_norm

    win_classes = []
    for _, raw_wtitle, _ in hwnds:
        c_win, _ = _strip_tab_audio_badge(raw_wtitle)
        kind_w = _classify_web_tab(c_win)
        c_win_norm = _norm_spaces(c_win)
        win_classes.append((c_win, kind_w))
        if has_st and (st_norm in c_win_norm or (len(st_prefix) >= 12 and st_prefix in c_win_norm)):
            if kind_w in ("non_music", "other"):
                _MUSIC_CHECK_CACHE.update({"key": cache_key, "ts": now, "val": False})
                return False
            if kind_w == "music":
                _MUSIC_CHECK_CACHE.update({"key": cache_key, "ts": now, "val": True})
                return True

    uia, _ = _get_thread_uia()
    all_tabs = []       # [(clean_title, tab_kind, is_audible_tab)]
    if uia:
        tab_cond = uia.CreatePropertyCondition(30003, 50019)  # TabItem
        for h, _, cls_nm in hwnds[:3]:
            try:
                root_el = uia.ElementFromHandle(h)
                if not root_el:
                    continue
                tabs = root_el.FindAll(4, tab_cond)
                is_moz = "MozillaWindowClass" in cls_nm
                for i in range(min(tabs.Length, 35)):
                    tel = tabs.GetElement(i)
                    raw_tnm = tel.CurrentName or ""
                    clean_t, had_audio = _strip_tab_audio_badge(raw_tnm)
                    if not clean_t:
                        continue
                    if not had_audio and is_moz:
                        had_audio = _firefox_tab_has_mute_button(uia, tel)
                    tkind = _classify_web_tab(clean_t)
                    all_tabs.append((clean_t, tkind, had_audio))
            except Exception:
                pass

    # А. Если название из SMTC совпадает с заголовком вкладки обычного YouTube / Twitch / видео — сразу отклоняем!
    if has_st:
        for clean_t, tkind, _ in all_tabs:
            ct_norm = _norm_spaces(clean_t)
            if st_norm in ct_norm or (len(st_prefix) >= 12 and st_prefix in ct_norm):
                if tkind in ("non_music", "other"):
                    _MUSIC_CHECK_CACHE.update({"key": cache_key, "ts": now, "val": False})
                    return False
                if tkind == "music":
                    _MUSIC_CHECK_CACHE.update({"key": cache_key, "ts": now, "val": True})
                    return True

    # Б. Если браузер пометил вкладки значком звука 🔊: если звучит хотя бы один YouTube/видеосайт — отклоняем, чтобы не ставить видео на паузу!
    audible_tabs = [t for t in all_tabs if t[2]]
    if audible_tabs:
        if any(tk in ("non_music", "other") for _, tk, _ in audible_tabs):
            _MUSIC_CHECK_CACHE.update({"key": cache_key, "ts": now, "val": False})
            return False
        has_audible_music = any(tk in ("music", "vk_page") for _, tk, _ in audible_tabs)
        _MUSIC_CHECK_CACHE.update({"key": cache_key, "ts": now, "val": has_audible_music})
        return has_audible_music

    # В. Если активная открытая вкладка окна — обычный YouTube / Twitch / сериал (и выше музыка положительно не подтвердилась) — отклоняем!
    if any(kw == "non_music" for _, kw in win_classes):
        _MUSIC_CHECK_CACHE.update({"key": cache_key, "ts": now, "val": False})
        return False

    # В2. Если в браузере открыта хоть одна вкладка YouTube / видео, а звучащую вкладку определить не удалось —
    # не рискуем: лучше не подхватить музыку, чем глушить или ставить на паузу видео.
    if any(tk == "non_music" for _, tk, _ in all_tabs):
        _MUSIC_CHECK_CACHE.update({"key": cache_key, "ts": now, "val": False})
        return False

    # Г. Разрешаем браузер ТОЛЬКО если среди открытых вкладок / окон реально есть музыкальный сервис!
    any_music_open = any(tk in ("music", "vk_page") for _, tk, _ in all_tabs) or any(
        kw in ("music", "vk_page") for _, kw in win_classes
    )
    _MUSIC_CHECK_CACHE.update({"key": cache_key, "ts": now, "val": any_music_open})
    return any_music_open


def _strip_browser_suffix(raw_title):
    t = (raw_title or "").strip()
    for suf in BROWSER_TITLE_SUFFIXES:
        if t.endswith(suf):
            t = t[: -len(suf)].strip()
            break
    t = re.sub(r"^\(\d+\)\s*", "", t)
    t = t.lstrip("▶⏸🔊🔈🎵🎶• ").strip()
    return t


def _strip_site_branding(title_text):
    t = (title_text or "").strip()
    for suf in SITE_BRAND_SUFFIXES:
        if t.lower().endswith(suf.lower()):
            t = t[: -len(suf)].strip()
            break
    return t


def _split_artist_title_smart(raw_text, title_first=False):
    txt = _strip_site_branding(raw_text)
    if not txt:
        return None, None
    low = txt.lower()
    if low in PLACEHOLDER_MEDIA_TITLES:
        return None, None
    bad_sides = {
        "вконтакте", "vk", "музыка вконтакте", "vk музыка",
        "яндекс музыка", "яндекс.музыка", "yandex music", "youtube", "youtube music",
    }
    for sep in (" — ", " – ", " - "):
        if sep in txt:
            left, right = txt.split(sep, 1)
            left, right = left.strip(), right.strip()
            if left and right and left.lower() not in bad_sides and right.lower() not in bad_sides:
                if title_first:
                    return left, right
                return right, left
    return None, None


def _get_thread_uia():
    if not hasattr(_UIA_LOCAL, "uia"):
        try:
            import comtypes
            import comtypes.client
            try:
                comtypes.CoInitialize()
            except Exception:
                pass
            mod = comtypes.client.GetModule("UIAutomationCore.dll")
            _UIA_LOCAL.mod = mod
            _UIA_LOCAL.uia = comtypes.client.CreateObject(
                "{ff48dba4-60ef-4201-aa87-54103eef594e}", interface=mod.IUIAutomation
            )
        except Exception:
            _UIA_LOCAL.uia = None
            _UIA_LOCAL.mod = None
    return _UIA_LOCAL.uia, _UIA_LOCAL.mod


def _enum_browser_hwnds(target_exes):
    targets = {e.lower() for e in target_exes if e}
    pids = set()
    target_dirs = set()
    for p in psutil.process_iter(["name", "exe"]):
        try:
            nm = (p.info["name"] or "").lower()
            if nm in targets:
                pids.add(p.pid)
                if p.info.get("exe"):
                    target_dirs.add(os.path.normcase(os.path.dirname(p.info["exe"])))
                parent = p.parent()
                if parent:
                    pids.add(parent.pid)
        except Exception:
            pass
    if target_dirs:
        for p in psutil.process_iter(["exe"]):
            try:
                ex = p.info.get("exe")
                if ex and os.path.normcase(os.path.dirname(ex)) in target_dirs:
                    pids.add(p.pid)
            except Exception:
                pass
    if not pids:
        return []

    u = ctypes.windll.user32
    u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    res = []
    private_markers = (
        "приватный просмотр",
        "private browsing",
        "режим инкогнито",
        "инкогнито",
        "incognito",
        "inprivate",
    )

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def cb(h, _):
        if not u.IsWindowVisible(h):
            return True
        pid = wintypes.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value in pids:
            cls = ctypes.create_unicode_buffer(128)
            u.GetClassNameW(h, cls, 128)
            if "Chrome_WidgetWin" in cls.value or "MozillaWindowClass" in cls.value:
                buf = ctypes.create_unicode_buffer(512)
                u.GetWindowTextW(h, buf, 512)
                wtxt = buf.value.strip()
                if wtxt and not any(pm in wtxt.lower() for pm in private_markers):
                    res.append((h, wtxt, cls.value))
        return True

    u.EnumWindows(cb, 0)
    return res


def _wake_chromium_accessibility(top_hwnd):
    """Активирует UIA-дерево активной вкладки Chromium без блокировки потока."""
    u = ctypes.windll.user32
    WM_GETOBJECT = 0x003D
    OBJID_CLIENT = -4
    SMTO_ABORTIFHUNG = 0x0002

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def child_cb(ch, _):
        cls = ctypes.create_unicode_buffer(128)
        u.GetClassNameW(ch, cls, 128)
        if "Chrome_RenderWidgetHostHWND" in cls.value:
            res = wintypes.DWORD()
            u.SendMessageTimeoutW(
                ch, WM_GETOBJECT, 0, OBJID_CLIENT, SMTO_ABORTIFHUNG, 35, ctypes.byref(res)
            )
        return True

    try:
        u.EnumChildWindows(top_hwnd, child_cb, 0)
    except Exception:
        pass


def read_browser_vk_or_web_track(exe_name):
    """
    Читает играющий в браузере трек Яндекс Музыки Web / ВК / YouTube Music / SoundCloud
    напрямую из заголовка окна, вкладок и DOM-плеера через Windows UIAutomation (кэш 1.15 сек).
    Возвращает dict {"title": ..., "artist": ..., "is_vk": bool, "is_ym": bool}.
    """
    exe_low = (exe_name or "").lower()
    now = time.monotonic()
    if _BROWSER_META_CACHE["exe"] == exe_low and (now - _BROWSER_META_CACHE["ts"]) < 1.15:
        if _BROWSER_META_CACHE["result"] is not None:
            return _BROWSER_META_CACHE["result"]

    stem_label = os.path.splitext(os.path.basename(exe_low))[0].capitalize() or "Браузер"
    browser_label = BROWSER_EXE_LABELS.get(exe_low, stem_label)
    hwnds = _enum_browser_hwnds((exe_low,))
    found_vk_tab = False
    found_ym_tab = False
    best_win_clean = ""

    ym_markers = ("яндекс музыка", "яндекс\xa0музыка", "яндекс.музыка", "yandex music", "моя волна", "music.yandex")
    vk_markers = ("вконтакте", "музыка вконтакте", "моя музыка", "vk музыка", "vk music", "vk.com", "vk.ru")

    # 1. Быстрая проверка заголовков окон браузера (ТОЛЬКО музыкальные сайты, игнорируем обычный YouTube / Twitch / видео)
    for h, raw_wtitle, cls_nm in hwnds:
        clean, _ = _strip_tab_audio_badge(raw_wtitle)
        if not clean:
            continue
        w_kind = _classify_web_tab(clean)
        if w_kind in ("non_music", "other"):
            continue
        low = clean.lower()
        is_ym_win = any(k in low for k in ym_markers)
        is_vk_win = any(k in low for k in vk_markers)
        if is_ym_win:
            found_ym_tab = True
        if is_vk_win:
            found_vk_tab = True

        t_parsed, a_parsed = _split_artist_title_smart(clean, title_first=(is_ym_win or "youtube music" in low))
        if t_parsed and a_parsed and not any(low.startswith(gp) for gp in GENERIC_PAGE_PREFIXES):
            out = {"title": t_parsed, "artist": a_parsed, "is_vk": found_vk_tab, "is_ym": is_ym_win}
            _BROWSER_META_CACHE.update({"exe": exe_low, "ts": now, "result": out})
            return out
        stripped = _strip_site_branding(clean)
        if not best_win_clean and stripped and not is_placeholder_media_title(stripped):
            best_win_clean = stripped

    # 2. Инспекция вкладок и DOM-плеера (Яндекс Музыка Web + ВК + YT Music + SC) через UIAutomation
    uia, _ = _get_thread_uia()
    found_other_music_tab = ""
    if uia and hwnds:
        for h, raw_wtitle, cls_nm in hwnds[:3]:
            try:
                if "Chrome_WidgetWin" in cls_nm:
                    _wake_chromium_accessibility(h)
                root_el = uia.ElementFromHandle(h)
                if not root_el:
                    continue

                tab_cond = uia.CreatePropertyCondition(30003, 50019)  # UIA_TabItemControlTypeId
                tabs = root_el.FindAll(4, tab_cond)
                for i in range(min(tabs.Length, 30)):
                    tnm, _ = _strip_tab_audio_badge(tabs.GetElement(i).CurrentName or "")
                    if not tnm:
                        continue
                    t_kind = _classify_web_tab(tnm)
                    if t_kind in ("non_music", "other"):
                        continue
                    tlow = tnm.lower()
                    is_ym_t = any(k in tlow for k in ym_markers)
                    is_vk_t = any(k in tlow for k in vk_markers)
                    if is_ym_t:
                        found_ym_tab = True
                    elif is_vk_t:
                        found_vk_tab = True
                    elif not found_other_music_tab:
                        found_other_music_tab = _strip_site_branding(tnm)
                    tp, ap = _split_artist_title_smart(tnm, title_first=(is_ym_t or "youtube music" in tlow))
                    if tp and ap and not any(tlow.startswith(gp) for gp in GENERIC_PAGE_PREFIXES):
                        out = {"title": tp, "artist": ap, "is_vk": is_vk_t, "is_ym": is_ym_t}
                        _BROWSER_META_CACHE.update({"exe": exe_low, "ts": now, "result": out})
                        return out

                # Если активная вкладка — Яндекс Музыка Web или ВК, сканируем элементы плеера в DOM
                clean_w = _strip_browser_suffix(raw_wtitle).lower()
                likely_ym_active = found_ym_tab or any(
                    k in clean_w for k in ("яндекс", "моя волна", "коллекция", "yandex")
                )
                likely_vk_active = found_vk_tab or any(
                    k in clean_w for k in ("вконтакте", "музыка", "новости", "мессенджер", "друзья", "сообщества", "vk")
                )
                if likely_ym_active or likely_vk_active:
                    # Собираем Text (50020) и Hyperlink (50005) — в Яндекс Музыке Web название и артист это ссылки <a>!
                    c_txt = uia.CreatePropertyCondition(30003, 50020)
                    c_lnk = uia.CreatePropertyCondition(30003, 50005)
                    or_cond = uia.CreateOrCondition(c_txt, c_lnk)
                    nodes = root_el.FindAll(4, or_cond)
                    limit = min(nodes.Length, 220)
                    candidates = []
                    ym_title_hit = ""
                    ym_artist_hit = ""

                    for i in range(limit):
                        el = nodes.GetElement(i)
                        val = (el.CurrentName or "").strip()
                        if not val or len(val) > 140:
                            continue
                        cls_attr = ""
                        aid_attr = ""
                        try:
                            cls_attr = (el.CurrentClassName or "").lower()
                            aid_attr = (el.CurrentAutomationId or "").lower()
                        except Exception:
                            pass

                        # Прямое попадание в классы плеера Яндекс Музыки Web (v5 Next.js Meta_title / v4 track__title)
                        if any(k in cls_attr for k in ("meta_title", "track__title", "playerbartitle")):
                            if not ym_title_hit:
                                ym_title_hit = val
                        elif any(k in cls_attr for k in ("meta_artist", "track__artists", "meta_performer")):
                            if not ym_artist_hit:
                                ym_artist_hit = val

                        # Прямое попадание в классическую шапку ВК (.top_audio_player_title)
                        if "audio_player_title" in cls_attr or "audio_player_title" in aid_attr:
                            tp, ap = _split_artist_title_smart(val, title_first=False)
                            out = {
                                "title": tp or val,
                                "artist": ap or "ВК Музыка",
                                "is_vk": True,
                                "is_ym": False,
                            }
                            _BROWSER_META_CACHE.update({"exe": exe_low, "ts": now, "result": out})
                            return out

                        candidates.append((val, cls_attr))

                    if ym_title_hit:
                        out = {
                            "title": ym_title_hit,
                            "artist": ym_artist_hit or "Яндекс Музыка",
                            "is_vk": False,
                            "is_ym": True,
                        }
                        _BROWSER_META_CACHE.update({"exe": exe_low, "ts": now, "result": out})
                        return out

                    # В новом плеере ЯМ Web и ВК рядом с таймкодом MM:SS идут Название и Исполнитель
                    time_re = re.compile(r"^-?\d{1,2}:\d{2}(?:\s*/\s*\d{1,2}:\d{2})?$")
                    ui_noise = {
                        "моя музыка", "плейлисты", "рекомендации", "сниппеты", "подкасты",
                        "обзор", "все", "главная", "лента", "мессенджер", "друзья",
                        "яндекс музыка", "моя волна", "коллекция", "подкасты и книги", "детям",
                        "поиск", "настройки", "профиль",
                    }
                    for idx, (val, _) in enumerate(candidates):
                        if time_re.match(val):
                            before = [
                                c[0] for c in candidates[max(0, idx - 5): idx]
                                if len(c[0]) >= 2
                                and not time_re.match(c[0])
                                and c[0].lower() not in ui_noise
                            ]
                            if len(before) >= 2:
                                t_cand, a_cand = before[-2], before[-1]
                                tp, ap = _split_artist_title_smart(t_cand, title_first=likely_ym_active)
                                out = {
                                    "title": tp or t_cand,
                                    "artist": ap or a_cand,
                                    "is_vk": bool(likely_vk_active and not likely_ym_active),
                                    "is_ym": bool(likely_ym_active),
                                }
                                _BROWSER_META_CACHE.update({"exe": exe_low, "ts": now, "result": out})
                                return out
            except Exception:
                pass

    if found_ym_tab:
        out = {"title": "Яндекс Музыка", "artist": f"{browser_label} (веб-плеер)", "is_vk": False, "is_ym": True}
    elif found_vk_tab:
        out = {"title": "ВК Музыка", "artist": f"{browser_label} (веб-плеер)", "is_vk": True, "is_ym": False}
    elif found_other_music_tab:
        out = {"title": found_other_music_tab, "artist": browser_label, "is_vk": False, "is_ym": False}
    elif best_win_clean:
        out = {"title": best_win_clean, "artist": browser_label, "is_vk": False, "is_ym": False}
    else:
        out = None

    _BROWSER_META_CACHE.update({"exe": exe_low, "ts": now, "result": out})
    return out


def trigger_browser_media_command(cmd, target_exes):
    """
    Управляет воспроизведением ТОЛЬКО музыкальных веб-плееров (Яндекс Музыка Web / ВК / YT Music / SC)
    без потери фокуса Dota 2. НИКОГДА не трогает окна с обычным YouTube / видео и не шлёт глобальный Play/Pause!
    """
    btn_keywords = {
        "play": ("пауза", "приостановить", "воспроизведение", "воспроизвести", "продолжить", "play", "pause"),
        "next": ("следующий трек", "следующая аудиозапись", "следующая", "далее", "вперёд", "next track", "next"),
        "prev": ("предыдущий трек", "предыдущая аудиозапись", "предыдущая", "назад", "previous track", "previous"),
    }.get(cmd)
    if not btn_keywords:
        return False

    # Исключаем подписи кнопок видеоплеера YouTube ("Пауза (k)", "Смотреть (k)", "Следующее видео (SHIFT+n)")
    video_player_excludes = ("(k)", "shift+n", "shift+p", "следующее видео", "предыдущее видео", "next video", "youtube")

    uia, mod = _get_thread_uia()
    hwnds = _enum_browser_hwnds(target_exes)
    if uia and mod and hwnds:
        bcond = uia.CreatePropertyCondition(30003, 50000)  # UIA_ButtonControlTypeId
        for h, raw_wtitle, cls_nm in hwnds[:3]:
            try:
                c_win, _ = _strip_tab_audio_badge(raw_wtitle)
                if _classify_web_tab(c_win) not in ("music", "vk_page"):
                    continue
                if "Chrome_WidgetWin" in cls_nm:
                    _wake_chromium_accessibility(h)
                root_el = uia.ElementFromHandle(h)
                if not root_el:
                    continue
                btns = root_el.FindAll(4, bcond)
                for i in range(min(btns.Length, 200)):
                    btn = btns.GetElement(i)
                    nm = (btn.CurrentName or "").strip().lower()
                    if not nm or any(vx in nm for vx in video_player_excludes):
                        continue
                    if any(kw == nm or nm.startswith(kw) for kw in btn_keywords):
                        inv = btn.GetCurrentPattern(10000)
                        if inv:
                            inv_pat = inv.QueryInterface(mod.IUIAutomationInvokePattern)
                            inv_pat.Invoke()
                            _BROWSER_META_CACHE["ts"] = 0.0
                            return True
            except Exception:
                pass
    return False


def export_vk_browser_addon(bundled_addon_dir):
    """
    Распаковывает встроенное мини-расширение Dota Overlay Web Music Bridge в постоянную папку
    %LOCALAPPDATA%\\Programs\\DotaOverlay\\vk_browser_addon и открывает её в Проводнике.
    """
    import shutil
    dst_dir = os.path.join(
        os.environ.get("LOCALAPPDATA", "."), "Programs", "DotaOverlay", "vk_browser_addon"
    )
    os.makedirs(dst_dir, exist_ok=True)
    for fn in ("manifest.json", "vk_mediasession.user.js"):
        src = os.path.join(bundled_addon_dir, fn)
        if os.path.isfile(src):
            shutil.copy2(src, os.path.join(dst_dir, fn))
    try:
        os.startfile(dst_dir)
    except Exception:
        pass
    return dst_dir


# ---------------------------------------------------------------- 5. Проверка активного окна Dota 2 (для Dodge Mode)
_FG_CACHE = {"hwnd": 0, "ts": 0.0, "is_dota": False}


def is_dota_foreground():
    """Быстро проверяет (с кэшем по HWND), является ли Dota 2 текущим активным окном."""
    now = time.monotonic()
    try:
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return False
        if hwnd == _FG_CACHE["hwnd"] and (now - _FG_CACHE["ts"]) < 0.6:
            return _FG_CACHE["is_dota"]
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        is_dota = False
        if pid.value:
            try:
                is_dota = psutil.Process(pid.value).name().lower() == "dota2.exe"
            except Exception:
                is_dota = False
        _FG_CACHE["hwnd"] = hwnd
        _FG_CACHE["ts"] = now
        _FG_CACHE["is_dota"] = is_dota
        return is_dota
    except Exception:
        return False


# ---------------------------------------------------------------- 6. Караоке-строка текста песни (LRCLIB Synced Lyrics)
_LRC_TAG_RE = re.compile(r"\[(\d{1,2}):(\d{2})(?:[.:](\d{1,3}))?\]")
_LYRICS_CACHE = {}
_LYRICS_LOCK = threading.Lock()


def parse_lrc_lines(lrc_text):
    """Парсит синхронный LRC-текст в отсортированный список [(секунды, строка), ...]."""
    if not lrc_text:
        return []
    entries = []
    for raw_ln in lrc_text.splitlines():
        tags = list(_LRC_TAG_RE.finditer(raw_ln))
        if not tags:
            continue
        lyric = _LRC_TAG_RE.sub("", raw_ln).strip()
        for m in tags:
            mm = int(m.group(1))
            ss = int(m.group(2))
            frac_s = m.group(3) or "0"
            frac = int(frac_s) / (1000.0 if len(frac_s) == 3 else (100.0 if len(frac_s) == 2 else 10.0))
            entries.append((mm * 60.0 + ss + frac, lyric))
    entries.sort(key=lambda x: x[0])
    return entries


def lookup_lyric_line(parsed_lines, pos_sec):
    """Возвращает текущую строчку песни для позиции pos_sec (с опережением 0.22 сек под вокал)."""
    if not parsed_lines:
        return ""
    times = [x[0] for x in parsed_lines]
    idx = bisect.bisect_right(times, float(pos_sec) + 0.22) - 1
    if idx < 0:
        return ""
    return parsed_lines[idx][1]


def _clean_query_title(s):
    s = re.sub(r"\s*[\(\[](?:feat\.?|ft\.?|prod\.?|ost|remix|slowed|speed up)[^\)\]]*[\)\]]", "", s, flags=re.I)
    return s.strip()


def fetch_synced_lyrics(title, artist, duration=0.0):
    """
    Ищет синхронный текст (.lrc) в открытой базе LRCLIB (бесплатно, без API-ключей).
    Кэширует результат в памяти, чтобы не делать повторных запросов.
    """
    t = (title or "").strip()
    a = (artist or "").strip()
    if not t or is_placeholder_media_title(t, a) or is_voice_message_metadata(t, a):
        return []

    cache_key = (t.lower(), a.lower())
    with _LYRICS_LOCK:
        if cache_key in _LYRICS_CACHE:
            return _LYRICS_CACHE[cache_key]

    headers = {
        "User-Agent": "DotaOverlay/3.13 (https://github.com/pisun7175-bit/dota2-music-overlay)",
        "Accept": "application/json",
    }
    ctx = _https_ctx()
    parsed = []

    def _query_json(url):
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=4.5, context=ctx) as resp:
            return json.loads(resp.read().decode("utf-8", errors="ignore"))

    # 1. Точный запрос /api/get (если известен артист)
    if a:
        try:
            params = {"track_name": t, "artist_name": a}
            if duration and duration > 15:
                params["duration"] = int(round(duration))
            data = _query_json("https://lrclib.net/api/get?" + urllib.parse.urlencode(params))
            if isinstance(data, dict) and data.get("syncedLyrics"):
                parsed = parse_lrc_lines(data["syncedLyrics"])
        except Exception:
            pass

    # 2. Поиск /api/search (в том числе по очищенному от "(feat. ...)" названию и первому артисту)
    if not parsed:
        primary_artist = a.split(",")[0].strip() if a else ""
        queries = [(t, primary_artist)]
        ct = _clean_query_title(t)
        if ct and ct.lower() != t.lower():
            queries.append((ct, primary_artist))

        for qt, qa in queries:
            try:
                q_str = f"{qa} {qt}".strip() if qa else qt
                items = _query_json(
                    "https://lrclib.net/api/search?" + urllib.parse.urlencode({"q": q_str})
                )
                if isinstance(items, list):
                    synced_items = [it for it in items if isinstance(it, dict) and it.get("syncedLyrics")]
                    if synced_items:
                        if duration and duration > 15:
                            synced_items.sort(key=lambda it: abs(float(it.get("duration") or 0) - duration))
                        parsed = parse_lrc_lines(synced_items[0]["syncedLyrics"])
                        if parsed:
                            break
            except Exception:
                pass

    with _LYRICS_LOCK:
        if len(_LYRICS_CACHE) >= 80:
            _LYRICS_CACHE.pop(next(iter(_LYRICS_CACHE)))
        _LYRICS_CACHE[cache_key] = parsed
    return parsed

