import ctypes
import datetime
import os
import queue
import threading
import winsound
from tkinter import filedialog
from typing import Callable, Dict, List, Optional

import customtkinter as ctk
import pystray
from PIL import Image, ImageDraw

from . import APP_VERSION
from .auto_updater import check_for_update, download_and_apply_update
from .coach_manager import SeshCoachManager
from .coach_memory import CoachMemoryStore
from .config import (
    DEFAULT_API_URL,
    get_clips_output_dir,
    list_audio_devices,
    load_config,
    save_config,
)
from .game_detector import detect_active_game
from .mgs_codec_overlay import MgsCodecOverlay
from .replay_engine import ReplayEngine
from .triggers import SmartTriggerManager
from .uploader import ClipUploadManager

BG_BLACK = "#080808"
BG_PANEL = "#101010"
BORDER_DIM = "#262626"
ACCENT_GREEN = "#39FF14"
ACCENT_RED = "#FF2A2A"
ACCENT_AMBER = "#FFB800"
TEXT_MAIN = "#EAEAEA"
TEXT_DIM = "#8A8A8A"

PERSONA_LABEL_TO_ID = {
    "SESH HAFIZA MODU": "SESH_MEMORY",
    "G-MAN (HALF-LIFE)": "G_MAN",
    "ARTHUR MORGAN": "ARTHUR_MORGAN",
    "XAVIER / ABSÜRT FİLOZOF": "XAVIER",
}
PERSONA_ID_TO_LABEL = {v: k for k, v in PERSONA_LABEL_TO_ID.items()}

LLM_LABEL_TO_ID = {
    "HAZIR REPLİK + HAFIZA (0 GPU)": "FALLBACK",
    "YEREL OLLAMA (GPU)": "OLLAMA",
    "GROQ API (0 GPU)": "GROQ",
    "GEMINI FLASH API (0 GPU)": "GEMINI",
}
LLM_ID_TO_LABEL = {v: k for k, v in LLM_LABEL_TO_ID.items()}


def _play_trigger_beep() -> None:
    def _beep() -> None:
        try:
            winsound.Beep(920, 85)
            winsound.Beep(1380, 110)
        except Exception:
            pass

    threading.Thread(target=_beep, daemon=True).start()


def _build_tray_icon_image() -> Image.Image:
    img = Image.new("RGBA", (64, 64), (8, 8, 8, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle([2, 2, 61, 61], outline=(57, 255, 20, 255), width=4)
    draw.rectangle([14, 14, 48, 22], fill=(57, 255, 20, 255))
    draw.rectangle([14, 14, 22, 34], fill=(57, 255, 20, 255))
    draw.rectangle([14, 28, 48, 36], fill=(57, 255, 20, 255))
    draw.rectangle([40, 28, 48, 49], fill=(57, 255, 20, 255))
    draw.rectangle([14, 42, 48, 50], fill=(57, 255, 20, 255))
    draw.rectangle([46, 8, 56, 18], fill=(255, 42, 42, 255))
    return img


def _apply_noactivate_topmost(window: ctk.CTkToplevel) -> None:
    try:
        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id()) or window.winfo_id()
        style = ctypes.windll.user32.GetWindowLongW(hwnd, -20)
        ctypes.windll.user32.SetWindowLongW(hwnd, -20, style | 0x08000000 | 0x00000008 | 0x00000080)
    except Exception:
        pass


class CountdownToast(ctk.CTkToplevel):
    """Non-focus-stealing bottom-right 10s cancelable upload countdown toast."""

    def __init__(
        self,
        master: ctk.CTk,
        clip_meta: Dict,
        cancel_cb: Callable[[str], None],
        on_closed: Callable[[], None],
    ) -> None:
        super().__init__(master)
        self.clip_meta = clip_meta
        self.cancel_cb = cancel_cb
        self.on_closed = on_closed
        self.remaining = 10
        self._closed = False

        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.configure(fg_color=BG_BLACK)

        w, h = 360, 128
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        self.geometry(f"{w}x{h}+{max(12, sw - w - 20)}+{max(12, sh - h - 56)}")

        frame = ctk.CTkFrame(
            self, fg_color=BG_BLACK, border_width=2, border_color=ACCENT_GREEN, corner_radius=0
        )
        frame.pack(fill="both", expand=True)

        header = ctk.CTkFrame(frame, fg_color="#141414", corner_radius=0, height=28)
        header.pack(fill="x", padx=2, pady=(2, 0))
        ctk.CTkLabel(
            header, text="● SESH KLİP YAKALANDI", font=("Consolas", 11, "bold"), text_color=ACCENT_GREEN
        ).pack(side="left", padx=8, pady=3)
        self.lbl_timer = ctk.CTkLabel(
            header, text="10s", font=("Consolas", 12, "bold"), text_color=ACCENT_AMBER
        )
        self.lbl_timer.pack(side="right", padx=8, pady=3)

        ctk.CTkLabel(
            frame,
            text=str(clip_meta.get("title", "Yeni Klip"))[:46],
            font=("Consolas", 12, "bold"),
            text_color=TEXT_MAIN,
            anchor="w",
        ).pack(fill="x", padx=10, pady=(6, 0))

        self.lbl_sub = ctk.CTkLabel(
            frame,
            text=f"{clip_meta.get('gameName', 'Masaüstü')} • 10 sn içinde Sesh Hub'a yüklenecek",
            font=("Consolas", 10),
            text_color=TEXT_DIM,
            anchor="w",
        )
        self.lbl_sub.pack(fill="x", padx=10, pady=(2, 6))

        btn_row = ctk.CTkFrame(frame, fg_color="transparent", corner_radius=0)
        btn_row.pack(fill="x", padx=10, pady=(0, 8))
        self.progress = ctk.CTkProgressBar(
            btn_row, height=8, corner_radius=0, fg_color="#1C1C1C", progress_color=ACCENT_GREEN
        )
        self.progress.set(1.0)
        self.progress.pack(side="left", fill="x", expand=True, padx=(0, 10))

        ctk.CTkButton(
            btn_row,
            text="⛔ İPTAL ET",
            width=96,
            height=26,
            corner_radius=0,
            fg_color=ACCENT_RED,
            hover_color="#C91D1D",
            text_color="#FFFFFF",
            font=("Consolas", 11, "bold"),
            command=self._on_cancel,
        ).pack(side="right")

        _apply_noactivate_topmost(self)
        self.after(1000, self._tick)

    def _tick(self) -> None:
        if self._closed:
            return
        self.remaining -= 1
        if self.remaining <= 0:
            self._close_safely()
            return
        self.lbl_timer.configure(text=f"{self.remaining}s")
        self.lbl_sub.configure(
            text=f"{self.clip_meta.get('gameName', 'Masaüstü')} • {self.remaining} sn içinde Sesh Hub'a yüklenecek"
        )
        self.progress.set(max(0.0, self.remaining / 10.0))
        self.after(1000, self._tick)

    def _on_cancel(self) -> None:
        if self._closed:
            return
        clip_id = str(self.clip_meta.get("id", ""))
        if clip_id:
            self.cancel_cb(clip_id)
        self._close_safely()

    def _close_safely(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self.destroy()
        except Exception:
            pass
        self.on_closed()


class SeshClipperApp:
    """Pirate Broadcast Terminal GUI + System Tray + MGS Codec Sesh Coach AI."""

    def __init__(self) -> None:
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("green")

        self.config: Dict = load_config()
        self.ui_queue: "queue.Queue[tuple]" = queue.Queue()

        self.memory = CoachMemoryStore(self.config.get("discordNickMap"))
        self.engine: Optional[ReplayEngine] = None
        self.triggers: Optional[SmartTriggerManager] = None
        self.uploader: Optional[ClipUploadManager] = None
        self.coach: Optional[SeshCoachManager] = None
        self.tray_icon: Optional[pystray.Icon] = None
        self.active_toasts: List[CountdownToast] = []
        self._broadcast_running = False
        self._exiting = False
        self._pending_update: Optional[Dict] = None

        self.root = ctk.CTk()
        self.root.title(f"SESH CLIPPER v{APP_VERSION} // KORSAN REJİ & SESH KOÇ")
        self.root.geometry("610x780")
        self.root.resizable(False, False)
        self.root.configure(fg_color=BG_BLACK)
        self.root.protocol("WM_DELETE_WINDOW", self._on_window_close)

        self.codec_overlay = MgsCodecOverlay(self.root)
        self.mics, self.loopbacks = list_audio_devices()
        self._build_ui()
        self._ensure_coach_initialized()
        self._start_tray()
        self._check_updates_async()

        self.root.after(100, self._process_ui_queue)
        self.root.after(1500, self._refresh_detected_game)

    def _build_ui(self) -> None:
        shell = ctk.CTkFrame(
            self.root, fg_color=BG_BLACK, border_width=1, border_color=BORDER_DIM, corner_radius=0
        )
        shell.pack(fill="both", expand=True, padx=8, pady=8)

        # Header
        header = ctk.CTkFrame(
            shell, fg_color=BG_PANEL, border_width=1, border_color=ACCENT_GREEN, corner_radius=0
        )
        header.pack(fill="x", padx=8, pady=(8, 4))

        r1 = ctk.CTkFrame(header, fg_color="transparent", corner_radius=0)
        r1.pack(fill="x", padx=10, pady=(6, 2))
        ctk.CTkLabel(
            r1, text=f"📺 SESH CLIPPER v{APP_VERSION} // KORSAN REJİ", font=("Consolas", 14, "bold"), text_color=ACCENT_GREEN
        ).pack(side="left")
        self.lbl_live = ctk.CTkLabel(
            r1, text="● BEKLEMEDE", font=("Consolas", 11, "bold"), text_color=ACCENT_AMBER
        )
        self.lbl_live.pack(side="right")

        r2 = ctk.CTkFrame(header, fg_color="transparent", corner_radius=0)
        r2.pack(fill="x", padx=10, pady=(0, 6))
        self.lbl_gpu = ctk.CTkLabel(r2, text="GPU: TARANIYOR...", font=("Consolas", 10), text_color=TEXT_DIM)
        self.lbl_gpu.pack(side="left")
        self.lbl_game = ctk.CTkLabel(r2, text="OYUN: MASAÜSTÜ", font=("Consolas", 10, "bold"), text_color=TEXT_MAIN)
        self.lbl_game.pack(side="right")

        # Auto-updater banner button inside top bar (shown only when GitHub Releases has newer version)
        self.btn_update = ctk.CTkButton(
            header,
            text="⬇️ YENİ SÜRÜM MEVCUT (GÜNCELLE)",
            height=26,
            corner_radius=0,
            fg_color=ACCENT_AMBER,
            hover_color=ACCENT_GREEN,
            text_color=BG_BLACK,
            font=("Consolas", 11, "bold"),
            command=self._apply_update_clicked,
        )

        # Tabs
        self.tabs = ctk.CTkTabview(
            shell,
            corner_radius=0,
            fg_color=BG_PANEL,
            border_width=1,
            border_color=BORDER_DIM,
            segmented_button_fg_color="#101010",
            segmented_button_selected_color=ACCENT_GREEN,
            segmented_button_selected_hover_color="#2AD00F",
            segmented_button_unselected_color="#1A1A1A",
            segmented_button_unselected_hover_color="#2A2A2A",
            text_color="#E4E4E7",
            command=self._style_tab_buttons,
            height=480,
        )
        self.tabs.pack(fill="x", padx=8, pady=4)

        t_rec = self.tabs.add("📺 REJİ & YAKALAMA")
        t_coach = self.tabs.add("🎙️ SESH KOÇ & CODEC")
        t_mem = self.tabs.add("🧠 HAFIZA & DİSCORD")

        self._build_rec_tab(t_rec)
        self._build_coach_tab(t_coach)
        self._build_memory_tab(t_mem)
        self._style_tab_buttons()

        # Bottom action buttons
        actions = ctk.CTkFrame(shell, fg_color="transparent", corner_radius=0)
        actions.pack(fill="x", padx=8, pady=(4, 4))

        self.btn_start = ctk.CTkButton(
            actions,
            text="▶ YAYINI BAŞLAT (SİSTEM TEPSİSİNE KÜÇÜLT)",
            height=38,
            corner_radius=0,
            fg_color=ACCENT_GREEN,
            hover_color="#2AD00F",
            text_color=BG_BLACK,
            font=("Consolas", 12, "bold"),
            command=self._start_and_minimize,
        )
        self.btn_start.pack(fill="x", pady=(0, 4))

        sub = ctk.CTkFrame(actions, fg_color="transparent", corner_radius=0)
        sub.pack(fill="x")
        ctk.CTkButton(
            sub, text="🎬 ŞİMDİ KLİP AL", height=28, corner_radius=0, fg_color="#181818",
            border_width=1, border_color=ACCENT_GREEN, text_color=ACCENT_GREEN,
            font=("Consolas", 10, "bold"), command=self._manual_clip
        ).pack(side="left", fill="x", expand=True, padx=(0, 3))
        ctk.CTkButton(
            sub, text="📡 CODEC TEST ET", height=28, corner_radius=0, fg_color="#181818",
            border_width=1, border_color=ACCENT_AMBER, text_color=ACCENT_AMBER,
            font=("Consolas", 10, "bold"), command=self._test_codec
        ).pack(side="left", fill="x", expand=True, padx=3)
        ctk.CTkButton(
            sub, text="📁 KLİPLER", height=28, corner_radius=0, fg_color="#181818",
            border_width=1, border_color=BORDER_DIM, text_color=TEXT_MAIN,
            font=("Consolas", 10, "bold"), command=self._open_clips_dir
        ).pack(side="left", fill="x", expand=True, padx=3)
        ctk.CTkButton(
            sub, text="✖ ÇIKIŞ", width=68, height=28, corner_radius=0, fg_color="#1A0B0B",
            hover_color=ACCENT_RED, border_width=1, border_color=ACCENT_RED, text_color="#FFFFFF",
            font=("Consolas", 10, "bold"), command=self._quit_app
        ).pack(side="right", padx=(3, 0))

        # Console Log
        log_frame = ctk.CTkFrame(
            shell, fg_color="#050505", border_width=1, border_color=BORDER_DIM, corner_radius=0
        )
        log_frame.pack(fill="both", expand=True, padx=8, pady=(2, 8))
        ctk.CTkLabel(
            log_frame, text="REJİ TELEMETRİ GÜNLÜĞÜ // CH-09", font=("Consolas", 9, "bold"), text_color=TEXT_DIM, anchor="w"
        ).pack(fill="x", padx=6, pady=(3, 0))
        self.txt_log = ctk.CTkTextbox(
            log_frame, corner_radius=0, fg_color="#050505", text_color=ACCENT_GREEN, font=("Consolas", 10)
        )
        self.txt_log.pack(fill="both", expand=True, padx=4, pady=4)
        self.txt_log.configure(state="disabled")

        self._append_log("Sesh Clipper + Sesh Koç hazır. 'YAYINI BAŞLAT' ile oyuna dönebilirsiniz.")
        self._detect_gpu_label_async()

    def _build_rec_tab(self, parent: ctk.CTkFrame) -> None:
        self._sec_lbl(parent, "01 // OPERATÖR & ODA")
        r1 = ctk.CTkFrame(parent, fg_color="transparent")
        r1.pack(fill="x", padx=8, pady=3)
        ctk.CTkLabel(r1, text="ÜYE:", width=82, anchor="w", font=("Consolas", 11), text_color=TEXT_DIM).pack(side="left")
        self.var_user = ctk.StringVar(value=str(self.config.get("recordedBy", "Tünel")))
        ctk.CTkOptionMenu(
            r1, variable=self.var_user, values=["Tünel", "Bengal", "YSL"], width=140, corner_radius=0,
            fg_color="#181818", button_color=ACCENT_GREEN, text_color=TEXT_MAIN, font=("Consolas", 11, "bold")
        ).pack(side="left", padx=(0, 10))
        ctk.CTkLabel(r1, text="ODA PIN:", width=62, anchor="w", font=("Consolas", 11), text_color=TEXT_DIM).pack(side="left")
        self.entry_pin = ctk.CTkEntry(r1, width=90, corner_radius=0, fg_color="#050505", border_color=BORDER_DIM, text_color=ACCENT_GREEN, font=("Consolas", 11, "bold"))
        self.entry_pin.insert(0, str(self.config.get("roomPasscode", "1905")))
        self.entry_pin.pack(side="left", fill="x", expand=True)

        self._sec_lbl(parent, "02 // MİKROFON & WASAPI LOOPBACK")
        mic_names = [m["name"] for m in self.mics] or ["Varsayılan Mikrofon"]
        self.var_mic = ctk.StringVar(value=self.config.get("micDeviceName") if self.config.get("micDeviceName") in mic_names else mic_names[0])
        rm = ctk.CTkFrame(parent, fg_color="transparent")
        rm.pack(fill="x", padx=8, pady=3)
        ctk.CTkLabel(rm, text="MİKROFON:", width=82, anchor="w", font=("Consolas", 11), text_color=TEXT_DIM).pack(side="left")
        ctk.CTkOptionMenu(rm, variable=self.var_mic, values=mic_names, corner_radius=0, fg_color="#181818", button_color="#262626", font=("Consolas", 10)).pack(side="left", fill="x", expand=True)

        lb_names = [l["name"] for l in self.loopbacks] or ["Varsayılan Sistem Çıkışı (WASAPI)"]
        self.var_lb = ctk.StringVar(value=self.config.get("loopbackDeviceName") if self.config.get("loopbackDeviceName") in lb_names else lb_names[0])
        rl = ctk.CTkFrame(parent, fg_color="transparent")
        rl.pack(fill="x", padx=8, pady=3)
        ctk.CTkLabel(rl, text="SİSTEM/DC:", width=82, anchor="w", font=("Consolas", 11), text_color=TEXT_DIM).pack(side="left")
        ctk.CTkOptionMenu(rl, variable=self.var_lb, values=lb_names, corner_radius=0, fg_color="#181818", button_color="#262626", font=("Consolas", 10)).pack(side="left", fill="x", expand=True)

        self._sec_lbl(parent, "03 // KALİTE & AKILLI TETİKLEYİCİLER")
        rv = ctk.CTkFrame(parent, fg_color="transparent")
        rv.pack(fill="x", padx=8, pady=3)
        ctk.CTkLabel(rv, text="KALİTE:", width=82, anchor="w", font=("Consolas", 11), text_color=TEXT_DIM).pack(side="left")
        self.var_res = ctk.StringVar(value=str(self.config.get("resolution", "1080p")))
        ctk.CTkOptionMenu(rv, variable=self.var_res, values=["1080p", "720p"], width=110, corner_radius=0, fg_color="#181818", button_color="#262626", font=("Consolas", 11, "bold")).pack(side="left", padx=(0, 10))
        ctk.CTkLabel(rv, text="KISAYOL:", width=62, anchor="w", font=("Consolas", 11), text_color=TEXT_DIM).pack(side="left")
        self.var_hotkey = ctk.StringVar(value=str(self.config.get("hotkey", "F9")))
        ctk.CTkOptionMenu(rv, variable=self.var_hotkey, values=["F9", "F8", "F10", "F12", "Ctrl+Shift+S"], corner_radius=0, fg_color="#181818", button_color="#262626", text_color=ACCENT_GREEN, font=("Consolas", 11, "bold")).pack(side="left", fill="x", expand=True)

        rs = ctk.CTkFrame(parent, fg_color="transparent")
        rs.pack(fill="x", padx=8, pady=6)
        self.var_voice = ctk.BooleanVar(value=bool(self.config.get("voiceEnabled", True)))
        ctk.CTkCheckBox(rs, text='Sesli Komut ("Klip al" / "Klip kaydet")', variable=self.var_voice, corner_radius=0, fg_color=ACCENT_GREEN, checkmark_color=BG_BLACK, font=("Consolas", 11)).pack(anchor="w", pady=2)
        self.var_hybrid = ctk.BooleanVar(value=bool(self.config.get("hybridEnabled", True)))
        ctk.CTkCheckBox(rs, text="Hibrit Oyun Aksiyonu + Sesli Reaksiyon (Otomatik 45sn uzatma)", variable=self.var_hybrid, corner_radius=0, fg_color=ACCENT_GREEN, checkmark_color=BG_BLACK, font=("Consolas", 11)).pack(anchor="w", pady=2)
        self.var_coach_en = ctk.BooleanVar(value=bool(self.config.get("coachEnabled", True)))
        ctk.CTkCheckBox(rs, text="Sesh Koç MGS Codec Gözlemcisi (35sn anti-spam + Alt+V Soru Sor)", variable=self.var_coach_en, corner_radius=0, fg_color=ACCENT_GREEN, checkmark_color=BG_BLACK, font=("Consolas", 11)).pack(anchor="w", pady=2)

    def _build_coach_tab(self, parent: ctk.CTkFrame) -> None:
        self._sec_lbl(parent, "01 // KİŞİLİK PAKETİ & MGS CODEC")
        rp = ctk.CTkFrame(parent, fg_color="transparent")
        rp.pack(fill="x", padx=8, pady=3)
        ctk.CTkLabel(rp, text="KİŞİLİK:", width=96, anchor="w", font=("Consolas", 11), text_color=TEXT_DIM).pack(side="left")
        cur_p = PERSONA_ID_TO_LABEL.get(str(self.config.get("coachPersona", "SESH_MEMORY")), "SESH HAFIZA MODU")
        self.var_persona = ctk.StringVar(value=cur_p)
        ctk.CTkOptionMenu(rp, variable=self.var_persona, values=list(PERSONA_LABEL_TO_ID.keys()), corner_radius=0, fg_color="#181818", button_color=ACCENT_GREEN, text_color=ACCENT_GREEN, font=("Consolas", 11, "bold")).pack(side="left", fill="x", expand=True)

        self._sec_lbl(parent, "02 // YAPAY ZEKA MOTORU (OLLAMA / GROQ / GEMİNİ / HAZIR)")
        rl = ctk.CTkFrame(parent, fg_color="transparent")
        rl.pack(fill="x", padx=8, pady=3)
        ctk.CTkLabel(rl, text="LLM MOTORU:", width=96, anchor="w", font=("Consolas", 11), text_color=TEXT_DIM).pack(side="left")
        cur_l = LLM_ID_TO_LABEL.get(str(self.config.get("coachLlmBackend", "FALLBACK")), "HAZIR REPLİK + HAFIZA (0 GPU)")
        self.var_llm = ctk.StringVar(value=cur_l)
        ctk.CTkOptionMenu(rl, variable=self.var_llm, values=list(LLM_LABEL_TO_ID.keys()), corner_radius=0, fg_color="#181818", button_color="#262626", font=("Consolas", 10, "bold")).pack(side="left", fill="x", expand=True)

        rmod = ctk.CTkFrame(parent, fg_color="transparent")
        rmod.pack(fill="x", padx=8, pady=3)
        ctk.CTkLabel(rmod, text="OLLAMA MODEL:", width=96, anchor="w", font=("Consolas", 10), text_color=TEXT_DIM).pack(side="left")
        self.entry_ollama = ctk.CTkEntry(rmod, corner_radius=0, fg_color="#050505", border_color=BORDER_DIM, font=("Consolas", 10))
        self.entry_ollama.insert(0, str(self.config.get("ollamaModel", "llama3.2:3b")))
        self.entry_ollama.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkLabel(rmod, text="BEKLEME(sn):", width=82, anchor="w", font=("Consolas", 10), text_color=TEXT_DIM).pack(side="left")
        self.entry_cd = ctk.CTkEntry(rmod, width=54, corner_radius=0, fg_color="#050505", border_color=BORDER_DIM, font=("Consolas", 10))
        self.entry_cd.insert(0, str(self.config.get("coachCooldownSec", 35)))
        self.entry_cd.pack(side="left")

        rkey = ctk.CTkFrame(parent, fg_color="transparent")
        rkey.pack(fill="x", padx=8, pady=3)
        ctk.CTkLabel(rkey, text="API KEY:", width=96, anchor="w", font=("Consolas", 10), text_color=TEXT_DIM).pack(side="left")
        self.entry_api_key = ctk.CTkEntry(rkey, placeholder_text="Groq veya Gemini Flash API Key (İsteğe bağlı)", show="*", corner_radius=0, fg_color="#050505", border_color=BORDER_DIM, font=("Consolas", 10))
        existing_key = str(self.config.get("groqApiKey") or self.config.get("geminiApiKey") or "")
        if existing_key:
            self.entry_api_key.insert(0, existing_key)
        self.entry_api_key.pack(side="left", fill="x", expand=True)

        self._sec_lbl(parent, "03 // ÖZEL KARAKTER & RVC SES YÜKLE (İSTEĞE BAĞLI)")
        self.entry_custom_img = self._file_picker_row(parent, "PORTRE (.PNG):", str(self.config.get("customPortraitPath", "")), [("Image", "*.png *.jpg *.jpeg")])
        self.entry_custom_pth = self._file_picker_row(parent, "SES (.PTH):", str(self.config.get("customVoiceModelPath", "")), [("RVC Model", "*.pth *.onnx")])
        self.entry_custom_wav = self._file_picker_row(parent, "REF (.WAV):", str(self.config.get("customVoiceRefWavPath", "")), [("WAV Audio", "*.wav")])

        rcmd = ctk.CTkFrame(parent, fg_color="transparent")
        rcmd.pack(fill="x", padx=8, pady=3)
        ctk.CTkLabel(rcmd, text="RVC/XTTS CMD:", width=96, anchor="w", font=("Consolas", 10), text_color=TEXT_DIM).pack(side="left")
        self.entry_voice_cmd = ctk.CTkEntry(rcmd, placeholder_text="Özel TTS komutu (%SESH_OUT_WAV%)", corner_radius=0, fg_color="#050505", border_color=BORDER_DIM, font=("Consolas", 10))
        self.entry_voice_cmd.insert(0, str(self.config.get("customVoiceHookCmd", "")))
        self.entry_voice_cmd.pack(side="left", fill="x", expand=True)

        ctk.CTkLabel(
            parent,
            text="İpucu: Oyundayken Alt+V tuşuna basıp konuşarak koça canlı soru sorabilirsiniz ('Ne eşya alayım?', 'Kim satıyor?').",
            font=("Consolas", 9),
            text_color=ACCENT_AMBER,
            wraplength=540,
            anchor="w",
        ).pack(fill="x", padx=8, pady=(6, 2))

    def _build_memory_tab(self, parent: ctk.CTkFrame) -> None:
        self._sec_lbl(parent, "01 // DİSCORD CHATLOG & SESH LÜGATI BESLEME")
        btns = ctk.CTkFrame(parent, fg_color="transparent")
        btns.pack(fill="x", padx=8, pady=4)
        ctk.CTkButton(
            btns, text="📂 DİSCORD CHATLOG (.JSON / .TXT) YÜKLE", height=32, corner_radius=0,
            fg_color="#181818", border_width=1, border_color=ACCENT_GREEN, text_color=ACCENT_GREEN,
            font=("Consolas", 10, "bold"), command=self._import_discord_log
        ).pack(side="left", fill="x", expand=True, padx=(0, 4))
        ctk.CTkButton(
            btns, text="🔄 SESH HUB LÜGAT & SÖZLERİ ÇEK", height=32, corner_radius=0,
            fg_color="#181818", border_width=1, border_color=ACCENT_AMBER, text_color=ACCENT_AMBER,
            font=("Consolas", 10, "bold"), command=self._sync_sesh_hub_memory
        ).pack(side="left", fill="x", expand=True, padx=(4, 0))

        self.lbl_mem_stats = ctk.CTkLabel(
            parent, text=self.memory.summary_stats(), font=("Consolas", 10, "bold"), text_color=TEXT_MAIN, anchor="w"
        )
        self.lbl_mem_stats.pack(fill="x", padx=8, pady=4)

        self._sec_lbl(parent, "02 // DİSCORD NİCK -> EKİP ÜYESİ EŞLEŞTİRME TABLOSU")
        ctk.CTkLabel(
            parent,
            text="Her satıra 'discord_nick = Üye' yazın (Örn: tunel34 = Tünel, bengal_tr = Bengal, ysl = YSL):",
            font=("Consolas", 9),
            text_color=TEXT_DIM,
            anchor="w",
        ).pack(fill="x", padx=8, pady=(2, 2))

        self.txt_nick_map = ctk.CTkTextbox(
            parent, height=160, corner_radius=0, fg_color="#050505", border_width=1, border_color=BORDER_DIM, text_color=ACCENT_GREEN, font=("Consolas", 10)
        )
        self.txt_nick_map.pack(fill="x", padx=8, pady=4)
        nick_map = self.config.get("discordNickMap", {"tunel": "Tünel", "bengal": "Bengal", "ysl": "YSL"})
        for k, v in nick_map.items():
            self.txt_nick_map.insert("end", f"{k} = {v}\n")

        ctk.CTkButton(
            parent, text="💾 EŞLEŞTİRME & HAFIZA AYARLARINI KAYDET", height=30, corner_radius=0,
            fg_color="#163D0F", border_width=1, border_color=ACCENT_GREEN, text_color=ACCENT_GREEN,
            font=("Consolas", 10, "bold"), command=self._save_nick_map_action
        ).pack(fill="x", padx=8, pady=4)

    def _sec_lbl(self, parent: ctk.CTkFrame, text: str) -> None:
        ctk.CTkLabel(parent, text=text, font=("Consolas", 10, "bold"), text_color=ACCENT_GREEN, anchor="w").pack(fill="x", padx=8, pady=(6, 2))

    def _file_picker_row(self, parent: ctk.CTkFrame, label: str, initial: str, filetypes: list) -> ctk.CTkEntry:
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=8, pady=2)
        ctk.CTkLabel(row, text=label, width=96, anchor="w", font=("Consolas", 10), text_color=TEXT_DIM).pack(side="left")
        entry = ctk.CTkEntry(row, corner_radius=0, fg_color="#050505", border_color=BORDER_DIM, font=("Consolas", 10))
        entry.insert(0, initial)
        entry.pack(side="left", fill="x", expand=True, padx=(0, 4))

        def _browse() -> None:
            p = filedialog.askopenfilename(filetypes=filetypes)
            if p:
                entry.delete(0, "end")
                entry.insert(0, p)

        ctk.CTkButton(
            row, text="SEÇ", width=52, height=24, corner_radius=0, fg_color="#181818", border_width=1, border_color=BORDER_DIM, font=("Consolas", 9, "bold"), command=_browse
        ).pack(side="right")
        return entry

    def _parse_nick_map(self) -> Dict[str, str]:
        out: Dict[str, str] = {}
        raw = self.txt_nick_map.get("1.0", "end")
        for line in raw.splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                if k.strip() and v.strip():
                    out[k.strip().lower()] = v.strip()
        return out or {"tunel": "Tünel", "bengal": "Bengal", "ysl": "YSL"}

    def _save_nick_map_action(self) -> None:
        nm = self._parse_nick_map()
        self.config["discordNickMap"] = nm
        self.memory.set_nick_map(nm)
        self._collect_and_save_config()
        self._append_log("Discord nick eşleştirme tablosu kaydedildi.")

    def _import_discord_log(self) -> None:
        path = filedialog.askopenfilename(
            title="Discord Chatlog Seç (.json veya .txt)",
            filetypes=[("Discord Log", "*.json *.txt"), ("All Files", "*.*")],
        )
        if not path:
            return
        self._save_nick_map_action()
        _, msg = self.memory.ingest_discord_file(path)
        self.lbl_mem_stats.configure(text=self.memory.summary_stats())
        self._append_log(msg)

    def _sync_sesh_hub_memory(self) -> None:
        self._append_log("Sesh Hub lügat & söz arşivi senkronize ediliyor...")

        def _bg() -> None:
            _, msg = self.memory.sync_from_sesh_hub("https://sesh-hub.vercel.app")
            self.ui_queue.put(("mem_stats", self.memory.summary_stats()))
            self.ui_queue.put(("status", msg))

        threading.Thread(target=_bg, daemon=True).start()

    def _detect_gpu_label_async(self) -> None:
        def _probe() -> None:
            try:
                from .gpu_ffmpeg import detect_best_encoder, get_ffmpeg_exe

                _, label, _ = detect_best_encoder(get_ffmpeg_exe())
                self.ui_queue.put(("gpu", label))
            except Exception as exc:
                self.ui_queue.put(("gpu", f"CPU ({exc})"))

        threading.Thread(target=_probe, daemon=True).start()

    def _append_log(self, msg: str) -> None:
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        self.txt_log.configure(state="normal")
        self.txt_log.insert("end", f"[{ts}] {msg}\n")
        self.txt_log.see("end")
        self.txt_log.configure(state="disabled")

    def _collect_and_save_config(self) -> Dict:
        self.config["recordedBy"] = self.var_user.get().strip() or "Tünel"
        self.config["roomPasscode"] = self.entry_pin.get().strip() or "1905"
        self.config["micDeviceName"] = self.var_mic.get().strip()
        self.config["loopbackDeviceName"] = self.var_lb.get().strip()
        self.config["resolution"] = self.var_res.get().strip() or "1080p"
        self.config["fps"] = 60
        self.config["hotkey"] = self.var_hotkey.get().strip() or "F9"
        self.config["voiceEnabled"] = bool(self.var_voice.get())
        self.config["hybridEnabled"] = bool(self.var_hybrid.get())
        self.config["coachEnabled"] = bool(self.var_coach_en.get())

        self.config["coachPersona"] = PERSONA_LABEL_TO_ID.get(self.var_persona.get(), "SESH_MEMORY")
        llm_id = LLM_LABEL_TO_ID.get(self.var_llm.get(), "FALLBACK")
        self.config["coachLlmBackend"] = llm_id
        self.config["ollamaModel"] = self.entry_ollama.get().strip() or "llama3.2:3b"
        try:
            self.config["coachCooldownSec"] = max(35, int(self.entry_cd.get().strip() or "35"))
        except ValueError:
            self.config["coachCooldownSec"] = 35
        key_val = self.entry_api_key.get().strip()
        if llm_id == "GEMINI":
            self.config["geminiApiKey"] = key_val
        elif llm_id == "GROQ":
            self.config["groqApiKey"] = key_val
        self.config["customPortraitPath"] = self.entry_custom_img.get().strip()
        self.config["customVoiceModelPath"] = self.entry_custom_pth.get().strip()
        self.config["customVoiceRefWavPath"] = self.entry_custom_wav.get().strip()
        self.config["customVoiceHookCmd"] = self.entry_voice_cmd.get().strip()
        self.config["discordNickMap"] = self._parse_nick_map()
        if not self.config.get("apiUrl"):
            self.config["apiUrl"] = DEFAULT_API_URL
        save_config(self.config)
        return self.config

    def _ensure_coach_initialized(self) -> None:
        if self.coach is None:
            self.coach = SeshCoachManager(
                config=self.config,
                engine=self.engine,
                memory=self.memory,
                on_show_codec=lambda data: self.ui_queue.put(("codec_show", data)),
                on_status=lambda msg: self.ui_queue.put(("status", msg)),
            )

    def _start_services(self) -> None:
        cfg = self._collect_and_save_config()
        self._stop_services()

        self.uploader = ClipUploadManager(
            config=cfg,
            on_show_countdown=lambda meta, cb: self.ui_queue.put(("toast", (meta, cb))),
            on_status=lambda msg: self.ui_queue.put(("status", msg)),
        )
        self.engine = ReplayEngine(
            config=cfg,
            on_clip_ready=self.uploader.enqueue_with_countdown,
            on_status=lambda msg: self.ui_queue.put(("status", msg)),
        )
        self.coach = SeshCoachManager(
            config=cfg,
            engine=self.engine,
            memory=self.memory,
            on_show_codec=lambda data: self.ui_queue.put(("codec_show", data)),
            on_status=lambda msg: self.ui_queue.put(("status", msg)),
        )
        self.triggers = SmartTriggerManager(
            engine=self.engine,
            config=cfg,
            on_trigger_fired=lambda trig: self.ui_queue.put(("trigger", trig)),
            on_ptt_question=self.coach.handle_ptt_question,
        )

        self.uploader.start()
        self.engine.start()
        self.coach.start()
        self.triggers.start()
        self._broadcast_running = True

        self.lbl_live.configure(text="● CANLI REJİ & KOÇ AKTİF", text_color=ACCENT_GREEN)
        self.btn_start.configure(
            text="⏹ YAYINI GÜNCELLE / SİSTEM TEPSİSİNE GİZLE",
            fg_color="#163D0F",
            text_color=ACCENT_GREEN,
            border_width=1,
            border_color=ACCENT_GREEN,
        )
        self._append_log(
            f"Yayın aktif: {cfg['recordedBy']} | {cfg['resolution']}@60 | Koç: {cfg['coachPersona']}"
        )

    def _stop_services(self) -> None:
        self._broadcast_running = False
        for mod in (self.triggers, self.coach, self.engine, self.uploader):
            if mod:
                try:
                    mod.stop()
                except Exception:
                    pass
        self.triggers = None
        self.engine = None
        self.uploader = None

    def _start_and_minimize(self) -> None:
        self._start_services()
        self.root.withdraw()

    def _manual_clip(self) -> None:
        if not self._broadcast_running or not self.engine:
            self._start_services()
        if self.engine:
            _play_trigger_beep()
            self._append_log("Manuel test klibi tetiklendi...")
            self.engine.capture_clip_async("MANUAL_HOTKEY")

    def _test_codec(self) -> None:
        self._collect_and_save_config()
        self._ensure_coach_initialized()
        if self.coach:
            self.coach.start()
            self._append_log("MGS Codec telsiz testi başlatıldı...")
            self.coach.trigger_test_roast()

    def _open_clips_dir(self) -> None:
        try:
            os.startfile(str(get_clips_output_dir()))
        except Exception as exc:
            self._append_log(f"Klasör açılamadı: {exc}")

    def _refresh_detected_game(self) -> None:
        if self._exiting:
            return
        try:
            game = detect_active_game() or "Masaüstü"
            self.lbl_game.configure(text=f"OYUN: {game.upper()}")
        except Exception:
            pass
        self.root.after(2000, self._refresh_detected_game)

    def _process_ui_queue(self) -> None:
        if self._exiting:
            return
        while True:
            try:
                kind, payload = self.ui_queue.get_nowait()
            except queue.Empty:
                break

            if kind == "gpu":
                self.lbl_gpu.configure(text=f"ENCODER: {payload}")
            elif kind == "mem_stats":
                self.lbl_mem_stats.configure(text=str(payload))
            elif kind == "status":
                self._append_log(str(payload))
            elif kind == "trigger":
                _play_trigger_beep()
                self._append_log(f"⚡ TETİKLEYİCİ ALGILANDI: {payload}")
            elif kind == "toast":
                meta, cancel_cb = payload
                self._show_countdown_toast(meta, cancel_cb)
            elif kind == "codec_show":
                self.codec_overlay.show_transmission(
                    persona_id=payload.get("personaId", "SESH_MEMORY"),
                    target_member=payload.get("targetMember", "Tünel"),
                    subtitle=payload.get("text", ""),
                    envelope=payload.get("envelope", []),
                    duration_sec=float(payload.get("duration", 3.0)),
                    custom_portrait_path=str(payload.get("customPortraitPath", "")),
                )
            elif kind == "show_window":
                self.root.deiconify()
                self.root.lift()
                self.root.focus_force()
            elif kind == "manual_clip":
                self._manual_clip()
            elif kind == "test_codec":
                self._test_codec()
            elif kind == "toggle_broadcast":
                if self._broadcast_running:
                    self._stop_services()
                    self.lbl_live.configure(text="● DURAKLATILDI", text_color=ACCENT_AMBER)
                    self.btn_start.configure(
                        text="▶ YAYINI BAŞLAT (SİSTEM TEPSİSİNE KÜÇÜLT)",
                        fg_color=ACCENT_GREEN,
                        text_color=BG_BLACK,
                    )
                    self._append_log("Yayın durduruldu.")
                else:
                    self._start_services()
            elif kind == "quit":
                self._quit_app()
                return
            elif kind == "update_ready":
                self._pending_update = payload
                ver = payload.get("version", "")
                self.btn_update.configure(
                    text=f"⬇️ YENİ SÜRÜM MEVCUT ({ver}) — GÜNCELLE"
                )
                self.btn_update.pack(fill="x", padx=10, pady=(0, 6))
                self._append_log(f"🆕 GitHub'da yeni sürüm bulundu: {ver}")
            elif kind == "update_apply_quit":
                self._quit_app()
                return
            elif kind == "update_reset":
                self.btn_update.configure(
                    state="normal", text="⬇️ YENİ SÜRÜM MEVCUT (GÜNCELLE)"
                )

        self.root.after(100, self._process_ui_queue)

    def _style_tab_buttons(self, *_args) -> None:
        try:
            active = self.tabs.get()
            for name, btn in self.tabs._segmented_button._buttons_dict.items():
                is_sel = name == active
                btn.configure(
                    fg_color=ACCENT_GREEN if is_sel else "#1A1A1A",
                    text_color=BG_BLACK if is_sel else "#E4E4E7",
                )
        except Exception:
            pass

    def _check_updates_async(self) -> None:
        def _worker() -> None:
            info = check_for_update(self.config)
            if info:
                self.ui_queue.put(("update_ready", info))

        threading.Thread(target=_worker, daemon=True).start()

    def _apply_update_clicked(self) -> None:
        if not self._pending_update:
            return
        url = str(self._pending_update.get("downloadUrl", ""))
        if not url:
            return
        self.btn_update.configure(state="disabled", text="⬇️ İNDİRİLİYOR VE YENİDEN BAŞLATILIYOR...")

        def _do() -> None:
            ok = download_and_apply_update(
                url, lambda msg: self.ui_queue.put(("status", msg))
            )
            if ok:
                self.ui_queue.put(("update_apply_quit", None))
            else:
                self.ui_queue.put(("update_reset", None))

        threading.Thread(target=_do, daemon=True).start()

    def _show_countdown_toast(
        self, clip_meta: Dict, cancel_cb: Callable[[str], None]
    ) -> None:
        for old in list(self.active_toasts):
            old._close_safely()
        self.active_toasts.clear()

        def _on_closed() -> None:
            self.active_toasts = [t for t in self.active_toasts if not t._closed]

        self.active_toasts.append(CountdownToast(self.root, clip_meta, cancel_cb, _on_closed))

    def _start_tray(self) -> None:
        image = _build_tray_icon_image()
        menu = pystray.Menu(
            pystray.MenuItem("🎛️ Kontrol Panelini Aç", lambda: self.ui_queue.put(("show_window", None)), default=True),
            pystray.MenuItem("🎬 Şimdi Klip Al", lambda: self.ui_queue.put(("manual_clip", None))),
            pystray.MenuItem("📡 MGS Codec Test Et", lambda: self.ui_queue.put(("test_codec", None))),
            pystray.MenuItem("⏯ Yayını Başlat / Durdur", lambda: self.ui_queue.put(("toggle_broadcast", None))),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("❌ Çıkış", lambda: self.ui_queue.put(("quit", None))),
        )
        self.tray_icon = pystray.Icon("SeshClipper", image, "Sesh Clipper // Korsan Reji", menu)
        threading.Thread(target=self.tray_icon.run, daemon=True).start()

    def _on_window_close(self) -> None:
        if self._broadcast_running:
            self.root.withdraw()
        else:
            self._quit_app()

    def _quit_app(self) -> None:
        self._exiting = True
        self._stop_services()
        if self.coach:
            try:
                self.coach.stop()
            except Exception:
                pass
        if self.tray_icon:
            try:
                self.tray_icon.stop()
            except Exception:
                pass
        try:
            self.root.quit()
            self.root.destroy()
        except Exception:
            pass

    def run(self) -> None:
        self.root.mainloop()
