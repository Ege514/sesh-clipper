import json
import queue
import threading
import time
import winsound
from typing import Callable, Dict, Optional

import cv2
import keyboard
import mss
import numpy as np
import requests
import urllib3

from .config import get_resource_path
from .game_detector import detect_active_game
from .replay_engine import ReplayEngine, _downsample_to_16k_mono

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

WAKE_PHRASES = (
    "klip al",
    "ses kaydet",
    "sesi kaydet",
    "klip kaydet",
    "kayıt al",
    "klip de",
)


class SmartTriggerManager:
    """Coordinates Voice Command (Vosk), Hybrid Action+Reaction, PTT Q&A (Alt+V), and Global Hotkey."""

    def __init__(
        self,
        engine: ReplayEngine,
        config: Dict,
        on_trigger_fired: Callable[[str], None],
        on_ptt_question: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.engine = engine
        self.config = config
        self.on_trigger_fired = on_trigger_fired
        self.on_ptt_question = on_ptt_question

        self._running = False
        self._hotkey_registered: Optional[str] = None
        self._ptt_registered: Optional[str] = None
        self._ptt_busy = False
        self._vosk_model = None
        self._last_voice_ts = 0.0
        self._last_hybrid_ts = 0.0
        self._last_game_action_ts = 0.0
        self._seen_lol_event_ids = set()

    def start(self) -> None:
        if self._running:
            return
        self._running = True

        # 1. Global Hotkey (F9 default)
        hk = str(self.config.get("hotkey", "F9")).strip() or "F9"
        try:
            self._hotkey_registered = hk
            keyboard.add_hotkey(hk, self._handle_manual_hotkey)
        except Exception:
            self._hotkey_registered = None

        # 1b. Coach Push-To-Ask Hotkey (Alt+V default)
        ptt = str(self.config.get("coachPttHotkey", "alt+v")).strip() or "alt+v"
        if self.on_ptt_question:
            try:
                self._ptt_registered = ptt
                keyboard.add_hotkey(ptt, self._handle_ptt_hotkey)
            except Exception:
                self._ptt_registered = None

        # 2. Offline Vosk Voice Command Thread
        if self.config.get("voiceEnabled", True):
            threading.Thread(target=self._run_vosk_listener, daemon=True).start()

        # 3. Hybrid Game Action + Voice Reaction Thread
        if self.config.get("hybridEnabled", True):
            threading.Thread(target=self._run_game_action_watcher, daemon=True).start()
            threading.Thread(target=self._run_reaction_watcher, daemon=True).start()

    def stop(self) -> None:
        self._running = False
        if self._hotkey_registered:
            try:
                keyboard.remove_hotkey(self._hotkey_registered)
            except Exception:
                pass
            self._hotkey_registered = None
        if self._ptt_registered:
            try:
                keyboard.remove_hotkey(self._ptt_registered)
            except Exception:
                pass
            self._ptt_registered = None

    def _fire(self, trigger_type: str) -> None:
        self.on_trigger_fired(trigger_type)
        self.engine.capture_clip_async(trigger_type)

    def _handle_manual_hotkey(self) -> None:
        if self._running:
            self._fire("MANUAL_HOTKEY")

    def _handle_ptt_hotkey(self) -> None:
        if not self._running or not self.on_ptt_question or self._ptt_busy:
            return
        self._ptt_busy = True
        threading.Thread(target=self._capture_and_transcribe_question, daemon=True).start()

    def _capture_and_transcribe_question(self) -> None:
        try:
            try:
                winsound.Beep(740, 65)
                winsound.Beep(1100, 75)
            except Exception:
                pass
            t0 = time.time()
            time.sleep(3.2)
            t1 = time.time()
            try:
                winsound.Beep(520, 80)
            except Exception:
                pass

            mic = self.engine.mic_ring
            with mic.lock:
                chunks = [pcm for (ts, pcm) in mic.ring if t0 <= ts <= t1]

            question = ""
            if chunks and self._vosk_model is not None:
                try:
                    import vosk  # type: ignore

                    rec = vosk.KaldiRecognizer(self._vosk_model, 16000)
                    raw_16k = _downsample_to_16k_mono(
                        b"".join(chunks), mic.sample_rate, mic.channels
                    )
                    if raw_16k:
                        rec.AcceptWaveform(raw_16k)
                        question = json.loads(rec.FinalResult()).get("text", "").strip()
                except Exception:
                    question = ""

            if not question:
                question = "Durumumuz ne, kim satıyor ve ne eşya alayım?"
            if self.on_ptt_question:
                self.on_ptt_question(question)
        finally:
            self._ptt_busy = False

    def _run_vosk_listener(self) -> None:
        try:
            import vosk  # type: ignore
        except Exception:
            return

        model_dir = get_resource_path("models/vosk-model-small-tr-0.3")
        if not model_dir.exists():
            return

        try:
            vosk.SetLogLevel(-1)
            model = vosk.Model(str(model_dir))
            self._vosk_model = model
            grammar = json.dumps(
                ["klip", "al", "ses", "sesi", "kaydet", "kayıt", "de", "[unk]"],
                ensure_ascii=False,
            )
            rec = vosk.KaldiRecognizer(model, 16000, grammar)
        except Exception:
            return

        while self._running:
            try:
                pcm = self.engine.vosk_queue.get(timeout=0.5)
            except queue.Empty:
                continue

            if rec.AcceptWaveform(pcm):
                text = json.loads(rec.Result()).get("text", "").lower()
            else:
                text = json.loads(rec.PartialResult()).get("partial", "").lower()

            if text and any(p in text for p in WAKE_PHRASES):
                now = time.time()
                if now - self._last_voice_ts > 14.0:
                    self._last_voice_ts = now
                    rec.Reset()
                    self._fire("VOICE_COMMAND")

    def _run_game_action_watcher(self) -> None:
        """Poll LoL Live Client Data API or 2-FPS OpenCV screen delta for other games."""
        prev_gray = None
        baseline_delta = 10.0

        with mss.mss() as sct:
            monitor = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
            while self._running:
                game = detect_active_game()
                if game == "LoL":
                    try:
                        r = requests.get(
                            "https://127.0.0.1:2999/liveclientdata/eventdata",
                            verify=False,
                            timeout=1.0,
                        )
                        if r.ok:
                            events = r.json().get("Events", [])
                            for ev in events:
                                ev_id = ev.get("EventID")
                                ev_name = ev.get("EventName", "")
                                if ev_id not in self._seen_lol_event_ids:
                                    self._seen_lol_event_ids.add(ev_id)
                                    if ev_name in {
                                        "ChampionKill",
                                        "Multikill",
                                        "Ace",
                                        "BaronKill",
                                        "DragonKill",
                                        "HeraldKill",
                                    }:
                                        self._last_game_action_ts = time.time()
                        time.sleep(0.9)
                        continue
                    except Exception:
                        pass

                # Generic 2-FPS lightweight OpenCV screen intensity burst analyzer
                try:
                    shot = np.asarray(sct.grab(monitor))
                    small = cv2.resize(shot, (160, 90), interpolation=cv2.INTER_AREA)
                    gray = cv2.cvtColor(small, cv2.COLOR_BGRA2GRAY)
                    if prev_gray is not None:
                        diff = float(np.mean(cv2.absdiff(gray, prev_gray)))
                        if diff > max(18.0, baseline_delta * 2.1):
                            self._last_game_action_ts = time.time()
                        baseline_delta = baseline_delta * 0.92 + min(diff, 35.0) * 0.08
                    prev_gray = gray
                except Exception:
                    pass
                time.sleep(0.5)

    def _run_reaction_watcher(self) -> None:
        """Detect sudden laugh/scream spikes in Mic or WASAPI Loopback & match 8s window."""
        while self._running:
            time.sleep(0.25)
            mic = self.engine.mic_ring
            sys_ring = self.engine.loopback_ring

            mic_spike = mic.latest_dbfs > -22.0 and (
                mic.latest_dbfs - mic.baseline_dbfs
            ) > 12.0
            sys_spike = sys_ring.latest_dbfs > -20.0 and (
                sys_ring.latest_dbfs - sys_ring.baseline_dbfs
            ) > 11.0

            if mic_spike or sys_spike:
                now = time.time()
                if (now - self._last_game_action_ts) <= 8.0 and (
                    now - self._last_hybrid_ts
                ) > 25.0:
                    self._last_hybrid_ts = now
                    self._fire("HYBRID_REACTION")
