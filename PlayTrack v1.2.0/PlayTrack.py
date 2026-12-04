from __future__ import annotations

import os
import ntpath
import sqlite3
import subprocess
import time
from datetime import datetime
from pathlib import Path
from tkinter import Tk, Toplevel, StringVar, messagebox, filedialog
from tkinter import ttk

import psutil
import pystray
from PIL import Image, ImageDraw

APP_NAME = "PlayTrack"
APP_VERSION = "1.2.0"
IDLE_POLL_INTERVAL_MS = 5000
ACTIVE_POLL_INTERVAL_MS = 3000
CHECKPOINT_INTERVAL_SECONDS = 5.0
UI_REFRESH_INTERVAL_SECONDS = 15.0

THEMES = {
    "dark": {
        "bg": "#171b24",
        "panel": "#202633",
        "panel_alt": "#2b3343",
        "fg": "#edf0f7",
        "muted": "#9da8bb",
        "subtle": "#758198",
        "accent": "#6f89ff",
        "accent_hover": "#5873ed",
        "selected": "#4057ba",
        "border": "#343e50",
        "field": "#202633",
    },
    "light": {
        "bg": "#f3f5f9",
        "panel": "#ffffff",
        "panel_alt": "#e8edf5",
        "fg": "#202838",
        "muted": "#5e6a7d",
        "subtle": "#778397",
        "accent": "#4969e8",
        "accent_hover": "#3555d1",
        "selected": "#d9e2ff",
        "border": "#d6deea",
        "field": "#ffffff",
    },
}


def app_data_dir() -> Path:
    """Return a per-user data directory that survives app updates."""
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or str(Path.home())
        path = Path(base) / APP_NAME
    else:
        path = Path.home() / ".local" / "share" / APP_NAME.lower()
    path.mkdir(parents=True, exist_ok=True)
    return path


def windows_path_key(value: str | os.PathLike | None) -> str:
    """Normalize Windows paths consistently, including during non-Windows tests."""
    if value is None:
        return ""
    raw = os.path.expandvars(os.fspath(value)).strip().strip('"')
    return ntpath.normcase(ntpath.normpath(raw)).casefold() if raw else ""


def windows_exe_name(value: str | os.PathLike | None) -> str:
    """Return a Windows executable basename without depending on host OS."""
    if value is None:
        return ""
    return ntpath.basename(os.fspath(value).strip().strip('"')).casefold()


def game_process_matches(
    process_name: str | None,
    process_exe: str | None,
    game_exe: str,
    configured_process_name: str,
) -> bool:
    """Match a process by exact EXE path, or by an explicit custom process name.

    The normal/default process name is not enough on its own: two unrelated games
    can ship an executable with the same basename in different directories.
    A deliberately customized process name remains a supported fallback for
    launchers that start a separate game executable.
    """
    actual_name = windows_exe_name(process_name)
    expected_name = windows_exe_name(configured_process_name)
    if not actual_name or actual_name != expected_name:
        return False

    actual_path = windows_path_key(process_exe)
    expected_path = windows_path_key(game_exe)
    if actual_path and actual_path == expected_path:
        return True

    is_custom_name = expected_name != windows_exe_name(game_exe)
    return is_custom_name


def format_duration(seconds: float | int) -> str:
    total = max(0, int(seconds or 0))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours} sa {minutes:02d} dk"
    if minutes:
        return f"{minutes} dk {secs:02d} sn"
    return f"{secs} sn"


def format_timestamp(timestamp: float | None) -> str:
    if not timestamp:
        return "—"
    return datetime.fromtimestamp(timestamp).strftime("%d.%m.%Y %H:%M")


def make_tray_image() -> Image.Image:
    image = Image.new("RGBA", (64, 64), (23, 27, 36, 255))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((7, 7, 57, 57), radius=13, fill=(83, 112, 255, 255))
    draw.rounded_rectangle((15, 25, 49, 42), radius=7, fill=(245, 247, 255, 255))
    draw.rectangle((22, 29, 25, 38), fill=(83, 112, 255, 255))
    draw.rectangle((19, 32, 28, 35), fill=(83, 112, 255, 255))
    draw.ellipse((37, 29, 42, 34), fill=(83, 112, 255, 255))
    draw.ellipse((42, 34, 47, 39), fill=(83, 112, 255, 255))
    return image


class PlayTrackApp:
    def __init__(self, root: Tk):
        self.root = root
        self.root.title(f"{APP_NAME} {APP_VERSION} — Oyun Kütüphanem")
        self.root.geometry("1020x680")
        self.root.minsize(860, 580)

        self.db_path = app_data_dir() / "playtrack.sqlite3"
        self.db = sqlite3.connect(self.db_path)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        # FULL keeps each committed checkpoint durable; checkpoints are batched to avoid
        # writing to disk on every process scan.
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("PRAGMA foreign_keys=ON")
        self._create_schema()

        self.active_sessions: dict[int, dict] = {}
        for row in self.db.execute(
            "SELECT id, game_id, started_at, last_checkpoint FROM sessions WHERE status='active'"
        ):
            self.active_sessions[int(row["game_id"])] = {
                "session_id": int(row["id"]),
                "started_at": float(row["started_at"]),
                "last_checkpoint": float(row["last_checkpoint"]),
                "last_mono": None,
                "pending_seconds": 0.0,
            }

        self.selected_game_id: int | None = None
        self.tray_icon: pystray.Icon | None = None
        self._closing = False
        self._last_ui_refresh = 0.0
        self.status_text = StringVar(value="Canlı izleme hazırlanıyor…")
        self.detail_name = StringVar(value="Bir oyun seçin")
        self.detail_total = StringVar(value="0 sa 00 dk")
        self.detail_path = StringVar(value="")
        self.detail_status = StringVar(value="Durum: bekleniyor")

        saved_theme = self.db.execute("SELECT value FROM settings WHERE key='theme'").fetchone()
        self.theme_name = saved_theme["value"] if saved_theme and saved_theme["value"] in THEMES else "dark"
        self.style = ttk.Style()
        self._configure_style()
        self._build_ui()
        self._apply_theme()

        self._start_tray()
        self.root.protocol("WM_DELETE_WINDOW", self.minimize_to_tray)
        self.refresh_games()
        self.root.after(500, self._tracking_tick)

    def _create_schema(self) -> None:
        self.db.executescript(
            """
            CREATE TABLE IF NOT EXISTS games (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                exe_path TEXT NOT NULL UNIQUE,
                process_name TEXT NOT NULL,
                total_seconds REAL NOT NULL DEFAULT 0,
                added_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
                started_at REAL NOT NULL,
                ended_at REAL,
                duration_seconds REAL NOT NULL DEFAULT 0,
                last_checkpoint REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'active'
            );
            CREATE INDEX IF NOT EXISTS idx_sessions_game_started
                ON sessions(game_id, started_at DESC);
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        self.db.commit()

    def _configure_style(self) -> None:
        try:
            self.style.theme_use("clam")
        except Exception:
            pass
        self.style.configure("App.TFrame", borderwidth=0)
        self.style.configure("App.TLabel", font=("Segoe UI", 9))
        self.style.configure("Title.TLabel", font=("Segoe UI", 19, "bold"))
        self.style.configure("Subtitle.TLabel", font=("Segoe UI", 10))
        self.style.configure("Section.TLabel", font=("Segoe UI", 9, "bold"))
        self.style.configure("Metric.TLabel", font=("Segoe UI", 25, "bold"))
        self.style.configure("GameTitle.TLabel", font=("Segoe UI", 17, "bold"))
        self.style.configure("Small.TLabel", font=("Segoe UI", 8))
        self.style.configure("App.TButton", font=("Segoe UI", 9, "bold"), padding=(12, 8))
        self.style.configure("Accent.TButton", font=("Segoe UI", 9, "bold"), padding=(12, 8))
        self.style.configure("Danger.TButton", font=("Segoe UI", 9, "bold"), padding=(12, 8))
        self.style.configure("App.TEntry", padding=7)
        self.style.configure("App.Treeview", rowheight=31, borderwidth=0, font=("Segoe UI", 10))
        self.style.configure("App.Treeview.Heading", relief="flat", font=("Segoe UI", 9, "bold"))

    def _apply_theme(self) -> None:
        colors = THEMES[self.theme_name]
        self.root.configure(bg=colors["bg"])

        self.style.configure("App.TFrame", background=colors["bg"])
        self.style.configure("App.TLabel", background=colors["bg"], foreground=colors["fg"])
        self.style.configure("Title.TLabel", background=colors["bg"], foreground=colors["fg"])
        self.style.configure("Subtitle.TLabel", background=colors["bg"], foreground=colors["muted"])
        self.style.configure("Section.TLabel", background=colors["bg"], foreground=colors["muted"])
        self.style.configure("Metric.TLabel", background=colors["bg"], foreground=colors["accent"])
        self.style.configure("GameTitle.TLabel", background=colors["bg"], foreground=colors["fg"])
        self.style.configure("Small.TLabel", background=colors["bg"], foreground=colors["subtle"])

        self.style.configure(
            "App.TButton", background=colors["panel_alt"], foreground=colors["fg"],
            bordercolor=colors["border"], focusthickness=0,
        )
        self.style.map(
            "App.TButton",
            background=[("active", colors["border"]), ("pressed", colors["panel"])],
            foreground=[("disabled", colors["subtle"])],
        )
        self.style.configure(
            "Accent.TButton", background=colors["accent"], foreground="#ffffff",
            bordercolor=colors["accent"], focusthickness=0,
        )
        self.style.map(
            "Accent.TButton",
            background=[("active", colors["accent_hover"]), ("pressed", colors["accent_hover"])],
            foreground=[("disabled", "#e4e8f5")],
        )
        danger = "#b9364d" if self.theme_name == "dark" else "#c62842"
        danger_hover = "#d14960" if self.theme_name == "dark" else "#aa1e35"
        self.style.configure(
            "Danger.TButton", background=danger, foreground="#ffffff", bordercolor=danger,
            focusthickness=0,
        )
        self.style.map(
            "Danger.TButton", background=[("active", danger_hover), ("pressed", danger_hover)],
            foreground=[("disabled", "#e4e8f5")],
        )
        self.style.configure(
            "App.TEntry", fieldbackground=colors["field"], foreground=colors["fg"],
            insertcolor=colors["fg"], bordercolor=colors["border"],
        )
        self.style.configure(
            "App.Treeview", background=colors["panel"], foreground=colors["fg"],
            fieldbackground=colors["panel"], bordercolor=colors["border"],
        )
        self.style.map(
            "App.Treeview", background=[("selected", colors["selected"])],
            foreground=[("selected", colors["fg"])],
        )
        self.style.configure(
            "App.Treeview.Heading", background=colors["panel_alt"],
            foreground=colors["fg"], bordercolor=colors["border"],
        )
        if hasattr(self, "theme_button"):
            self.theme_button.configure(text="☀ Açık mod" if self.theme_name == "dark" else "🌙 Koyu mod")

    def toggle_theme(self) -> None:
        self.theme_name = "light" if self.theme_name == "dark" else "dark"
        self.db.execute(
            "INSERT INTO settings(key, value) VALUES('theme', ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (self.theme_name,),
        )
        self.db.commit()
        self._apply_theme()
        self.status_text.set("Açık tema etkin." if self.theme_name == "light" else "Koyu tema etkin.")

    def _build_ui(self) -> None:
        header = ttk.Frame(self.root, style="App.TFrame")
        header.pack(fill="x", padx=24, pady=(20, 12))
        ttk.Label(header, text="PLAYTRACK", style="Title.TLabel").pack(side="left")
        ttk.Label(
            header, text="Oyun kütüphanen · Oyun süresi takibi", style="Subtitle.TLabel"
        ).pack(side="left", padx=(15, 0), pady=(6, 0))

        self.theme_button = ttk.Button(header, text="☀ Açık mod", command=self.toggle_theme, style="App.TButton")
        self.theme_button.pack(side="right")

        actions = ttk.Frame(self.root, style="App.TFrame")
        actions.pack(fill="x", padx=24, pady=(0, 14))
        ttk.Button(actions, text="＋ Oyun ekle", command=self.add_game_dialog, style="Accent.TButton").pack(side="left")
        ttk.Button(actions, text="▶ Başlat", command=self.launch_selected, style="App.TButton").pack(side="left", padx=8)
        ttk.Button(actions, text="■ Oyunu Kapat", command=self.close_selected_game, style="Danger.TButton").pack(side="left")
        ttk.Button(actions, text="Oyunu sil", command=self.delete_selected, style="App.TButton").pack(side="left", padx=(8, 0))
        ttk.Button(actions, text="Yenile", command=self.refresh_games, style="App.TButton").pack(side="right")

        content = ttk.Frame(self.root, style="App.TFrame")
        content.pack(fill="both", expand=True, padx=24, pady=(0, 16))
        content.columnconfigure(0, weight=5)
        content.columnconfigure(1, weight=6)
        content.rowconfigure(0, weight=1)

        left = ttk.Frame(content, style="App.TFrame")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        right = ttk.Frame(content, style="App.TFrame")
        right.grid(row=0, column=1, sticky="nsew", padx=(10, 0))

        ttk.Label(left, text="OYUNLAR", style="Section.TLabel").pack(anchor="w", pady=(0, 8))
        self.games_tree = ttk.Treeview(
            left, columns=("total", "state"), show="tree headings", selectmode="browse",
            style="App.Treeview",
        )
        self.games_tree.heading("#0", text="Oyun")
        self.games_tree.heading("total", text="Toplam süre")
        self.games_tree.heading("state", text="Durum")
        self.games_tree.column("#0", width=190, minwidth=130)
        self.games_tree.column("total", width=105, anchor="center")
        self.games_tree.column("state", width=85, anchor="center")
        self.games_tree.pack(fill="both", expand=True)
        self.games_tree.bind("<<TreeviewSelect>>", self.on_game_selected)

        card = ttk.Frame(right, style="App.TFrame")
        card.pack(fill="x", pady=(18, 18))
        ttk.Label(card, textvariable=self.detail_name, style="GameTitle.TLabel").pack(anchor="w")
        ttk.Label(card, textvariable=self.detail_total, style="Metric.TLabel").pack(anchor="w", pady=(5, 2))
        ttk.Label(card, text="TOPLAM OYNAMA SÜRESİ", style="Section.TLabel").pack(anchor="w")
        ttk.Label(card, textvariable=self.detail_status, style="App.TLabel").pack(anchor="w", pady=(12, 3))
        ttk.Label(
            card, textvariable=self.detail_path, wraplength=470, style="Small.TLabel"
        ).pack(anchor="w")

        ttk.Label(right, text="SON OTURUMLAR", style="Section.TLabel").pack(anchor="w", pady=(4, 8))
        self.history_tree = ttk.Treeview(
            right, columns=("start", "end", "duration"), show="headings", height=9,
            style="App.Treeview",
        )
        self.history_tree.heading("start", text="Başlangıç")
        self.history_tree.heading("end", text="Bitiş")
        self.history_tree.heading("duration", text="Süre")
        self.history_tree.column("start", width=142, anchor="center")
        self.history_tree.column("end", width=142, anchor="center")
        self.history_tree.column("duration", width=100, anchor="center")
        self.history_tree.pack(fill="both", expand=True)

        footer = ttk.Frame(self.root, style="App.TFrame")
        footer.pack(fill="x", padx=24, pady=(0, 14))
        ttk.Label(footer, textvariable=self.status_text, style="Small.TLabel").pack(side="left")
        ttk.Label(footer, text="Veriler bu bilgisayarda saklanır", style="Small.TLabel").pack(side="right")

    def _start_tray(self) -> None:
        try:
            menu = pystray.Menu(
                pystray.MenuItem("PlayTrack'i aç", self._tray_show, default=True),
                pystray.MenuItem("Çıkış", self._tray_exit),
            )
            self.tray_icon = pystray.Icon(APP_NAME, make_tray_image(), f"PlayTrack {APP_VERSION} — Oyun süresi takibi", menu)
            self.tray_icon.run_detached()
        except Exception as exc:
            self.tray_icon = None
            self.status_text.set(f"Sistem tepsisi kullanılamadı: {exc}. Pencereyi açık tutun.")

    def _tray_show(self, icon=None, item=None) -> None:
        self.root.after(0, self._show_window)

    def _tray_exit(self, icon=None, item=None) -> None:
        self.root.after(0, self.quit_app)

    def _show_window(self) -> None:
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def minimize_to_tray(self) -> None:
        if self.tray_icon is None:
            messagebox.showwarning(
                "Sistem tepsisi kullanılamıyor",
                "Arka planda izleme için PlayTrack penceresini açık bırakın.",
                parent=self.root,
            )
            return
        self.root.withdraw()
        self.status_text.set("PlayTrack sistem tepsisinde çalışıyor; oyun süreleri kaydediliyor.")

    def quit_app(self) -> None:
        if self._closing:
            return
        active_names = []
        for game_id in self.active_sessions:
            row = self.db.execute("SELECT name FROM games WHERE id=?", (game_id,)).fetchone()
            if row:
                active_names.append(row["name"])
        if active_names:
            names = ", ".join(active_names[:4])
            if len(active_names) > 4:
                names += f" ve {len(active_names) - 4} oyun daha"
            proceed = messagebox.askyesno(
                "İzlemeyi durdur",
                f"Şu anda açık görünen oyun(lar): {names}.\n\n"
                "PlayTrack kapanırsa oyun kapandıktan sonraki süreyi izleyemez.\n"
                "Pencereyi kapatarak uygulamayı sistem tepsisinde çalışır bırakabilirsiniz.\n\n"
                "Yine de çıkmak istiyor musunuz?",
                parent=self.root,
            )
            if not proceed:
                return

        self._closing = True
        now_wall = time.time()
        for game_id, state in list(self.active_sessions.items()):
            pending = float(state.get("pending_seconds", 0.0))
            if pending > 0:
                self._add_playtime(game_id, state["session_id"], pending, now_wall)
            self.db.execute(
                "UPDATE sessions SET last_checkpoint=? WHERE id=? AND status='active'",
                (now_wall, state["session_id"]),
            )
        try:
            if self.tray_icon is not None:
                self.tray_icon.stop()
        except Exception:
            pass
        try:
            self.db.commit()
            self.db.close()
        finally:
            self.root.destroy()

    def refresh_games(self) -> None:
        rows = self.db.execute(
            "SELECT id, name, total_seconds FROM games ORDER BY name COLLATE NOCASE"
        ).fetchall()
        live_ids: set[str] = set()
        for row in rows:
            game_id = int(row["id"])
            iid = str(game_id)
            live_ids.add(iid)
            total = float(row["total_seconds"]) + float(
                self.active_sessions.get(game_id, {}).get("pending_seconds", 0.0)
            )
            values = (format_duration(total), "Oynanıyor" if game_id in self.active_sessions else "Hazır")
            if self.games_tree.exists(iid):
                self.games_tree.item(iid, text=row["name"], values=values)
            else:
                self.games_tree.insert("", "end", iid=iid, text=row["name"], values=values)
        for iid in self.games_tree.get_children():
            if iid not in live_ids:
                self.games_tree.delete(iid)

        if self.selected_game_id is not None and self.games_tree.exists(str(self.selected_game_id)):
            self.games_tree.selection_set(str(self.selected_game_id))
        elif rows and self.selected_game_id is None:
            self.selected_game_id = int(rows[0]["id"])
            self.games_tree.selection_set(str(self.selected_game_id))
        elif self.selected_game_id is not None and not self.games_tree.exists(str(self.selected_game_id)):
            self.selected_game_id = None
        self._refresh_selected_detail(refresh_history=True)
        self._last_ui_refresh = time.monotonic()

    def on_game_selected(self, _event=None) -> None:
        selection = self.games_tree.selection()
        self.selected_game_id = int(selection[0]) if selection else None
        self._refresh_selected_detail(refresh_history=True)

    def _refresh_selected_detail(self, refresh_history: bool = True) -> None:
        if self.selected_game_id is None:
            self.detail_name.set("Bir oyun seçin")
            self.detail_total.set("0 sa 00 dk")
            self.detail_path.set("")
            self.detail_status.set("Durum: bekleniyor")
            if refresh_history:
                self._clear_history()
            return

        game = self.db.execute("SELECT * FROM games WHERE id=?", (self.selected_game_id,)).fetchone()
        if game is None:
            return
        pending = float(self.active_sessions.get(self.selected_game_id, {}).get("pending_seconds", 0.0))
        self.detail_name.set(game["name"])
        self.detail_total.set(format_duration(float(game["total_seconds"]) + pending))
        self.detail_path.set(game["exe_path"])
        if self.selected_game_id in self.active_sessions:
            self.detail_status.set("● Şu anda oynanıyor — süre kaydı açık")
        else:
            self.detail_status.set("○ Şu anda çalışmıyor")
        if refresh_history:
            self._refresh_history()

    def _clear_history(self) -> None:
        for item in self.history_tree.get_children():
            self.history_tree.delete(item)

    def _refresh_history(self) -> None:
        self._clear_history()
        if self.selected_game_id is None:
            return
        sessions = self.db.execute(
            "SELECT started_at, ended_at, duration_seconds, status FROM sessions "
            "WHERE game_id=? ORDER BY started_at DESC LIMIT 12",
            (self.selected_game_id,),
        ).fetchall()
        for row in sessions:
            end_text = "Devam ediyor" if row["status"] == "active" else format_timestamp(row["ended_at"])
            self.history_tree.insert(
                "", "end",
                values=(format_timestamp(row["started_at"]), end_text, format_duration(row["duration_seconds"])),
            )

    def _refresh_live_display(self) -> None:
        rows = self.db.execute("SELECT id, total_seconds FROM games").fetchall()
        for row in rows:
            game_id = int(row["id"])
            pending = float(self.active_sessions.get(game_id, {}).get("pending_seconds", 0.0))
            iid = str(game_id)
            if self.games_tree.exists(iid):
                state_text = "Oynanıyor" if game_id in self.active_sessions else "Hazır"
                self.games_tree.item(iid, values=(format_duration(float(row["total_seconds"]) + pending), state_text))
        self._refresh_selected_detail(refresh_history=False)

    def add_game_dialog(self) -> None:
        dialog = Toplevel(self.root)
        dialog.title("Oyun ekle")
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.geometry("540x270")
        dialog.configure(bg=THEMES[self.theme_name]["bg"])

        name_var = StringVar()
        path_var = StringVar()
        process_var = StringVar()
        colors = THEMES[self.theme_name]

        def choose_exe() -> None:
            path = filedialog.askopenfilename(
                parent=dialog,
                title="Oyunun EXE dosyasını seç",
                filetypes=[("Windows uygulaması", "*.exe"), ("Tüm dosyalar", "*.*")],
            )
            if path:
                path_var.set(path)
                if not name_var.get().strip():
                    name_var.set(Path(path).stem)
                if not process_var.get().strip():
                    process_var.set(Path(path).name)

        outer = ttk.Frame(dialog, style="App.TFrame", padding=18)
        outer.pack(fill="both", expand=True)
        ttk.Label(outer, text="Oyun adı", style="Section.TLabel").pack(anchor="w")
        ttk.Entry(outer, textvariable=name_var, width=66, style="App.TEntry").pack(fill="x", pady=(4, 10))
        ttk.Label(outer, text="Oyunun EXE dosyası", style="Section.TLabel").pack(anchor="w")
        path_line = ttk.Frame(outer, style="App.TFrame")
        path_line.pack(fill="x", pady=(4, 10))
        ttk.Entry(path_line, textvariable=path_var, width=52, style="App.TEntry").pack(side="left", fill="x", expand=True)
        ttk.Button(path_line, text="Gözat…", command=choose_exe, style="App.TButton").pack(side="left", padx=(7, 0))
        ttk.Label(
            outer, text="İzlenecek işlem adı (genelde EXE adıyla aynıdır)", style="Section.TLabel"
        ).pack(anchor="w")
        ttk.Entry(outer, textvariable=process_var, width=66, style="App.TEntry").pack(fill="x", pady=(4, 12))

        def save() -> None:
            name = name_var.get().strip()
            path = path_var.get().strip().strip('"')
            proc_name = process_var.get().strip()
            if not name or not path or not proc_name:
                messagebox.showerror("Eksik bilgi", "Oyun adı, EXE yolu ve işlem adı gereklidir.", parent=dialog)
                return
            if not Path(path).is_file():
                messagebox.showerror("Dosya bulunamadı", "Seçilen EXE dosyası bulunamadı.", parent=dialog)
                return
            normalized = os.path.normcase(os.path.abspath(path))
            try:
                self.db.execute(
                    "INSERT INTO games(name, exe_path, process_name, added_at) VALUES (?, ?, ?, ?)",
                    (name, normalized, Path(proc_name).name, time.time()),
                )
                self.db.commit()
            except sqlite3.IntegrityError:
                messagebox.showerror("Zaten ekli", "Bu EXE dosyası kütüphanede zaten bulunuyor.", parent=dialog)
                return
            dialog.destroy()
            self.refresh_games()
            new_row = self.db.execute("SELECT id FROM games WHERE exe_path=?", (normalized,)).fetchone()
            if new_row:
                self.selected_game_id = int(new_row["id"])
                self.games_tree.selection_set(str(self.selected_game_id))
                self._refresh_selected_detail(refresh_history=True)

        buttons = ttk.Frame(outer, style="App.TFrame")
        buttons.pack(fill="x")
        ttk.Button(buttons, text="İptal", command=dialog.destroy, style="App.TButton").pack(side="right")
        ttk.Button(buttons, text="Kütüphaneye ekle", command=save, style="Accent.TButton").pack(side="right", padx=(0, 8))

    def launch_selected(self) -> None:
        if self.selected_game_id is None:
            messagebox.showinfo("Oyun seçilmedi", "Önce kütüphaneden bir oyun seçin.", parent=self.root)
            return
        game = self.db.execute("SELECT * FROM games WHERE id=?", (self.selected_game_id,)).fetchone()
        if game is None:
            return
        exe_path = game["exe_path"]
        if not Path(exe_path).is_file():
            messagebox.showerror("EXE bulunamadı", f"Oyun dosyası bulunamadı:\n{exe_path}", parent=self.root)
            return
        try:
            subprocess.Popen([exe_path], cwd=str(Path(exe_path).parent))
            self.status_text.set(f"{game['name']} başlatıldı; işlem algılandığında süre sayılacak.")
        except Exception as exc:
            messagebox.showerror("Oyun başlatılamadı", str(exc), parent=self.root)

    def _find_game_processes(self, game) -> tuple[list[psutil.Process], bool]:
        """Find processes for one game. Returns (processes, used_name_fallback)."""
        configured_name = str(game["process_name"] or "")
        expected_name = windows_exe_name(configured_name)
        expected_path = windows_path_key(str(game["exe_path"] or ""))
        is_custom_name = expected_name != windows_exe_name(str(game["exe_path"] or ""))
        exact_matches: list[psutil.Process] = []
        fallback_matches: list[psutil.Process] = []

        if not expected_name:
            return [], False

        try:
            for proc in psutil.process_iter(attrs=["name"]):
                try:
                    actual_name = windows_exe_name(proc.info.get("name"))
                    if actual_name != expected_name:
                        continue
                    try:
                        actual_path = windows_path_key(proc.exe())
                    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, OSError):
                        actual_path = ""

                    matches_game = game_process_matches(
                        actual_name, actual_path, str(game["exe_path"]), configured_name
                    )
                    if not matches_game:
                        continue
                    if actual_path and actual_path == expected_path:
                        exact_matches.append(proc)
                    else:
                        # The process name was explicitly overridden in the Add Game
                        # dialog to support launchers that spawn another executable.
                        fallback_matches.append(proc)
                except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                    continue
        except (psutil.Error, OSError):
            return [], False

        if exact_matches:
            return exact_matches, False
        if fallback_matches:
            return fallback_matches, True
        return [], False

    def close_selected_game(self) -> None:
        """End the selected game's process tree, similar to Task Manager's End task."""
        if self.selected_game_id is None:
            messagebox.showinfo("Oyun seçilmedi", "Önce kütüphaneden bir oyun seçin.", parent=self.root)
            return

        game = self.db.execute("SELECT * FROM games WHERE id=?", (self.selected_game_id,)).fetchone()
        if game is None:
            return

        processes, used_name_fallback = self._find_game_processes(game)
        if not processes:
            self.status_text.set(f"{game['name']} için çalışan oyun işlemi bulunamadı.")
            messagebox.showinfo(
                "Oyun çalışmıyor",
                "Bu oyunun kayıtlı EXE dosyası şu anda çalışmıyor.\n\n"
                "Not: Bazı oyun başlatıcıları farklı bir oyun EXE'si açabilir. Böyleyse oyun ekleme ayarındaki işlem adını kontrol edin.\n"
                "Oyun yönetici yetkisiyle çalışıyorsa PlayTrack'i de yönetici olarak açmayı deneyin.",
                parent=self.root,
            )
            return

        entries = []
        for proc in processes[:8]:
            try:
                proc_name = proc.name()
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                proc_name = str(game["process_name"])
            try:
                proc_path = proc.exe()
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, OSError):
                proc_path = "Dosya yolu okunamadı"
            entries.append(f"• {proc_name}  |  PID: {proc.pid}\n  {proc_path}")

        extra = len(processes) - len(entries)
        if extra > 0:
            entries.append(f"• ve {extra} eşleşen işlem daha")
        fallback_note = (
            "\n\nİşlemler, oyun ayarlarında özel olarak belirtilen işlem adına göre eşleşti."
            " Listelenen işlemlerin doğru oyuna ait olduğunu kontrol et."
            if used_name_fallback else ""
        )
        prompt = (
            f"{game['name']} için aşağıdaki işlem(ler) Windows Görev Yöneticisi'ndeki "
            "'Görevi sonlandır' işlemi gibi kapatılacak.\n\n"
            + "\n".join(entries)
            + fallback_note
            + "\n\nKaydedilmemiş oyun ilerlemesi kaybolabilir. Devam edilsin mi?"
        )
        if not messagebox.askyesno("Oyunu kapat", prompt, parent=self.root):
            return

        # Include child processes (crash reporters, helper processes, etc.) and
        # terminate them with their parent so the game does not remain half-open.
        targets: dict[int, psutil.Process] = {}
        for proc in processes:
            try:
                for child in proc.children(recursive=True):
                    targets[child.pid] = child
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                pass
            targets[proc.pid] = proc

        target_list = list(targets.values())
        for proc in target_list:
            try:
                proc.terminate()
            except (psutil.NoSuchProcess, psutil.ZombieProcess):
                continue
            except (psutil.AccessDenied, OSError):
                continue

        _gone, alive = psutil.wait_procs(target_list, timeout=2.5)
        if alive:
            for proc in alive:
                try:
                    proc.kill()
                except (psutil.NoSuchProcess, psutil.ZombieProcess):
                    continue
                except (psutil.AccessDenied, OSError):
                    continue
            _gone_after_kill, alive = psutil.wait_procs(alive, timeout=1.5)

        remaining = 0
        for proc in alive:
            try:
                if proc.is_running():
                    remaining += 1
            except (psutil.NoSuchProcess, psutil.ZombieProcess):
                pass
            except psutil.Error:
                remaining += 1

        if remaining:
            self.status_text.set(f"{game['name']} işlemlerinin bir kısmı kapatılamadı.")
            messagebox.showwarning(
                "Bazı işlemler kapatılamadı",
                f"{remaining} işlem hâlâ çalışıyor olabilir. Oyun yönetici yetkisiyle çalışıyorsa "
                "PlayTrack'i yönetici olarak başlatıp tekrar deneyin veya Görev Yöneticisi'ni kullanın.",
                parent=self.root,
            )
        else:
            self.status_text.set(f"{game['name']} kapatıldı.")
            messagebox.showinfo("Oyun kapatıldı", f"{game['name']} işlemi ve alt işlemleri kapatıldı.", parent=self.root)

        # Run one tracking pass without creating a second recurring timer chain.
        self.root.after(250, lambda: self._tracking_tick(schedule_next=False))

    def delete_selected(self) -> None:
        if self.selected_game_id is None:
            return
        if self.selected_game_id in self.active_sessions:
            messagebox.showwarning(
                "Oyun çalışıyor", "Şu anda oynandığı algılanan bir oyun silinemez. Önce oyunu kapatın.",
                parent=self.root,
            )
            return
        game = self.db.execute("SELECT name FROM games WHERE id=?", (self.selected_game_id,)).fetchone()
        if not game:
            return
        if not messagebox.askyesno(
            "Oyunu sil", f"{game['name']} ve bu oyunun oturum geçmişi silinsin mi?", parent=self.root
        ):
            return
        self.db.execute("DELETE FROM games WHERE id=?", (self.selected_game_id,))
        self.db.commit()
        self.selected_game_id = None
        self.refresh_games()

    def _scan_running_processes(self, games) -> set[int]:
        """Return game IDs with matching processes, not just matching file names."""
        targets_by_name: dict[str, dict] = {}
        for game in games:
            game_id = int(game["id"])
            process_name = windows_exe_name(str(game["process_name"] or ""))
            if not process_name:
                continue
            bucket = targets_by_name.setdefault(process_name, {"paths": {}, "custom_ids": set()})
            exe_name = windows_exe_name(str(game["exe_path"] or ""))
            if process_name == exe_name:
                path_key = windows_path_key(str(game["exe_path"] or ""))
                bucket["paths"].setdefault(path_key, set()).add(game_id)
            else:
                # Explicit process-name override supports games spawned by launchers.
                bucket["custom_ids"].add(game_id)

        if not targets_by_name:
            return set()

        running_ids: set[int] = set()
        try:
            for proc in psutil.process_iter(attrs=["name"]):
                try:
                    process_name = windows_exe_name(proc.info.get("name"))
                    bucket = targets_by_name.get(process_name)
                    if not bucket:
                        continue

                    # Only query the executable path for a process whose name matches
                    # a tracked game, keeping the background scan lightweight.
                    running_ids.update(bucket["custom_ids"])
                    if bucket["paths"]:
                        try:
                            process_path = windows_path_key(proc.exe())
                        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, OSError):
                            process_path = ""
                        if process_path:
                            running_ids.update(bucket["paths"].get(process_path, set()))
                except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                    continue
        except (psutil.Error, OSError):
            pass
        return running_ids

    def _tracking_tick(self, schedule_next: bool = True) -> None:
        if self._closing:
            return

        now_wall = time.time()
        now_mono = time.monotonic()
        games = self.db.execute("SELECT id, name, exe_path, process_name FROM games").fetchall()
        running_game_ids = self._scan_running_processes(games)
        changed = False
        needs_commit = False

        for game in games:
            game_id = int(game["id"])
            is_running = game_id in running_game_ids
            state = self.active_sessions.get(game_id)

            if state is not None and state["last_mono"] is None:
                # Resume an interrupted session only if its process is still present.
                if is_running:
                    recovered_delta = max(0.0, now_wall - state["last_checkpoint"])
                    self._add_playtime(game_id, state["session_id"], recovered_delta, now_wall)
                    state["last_checkpoint"] = now_wall
                    state["last_mono"] = now_mono
                    state["pending_seconds"] = 0.0
                    needs_commit = True
                else:
                    self.db.execute(
                        "UPDATE sessions SET status='ended', ended_at=? WHERE id=?",
                        (state["last_checkpoint"], state["session_id"]),
                    )
                    self.active_sessions.pop(game_id, None)
                    changed = True
                    needs_commit = True

            elif state is not None:
                delta = max(0.0, now_mono - state["last_mono"])
                state["last_mono"] = now_mono
                state["pending_seconds"] += delta

                if not is_running:
                    pending = float(state["pending_seconds"])
                    if pending > 0:
                        self._add_playtime(game_id, state["session_id"], pending, now_wall)
                    self.db.execute(
                        "UPDATE sessions SET status='ended', ended_at=?, last_checkpoint=? WHERE id=?",
                        (now_wall, now_wall, state["session_id"]),
                    )
                    self.active_sessions.pop(game_id, None)
                    changed = True
                    needs_commit = True
                elif state["pending_seconds"] >= CHECKPOINT_INTERVAL_SECONDS:
                    self._add_playtime(
                        game_id, state["session_id"], float(state["pending_seconds"]), now_wall
                    )
                    state["last_checkpoint"] = now_wall
                    state["pending_seconds"] = 0.0
                    needs_commit = True

            elif is_running:
                cursor = self.db.execute(
                    "INSERT INTO sessions(game_id, started_at, last_checkpoint, status) "
                    "VALUES (?, ?, ?, 'active')",
                    (game_id, now_wall, now_wall),
                )
                self.active_sessions[game_id] = {
                    "session_id": int(cursor.lastrowid),
                    "started_at": now_wall,
                    "last_checkpoint": now_wall,
                    "last_mono": now_mono,
                    "pending_seconds": 0.0,
                }
                changed = True
                needs_commit = True

        if needs_commit:
            self.db.commit()

        if self.active_sessions:
            names = [str(row["name"]) for row in games if int(row["id"]) in self.active_sessions]
            status = "Süre kaydediliyor: " + ", ".join(names[:3])
        else:
            status = "Canlı izleme açık · Oyunlar otomatik algılanıyor"
        if self.status_text.get() != status:
            self.status_text.set(status)

        now = time.monotonic()
        if changed:
            self.refresh_games()
        elif self.root.state() != "withdrawn" and now - self._last_ui_refresh >= UI_REFRESH_INTERVAL_SECONDS:
            self._refresh_live_display()
            self._last_ui_refresh = now

        if schedule_next:
            interval = ACTIVE_POLL_INTERVAL_MS if self.active_sessions else IDLE_POLL_INTERVAL_MS
            self.root.after(interval, self._tracking_tick)

    def _add_playtime(self, game_id: int, session_id: int, delta: float, checkpoint: float) -> None:
        if delta <= 0:
            return
        self.db.execute(
            "UPDATE sessions SET duration_seconds=duration_seconds+?, last_checkpoint=? WHERE id=?",
            (delta, checkpoint, session_id),
        )
        self.db.execute(
            "UPDATE games SET total_seconds=total_seconds+? WHERE id=?",
            (delta, game_id),
        )


def main() -> None:
    root = Tk()
    PlayTrackApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
