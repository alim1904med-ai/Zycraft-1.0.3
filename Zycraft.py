"""
Zycraft — аккуратный лаунчер Minecraft Java Edition для Windows.

Установка:
    py -m pip install minecraft-launcher-lib

Запуск:
    py Zycraft.py

Вход выполняется через Ely.by; пароль не сохраняется.
Лаунчер не обходит лицензию и не хранит пароль Microsoft.
"""

import os
import sys
import shutil
import threading
import subprocess
import json
import uuid
import random
import urllib.request
import urllib.parse
import urllib.error
import ssl
import re
import base64
import ctypes
import ctypes.wintypes
import webbrowser

# Используем актуальный пакет корневых сертификатов, чтобы HTTPS работал
# и в собранном EXE, где системный CA bundle может быть недоступен.
try:
    import certifi
    ssl._create_default_https_context = lambda: ssl.create_default_context(cafile=certifi.where())
except ImportError:
    # Если certifi не установлен при запуске исходника, используем хранилище ОС.
    ssl._create_default_https_context = ssl.create_default_context


def _open_url_with_retry(request, timeout=90, attempts=4):
    """Открывает HTTPS-соединение с повторными попытками при сетевых сбоях."""
    last_error = None
    for attempt in range(attempts):
        try:
            return urllib.request.urlopen(request, timeout=timeout)
        except urllib.error.HTTPError as exc:
            # Повторяем только временные серверные ошибки.
            if exc.code not in (500, 502, 503, 504) or attempt == attempts - 1:
                raise
            last_error = exc
        except (urllib.error.URLError, TimeoutError, ConnectionError, ssl.SSLError) as exc:
            last_error = exc
            if attempt == attempts - 1:
                raise
        # 2, 4 и 8 секунд — даём сети время восстановиться.
        import time
        time.sleep(2 ** (attempt + 1))
    raise last_error


def _download_url(url, destination, timeout=120):
    """Скачивает файл с повторами и не оставляет частичный файл при сбое."""
    request = urllib.request.Request(
        url, headers={"User-Agent": "ZycraftLauncher/1.2"}
    )
    temporary = destination + ".part"
    try:
        with _open_url_with_retry(request, timeout=timeout) as response, open(temporary, "wb") as out:
            while True:
                chunk = response.read(1024 * 256)
                if not chunk:
                    break
                out.write(chunk)
        os.replace(temporary, destination)
    finally:
        try:
            if os.path.exists(temporary):
                os.remove(temporary)
        except OSError:
            pass



# Network resilience patch: default timeout and retries for requests-based APIs
# (including Fabric meta.fabricmc.net calls used by minecraft-launcher-lib).
try:
    import requests as _zy_requests
    _zy_original_request = _zy_requests.sessions.Session.request

    def _zy_request_with_retry(self, method, url, **kwargs):
        kwargs.setdefault("timeout", (15, 45))
        last_exc = None
        for attempt in range(3):
            try:
                return _zy_original_request(self, method, url, **kwargs)
            except (_zy_requests.exceptions.Timeout,
                    _zy_requests.exceptions.ConnectionError) as exc:
                last_exc = exc
                if attempt >= 2 or str(method).upper() not in ("GET", "HEAD"):
                    raise
                import time as _zy_time
                _zy_time.sleep(2 * (attempt + 1))
        raise last_exc

    _zy_requests.sessions.Session.request = _zy_request_with_retry
except ImportError:
    pass

import tkinter as tk
import io
from tkinter import ttk, messagebox, filedialog

try:
    from PIL import Image, ImageTk
except ImportError:
    Image = ImageTk = None

try:
    import minecraft_launcher_lib
except ImportError:
    minecraft_launcher_lib = None

def _base_minecraft_version(value):
    """Возвращает базовую версию Minecraft из vanilla- или loader-профиля."""
    value = str(value or "").strip()
    # Fabric/Quilt/NeoForge profile ids: fabric-loader-0.20.1-1.16.5
    match = re.match(r"^(?:fabric|quilt|neoforge)-.+?-(\d+\.\d+(?:\.\d+)?)$", value, re.I)
    if match:
        return match.group(1)
    # Forge ids may be either 1.16.5-forge-... or forge-...-1.16.5
    match = re.match(r"^(\d+\.\d+(?:\.\d+)?)-forge(?:-|$)", value, re.I)
    if match:
        return match.group(1)
    match = re.match(r"^forge-.+?-(\d+\.\d+(?:\.\d+)?)$", value, re.I)
    if match:
        return match.group(1)
    return value

def _dpapi_transform(data, protect=True):
    """Encrypt/decrypt small secrets with Windows DPAPI for the current user."""
    if os.name != "nt":
        raise OSError("Безопасное сохранение токена доступно только в Windows.")

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", ctypes.wintypes.DWORD),
                    ("pbData", ctypes.POINTER(ctypes.c_byte))]

    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    source_buffer = ctypes.create_string_buffer(data)
    source = DATA_BLOB(len(data), ctypes.cast(source_buffer, ctypes.POINTER(ctypes.c_byte)))
    destination = DATA_BLOB()
    if protect:
        ok = crypt32.CryptProtectData(
            ctypes.byref(source), "Zycraft account token", None, None, None, 0,
            ctypes.byref(destination)
        )
    else:
        ok = crypt32.CryptUnprotectData(
            ctypes.byref(source), None, None, None, None, 0,
            ctypes.byref(destination)
        )
    if not ok:
        raise ctypes.WinError()
    try:
        return ctypes.string_at(destination.pbData, destination.cbData)
    finally:
        kernel32.LocalFree(destination.pbData)


def _dpapi_protect(data):
    return _dpapi_transform(data, True)


def _dpapi_unprotect(data):
    return _dpapi_transform(data, False)


APP_NAME = "ZYCRAFT"
CONFIG_DIR = os.path.join(
    os.environ.get("APPDATA", os.path.expanduser("~")), ".zycraft"
)
SETTINGS_FILE = os.path.join(CONFIG_DIR, "settings.json")
GAME_DIR = os.path.join(
    os.environ.get("APPDATA", os.path.expanduser("~")), ".minecraft"
)
BG = "#15171B"
SIDEBAR = "#202329"
PANEL = "#292D34"
PANEL_2 = "#343942"
ACCENT = "#4D83D8"
ACCENT_HOVER = "#6598E8"
TEXT = "#E8EAF0"
MUTED = "#A5ABB5"
GREEN = "#64C99A"
RED = "#E07A82"


def _write_mod_log(message):
    """Сохраняет подробности установки модов для диагностики ошибок."""
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        log_path = os.path.join(CONFIG_DIR, "mod_installer.log")
        from datetime import datetime
        with open(log_path, "a", encoding="utf-8") as log:
            log.write(f"\n[{datetime.now().isoformat(timespec='seconds')}] {message}\n")
    except OSError:
        pass


class Zycraft(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_NAME)
        self.geometry("1080x700")
        self.minsize(900, 620)
        self.configure(bg=BG)

        self.versions = []
        self.installed_versions = set()
        self.account = None
        self.launch_profile = None
        self.busy = False
        self.selected_page = "Главная"
        self.ram_choice = "4096 МБ"
        self.version_choice = None
        self.theme_mode = "light"
        self._load_settings()
        self._apply_palette(self.theme_mode)
        self.loader_choice = "Vanilla"
        self.mod_results = []
        self.mod_icon_images = []
        self.mod_icon_data = {}
        self.selected_mod_index = None
        self.mod_installing = False

        self._setup_style()
        self._build_layout()
        self._set_status("Готов к работе")
        if minecraft_launcher_lib:
            self.refresh_versions()
        else:
            self._set_status("Нужно установить minecraft-launcher-lib")

    def _load_settings(self):
        """Восстанавливает сохранённые настройки при запуске лаунчера."""
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8") as file:
                settings = json.load(file)
            saved_theme = settings.get("theme_mode")
            if isinstance(saved_theme, str) and saved_theme.strip():
                self.theme_mode = saved_theme.strip()
            saved_ram = settings.get("ram_choice")
            if isinstance(saved_ram, str) and saved_ram.strip():
                self.ram_choice = saved_ram.strip()
            saved_version = settings.get("selected_version")
            if isinstance(saved_version, str) and saved_version.strip():
                self.version_choice = _base_minecraft_version(saved_version)
            saved_profile = settings.get("launch_profile")
            if isinstance(saved_profile, str) and saved_profile.strip():
                self.launch_profile = saved_profile.strip()
            encrypted_account = settings.get("account_dpapi")
            if encrypted_account:
                try:
                    raw = base64.b64decode(encrypted_account)
                    account_json = _dpapi_unprotect(raw)
                    account = json.loads(account_json.decode("utf-8"))
                    if all(account.get(k) for k in ("name", "id", "access_token", "client_token")):
                        self.account = account
                except Exception as exc:
                    _write_mod_log(f"ACCOUNT_RESTORE_ERROR {type(exc).__name__}: {exc}")
        except (OSError, json.JSONDecodeError, AttributeError, TypeError):
            pass

    def _save_settings(self):
        """Persist launcher settings using atomic replace."""
        try:
            os.makedirs(CONFIG_DIR, exist_ok=True)
            settings = {
                "selected_version": self.version_choice,
                "launch_profile": self.launch_profile,
                "ram_choice": self.ram_choice,
                "theme_mode": self.theme_mode,
            }
            if self.account:
                protected = _dpapi_protect(json.dumps(self.account).encode("utf-8"))
                settings["account_dpapi"] = base64.b64encode(protected).decode("ascii")
            tmp_path = SETTINGS_FILE + ".tmp"
            with open(tmp_path, "w", encoding="utf-8") as file:
                json.dump(settings, file, ensure_ascii=False, indent=2)
                file.flush()
                os.fsync(file.fileno())
            os.replace(tmp_path, SETTINGS_FILE)
        except (OSError, Exception):
            pass

    def _setup_style(self):
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(
            "Frost.TCombobox",
            fieldbackground=PANEL_2,
            background=PANEL_2,
            foreground=TEXT,
            arrowcolor=ACCENT,
            bordercolor=PANEL_2,
            lightcolor=PANEL_2,
            darkcolor=PANEL_2,
            padding=10,
        )
        style.map(
            "Frost.TCombobox",
            fieldbackground=[("readonly", PANEL_2)],
            foreground=[("readonly", TEXT)],
            selectbackground=[("readonly", PANEL_2)],
            selectforeground=[("readonly", TEXT)],
        )
        style.configure(
            "Frost.Horizontal.TProgressbar",
            troughcolor=PANEL_2,
            background=ACCENT,
            bordercolor=PANEL_2,
            lightcolor=ACCENT,
            darkcolor=ACCENT,
        )

    def _label(self, parent, text, size=10, color=TEXT, weight="normal"):
        return tk.Label(
            parent, text=text, bg=parent.cget("bg"), fg=color,
            font=("Segoe UI", size, weight), anchor="w"
        )

    def _card(self, parent, padx=20, pady=18):
        return tk.Frame(parent, bg=PANEL, padx=padx, pady=pady,
                        highlightthickness=1, highlightbackground="#E8E1F1")

    def _button(self, parent, text, command, primary=False, width=None):
        bg = ACCENT if primary else PANEL_2
        fg = "#FFFFFF" if primary else TEXT
        active = ACCENT_HOVER if primary else "#E8E1F1"
        btn = tk.Button(
            parent, text=text, command=command,
            bg=bg, fg=fg, activebackground=active, activeforeground=fg,
            relief="flat", bd=0, cursor="hand2",
            font=("Segoe UI", 10, "bold"), padx=16, pady=11,
            width=width
        )
        return btn

    def _build_layout(self):
        # Sidebar
        self.sidebar = tk.Frame(self, bg=SIDEBAR, width=175)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)

        brand = tk.Frame(self.sidebar, bg=SIDEBAR)
        brand.pack(fill="x", padx=16, pady=(18, 22))
        tk.Label(brand, text="❄", bg=SIDEBAR, fg=ACCENT,
                 font=("Segoe UI Symbol", 28)).pack(side="left")
        brand_text = tk.Frame(brand, bg=SIDEBAR)
        brand_text.pack(side="left", padx=(9, 0))
        tk.Label(brand_text, text="ZYCRAFT", bg=SIDEBAR, fg=TEXT,
                 font=("Segoe UI", 15, "bold")).pack(anchor="w")
        tk.Label(brand_text, text="MINECRAFT JAVA", bg=SIDEBAR, fg=MUTED,
                 font=("Segoe UI", 8, "bold")).pack(anchor="w")

        self.nav_buttons = {}
        main_nav = [("Главная", "▣"), ("Версии", "⚒"), ("Сервера", "▤"),
                    ("Моды", "▧"), ("Ресурс паки", "▤"), ("Новости", "▤"), ("Лента", "☷"), ("Кооператив", "♟"), ("Купить премиум", "◆")]
        for label, symbol in main_nav:
            btn = tk.Button(
                self.sidebar, text=f"  {symbol}    {label}",
                command=lambda page=label: self.show_page(page),
                bg=SIDEBAR, fg=TEXT if label == "Главная" else MUTED,
                activebackground=PANEL_2, activeforeground=TEXT,
                relief="flat", bd=0, anchor="w", cursor="hand2",
                font=("Segoe UI", 10, "bold"), padx=10, pady=9
            )
            btn.pack(fill="x", padx=5, pady=1)
            self.nav_buttons[label] = btn

        # Bottom pinned items, as in the reference launcher.
        bottom = tk.Frame(self.sidebar, bg=SIDEBAR)
        bottom.pack(side="bottom", fill="x")
        tk.Frame(bottom, bg="#111318", height=1).pack(fill="x", pady=(0, 5))
        for label, symbol in [("Аккаунты", "♟"), ("Настройки", "⚙")]:
            btn = tk.Button(
                bottom, text=f"  {symbol}    {label}",
                command=lambda page=label: self.show_page(page),
                bg=SIDEBAR, fg=MUTED, activebackground=PANEL_2,
                activeforeground=TEXT, relief="flat", bd=0, anchor="w",
                cursor="hand2", font=("Segoe UI", 9, "bold"), padx=10, pady=8
            )
            btn.pack(fill="x", padx=5, pady=1)
            self.nav_buttons[label] = btn

        # Main area
        self.main = tk.Frame(self, bg=BG)
        self.main.pack(side="left", fill="both", expand=True)
        self.topbar = tk.Frame(self.main, bg=BG)
        self.topbar.pack(fill="x", padx=30, pady=(24, 12))
        self.page_title = tk.Label(
            self.topbar, text="Главная", bg=BG, fg=TEXT,
            font=("Segoe UI", 22, "bold")
        )
        self.page_title.pack(side="left")
        self.account_badge = tk.Label(
            self.topbar, text="●  Не выполнен вход", bg=PANEL,
            fg=MUTED, padx=13, pady=8, font=("Segoe UI", 9, "bold")
        )
        self.account_badge.pack(side="right")

        self.content = tk.Frame(self.main, bg=BG)
        self.content.pack(fill="both", expand=True, padx=30, pady=(8, 15))

        # Animated rain layer: stays behind the page widgets.
        self.rain_canvas = tk.Canvas(
            self.content, bg=BG, bd=0, highlightthickness=0
        )
        self.rain_canvas.place(relx=0, rely=0, relwidth=1, relheight=1)
        self.rain_canvas.tk.call("lower", self.rain_canvas._w)
        self.rain_drops = []
        self.rain_canvas.bind("<Configure>", self._reset_rain)
        self.after(120, self._animate_rain)

        self.statusbar = tk.Frame(self.main, bg=SIDEBAR, height=34)
        self.statusbar.pack(side="bottom", fill="x")
        self.statusbar.pack_propagate(False)
        self.status_label = tk.Label(
            self.statusbar, text="Готов к работе", bg=SIDEBAR, fg=MUTED,
            font=("Segoe UI", 9), anchor="w"
        )
        self.status_label.pack(side="left", padx=18, fill="y")
        self.progress = ttk.Progressbar(
            self.statusbar, mode="indeterminate", length=125,
            style="Frost.Horizontal.TProgressbar"
        )
        self.progress.pack(side="right", padx=18, pady=9)

        self.show_page("Главная")

    def _clear_content(self):
        for child in self.content.winfo_children():
            if child is not self.rain_canvas:
                child.destroy()
        self.rain_canvas.tk.call("lower", self.rain_canvas._w)

    def _reset_rain(self, _event=None):
        """Creates a calm layer of softly drifting snow particles."""
        if not hasattr(self, "rain_canvas"):
            return
        width = max(self.rain_canvas.winfo_width(), 1)
        height = max(self.rain_canvas.winfo_height(), 1)
        self.rain_drops = [
            {
                "x": random.randint(0, width),
                "y": random.randint(-height, height),
                "size": random.choice((2, 3, 4, 5)),
                "speed": random.uniform(0.35, 1.15),
                "drift": random.uniform(-0.22, 0.22),
                "phase": random.choice((0, 1, 2, 3)),
            }
            for _ in range(max(38, width // 18))
        ]

    def _animate_rain(self):
        if not self.winfo_exists():
            return
        try:
            canvas = self.rain_canvas
            width = max(canvas.winfo_width(), 1)
            height = max(canvas.winfo_height(), 1)
            if not self.rain_drops:
                self._reset_rain()
            canvas.delete("rain")
            colors = ("#E5DDF0", "#E9E3F3", "#DCD3EB", "#F0EAF6")
            for flake in self.rain_drops:
                flake["x"] += flake["drift"]
                flake["y"] += flake["speed"]
                if flake["y"] > height + 8:
                    flake["x"] = random.randint(0, width)
                    flake["y"] = random.randint(-35, -8)
                if flake["x"] < -8:
                    flake["x"] = width + 5
                elif flake["x"] > width + 8:
                    flake["x"] = -5

                x, y, r = flake["x"], flake["y"], flake["size"]
                color = colors[flake["phase"]]
                canvas.create_oval(
                    x-r, y-r, x+r, y+r, fill=color, outline="",
                    tags="rain"
                )
                # Tiny star-like glints on a few larger flakes.
                if r >= 4 and flake["phase"] == 0:
                    canvas.create_line(x-2, y, x+2, y, fill="#D8CBEA", tags="rain")
                    canvas.create_line(x, y-2, x, y+2, fill="#D8CBEA", tags="rain")
            self.after(55, self._animate_rain)
        except tk.TclError:
            return

    def show_page(self, page):
        # Сохраняем выбранную версию до пересоздания виджетов страницы.
        if hasattr(self, "version_box"):
            try:
                if self.version_box.winfo_exists():
                    current_version = self.version_box.get().strip()
                    if current_version:
                        self.version_choice = current_version
                        self._save_settings()
            except tk.TclError:
                pass
        self.selected_page = page
        self.page_title.configure(text=page)
        for name, button in self.nav_buttons.items():
            button.configure(
                bg=PANEL_2 if name == page else SIDEBAR,
                fg=TEXT if name == page else MUTED
            )
        if self.account:
            self.account_badge.configure(
                text=f"●  {self.account['name']}", fg=GREEN
            )
        else:
            self.account_badge.configure(
                text="●  Не выполнен вход", fg=MUTED
            )
        self._clear_content()
        if page == "Главная":
            self._home_page()
        elif page == "Аккаунты":
            self._accounts_page()
        elif page == "Настройки":
            self._settings_page()
        elif page == "Новости":
            self._news_page()
        elif page == "Купить премиум":
            self._premium_page()
        elif page in ("Сервера", "Лента", "Кооператив"):
            self._coming_soon_page(page)
        elif page == "Версии":
            self._versions_page()
        elif page == "Моды":
            self._mods_page()
        elif page == "Шейдеры":
            self._shaders_page()
        elif page in ("Ресурспаки", "Ресурс паки"):
            self._resourcepack_catalog_page()
        else:
            self._settings_page()

    def _accounts_page(self):
        card = self._card(self.content)
        card.pack(fill="x")
        self._label(card, "АККАУНТ ELY.BY", 11, ACCENT, "bold").pack(anchor="w")
        if self.account:
            tk.Label(card, text=f"Вход выполнен: {self.account.get('name', '')}",
                     bg=PANEL, fg=GREEN, font=("Segoe UI", 11, "bold")).pack(anchor="w", pady=12)
            self._button(card, "Выйти из аккаунта", self.logout).pack(anchor="w")
            self._button(card, "Добавить вход Microsoft", self.microsoft_login_notice).pack(anchor="w", pady=(8, 0))
        else:
            tk.Label(card, text="Вход не выполнен", bg=PANEL, fg=MUTED,
                     font=("Segoe UI", 10)).pack(anchor="w", pady=12)
            self._button(card, "Войти через Ely.by", self.login, primary=True).pack(anchor="w")
            self._button(card, "Войти через Microsoft", self.microsoft_login_notice).pack(anchor="w", pady=(8, 0))
        self._label(card, "Пароль не сохраняется; токен аккаунта защищается средствами Windows.", 9, MUTED).pack(anchor="w", pady=(12, 0))

    def _premium_page(self):
        card = self._card(self.content, padx=26, pady=24)
        card.pack(fill="x", pady=(8, 0))
        self._label(card, "ZYCRAFT PREMIUM", 18, ACCENT, "bold").pack(anchor="w")
        self._label(card, "Расширь возможности Zycraft и поддержи развитие лаунчера.", 11, MUTED).pack(anchor="w", pady=(10, 18))
        tk.Label(card, text="50 ₽", bg=PANEL, fg=TEXT, font=("Segoe UI", 30, "bold")).pack(anchor="w", pady=(0, 12))
        benefits = tk.Frame(card, bg=PANEL)
        benefits.pack(fill="x", pady=(0, 18))
        for item in ("◆ Поддержка разработчика", "◆ Премиум-статус Zycraft", "◆ Оплата на внешнем сайте"):
            self._label(benefits, item, 11, TEXT).pack(anchor="w", pady=5)
        self._button(card, "КУПИТЬ — 50 ₽", self._open_premium_purchase, primary=True).pack(anchor="w")
        self._label(card, "Кнопка откроет страницу покупки в браузере.", 9, MUTED).pack(anchor="w", pady=(12, 0))

    def _open_premium_purchase(self):
        try:
            webbrowser.open("https://climb-fine-map.tilda.ws/")
        except Exception as exc:
            messagebox.showerror("Покупка Premium", f"Не удалось открыть страницу покупки: {exc}")

    def _news_page(self):
        card = self._card(self.content)
        card.pack(fill="x", pady=(8, 0))
        self._label(card, "ОТКРЫТАЯ БЕТА ВЕРСИЯ ЛАУНЧЕРА", 14, ACCENT, "bold").pack(anchor="w")
        self._label(card, "Zycraft открыт для тестирования!\\n\\n"
            "Это бета-версия лаунчера. Возможны ошибки, сбои и недоработанные разделы. "
            "Пожалуйста, сообщайте о проблемах, чтобы помочь улучшить лаунчер.\\n\\n"
            "Спасибо, что тестируете Zycraft!", 10, MUTED).pack(anchor="w", pady=(12, 0))

    def microsoft_login_notice(self):
        messagebox.showinfo("Microsoft вход",
            "Microsoft-вход требует зарегистрированного OAuth-приложения Microsoft/Xbox/Minecraft "
            "и безопасно настроенного OAuth redirect. В этой версии кнопка обозначает будущую интеграцию; "
            "она пока не выполняет вход и не запрашивает пароль.")

    def _coming_soon_page(self, page):
        card = self._card(self.content)
        card.pack(fill="x", pady=(8, 0))
        self._label(card, page.upper(), 13, ACCENT, "bold").pack(anchor="w")
        self._label(card, "Раздел добавлен в меню. Его функциональность будет подключена в следующих обновлениях.", 10, MUTED).pack(anchor="w", pady=(12, 0))

    def _home_page(self):
        # Screenshot-inspired home: wide Minecraft banner, featured pack cards,
        # and a compact persistent launch strip.
        self.content.configure(bg=BG)
        hero = tk.Frame(self.content, bg="#17191E", height=245)
        hero.pack(fill="x", pady=(0, 12))
        hero.pack_propagate(False)
        self.hero_image_ref = None
        try:
            base_dir = os.path.dirname(os.path.abspath(__file__))
            if getattr(sys, "frozen", False):
                base_dir = getattr(sys, "_MEIPASS", base_dir)
            hero_path = os.path.join(base_dir, "hero.webp")
            if Image and os.path.isfile(hero_path):
                im = Image.open(hero_path).convert("RGB")
                im.thumbnail((1200, 400), Image.Resampling.LANCZOS)
                self.hero_image_ref = ImageTk.PhotoImage(im)
                tk.Label(hero, image=self.hero_image_ref, bg="#17191E", bd=0).pack(fill="both", expand=True)
            else:
                tk.Label(hero, text="MINECRAFT  •  ТВОЁ ПРИКЛЮЧЕНИЕ", bg="#17191E", fg=TEXT,
                         font=("Segoe UI", 22, "bold")).pack(expand=True)
        except Exception:
            tk.Label(hero, text="MINECRAFT  •  ТВОЁ ПРИКЛЮЧЕНИЕ", bg="#17191E", fg=TEXT,
                     font=("Segoe UI", 22, "bold")).pack(expand=True)

        section = tk.Frame(self.content, bg=BG)
        section.pack(fill="both", expand=True, pady=(0, 8))
        heading = tk.Frame(section, bg=BG)
        heading.pack(fill="x", pady=(0, 9))
        self._label(heading, "▣  ПОПУЛЯРНЫЕ СБОРКИ", 11, TEXT, "bold").pack(side="left")
        self._label(heading, "MODRINTH  •  CURSEFORGE", 9, MUTED, "bold").pack(side="right")

        cards = tk.Frame(section, bg=BG)
        cards.pack(fill="both", expand=True)
        featured = [
            ("Fabric", "Fabulously Optimized", "Красивые графики, быстрая производительность и знакомый Minecraft."),
            ("Challenge", "Zombie Invade 100 Days", "Выживание, испытания и опасные ночи."),
            ("Adventure", "Cobblemon", "Приключение с покемонами в мире Minecraft."),
            ("Adventure", "Cobbleverse", "Исследуй мир и собирай новых существ."),
        ]
        for i, (tag, name, desc) in enumerate(featured):
            card = tk.Frame(cards, bg=PANEL, highlightthickness=1, highlightbackground="#3A3D45")
            card.pack(side="left", fill="both", expand=True, padx=(0 if i == 0 else 6, 0), pady=2)
            tag_lbl = tk.Label(card, text=tag, bg="#3B414A", fg=TEXT, font=("Segoe UI", 8, "bold"), padx=6, pady=3)
            tag_lbl.pack(anchor="nw", padx=8, pady=(8, 4))
            tk.Label(card, text=name, bg=PANEL, fg=TEXT, font=("Segoe UI", 10, "bold"),
                     wraplength=150, justify="left").pack(anchor="w", padx=9, pady=(8, 4))
            tk.Label(card, text=desc, bg=PANEL, fg=MUTED, font=("Segoe UI", 8),
                     wraplength=150, justify="left").pack(anchor="w", padx=9, pady=(0, 8))
            tk.Label(card, text="⬇   Популярная сборка", bg=PANEL, fg=GREEN,
                     font=("Segoe UI", 8, "bold")).pack(anchor="w", padx=9, pady=(0, 8))

        # Compact launch controls across the bottom, as in the reference image.
        launch_strip = tk.Frame(self.content, bg=SIDEBAR, padx=10, pady=8)
        launch_strip.pack(fill="x", side="bottom")
        version_group = tk.Frame(launch_strip, bg=SIDEBAR)
        version_group.pack(side="left", fill="y")
        tk.Label(version_group, text="Версия", bg=SIDEBAR, fg=MUTED,
                 font=("Segoe UI", 8, "bold")).pack(anchor="w")
        self.version_box = ttk.Combobox(version_group, state="readonly", style="Frost.TCombobox", width=18)
        self.version_box["values"] = self.versions
        if self.versions:
            if self.version_choice not in self.versions:
                self.version_choice = self.versions[0]
            self.version_box.set(self.version_choice)
        elif self.version_choice:
            self.version_box.set(self.version_choice)
        self.version_box.bind("<<ComboboxSelected>>", lambda _e: (setattr(self, "version_choice", self.version_box.get().strip()), self._save_settings()))
        self.version_box.pack(anchor="w", pady=(3, 0))

        options = tk.Frame(launch_strip, bg=SIDEBAR)
        options.pack(side="left", padx=12)
        tk.Label(options, text="Загрузчик", bg=SIDEBAR, fg=MUTED, font=("Segoe UI", 8, "bold")).pack(anchor="w")
        self.loader_var = tk.StringVar(value=self.loader_choice)
        self.loader_box = ttk.Combobox(options, textvariable=self.loader_var, state="readonly", values=["Vanilla", "Fabric", "Forge", "OptiFine (установщик .jar)"], style="Frost.TCombobox", width=17)
        self.loader_box.pack(anchor="w", pady=(3, 0))
        self.loader_box.bind("<<ComboboxSelected>>", lambda _e: setattr(self, "loader_choice", self.loader_var.get()))
        ram_frame = tk.Frame(launch_strip, bg=SIDEBAR)
        ram_frame.pack(side="left", padx=(0, 10))
        tk.Label(ram_frame, text="RAM", bg=SIDEBAR, fg=MUTED, font=("Segoe UI", 8, "bold")).pack(anchor="w")
        self.ram_var = tk.StringVar(value=self.ram_choice)
        self.ram_box = ttk.Combobox(ram_frame, textvariable=self.ram_var, state="readonly", values=["2048 МБ", "3072 МБ", "4096 МБ", "6144 МБ", "8192 МБ", "10240 МБ", "12288 МБ", "16384 МБ"], style="Frost.TCombobox", width=10)
        self.ram_box.pack(anchor="w", pady=(3, 0))
        self.ram_box.bind("<<ComboboxSelected>>", lambda _e: self._save_ram_choice())

        play_area = tk.Frame(launch_strip, bg=SIDEBAR)
        play_area.pack(side="right", fill="y", padx=(8, 4))
        self.play_button = self._button(play_area, "▶   ИГРАТЬ", self.launch_game, primary=True)
        self.play_button.configure(font=("Segoe UI", 13, "bold"), padx=30, pady=14)
        self.play_button.pack(fill="y")
        self._button(play_area, "Установить / обновить", self.install_version).pack(fill="x", pady=(4, 0))

    def _versions_page(self):
        card = self._card(self.content)
        card.pack(fill="both", expand=True)
        self._label(card, "УСТАНОВЛЕННЫЕ ВЕРСИИ", 9, ACCENT, "bold").pack(
            anchor="w"
        )
        self._label(
            card, "Полный список версий из манифеста Mojang: релизы, снапшоты и старые версии. ✓ — уже установлена.",
            10, MUTED
        ).pack(anchor="w", pady=(8, 18))
        self.versions_list = tk.Listbox(
            card, bg=PANEL_2, fg=TEXT, selectbackground="#C8B7E5",
            selectforeground="#514A60", relief="flat", bd=0,
            font=("Segoe UI", 11), height=12,
            highlightthickness=0, activestyle="none"
        )
        self.versions_list.pack(fill="both", expand=True)
        for version in self.versions:
            marker = "  ✓" if version in self.installed_versions else ""
            self.versions_list.insert("end", f"   {version}{marker}")
        actions = tk.Frame(card, bg=PANEL)
        actions.pack(fill="x", pady=(15, 0))
        self._button(actions, "Обновить список", self.refresh_versions).pack(
            side="left"
        )
        self._button(actions, "Установить выбранную", self.install_version,
                     primary=True).pack(side="right")

    def _save_ram_choice(self, _event=None):
        value = getattr(self, "settings_ram_var", None)
        if value is not None:
            self.ram_choice = value.get()
        elif hasattr(self, "ram_var"):
            self.ram_choice = self.ram_var.get()
        if hasattr(self, "ram_var"):
            self.ram_var.set(self.ram_choice)
        self._save_settings()
        self._set_status(f"Выделение памяти: {self.ram_choice}")

    def _settings_page(self):
        card = self._card(self.content)
        card.pack(fill="x")
        self._label(card, "ПАПКА MINECRAFT", 9, ACCENT, "bold").pack(anchor="w")
        tk.Label(card, text=GAME_DIR, bg=PANEL, fg=TEXT,
                 font=("Segoe UI", 10), wraplength=650,
                 justify="left").pack(anchor="w", pady=(10, 5))
        self._label(card, "ОПЕРАТИВНАЯ ПАМЯТЬ MINECRAFT", 9, ACCENT, "bold").pack(anchor="w", pady=(18, 0))
        self._label(card, "Выбери объём RAM, который будет выделяться игре при запуске.", 9, MUTED).pack(anchor="w", pady=(7, 10))
        ram_row = tk.Frame(card, bg=PANEL)
        ram_row.pack(anchor="w")
        self.settings_ram_var = tk.StringVar(value=self.ram_choice)
        self.settings_ram_box = ttk.Combobox(
            ram_row, textvariable=self.settings_ram_var, state="readonly",
            values=["2048 МБ", "3072 МБ", "4096 МБ", "6144 МБ", "8192 МБ", "10240 МБ", "12288 МБ", "16384 МБ"],
            style="Frost.TCombobox", width=12
        )
        self.settings_ram_box.pack(side="left")
        self.settings_ram_box.bind("<<ComboboxSelected>>", self._save_ram_choice)
        self._button(ram_row, "Сохранить RAM", self._save_ram_choice, primary=True).pack(side="left", padx=10)

        theme_card = self._card(self.content)
        theme_card.pack(fill="x", pady=(14, 0))
        self._label(theme_card, "ТЕМА ОФОРМЛЕНИЯ", 9, ACCENT, "bold").pack(anchor="w")
        self._label(theme_card, "Выбери тему оформления лаунчера.", 9, MUTED).pack(
            anchor="w", pady=(7, 12)
        )
        theme_row = tk.Frame(theme_card, bg=PANEL)
        theme_row.pack(anchor="w")
        for theme_name, theme_key in [("🎄 Новогодняя", "christmas"),
                                      ("🎃 Хэллоуинская", "halloween"),
                                      ("🍂 Осенняя", "autumn"),
                                      ("☾ Темная", "dark"),
                                      ("☀ Светлая", "light")]:
            self._button(theme_row, theme_name, lambda mode=theme_key: self.set_theme(mode),
                         primary=self.theme_mode == theme_key).pack(side="left", padx=(0, 7), pady=4)

        info = self._card(self.content)
        info.pack(fill="x", pady=14)
        self._label(info, "О программе", 12, TEXT, "bold").pack(anchor="w")
        tk.Label(
            info,
            text="Zycraft — неофициальный удобный интерфейс для Minecraft Java. "
                 "Для игры нужна лицензия Minecraft и официальный вход Microsoft. "
                 "Лаунчер не запрашивает и не сохраняет пароль.",
            bg=PANEL, fg=MUTED, font=("Segoe UI", 9),
            wraplength=680, justify="left"
        ).pack(anchor="w", pady=(9, 0))

    def _apply_palette(self, mode):
        global BG, SIDEBAR, PANEL, PANEL_2, ACCENT, ACCENT_HOVER, TEXT, MUTED, GREEN, RED
        palettes = {
            "light": ("#F8F6FC", "#F0ECF7", "#FFFFFF", "#F2EEF8", "#B39DDB", "#C7B6E8", "#514A60", "#958CA5", "#79BFA6", "#D9829A"),
            "dark": ("#171522", "#201D2D", "#292538", "#353047", "#C7A9F4", "#D8C4F8", "#F5F0FA", "#B8AEC7", "#83D6B2", "#F08FA5"),
            "christmas": ("#14251D", "#102018", "#1C3328", "#284536", "#D64B4B", "#E66B6B", "#F4FFF7", "#B9D2C1", "#83D6B2", "#F08FA5"),
            "halloween": ("#21172A", "#19121F", "#2B2034", "#3A2A45", "#F28C28", "#FFAA50", "#FFF4E8", "#C6B3CC", "#9DD6A8", "#F08FA5"),
            "autumn": ("#2B2119", "#241A14", "#35271D", "#473426", "#C77732", "#E08D48", "#FFF3E5", "#CDB9A5", "#9DBB83", "#D9829A")
        }
        BG, SIDEBAR, PANEL, PANEL_2, ACCENT, ACCENT_HOVER, TEXT, MUTED, GREEN, RED = palettes.get(mode, palettes["light"])

    def set_theme(self, mode):
        if mode not in ("light", "dark", "christmas", "halloween", "autumn"):
            return
        self.theme_mode = mode
        self._apply_palette(mode)
        self._save_settings()
        for child in self.winfo_children():
            child.destroy()
        self.configure(bg=BG)
        self._setup_style()
        self._build_layout()
        names = {"light":"Светлая", "dark":"Тёмная", "christmas":"Новогодняя",
                 "halloween":"Хэллоуинская", "autumn":"Осенняя"}
        self._set_status(f"Тема «{names[mode]}» включена")

    def _shaders_page(self):
        """Install shader packs into the Minecraft root shaderpacks directory."""
        card = self._card(self.content, 22, 20)
        card.pack(fill="both", expand=True)
        self._label(card, "УСТАНОВКА ШЕЙДЕРОВ", 9, ACCENT, "bold").pack(anchor="w")
        self._label(
            card,
            "Выбери ZIP-архив шейдера или папку с файлами шейдера. "
            "Zycraft скопирует их в папку shaderpacks выбранной игровой директории.",
            10, MUTED
        ).pack(anchor="w", pady=(8, 18))

        destination = os.path.join(GAME_DIR, "shaderpacks")
        path_box = tk.Frame(card, bg=PANEL_2, padx=13, pady=12)
        path_box.pack(fill="x", pady=(0, 16))
        self._label(path_box, "ПАПКА УСТАНОВКИ", 8, MUTED, "bold").pack(anchor="w")
        tk.Label(
            path_box, text=destination, bg=PANEL_2, fg=TEXT,
            font=("Segoe UI", 9), anchor="w", justify="left", wraplength=650
        ).pack(anchor="w", pady=(5, 0))

        self._button(
            card, "Выбрать ZIP-файл шейдера", self._install_shader_zip, primary=True
        ).pack(anchor="w", pady=(0, 10))
        self._button(
            card, "Выбрать папку шейдера", self._install_shader_folder
        ).pack(anchor="w", pady=(0, 10))
        self._button(
            card, "Открыть папку shaderpacks", self._open_shaderpacks_folder
        ).pack(anchor="w", pady=(0, 18))

        self.shader_status = self._label(
            card, "Поддерживаются ZIP-архивы шейдеров и распакованные папки.", 9, MUTED
        )
        self.shader_status.pack(anchor="w")
        self._label(
            card,
            "Важно: для работы шейдеров в игре должен быть установлен Iris или OptiFine. "
            "Сам лаунчер устанавливает файлы шейдера, но не включает поддержку шейдеров в Minecraft.",
            9, MUTED
        ).pack(anchor="w", side="bottom", pady=(18, 0))

    def _shaderpacks_dir(self):
        return os.path.join(GAME_DIR, "shaderpacks")

    def _install_shader_zip(self):
        source = filedialog.askopenfilename(
            title="Выбери ZIP-архив шейдера",
            filetypes=[("Архивы шейдеров", "*.zip"), ("Все файлы", "*.*")]
        )
        if not source:
            return
        try:
            os.makedirs(self._shaderpacks_dir(), exist_ok=True)
            filename = os.path.basename(source)
            destination = os.path.join(self._shaderpacks_dir(), filename)
            if os.path.abspath(source) != os.path.abspath(destination):
                shutil.copy2(source, destination)
            self.shader_status.configure(
                text=f"Шейдер сохранён: {filename}", fg=GREEN
            )
            self._set_status("Шейдер установлен в папку shaderpacks")
            messagebox.showinfo(
                "Шейдер установлен",
                f"Файл скопирован в папку шейдеров Minecraft:\n{destination}\n\n"
                "Перезапусти игру и выбери шейдер в настройках графики."
            )
        except OSError as exc:
            self.shader_status.configure(text=f"Ошибка установки: {exc}", fg=RED)
            messagebox.showerror("Не удалось установить шейдер", str(exc))

    def _install_shader_folder(self):
        source = filedialog.askdirectory(title="Выбери распакованную папку шейдера")
        if not source:
            return
        try:
            os.makedirs(self._shaderpacks_dir(), exist_ok=True)
            folder_name = os.path.basename(os.path.normpath(source))
            destination = os.path.join(self._shaderpacks_dir(), folder_name)
            if os.path.abspath(source) != os.path.abspath(destination):
                if os.path.exists(destination):
                    shutil.rmtree(destination)
                shutil.copytree(source, destination)
            self.shader_status.configure(
                text=f"Папка шейдера скопирована: {folder_name}", fg=GREEN
            )
            self._set_status("Папка шейдера установлена")
            messagebox.showinfo(
                "Шейдер установлен",
                f"Папка скопирована сюда:\n{destination}\n\n"
                "Перезапусти игру и выбери шейдер в настройках графики."
            )
        except OSError as exc:
            self.shader_status.configure(text=f"Ошибка установки: {exc}", fg=RED)
            messagebox.showerror("Не удалось установить шейдер", str(exc))

    def _open_shaderpacks_folder(self):
        try:
            folder = self._shaderpacks_dir()
            os.makedirs(folder, exist_ok=True)
            if os.name == "nt":
                os.startfile(folder)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", folder])
            else:
                subprocess.Popen(["xdg-open", folder])
        except OSError as exc:
            messagebox.showerror("Не удалось открыть папку", str(exc))

    def _resourcepacks_page(self):
        """Install resource packs into the Minecraft root resourcepacks directory."""
        card = self._card(self.content, 22, 20)
        card.pack(fill="both", expand=True)
        self._label(card, "УСТАНОВКА РЕСУРСПАКОВ", 9, ACCENT, "bold").pack(anchor="w")
        self._label(
            card,
            "Выбери ZIP-архив ресурспака или распакованную папку. "
            "Файлы будут скопированы в папку resourcepacks корневой директории Minecraft.",
            10, MUTED
        ).pack(anchor="w", pady=(8, 18))

        destination = self._resourcepacks_dir()
        path_box = tk.Frame(card, bg=PANEL_2, padx=13, pady=12)
        path_box.pack(fill="x", pady=(0, 16))
        self._label(path_box, "ПАПКА УСТАНОВКИ", 8, MUTED, "bold").pack(anchor="w")
        tk.Label(
            path_box, text=destination, bg=PANEL_2, fg=TEXT,
            font=("Segoe UI", 9), anchor="w", justify="left", wraplength=650
        ).pack(anchor="w", pady=(5, 0))

        self._button(
            card, "Выбрать ZIP-файл ресурспака", self._install_resourcepack_zip,
            primary=True
        ).pack(anchor="w", pady=(0, 10))
        self._button(
            card, "Выбрать папку ресурспака", self._install_resourcepack_folder
        ).pack(anchor="w", pady=(0, 10))
        self._button(
            card, "Открыть папку resourcepacks", self._open_resourcepacks_folder
        ).pack(anchor="w", pady=(0, 18))

        self.resourcepack_status = self._label(
            card, "Ресурспаки появятся в меню «Наборы ресурсов» внутри Minecraft.", 9, MUTED
        )
        self.resourcepack_status.pack(anchor="w")
        self._label(
            card,
            "Важно: ZIP-архив должен содержать pack.mcmeta на верхнем уровне архива "
            "или внутри одной папки. Учитывай совместимость ресурспака с версией Minecraft.",
            9, MUTED
        ).pack(anchor="w", side="bottom", pady=(18, 0))

    def _resourcepack_catalog_page(self):
        """Browse and install resource packs from Modrinth's public catalog."""
        card = self._card(self.content, 18, 16)
        card.pack(fill="both", expand=True)
        self._label(card, "КАТАЛОГ РЕСУРС-ПАКОВ", 9, ACCENT, "bold").pack(anchor="w")
        self._label(card, "Подборка ресурс-паков из Modrinth. Нажми «Скачать», чтобы установить в Minecraft.", 9, MUTED).pack(anchor="w", pady=(7, 12))
        row = tk.Frame(card, bg=PANEL)
        row.pack(fill="x", pady=(0, 10))
        self.resource_search_var = tk.StringVar(value="")
        entry = ttk.Entry(row, textvariable=self.resource_search_var, width=35)
        entry.pack(side="left", padx=(0, 8))
        self._button(row, "Поиск", self._load_resourcepack_catalog, primary=True).pack(side="left")
        self._button(row, "Популярные", lambda: (self.resource_search_var.set(""), self._load_resourcepack_catalog())).pack(side="left", padx=8)
        list_frame = tk.Frame(card, bg=PANEL)
        list_frame.pack(fill="both", expand=True)
        canvas = tk.Canvas(list_frame, bg=PANEL, bd=0, highlightthickness=0)
        scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=canvas.yview)
        self.resourcepack_list = tk.Frame(canvas, bg=PANEL)
        self.resourcepack_list.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=self.resourcepack_list, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self.resourcepack_catalog_status = self._label(card, "Загрузка каталога...", 9, MUTED)
        self.resourcepack_catalog_status.pack(anchor="w", pady=(8, 0))
        self._load_resourcepack_catalog()

    def _load_resourcepack_catalog(self):
        if not hasattr(self, "resourcepack_list"):
            return
        for child in self.resourcepack_list.winfo_children():
            child.destroy()
        self.resourcepack_catalog_status.configure(text="Ищем ресурс-паки на Modrinth...")
        query = self.resource_search_var.get().strip() if hasattr(self, "resource_search_var") else ""
        def task():
            try:
                facets = urllib.parse.quote(json.dumps([["project_type:resourcepack"]]))
                url = "https://api.modrinth.com/v2/search?limit=20&index=downloads" + ("&query=" + urllib.parse.quote(query) if query else "") + "&facets=" + facets
                req = urllib.request.Request(url, headers={"User-Agent": "Zycraft/1.0 (resource pack catalog)"})
                with urllib.request.urlopen(req, timeout=25) as response:
                    hits = json.loads(response.read().decode("utf-8")).get("hits", [])
                self.after(0, lambda: self._display_resourcepack_results(hits))
            except Exception as exc:
                error_text = str(exc)
                self.after(0, lambda msg=error_text: self.resourcepack_catalog_status.configure(text=f"Каталог недоступен: {msg}"))
        threading.Thread(target=task, daemon=True).start()

    def _display_resourcepack_results(self, hits):
        for child in self.resourcepack_list.winfo_children():
            child.destroy()
        if not hits:
            self.resourcepack_catalog_status.configure(text="Ничего не найдено. Попробуй другое название.")
            return
        for hit in hits:
            name = hit.get("title", "Resource pack")
            desc = hit.get("description", "")
            slug = hit.get("slug", "")
            project_id = hit.get("project_id", "")
            item = tk.Frame(self.resourcepack_list, bg=PANEL_2, padx=12, pady=10)
            item.pack(fill="x", pady=5)
            tk.Label(item, text=name, bg=PANEL_2, fg=TEXT, font=("Segoe UI", 11, "bold")).pack(anchor="w")
            tk.Label(item, text=desc, bg=PANEL_2, fg=MUTED, font=("Segoe UI", 9), wraplength=680, justify="left").pack(anchor="w", pady=(4, 6))
            tk.Label(item, text=f"Загрузок: {hit.get('downloads', 0):,}  •  Modrinth", bg=PANEL_2, fg=MUTED, font=("Segoe UI", 8)).pack(anchor="w")
            self._button(item, "Скачать и установить", lambda pid=project_id, pname=name: self._download_catalog_resourcepack(pid, pname), primary=True).pack(anchor="w", pady=(8, 0))
        self.resourcepack_catalog_status.configure(text=f"Найдено: {len(hits)} ресурс-паков")

    def _download_catalog_resourcepack(self, project_id, project_name):
        def task():
            try:
                req = urllib.request.Request(f"https://api.modrinth.com/v2/project/{project_id}/version", headers={"User-Agent": "Zycraft/1.0 (resource pack catalog)"})
                with urllib.request.urlopen(req, timeout=25) as response:
                    versions = json.loads(response.read().decode("utf-8"))
                pack_versions = [v for v in versions if v.get("files")]
                if not pack_versions:
                    raise RuntimeError("У проекта нет доступного файла.")
                fileinfo = next((f for f in pack_versions[0]["files"] if f.get("primary")), pack_versions[0]["files"][0])
                filename = os.path.basename(fileinfo.get("filename", project_name + ".zip"))
                if not filename.lower().endswith(".zip"):
                    filename += ".zip"
                dest = os.path.join(self._resourcepacks_dir(), filename)
                os.makedirs(self._resourcepacks_dir(), exist_ok=True)
                _download_url(fileinfo["url"], dest, timeout=180)
                self.after(0, lambda: self.resourcepack_catalog_status.configure(text=f"Установлено: {filename}"))
                self.after(0, lambda: self._set_status("Ресурс-пак установлен"))
            except Exception as exc:
                error_text = str(exc)
                self.after(0, lambda msg=error_text: self.resourcepack_catalog_status.configure(text=f"Ошибка скачивания: {msg}"))
        threading.Thread(target=task, daemon=True).start()

    def _resourcepacks_dir(self):
        return os.path.join(GAME_DIR, "resourcepacks")

    def _install_resourcepack_zip(self):
        source = filedialog.askopenfilename(
            title="Выбери ZIP-архив ресурспака",
            filetypes=[("Архивы ресурспаков", "*.zip"), ("Все файлы", "*.*")]
        )
        if not source:
            return
        try:
            import zipfile
            with zipfile.ZipFile(source, "r") as archive:
                names = [n for n in archive.namelist() if not n.endswith("/")]
                if not any(n == "pack.mcmeta" or n.endswith("/pack.mcmeta") for n in names):
                    raise ValueError("В архиве не найден pack.mcmeta. Это может быть не ресурспак.")
            os.makedirs(self._resourcepacks_dir(), exist_ok=True)
            filename = os.path.basename(source)
            destination = os.path.join(self._resourcepacks_dir(), filename)
            if os.path.abspath(source) != os.path.abspath(destination):
                shutil.copy2(source, destination)
            self.resourcepack_status.configure(
                text=f"Ресурспак установлен: {filename}", fg=GREEN
            )
            self._set_status("Ресурспак установлен")
            messagebox.showinfo(
                "Ресурспак установлен",
                f"Архив скопирован сюда:\\n{destination}\\n\\n"
                "Открой Minecraft → Настройки → Наборы ресурсов, чтобы включить его."
            )
        except (OSError, ValueError, zipfile.BadZipFile) as exc:
            self.resourcepack_status.configure(text=f"Ошибка установки: {exc}", fg=RED)
            messagebox.showerror("Не удалось установить ресурспак", str(exc))

    def _install_resourcepack_folder(self):
        source = filedialog.askdirectory(title="Выбери распакованную папку ресурспака")
        if not source:
            return
        try:
            if not os.path.isfile(os.path.join(source, "pack.mcmeta")):
                # Разрешаем выбрать папку, внутри которой лежит единственная папка пака.
                children = [os.path.join(source, name) for name in os.listdir(source)]
                nested = [p for p in children if os.path.isdir(p) and
                          os.path.isfile(os.path.join(p, "pack.mcmeta"))]
                if len(nested) == 1:
                    source = nested[0]
                else:
                    raise ValueError("В выбранной папке не найден pack.mcmeta.")
            os.makedirs(self._resourcepacks_dir(), exist_ok=True)
            folder_name = os.path.basename(os.path.normpath(source))
            destination = os.path.join(self._resourcepacks_dir(), folder_name)
            if os.path.abspath(source) != os.path.abspath(destination):
                if os.path.exists(destination):
                    shutil.rmtree(destination)
                shutil.copytree(source, destination)
            self.resourcepack_status.configure(
                text=f"Ресурспак установлен: {folder_name}", fg=GREEN
            )
            self._set_status("Ресурспак установлен")
            messagebox.showinfo(
                "Ресурспак установлен",
                f"Папка скопирована сюда:\\n{destination}\\n\\n"
                "Открой Minecraft → Настройки → Наборы ресурсов, чтобы включить его."
            )
        except (OSError, ValueError) as exc:
            self.resourcepack_status.configure(text=f"Ошибка установки: {exc}", fg=RED)
            messagebox.showerror("Не удалось установить ресурспак", str(exc))

    def _open_resourcepacks_folder(self):
        try:
            folder = self._resourcepacks_dir()
            os.makedirs(folder, exist_ok=True)
            if os.name == "nt":
                os.startfile(folder)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", folder])
            else:
                subprocess.Popen(["xdg-open", folder])
        except OSError as exc:
            messagebox.showerror("Не удалось открыть папку", str(exc))

    def _mods_page(self):
        card = self._card(self.content, 20, 16)
        card.pack(fill="both", expand=True)
        self._label(card, "КАТАЛОГ MODRINTH", 9, ACCENT, "bold").pack(anchor="w")
        self._label(
            card,
            "Моды с иконками, кратким описанием и быстрым выбором. "
            "Установка проверяет совместимость с выбранной версией Minecraft и загрузчиком.",
            9, MUTED
        ).pack(anchor="w", pady=(6, 12))

        search_row = tk.Frame(card, bg=PANEL)
        search_row.pack(fill="x")
        self.mod_search_var = tk.StringVar()
        self.mod_search_entry = tk.Entry(
            search_row, textvariable=self.mod_search_var, bg=PANEL_2, fg=TEXT,
            insertbackground=TEXT, relief="flat", font=("Segoe UI", 10)
        )
        self.mod_search_entry.pack(side="left", fill="x", expand=True, ipady=10, padx=(0, 8))
        self.mod_search_entry.bind("<Return>", lambda _event: self.search_mods())
        self._button(search_row, "⌕  Поиск", self.search_mods, primary=True).pack(side="right")

        filters = tk.Frame(card, bg=PANEL)
        filters.pack(fill="x", pady=(10, 10))
        self._label(filters, "Загрузчик", 9, TEXT, "bold").pack(side="left", padx=(0, 7))
        self.mod_loader_var = tk.StringVar(value="fabric")
        self.mod_loader_box = ttk.Combobox(
            filters, textvariable=self.mod_loader_var, state="readonly",
            values=["fabric", "forge", "neoforge", "quilt"], width=12,
            style="Frost.TCombobox"
        )
        self.mod_loader_box.pack(side="left")
        self.mod_loader_box.bind("<<ComboboxSelected>>", lambda _event: self.search_mods())
        self.mod_sort_var = tk.StringVar(value="Популярные")
        self.mod_sort_box = ttk.Combobox(
            filters, textvariable=self.mod_sort_var, state="readonly",
            values=["Популярные", "Недавно обновлены"], width=18,
            style="Frost.TCombobox"
        )
        self.mod_sort_box.pack(side="right")
        self.mod_sort_box.bind("<<ComboboxSelected>>", lambda _event: self.search_mods())
        self._label(filters, "Сортировка", 9, TEXT, "bold").pack(side="right", padx=(0, 7))

        self.mod_results_label = self._label(card, "Введите название мода для поиска.", 9, MUTED)
        self.mod_results_label.pack(anchor="w", pady=(0, 8))

        list_frame = tk.Frame(card, bg=PANEL)
        list_frame.pack(fill="both", expand=True)
        self.mods_canvas = tk.Canvas(list_frame, bg=PANEL, bd=0, highlightthickness=0)
        scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=self.mods_canvas.yview)
        self.mods_canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.mods_canvas.pack(side="left", fill="both", expand=True)
        self.mods_cards = tk.Frame(self.mods_canvas, bg=PANEL)
        self.mods_canvas_window = self.mods_canvas.create_window(
            (0, 0), window=self.mods_cards, anchor="nw"
        )
        self.mods_cards.bind(
            "<Configure>",
            lambda _event: self.mods_canvas.configure(
                scrollregion=self.mods_canvas.bbox("all")
            )
        )
        self.mods_canvas.bind(
            "<Configure>",
            lambda event: self.mods_canvas.itemconfigure(
                self.mods_canvas_window, width=event.width
            )
        )
        self.mods_canvas.bind_all("<MouseWheel>", self._mods_mousewheel)

        self.mod_description = tk.Label(
            card, text="Выбери мод в каталоге, чтобы увидеть подробности.",
            bg=PANEL, fg=MUTED, font=("Segoe UI", 9),
            wraplength=680, justify="left", anchor="w"
        )
        self.mod_description.pack(fill="x", pady=(10, 7))
        self.install_mod_button = self._button(
            card, "↓  Установить выбранный мод", self.install_selected_mod, primary=True
        )
        self.install_mod_button.pack(anchor="e")

    def _mods_mousewheel(self, event):
        if hasattr(self, "mods_canvas") and self.mods_canvas.winfo_exists():
            self.mods_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def _render_mod_cards(self, icon_data=None):
        for child in self.mods_cards.winfo_children():
            child.destroy()
        self.mod_icon_images = []
        if not self.mod_results:
            tk.Label(
                self.mods_cards, text="Ничего не найдено. Попробуйте изменить запрос.",
                bg=PANEL, fg=MUTED, font=("Segoe UI", 10), pady=22
            ).pack(fill="x")
            return

        for index, hit in enumerate(self.mod_results):
            card = tk.Frame(
                self.mods_cards, bg=PANEL_2, padx=10, pady=10,
                highlightthickness=1, highlightbackground="#E8E1F1"
            )
            card.pack(fill="x", pady=(0, 7))
            icon_label = tk.Label(
                card, text="✦", bg="#E7DDF4", fg=ACCENT,
                font=("Segoe UI Symbol", 22), width=3, height=2
            )
            icon_label.pack(side="left", padx=(0, 11))
            data = (icon_data or {}).get(index)
            if data and Image is not None:
                try:
                    image = Image.open(io.BytesIO(data)).convert("RGBA")
                    image.thumbnail((54, 54))
                    photo = ImageTk.PhotoImage(image)
                    self.mod_icon_images.append(photo)
                    icon_label.configure(image=photo, text="", bg=PANEL_2, width=54, height=54)
                except Exception:
                    pass

            text_frame = tk.Frame(card, bg=PANEL_2)
            text_frame.pack(side="left", fill="both", expand=True)
            title = hit.get("title") or hit.get("slug") or "Без названия"
            tk.Label(
                text_frame, text=title, bg=PANEL_2, fg=TEXT,
                font=("Segoe UI", 10, "bold"), anchor="w"
            ).pack(fill="x")
            desc = hit.get("description") or "Описание не указано."
            tk.Label(
                text_frame, text=desc, bg=PANEL_2, fg=MUTED,
                font=("Segoe UI", 8), anchor="w", justify="left",
                wraplength=490
            ).pack(fill="x", pady=(3, 4))
            tk.Label(
                text_frame,
                text=f"⬇ {hit.get('downloads', 0):,} загрузок   ·   {', '.join(hit.get('categories', [])[:2]) or 'Мод'}",
                bg=PANEL_2, fg=ACCENT, font=("Segoe UI", 8, "bold"), anchor="w"
            ).pack(fill="x")
            select_btn = tk.Button(
                card, text="Выбрать", command=lambda i=index: self._select_mod(i),
                bg=ACCENT if index == self.selected_mod_index else PANEL,
                fg="#FFFFFF" if index == self.selected_mod_index else TEXT,
                activebackground=ACCENT_HOVER, relief="flat", bd=0,
                cursor="hand2", font=("Segoe UI", 8, "bold"), padx=10, pady=7
            )
            select_btn.pack(side="right", padx=(8, 0))
            card.bind("<Button-1>", lambda _event, i=index: self._select_mod(i))
            text_frame.bind("<Button-1>", lambda _event, i=index: self._select_mod(i))
            icon_label.bind("<Button-1>", lambda _event, i=index: self._select_mod(i))

    def _select_mod(self, index):
        if not 0 <= index < len(self.mod_results):
            return
        self.selected_mod_index = index
        hit = self.mod_results[index]
        description = hit.get("description") or "Описание отсутствует."
        self.mod_description.configure(
            text=f"{hit.get('title', 'Мод')} — {description}\n"
                 f"Автор: {hit.get('author', 'не указан')}  ·  "
                 f"Загрузки: {hit.get('downloads', 0):,}\n"
                 f"Modrinth: https://modrinth.com/mod/{hit.get('slug', '')}"
        )
        self._render_mod_cards(self.mod_icon_data)

    def search_mods(self):
        if not hasattr(self, "mods_canvas") or not self.mods_canvas.winfo_exists():
            return
        query = self.mod_search_var.get().strip()
        self.mod_results_label.configure(text="Ищем моды на Modrinth…")
        self.mod_description.configure(text="Загружаем каталог и иконки…")

        def task():
            facets = [["project_type:mod"], [f"categories:{self.mod_loader_var.get()}"]]
            params = urllib.parse.urlencode({
                "query": query,
                "limit": 30,
                "index": "updated" if self.mod_sort_var.get() == "Недавно обновлены" else "downloads",
                "facets": json.dumps(facets)
            })
            request = urllib.request.Request(
                "https://api.modrinth.com/v2/search?" + params,
                headers={"User-Agent": "ZycraftLauncher/1.1 (mod browser)"}
            )
            with _open_url_with_retry(request, timeout=90) as response:
                data = json.loads(response.read().decode("utf-8"))
            # Показываем результаты сразу. Последовательная загрузка до 30 иконок
            # могла надолго занимать общий worker, из-за чего кнопка установки
            # молча игнорировалась как "занятая".
            hits = data.get("hits", [])
            icons = {}

            def update():
                if not self.winfo_exists() or not self.mods_canvas.winfo_exists():
                    return
                self.mod_results = hits
                self.mod_icon_data = icons
                self.selected_mod_index = None
                self._render_mod_cards(icons)
                self.mod_results_label.configure(text=f"Найдено модов: {len(hits)}")
                self.mod_description.configure(
                    text="Нажми «Выбрать» на карточке, чтобы посмотреть информацию и установить мод."
                    if hits else "По запросу ничего не найдено."
                )
            self.after(0, update)
        self._worker(task)

    def install_selected_mod(self):
        # Каталог модов использует карточки, а не старый Tk Listbox.
        # Индекс выставляется методом _select_mod при нажатии «Выбрать».
        index = self.selected_mod_index
        if index is None or not 0 <= index < len(self.mod_results):
            messagebox.showinfo("Выбери мод", "Сначала нажми «Выбрать» на карточке мода.")
            return
        hit = self.mod_results[index]
        loader = self.mod_loader_var.get()
        # На странице «Моды» виджет version_box не существует:
        # при переключении страниц он пересоздаётся. Поэтому используем
        # сохранённый выбор, а если главная страница открыта — читаем виджет.
        game_version = _base_minecraft_version(self.version_choice)
        try:
            if hasattr(self, "version_box") and self.version_box.winfo_exists():
                visible_version = self.version_box.get().strip()
                if visible_version:
                    game_version = _base_minecraft_version(visible_version)
                    self.version_choice = game_version
                    self._save_settings()
        except tk.TclError:
            # На вкладке «Моды» виджет главной страницы уже уничтожен.
            # В этом случае используем сохранённый self.version_choice.
            pass
        if not game_version:
            messagebox.showwarning(
                "Версия Minecraft",
                "Сначала выбери версию Minecraft на главной странице."
            )
            return

        if self.mod_installing:
            self._set_status("Установка мода уже выполняется. Подожди завершения.")
            return
        project_id = hit.get("project_id")
        if not project_id:
            messagebox.showerror("Ошибка мода", "В результатах Modrinth отсутствует project_id. Повтори поиск.")
            return

        self.mod_installing = True
        try:
            self.install_mod_button.configure(state="disabled", text="Загрузка мода…")
        except (AttributeError, tk.TclError):
            pass
        self._set_status(f"Подготовка установки: {hit.get('title', '')}…")

        def task():
            try:
                self._set_status(f"Поиск совместимой версии {hit.get('title', '')}…")
                # Убедиться, что для этой версии Minecraft установлен именно
                # тот загрузчик, который выбран в каталоге модов. Ранее мод
                # просто копировался в .minecraft\mods, даже если игра
                # запускалась как Vanilla — в таком случае мод в игре не виден.
                if not minecraft_launcher_lib:
                    raise RuntimeError("Не найдена minecraft-launcher-lib. Пересобери лаунчер через build_exe.bat.")
                callback = {
                    "setStatus": lambda value: self._set_status(str(value)),
                    "setProgress": lambda value: self._set_status(f"Установка загрузчика: {value}%"),
                    "setMax": lambda value: None,
                }
                self._set_status(f"Проверяем загрузчик {loader} для Minecraft {game_version}…")
                loader_api = minecraft_launcher_lib.mod_loader.get_mod_loader(loader)
                installed_profile = loader_api.install(game_version, GAME_DIR, callback=callback)
                if not installed_profile:
                    raise RuntimeError(f"Не удалось установить загрузчик {loader} для Minecraft {game_version}.")
                _write_mod_log(f"LOADER_READY loader={loader} minecraft={game_version} profile={installed_profile}")

                params = urllib.parse.urlencode({
                    "game_versions": json.dumps([game_version]),
                    "loaders": json.dumps([loader])
                })
                url = f"https://api.modrinth.com/v2/project/{project_id}/version?{params}"
                request = urllib.request.Request(
                    url, headers={"User-Agent": "ZycraftLauncher/1.0 (mod installer)"}
                )
                _write_mod_log(
                    f"START title={hit.get('title')} project_id={project_id} "
                    f"minecraft={game_version} loader={loader}"
                )
                with _open_url_with_retry(request, timeout=90) as response:
                    raw_versions = response.read().decode("utf-8")
                    versions = json.loads(raw_versions)
                _write_mod_log(f"API versions returned: {len(versions) if isinstance(versions, list) else 'invalid response'}")
                if not isinstance(versions, list) or not versions:
                    raise RuntimeError(
                        f"Modrinth не нашёл совместимую сборку для Minecraft {game_version} "
                        f"и загрузчика {loader}. Проверь выбранную версию Minecraft и загрузчик."
                    )
                files = versions[0].get("files", [])
                mod_file = next((f for f in files if f.get("primary")), files[0] if files else None)
                if not mod_file or not mod_file.get("url"):
                    raise RuntimeError("Modrinth не предоставил файл для загрузки.")
                # Minecraft loads mods from the game directory passed to the
                # launcher command. Keep the installation target identical to
                # GAME_DIR (not the process working directory or a guessed path).
                mods_dir = os.path.join(GAME_DIR, "mods")
                os.makedirs(mods_dir, exist_ok=True)
                filename = os.path.basename(mod_file.get("filename") or "mod.jar")
                destination = os.path.join(mods_dir, filename)
                _download_url(mod_file["url"], destination, timeout=120)
                if not os.path.isfile(destination) or os.path.getsize(destination) == 0:
                    raise RuntimeError("Сервер вернул пустой файл мода. Попробуй ещё раз.")
                _write_mod_log(f"SUCCESS filename={filename} path={destination} bytes={os.path.getsize(destination)} profile={installed_profile}")
                # Не записываем loader profile в selected_version: это не версия
                # Minecraft. Иначе следующая установка отправит строку вида
                # fabric-loader-0.20.1-1.16.5 в game_versions Modrinth API,
                # что приводит к unsupportedVersion.
                def preserve_base_version():
                    self.version_choice = game_version
                    self.launch_profile = str(installed_profile)
                    self._save_settings()
                    if hasattr(self, "version_box") and self.version_box.winfo_exists():
                        self.version_box.set(game_version)
                self.after(0, preserve_base_version)
                self._set_status(f"Мод установлен: {filename}; профиль {installed_profile}")
                self.after(0, lambda name=filename, profile=installed_profile: messagebox.showinfo(
                    "Мод установлен", f"{name} сохранён в папку mods.\n\n"
                    f"Профиль запуска автоматически переключён на {profile}. Запусти игру через Zycraft."
                ))
            except Exception as exc:
                error = f"{type(exc).__name__}: {str(exc) or repr(exc)}"
                _write_mod_log(f"ERROR {error}")
                self.after(0, lambda err=error: messagebox.showerror(
                    "Не удалось установить мод",
                    err + "\n\nПодробный журнал: %APPDATA%\\.zycraft\\mod_installer.log"
                ))
                self._set_status("Ошибка установки мода — см. сообщение и журнал")
            finally:
                def finish_install():
                    self.mod_installing = False
                    try:
                        if self.winfo_exists() and self.install_mod_button.winfo_exists():
                            self.install_mod_button.configure(state="normal", text="↓  Установить выбранный мод")
                    except (AttributeError, tk.TclError):
                        pass
                try:
                    self.after(0, finish_install)
                except tk.TclError:
                    pass

        # Установка мода выполняется в отдельном потоке и не зависит от
        # фонового обновления списка версий/поиска, которое могло блокировать _worker.
        threading.Thread(target=task, daemon=True).start()

    def _set_status(self, text):
        self.after(0, lambda: self.status_label.configure(text=text))

    def _busy(self, value):
        def update():
            self.busy = value
            if value:
                self.progress.start(10)
            else:
                self.progress.stop()
        self.after(0, update)

    def _worker(self, func):
        # Вызывается из обработчика Tkinter в главном потоке.
        # Устанавливаем флаг сразу, чтобы два быстрых нажатия не запускали
        # параллельные операции. Ранее занятый worker молча игнорировал клик.
        if self.busy:
            self._set_status("Предыдущее действие ещё выполняется. Подожди завершения.")
            return
        self.busy = True
        self._busy(True)

        def run():
            try:
                func()
            except Exception as exc:
                error = str(exc)
                self._set_status("Не удалось выполнить действие")
                self.after(0, lambda err=error: messagebox.showerror("Ошибка", err))
            finally:
                self._busy(False)

        try:
            threading.Thread(target=run, daemon=True).start()
        except Exception:
            self.busy = False
            self._busy(False)
            raise

    def refresh_versions(self):
        """Загружает полный список версий из официального манифеста Mojang."""
        if not minecraft_launcher_lib:
            self._set_status("Установи minecraft-launcher-lib")
            return

        def task():
            os.makedirs(GAME_DIR, exist_ok=True)
            self._set_status("Загрузка списка всех версий Minecraft...")

            # get_version_list() возвращает релизы, снапшоты и старые версии,
            # если они присутствуют в официальном манифесте Mojang.
            manifest = minecraft_launcher_lib.utils.get_version_list()
            all_versions = [
                item["id"] for item in manifest
                if isinstance(item, dict) and item.get("id")
            ]
            installed = minecraft_launcher_lib.utils.get_installed_versions(GAME_DIR)
            installed_ids = {
                item["id"] for item in installed
                if isinstance(item, dict) and item.get("id")
            }

            self.versions = all_versions
            self.installed_versions = installed_ids

            def update():
                if hasattr(self, "version_box") and self.version_box.winfo_exists():
                    choices = list(dict.fromkeys(self.versions + sorted(installed_ids)))
                    self.version_box["values"] = choices
                    current = self.version_box.get().strip() or self.version_choice
                    if current in choices:
                        self.version_choice = current
                        self.version_box.set(current)
                    elif choices:
                        self.version_choice = choices[0]
                        self.version_box.set(self.version_choice)
                    self._save_settings()

                if hasattr(self, "versions_list") and self.versions_list.winfo_exists():
                    self.versions_list.delete(0, "end")
                    for version in self.versions:
                        marker = "  ✓" if version in self.installed_versions else ""
                        self.versions_list.insert("end", f"   {version}{marker}")

                self.status_label.configure(
                    text=f"Доступно версий: {len(self.versions)} | "
                         f"Установлено: {len(self.installed_versions)}"
                )

            self.after(0, update)

        self._worker(task)

    def _selected_version(self):
        version = (self.version_box.get().strip()
                   if hasattr(self, "version_box") and self.version_box.winfo_exists()
                   else (self.version_choice or "").strip())
        if version:
            self.version_choice = version
            self._save_settings()
        if not version:
            messagebox.showwarning(
                "Выбери версию",
                "Сначала установи Minecraft или выбери версию на главной странице."
            )
            return None
        return version

    def install_version(self):
        if not minecraft_launcher_lib:
            messagebox.showerror(
                "Не найдена библиотека",
                "Выполни в CMD: py -m pip install --upgrade minecraft-launcher-lib"
            )
            return

        version = None
        if self.selected_page == "Версии" and hasattr(self, "versions_list"):
            selection = self.versions_list.curselection()
            if selection:
                version = self.versions[selection[0]]
        if not version and hasattr(self, "version_box") and self.version_box.winfo_exists():
            version = self.version_box.get().strip() or None
        if not version:
            messagebox.showwarning("Выбери версию", "Выбери версию Minecraft из списка.")
            return

        loader = getattr(self, "loader_choice", "Vanilla")
        if loader == "OptiFine (установщик .jar)":
            installer = filedialog.askopenfilename(
                title="Выбери установщик OptiFine",
                filetypes=[("Java archive", "*.jar"), ("Все файлы", "*.*")]
            )
            if not installer:
                return

            def optifine_task():
                self._set_status("Запуск установщика OptiFine...")
                try:
                    subprocess.Popen(["java", "-jar", installer], cwd=GAME_DIR)
                    self._set_status("Установщик OptiFine запущен. Заверши установку в его окне.")
                except FileNotFoundError:
                    raise RuntimeError("Java не найдена. Установи Java и добавь её в PATH.")
            self._worker(optifine_task)
            return

        if version not in self.versions:
            messagebox.showinfo(
                "Версия уже установлена",
                "Выбранный профиль уже установлен. Нажми «Играть» для запуска."
            )
            return

        def task():
            os.makedirs(GAME_DIR, exist_ok=True)
            callback = {
                "setStatus": lambda value: self._set_status(str(value)),
                "setProgress": lambda value: self._set_status(f"Загрузка файлов: {value}%"),
                "setMax": lambda value: None,
            }
            if loader == "Vanilla":
                self._set_status(f"Установка Minecraft {version}...")
                installed_id = minecraft_launcher_lib.install.install_minecraft_version(
                    version, GAME_DIR, callback=callback
                )
            else:
                self._set_status(f"Установка {loader} для Minecraft {version}...")
                mod_loader = minecraft_launcher_lib.mod_loader.get_mod_loader(loader.lower())
                installed_id = mod_loader.install(version, GAME_DIR, callback=callback)

            self._set_status(f"{loader}: {installed_id} установлен")

            # Keep the selected Minecraft base version separate from a loader
            # profile ID (for example fabric-loader-...-1.16.5).
            if loader == "Vanilla":
                self.launch_profile = None
                self.version_choice = version
            else:
                self.launch_profile = str(installed_id)
                self.version_choice = version

            def select_installed():
                if hasattr(self, "version_box") and self.version_box.winfo_exists():
                    values = list(self.version_box["values"])
                    if version not in values:
                        values.append(version)
                        self.version_box["values"] = values
                    self.version_box.set(version)
                self._save_settings()
            self.after(0, select_installed)
            # Дождаться завершения текущего фонового задания перед обновлением.
            self.after(700, self.refresh_versions)

        self._worker(task)

    def login(self):
        if not minecraft_launcher_lib:
            messagebox.showerror(
                "Не найдена библиотека",
                "Выполни в CMD: py -m pip install minecraft-launcher-lib"
            )
            return

        dialog = tk.Toplevel(self)
        dialog.title("Вход через Ely.by")
        dialog.configure(bg=PANEL)
        dialog.resizable(False, False)
        dialog.transient(self)
        dialog.grab_set()
        dialog.geometry("390x390")

        tk.Label(
            dialog, text="ВХОД ЧЕРЕЗ ELY.BY", bg=PANEL, fg=ACCENT,
            font=("Segoe UI", 13, "bold")
        ).pack(anchor="w", padx=24, pady=(22, 6))
        tk.Label(
            dialog,
            text="Данные отправляются напрямую на authserver.ely.by по HTTPS. "
                 "Пароль не сохраняется в лаунчере.",
            bg=PANEL, fg=MUTED, wraplength=335, justify="left",
            font=("Segoe UI", 9)
        ).pack(anchor="w", padx=24, pady=(0, 15))

        def field(label, show=None):
            tk.Label(
                dialog, text=label, bg=PANEL, fg=TEXT,
                font=("Segoe UI", 9, "bold")
            ).pack(anchor="w", padx=24, pady=(7, 5))
            entry = tk.Entry(
                dialog, show=show, bg=PANEL_2, fg=TEXT,
                insertbackground=TEXT, relief="flat",
                font=("Segoe UI", 10)
            )
            entry.pack(fill="x", padx=24, ipady=9)
            return entry

        username_entry = field("Логин или E-mail")
        password_entry = field("Пароль", show="*")
        otp_entry = field("Код 2FA (если включён, необязательно)")
        error_label = tk.Label(
            dialog, text="", bg=PANEL, fg=RED,
            font=("Segoe UI", 8), wraplength=330, justify="left"
        )
        error_label.pack(anchor="w", padx=24, pady=(8, 0))

        def submit():
            username = username_entry.get().strip()
            password = password_entry.get()
            otp = otp_entry.get().strip()
            if not username or not password:
                error_label.configure(text="Заполни логин и пароль.")
                return

            submit_button.configure(state="disabled", text="Выполняется вход...")
            error_label.configure(text="")
            dialog.update_idletasks()

            def authenticate():
                try:
                    client_token = str(uuid.uuid4())
                    password_value = password + (":" + otp if otp else "")
                    payload = {
                        "agent": {"name": "Minecraft", "version": 1},
                        "username": username,
                        "password": password_value,
                        "clientToken": client_token,
                        "requestUser": True
                    }
                    request = urllib.request.Request(
                        "https://authserver.ely.by/auth/authenticate",
                        data=json.dumps(payload).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST"
                    )
                    with _open_url_with_retry(request, timeout=90) as response:
                        result = json.loads(response.read().decode("utf-8"))

                    profile = result.get("selectedProfile")
                    if not profile:
                        profiles = result.get("availableProfiles", [])
                        if profiles:
                            profile = profiles[0]
                    if not profile:
                        raise RuntimeError(
                            "Ely.by не вернул игровой профиль для этого аккаунта."
                        )

                    account = {
                        "name": profile["name"],
                        "id": profile["id"],
                        "access_token": result["accessToken"],
                        "client_token": client_token
                    }

                    def success():
                        self.account = account
                        self._save_settings()
                        self.account_badge.configure(
                            text=f"●  {account['name']}", fg=GREEN
                        )
                        self.account_text.configure(
                            text=f"Вход выполнен: {account['name']}", fg=GREEN
                        )
                        dialog.destroy()
                        self._set_status(f"Вход выполнен: {account['name']}")
                    self.after(0, success)

                except urllib.error.HTTPError as exc:
                    try:
                        body = json.loads(exc.read().decode("utf-8"))
                        message = body.get("errorMessage") or body.get("error") or str(exc)
                    except Exception:
                        message = f"Ошибка авторизации (HTTP {exc.code})."
                    self.after(0, lambda: show_error(message))
                except Exception as exc:
                    message = str(exc)
                    self.after(0, lambda: show_error(message))

            def show_error(message):
                submit_button.configure(state="normal", text="Войти")
                error_label.configure(text=message)

            threading.Thread(target=authenticate, daemon=True).start()

        buttons = tk.Frame(dialog, bg=PANEL)
        buttons.pack(fill="x", padx=24, pady=14)
        submit_button = self._button(buttons, "Войти", submit, primary=True)
        submit_button.pack(side="left", fill="x", expand=True)
        self._button(buttons, "Отмена", dialog.destroy).pack(
            side="left", padx=(8, 0)
        )
        username_entry.focus_set()

    def logout(self):
        self.account = None
        self._save_settings()
        self.account_badge.configure(text="●  Не выполнен вход", fg=MUTED)
        self.account_text.configure(text="Вход не выполнен", fg=MUTED)
        self._set_status("Вы вышли из аккаунта Ely.by")

    def launch_game(self):
        if not minecraft_launcher_lib:
            messagebox.showerror(
                "Не найдена библиотека",
                "Выполни в CMD: py -m pip install minecraft-launcher-lib"
            )
            return
        base_version = self._selected_version()
        if not base_version:
            return
        # Use a loader profile only when it belongs to the currently selected
        # Minecraft base version. A stale profile from another version must
        # never override the user's selection (e.g. 1.16.5 instead of 26.3).
        profile = (self.launch_profile or "").strip()
        profile_base = _base_minecraft_version(profile) if profile else ""
        version = profile if profile and profile_base == base_version else base_version
        if not self.account:
            messagebox.showwarning(
                "Нужен вход",
                "Сначала войди через свой аккаунт Ely.by."
            )
            return

        try:
            ram = int(self.ram_var.get().split()[0])
        except (ValueError, AttributeError):
            messagebox.showerror("Память", "Выбери объём RAM.")
            return

        def task():
            self._set_status("Подготовка запуска Minecraft...")
            injector_dir = os.path.join(GAME_DIR, "zycraft")
            os.makedirs(injector_dir, exist_ok=True)
            injector_path = os.path.join(injector_dir, "authlib-injector.jar")

            if not os.path.isfile(injector_path):
                self._set_status("Загрузка компонента авторизации Ely.by...")
                injector_url = (
                    "https://github.com/yushijinhun/authlib-injector/"
                    "releases/download/v1.2.8/authlib-injector-1.2.8.jar"
                )
                _download_url(injector_url, injector_path, timeout=120)

            # minecraft-launcher-lib не предоставляет get_minecraft_options();
            # параметры запуска передаются обычным словарём.
            options = {}
            options.update({
                "username": self.account["name"],
                "uuid": self.account["id"],
                "token": self.account["access_token"],
                "jvmArguments": [
                    f"-Xmx{ram}M",
                    f"-Xms1024M",
                    f"-javaagent:{injector_path}=ely.by"
                ],
            })
            command = minecraft_launcher_lib.command.get_minecraft_command(
                version, GAME_DIR, options
            )
            subprocess.Popen(command, cwd=GAME_DIR)
            self._set_status("Minecraft запускается")

        self._worker(task)


if __name__ == "__main__":
    app = Zycraft()
    app.mainloop()
