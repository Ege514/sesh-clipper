import ctypes
import tkinter as tk
from typing import Dict, List, Optional

import customtkinter as ctk
from PIL import ImageTk

from .coach_portraits import PERSONAS, build_portrait_pair

# Win32 extended styles for click-through, non-activating topmost overlay
GWL_EXSTYLE = -20
WS_EX_TOPMOST = 0x00000008
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000


def _make_clickthrough_overlay(win: ctk.CTkToplevel) -> None:
    try:
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id()) or win.winfo_id()
        style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        ctypes.windll.user32.SetWindowLongW(
            hwnd,
            GWL_EXSTYLE,
            style | WS_EX_NOACTIVATE | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_TOOLWINDOW,
        )
    except Exception:
        pass


class MgsCodecOverlay(ctk.CTkToplevel):
    """
    Top-left 340x150 click-through MGS Codec / Telsiz window.
    Animates CRT scanlined portrait & green frequency bars from audio RMS envelope,
    then hides automatically 2 seconds after speech ends.
    """

    def __init__(self, master: ctk.CTk) -> None:
        super().__init__(master)
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        try:
            self.attributes("-alpha", 0.94)
        except Exception:
            pass
        self.geometry("340x150+20+20")
        self.configure(fg_color="#070707")

        self._session_seq = 0
        self._after_ids: List[str] = []
        self._photo_closed: Optional[ImageTk.PhotoImage] = None
        self._photo_open: Optional[ImageTk.PhotoImage] = None
        self._bar_rects: List[int] = []

        self._build_layout()
        self.withdraw()

    def _build_layout(self) -> None:
        outer = tk.Frame(self, bg="#070707", highlightbackground="#39FF14", highlightthickness=2)
        outer.pack(fill="both", expand=True)

        # Header strip
        top = tk.Frame(outer, bg="#0E1A0E", height=22)
        top.pack(fill="x", padx=2, pady=(2, 2))
        top.pack_propagate(False)

        self.lbl_freq = tk.Label(
            top,
            text="PTT // 140.85 MHz // SESH-CODEC",
            bg="#0E1A0E",
            fg="#39FF14",
            font=("Consolas", 8, "bold"),
        )
        self.lbl_freq.pack(side="left", padx=5)

        self.lbl_target = tk.Label(
            top,
            text="TARGET: Tünel",
            bg="#0E1A0E",
            fg="#C8FFD0",
            font=("Consolas", 8, "bold"),
        )
        self.lbl_target.pack(side="right", padx=5)

        # Body: Portrait (left) + Freq Bars & Persona (right)
        mid = tk.Frame(outer, bg="#070707", height=84)
        mid.pack(fill="x", padx=4)
        mid.pack_propagate(False)

        self.lbl_portrait = tk.Label(mid, bg="#040D04", width=84, height=84, bd=0)
        self.lbl_portrait.pack(side="left", padx=(2, 6))

        right = tk.Frame(mid, bg="#070707")
        right.pack(side="left", fill="both", expand=True)

        self.lbl_persona = tk.Label(
            right,
            text="SESH KOÇ // CANLI YAYIN",
            bg="#070707",
            fg="#39FF14",
            font=("Consolas", 9, "bold"),
            anchor="w",
        )
        self.lbl_persona.pack(fill="x", pady=(2, 2))

        self.bar_canvas = tk.Canvas(
            right, width=230, height=48, bg="#040D04", highlightbackground="#1A5C12", highlightthickness=1
        )
        self.bar_canvas.pack(fill="x", pady=(2, 2))
        for idx in range(10):
            x0 = 8 + idx * 22
            rid = self.bar_canvas.create_rectangle(
                x0, 40, x0 + 16, 44, fill="#39FF14", outline=""
            )
            self._bar_rects.append(rid)

        self.lbl_signal = tk.Label(
            right,
            text="SIGNAL: ACTIVE // RX",
            bg="#070707",
            fg="#8AE878",
            font=("Consolas", 8),
            anchor="w",
        )
        self.lbl_signal.pack(fill="x")

        # Subtitle line
        self.lbl_sub = tk.Label(
            outer,
            text="",
            bg="#040A04",
            fg="#EAEAEA",
            font=("Consolas", 8),
            anchor="nw",
            justify="left",
            wraplength=324,
            padx=5,
            pady=2,
        )
        self.lbl_sub.pack(fill="both", expand=True, padx=4, pady=(2, 3))

    def _cancel_timers(self) -> None:
        for aid in self._after_ids:
            try:
                self.after_cancel(aid)
            except Exception:
                pass
        self._after_ids.clear()

    def show_transmission(
        self,
        persona_id: str,
        target_member: str,
        subtitle: str,
        envelope: List[float],
        duration_sec: float,
        custom_portrait_path: str = "",
    ) -> None:
        self._cancel_timers()
        self._session_seq += 1
        seq = self._session_seq

        pmeta = PERSONAS.get(persona_id, PERSONAS["SESH_MEMORY"])
        closed_img, open_img = build_portrait_pair(persona_id, custom_portrait_path or None)
        self._photo_closed = ImageTk.PhotoImage(closed_img)
        self._photo_open = ImageTk.PhotoImage(open_img)

        self.lbl_freq.configure(text=f"PTT // {pmeta['freq']} // SESH-CODEC")
        self.lbl_target.configure(text=f"TARGET: {target_member}")
        self.lbl_persona.configure(text=f"{pmeta['name']} // CALL")
        self.lbl_signal.configure(text="SIGNAL: ENCRYPTED RX", fg="#39FF14")
        self.lbl_sub.configure(text=subtitle[:180])
        self.lbl_portrait.configure(image=self._photo_closed)

        self.deiconify()
        self.geometry("340x150+20+20")
        _make_clickthrough_overlay(self)

        steps = max(len(envelope), max(12, int(duration_sec / 0.06)))

        def _animate(step: int) -> None:
            if seq != self._session_seq:
                return
            if step >= steps:
                self.lbl_portrait.configure(image=self._photo_closed)
                self._set_bars(0.05)
                self.lbl_signal.configure(text="SIGNAL LOST // KAPATILIYOR...", fg="#FFB800")
                hide_id = self.after(2000, lambda: self._hide_if_same(seq))
                self._after_ids.append(hide_id)
                return

            amp = envelope[step] if step < len(envelope) else 0.1
            is_open = amp > 0.16 and (step % 2 == 0 or amp > 0.35)
            self.lbl_portrait.configure(
                image=self._photo_open if is_open else self._photo_closed
            )
            self._set_bars(amp, step)
            aid = self.after(60, lambda: _animate(step + 1))
            self._after_ids.append(aid)

        _animate(0)

    def _set_bars(self, amp: float, step: int = 0) -> None:
        base_h = max(4, min(42, int(amp * 42)))
        for idx, rid in enumerate(self._bar_rects):
            # Symmetric codec waveform shaping
            wobble = ((step + idx * 3) % 5) - 2
            dist = abs(idx - 4.5) / 5.0
            h = max(3, min(42, int(base_h * (1.05 - 0.55 * dist)) + wobble * 2))
            x0 = 8 + idx * 22
            self.bar_canvas.coords(rid, x0, 44 - h, x0 + 16, 44)

    def _hide_if_same(self, seq: int) -> None:
        if seq == self._session_seq:
            self.withdraw()
