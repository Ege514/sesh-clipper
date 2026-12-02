import collections
import datetime
import math
import os
import queue
import shutil
import subprocess
import tempfile
import threading
import time
import wave
import winsound
from pathlib import Path
from typing import Callable, Deque, Dict, List, Optional, Tuple

import numpy as np

from .config import get_clips_output_dir
from .game_detector import detect_active_game
from .gpu_ffmpeg import CREATE_NO_WINDOW, detect_best_encoder, get_ffmpeg_exe


_PA_LOCK = threading.Lock()
_SHARED_PA = None
_SHARED_PA_REFS = 0


def _acquire_pyaudio():
    global _SHARED_PA, _SHARED_PA_REFS
    with _PA_LOCK:
        if _SHARED_PA is None:
            import pyaudiowpatch as pyaudio  # type: ignore

            _SHARED_PA = pyaudio.PyAudio()
        _SHARED_PA_REFS += 1
        return _SHARED_PA


def _release_pyaudio() -> None:
    global _SHARED_PA, _SHARED_PA_REFS
    with _PA_LOCK:
        _SHARED_PA_REFS = max(0, _SHARED_PA_REFS - 1)
        if _SHARED_PA_REFS == 0 and _SHARED_PA is not None:
            try:
                _SHARED_PA.terminate()
            except Exception:
                pass
            _SHARED_PA = None


def _pcm_dbfs(pcm_bytes: bytes) -> float:
    if not pcm_bytes:
        return -90.0
    arr = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32)
    if arr.size == 0:
        return -90.0
    rms = float(np.sqrt(np.mean(np.square(arr))))
    if rms < 1.0:
        return -90.0
    return 20.0 * math.log10(rms / 32768.0)


def _downsample_to_16k_mono(
    pcm_bytes: bytes, src_rate: int, src_channels: int
) -> bytes:
    if not pcm_bytes:
        return b""
    arr = np.frombuffer(pcm_bytes, dtype=np.int16)
    if src_channels > 1:
        trim = (arr.size // src_channels) * src_channels
        if trim == 0:
            return b""
        arr = arr[:trim].reshape(-1, src_channels).mean(axis=1).astype(np.int16)
    if src_rate == 16000 or arr.size < 2:
        return arr.tobytes()
    ratio = 16000.0 / float(src_rate)
    out_len = max(1, int(round(arr.size * ratio)))
    idx = np.linspace(0, arr.size - 1, out_len)
    resampled = np.interp(idx, np.arange(arr.size), arr.astype(np.float32)).astype(
        np.int16
    )
    return resampled.tobytes()


class AudioRingStream:
    """Captures Mic or WASAPI Loopback audio continuously into a 55s RAM ring."""

    def __init__(
        self,
        device_name: str = "",
        is_loopback: bool = False,
        max_seconds: float = 55.0,
        vosk_queue: Optional[queue.Queue] = None,
    ) -> None:
        self.device_name = device_name
        self.is_loopback = is_loopback
        self.max_seconds = max_seconds
        self.vosk_queue = vosk_queue

        self.sample_rate = 48000
        self.channels = 2 if is_loopback else 1
        self.ring: Deque[Tuple[float, bytes]] = collections.deque()
        self.lock = threading.Lock()
        self.latest_dbfs = -90.0
        self.baseline_dbfs = -52.0
        self._running = False
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False

    def _pick_device_info(self, pa) -> Optional[Dict]:
        target = self.device_name.strip().lower()
        candidates: List[Dict] = []

        if self.is_loopback:
            if hasattr(pa, "get_loopback_device_info_generator"):
                for info in pa.get_loopback_device_info_generator():
                    candidates.append(info)
            if not candidates:
                for i in range(pa.get_device_count()):
                    info = pa.get_device_info_by_index(i)
                    if info.get("isLoopbackDevice", False):
                        candidates.append(info)
            # Match default WASAPI speaker if requested name empty
            if not target and candidates:
                try:
                    wasapi = pa.get_host_api_info_by_type(pa.get_host_api_info_by_index(0)["type"])
                    _ = wasapi
                except Exception:
                    pass
                try:
                    default_out = pa.get_default_wasapi_loopback()
                    if default_out:
                        return default_out
                except Exception:
                    pass
        else:
            for i in range(pa.get_device_count()):
                info = pa.get_device_info_by_index(i)
                if (
                    not info.get("isLoopbackDevice", False)
                    and int(info.get("maxInputChannels", 0)) > 0
                ):
                    candidates.append(info)
            if not target:
                try:
                    return pa.get_default_input_device_info()
                except Exception:
                    pass

        for c in candidates:
            if target and target in str(c.get("name", "")).lower():
                return c
        return candidates[0] if candidates else None

    def _run(self) -> None:
        try:
            import pyaudiowpatch as pyaudio  # type: ignore

            pa = _acquire_pyaudio()
        except Exception:
            return

        stream = None
        try:
            with _PA_LOCK:
                dev = self._pick_device_info(pa)
                if not dev:
                    return
                self.sample_rate = int(dev.get("defaultSampleRate", 48000))
                max_ch = int(dev.get("maxInputChannels", 1))
                self.channels = min(2, max(1, max_ch))
                frames_per_buf = max(512, int(self.sample_rate * 0.05))  # 50ms chunks

                stream = pa.open(
                    format=pyaudio.paInt16,
                    channels=self.channels,
                    rate=self.sample_rate,
                    input=True,
                    input_device_index=int(dev["index"]),
                    frames_per_buffer=frames_per_buf,
                )

            while self._running:
                try:
                    data = stream.read(frames_per_buf, exception_on_overflow=False)
                except Exception:
                    time.sleep(0.05)
                    continue
                now = time.time()
                db = _pcm_dbfs(data)
                self.latest_dbfs = db
                # Slow EMA baseline for spike detection
                self.baseline_dbfs = self.baseline_dbfs * 0.985 + min(db, -22.0) * 0.015

                with self.lock:
                    self.ring.append((now, data))
                    cutoff = now - self.max_seconds
                    while self.ring and self.ring[0][0] < cutoff:
                        self.ring.popleft()

                if self.vosk_queue is not None:
                    mono_16k = _downsample_to_16k_mono(
                        data, self.sample_rate, self.channels
                    )
                    if mono_16k:
                        try:
                            self.vosk_queue.put_nowait(mono_16k)
                        except queue.Full:
                            pass
        except Exception:
            pass
        finally:
            with _PA_LOCK:
                try:
                    if stream is not None:
                        stream.stop_stream()
                        stream.close()
                except Exception:
                    pass
            _release_pyaudio()

    def export_wav_window(self, start_ts: float, end_ts: float, out_path: Path) -> bool:
        with self.lock:
            chunks = [
                data for (ts, data) in self.ring if start_ts <= ts <= end_ts
            ]
        if not chunks:
            return False
        raw = b"".join(chunks)
        with wave.open(str(out_path), "wb") as wf:
            wf.setnchannels(self.channels)
            wf.setsampwidth(2)
            wf.setframerate(self.sample_rate)
            wf.writeframes(raw)
        return True


class ReplayEngine:
    """Manages FFmpeg rolling 30s+ video segments, dual audio rings, and clip export."""

    def __init__(
        self,
        config: Dict,
        on_clip_ready: Callable[[Dict], None],
        on_status: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.config = config
        self.on_clip_ready = on_clip_ready
        self.on_status = on_status

        self.ffmpeg_exe = get_ffmpeg_exe()
        self.encoder_name, self.encoder_label, self.encoder_args = (
            detect_best_encoder(self.ffmpeg_exe)
        )

        self.buffer_dir = Path(tempfile.gettempdir()) / "SeshClipperBuffer"
        self.vosk_queue: queue.Queue = queue.Queue(maxsize=120)

        self.mic_ring = AudioRingStream(
            device_name=str(config.get("micDeviceName", "")),
            is_loopback=False,
            max_seconds=55.0,
            vosk_queue=self.vosk_queue,
        )
        self.loopback_ring = AudioRingStream(
            device_name=str(config.get("loopbackDeviceName", "")),
            is_loopback=True,
            max_seconds=55.0,
            vosk_queue=None,
        )

        self._ffmpeg_proc: Optional[subprocess.Popen] = None
        self._running = False
        self._export_lock = threading.Lock()
        self._last_export_ts = 0.0

    def _emit_status(self, msg: str) -> None:
        if self.on_status:
            self.on_status(msg)

    def start(self) -> None:
        if self._running:
            return
        self._running = True

        # Reset temp rolling buffer
        shutil.rmtree(self.buffer_dir, ignore_errors=True)
        self.buffer_dir.mkdir(parents=True, exist_ok=True)

        self.mic_ring.start()
        self.loopback_ring.start()
        threading.Thread(target=self._video_watchdog_loop, daemon=True).start()
        self._emit_status(f"REJİ AKTİF // {self.encoder_label}")

    def stop(self) -> None:
        self._running = False
        self.mic_ring.stop()
        self.loopback_ring.stop()
        if self._ffmpeg_proc is not None:
            try:
                self._ffmpeg_proc.terminate()
                self._ffmpeg_proc.wait(timeout=3)
            except Exception:
                try:
                    self._ffmpeg_proc.kill()
                except Exception:
                    pass
            self._ffmpeg_proc = None
        shutil.rmtree(self.buffer_dir, ignore_errors=True)
        self._emit_status("BEKLEMEDE")

    def _video_watchdog_loop(self) -> None:
        """Keep rolling FFmpeg segmenter alive across desktop lock / display mode switches."""
        while self._running:
            self._start_video_buffer()
            proc = self._ffmpeg_proc
            if proc is None:
                time.sleep(2.0)
                continue
            while self._running and proc.poll() is None:
                time.sleep(0.5)
            if self._running:
                time.sleep(2.0)

    def _start_video_buffer(self) -> None:
        fps = int(self.config.get("fps", 60))
        res = str(self.config.get("resolution", "1080p"))
        scale_filter = (
            "scale=-2:720" if res == "720p" else "scale=min(1920\\,iw):-2"
        )
        seg_pattern = str(self.buffer_dir / "seg_%03d.ts")

        cmd = [
            self.ffmpeg_exe,
            "-y",
            "-loglevel",
            "error",
            "-f",
            "gdigrab",
            "-framerate",
            str(fps),
            "-draw_mouse",
            "1",
            "-i",
            "desktop",
            "-vf",
            scale_filter,
            "-pix_fmt",
            "yuv420p",
            "-c:v",
            self.encoder_name,
            *self.encoder_args,
            "-g",
            str(fps),
            "-keyint_min",
            str(fps),
            "-f",
            "segment",
            "-segment_time",
            "2",
            "-segment_wrap",
            "30",
            "-reset_timestamps",
            "1",
            seg_pattern,
        ]
        self._ffmpeg_proc = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=CREATE_NO_WINDOW,
        )

    def _beep_confirm(self) -> None:
        try:
            winsound.Beep(880, 75)
            winsound.Beep(1240, 100)
        except Exception:
            pass

    def capture_clip_async(
        self,
        trigger_type: str,
        title_tag: str = "",
        roast_wav_path: str = "",
    ) -> None:
        threading.Thread(
            target=self.export_clip,
            args=(trigger_type, title_tag, roast_wav_path),
            daemon=True,
        ).start()

    def export_clip(
        self,
        trigger_type: str,
        title_tag: str = "",
        roast_wav_path: str = "",
    ) -> Optional[Dict]:
        now = time.time()
        with self._export_lock:
            if now - self._last_export_ts < 5.0:
                return None
            self._last_export_ts = now

        self._beep_confirm()
        game_name = detect_active_game()
        pre_seconds = 25.0
        start_ts = now - pre_seconds

        # On HYBRID_REACTION, extend up to 45s total if laughter / high dBFS continues!
        if trigger_type == "HYBRID_REACTION":
            self._emit_status("🔥 REAKSİYON ALGILANDI — KLİP UZATILIYOR...")
            tail_deadline = now + 20.0  # 25 + 20 = 45s max
            quiet_since: Optional[float] = None
            while time.time() < tail_deadline and self._running:
                time.sleep(0.5)
                mic_hot = self.mic_ring.latest_dbfs > max(
                    -28.0, self.mic_ring.baseline_dbfs + 10.0
                )
                sys_hot = self.loopback_ring.latest_dbfs > max(
                    -26.0, self.loopback_ring.baseline_dbfs + 10.0
                )
                if mic_hot or sys_hot:
                    quiet_since = None
                else:
                    if quiet_since is None:
                        quiet_since = time.time()
                    elif time.time() - quiet_since >= 4.0:
                        break
        else:
            time.sleep(1.5)  # allow current rolling .ts segment to flush

        end_ts = time.time()
        total_duration = round(max(5.0, min(45.0, end_ts - start_ts)), 1)

        # Gather rolling .ts video segments inside [start_ts - 2, end_ts + 1]
        segments: List[Tuple[float, Path]] = []
        if self.buffer_dir.exists():
            for p in self.buffer_dir.glob("seg_*.ts"):
                try:
                    st = p.stat()
                    if st.st_size > 1024 and (start_ts - 2.5) <= st.st_mtime <= (end_ts + 2.0):
                        segments.append((st.st_mtime, p))
                except OSError:
                    continue
        segments.sort(key=lambda x: x[0])

        if not segments:
            self._emit_status("⚠️ Video segmenti hazır değil (2sn bekleyin).")
            return None

        # Copy segments safely before rolling FFmpeg overwrites them
        work_dir = Path(tempfile.mkdtemp(prefix="sesh_export_"))
        try:
            concat_file = work_dir / "concat.txt"
            copied_lines: List[str] = []
            for idx, (_, src_seg) in enumerate(segments):
                dst_seg = work_dir / f"c_{idx:03d}.ts"
                try:
                    shutil.copy2(src_seg, dst_seg)
                    escaped = str(dst_seg).replace("\\", "/").replace("'", "'\\''")
                    copied_lines.append(f"file '{escaped}'")
                except Exception:
                    continue

            if not copied_lines:
                return None

            concat_file.write_text("\n".join(copied_lines), encoding="utf-8")

            mic_wav = work_dir / "mic.wav"
            sys_wav = work_dir / "sys.wav"
            has_mic = self.mic_ring.export_wav_window(start_ts, end_ts, mic_wav)
            has_sys = self.loopback_ring.export_wav_window(start_ts, end_ts, sys_wav)

            out_dir = get_clips_output_dir()
            stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            safe_game = "".join(c for c in game_name if c.isalnum()) or "Clip"
            out_mp4 = out_dir / f"Sesh_{safe_game}_{stamp}.mp4"

            cmd: List[str] = [
                self.ffmpeg_exe,
                "-y",
                "-loglevel",
                "error",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_file),
            ]

            audio_inputs = []
            if has_sys:
                cmd.extend(["-i", str(sys_wav)])
                audio_inputs.append(len(audio_inputs) + 1)
            if has_mic:
                cmd.extend(["-i", str(mic_wav)])
                audio_inputs.append(len(audio_inputs) + 1)
            if roast_wav_path and Path(roast_wav_path).exists():
                cmd.extend(["-i", str(roast_wav_path)])
                audio_inputs.append(len(audio_inputs) + 1)

            if len(audio_inputs) >= 2:
                mix_labels = "".join(f"[{idx}:a]" for idx in audio_inputs)
                cmd.extend(
                    [
                        "-filter_complex",
                        f"{mix_labels}amix=inputs={len(audio_inputs)}:duration=longest:dropout_transition=0[aout]",
                        "-map",
                        "0:v:0",
                        "-map",
                        "[aout]",
                        "-c:v",
                        "copy",
                        "-c:a",
                        "aac",
                        "-b:a",
                        "160k",
                    ]
                )
            elif len(audio_inputs) == 1:
                cmd.extend(
                    [
                        "-map",
                        "0:v:0",
                        "-map",
                        "1:a:0",
                        "-c:v",
                        "copy",
                        "-c:a",
                        "aac",
                        "-b:a",
                        "160k",
                    ]
                )
            else:
                cmd.extend(["-c:v", "copy", "-an"])

            cmd.extend(["-movflags", "+faststart", "-shortest", str(out_mp4)])

            subprocess.run(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=CREATE_NO_WINDOW,
                timeout=25,
            )

            if not out_mp4.exists() or out_mp4.stat().st_size < 2048:
                return None

            trigger_nice = {
                "VOICE_COMMAND": "Sesli Komut",
                "HYBRID_REACTION": "Hibrit Aksiyon",
                "MANUAL_HOTKEY": "Kısayol",
                "AUTO_GAME": "Oyun Olayı",
            }.get(trigger_type, "Klip")
            suffix_tag = f" {title_tag.strip()}" if title_tag.strip() else ""
            title = f"{game_name} // {trigger_nice}{suffix_tag} ({datetime.datetime.now().strftime('%H:%M')})"

            clip_meta = {
                "id": f"local-{int(time.time()*1000)}",
                "filePath": str(out_mp4),
                "title": title,
                "gameName": game_name,
                "triggerType": trigger_type,
                "recordedBy": str(self.config.get("recordedBy", "Tünel")),
                "duration": total_duration,
                "createdAt": datetime.datetime.now().isoformat(),
            }
            self.on_clip_ready(clip_meta)
            self._emit_status(f"📼 KLİP HAZIR: {out_mp4.name}")
            return clip_meta
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)
