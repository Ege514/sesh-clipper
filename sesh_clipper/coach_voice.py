import asyncio
import base64
import os
import subprocess
import tempfile
import uuid
import wave
import winsound
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np

from .coach_portraits import PERSONAS
from .gpu_ffmpeg import CREATE_NO_WINDOW, get_ffmpeg_exe


class CoachVoiceEngine:
    """
    Zero-GPU voice synthesizer via edge-tts + bundled FFmpeg WAV decoder,
    with optional custom RVC/XTTS external hook and offline Windows SAPI fallback.
    """

    def __init__(self, config: Dict) -> None:
        self.config = config
        self.ffmpeg_exe = get_ffmpeg_exe()
        self.work_dir = Path(tempfile.gettempdir()) / "SeshCoachAudio"
        self.work_dir.mkdir(parents=True, exist_ok=True)

    def _compute_wav_envelope(self, wav_path: Path) -> tuple[float, List[float]]:
        try:
            with wave.open(str(wav_path), "rb") as wf:
                sr = wf.getframerate()
                ch = wf.getnchannels()
                n_frames = wf.getnframes()
                raw = wf.readframes(n_frames)
            arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
            if ch > 1 and arr.size >= ch:
                arr = arr.reshape(-1, ch).mean(axis=1)
            duration = max(0.8, float(n_frames) / float(max(1, sr)))
            step_samples = max(1, int(sr * 0.06))  # 60ms buckets
            env: List[float] = []
            for start in range(0, arr.size, step_samples):
                seg = arr[start : start + step_samples]
                rms = float(np.sqrt(np.mean(np.square(seg)))) / 11000.0
                env.append(round(min(1.0, max(0.04, rms)), 3))
            return duration, env or [0.35] * 20
        except Exception:
            return 2.5, [0.4, 0.7, 0.5, 0.8, 0.3] * 8

    def _mp3_to_wav(self, mp3_path: Path, wav_path: Path) -> bool:
        cmd = [
            self.ffmpeg_exe,
            "-y",
            "-loglevel",
            "error",
            "-i",
            str(mp3_path),
            "-ac",
            "1",
            "-ar",
            "24000",
            "-c:a",
            "pcm_s16le",
            str(wav_path),
        ]
        try:
            res = subprocess.run(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=CREATE_NO_WINDOW,
                timeout=12,
            )
            return res.returncode == 0 and wav_path.exists()
        except Exception:
            return False

    def _try_custom_voice_hook(self, text: str, wav_path: Path) -> bool:
        hook_cmd = str(self.config.get("customVoiceHookCmd", "")).strip()
        if not hook_cmd:
            return False
        env = os.environ.copy()
        env["SESH_TEXT"] = text
        env["SESH_OUT_WAV"] = str(wav_path)
        env["SESH_MODEL_PTH"] = str(self.config.get("customVoiceModelPath", ""))
        env["SESH_REF_WAV"] = str(self.config.get("customVoiceRefWavPath", ""))
        try:
            res = subprocess.run(
                hook_cmd,
                shell=True,
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=CREATE_NO_WINDOW,
                timeout=20,
            )
            return res.returncode == 0 and wav_path.exists() and wav_path.stat().st_size > 1000
        except Exception:
            return False

    def _try_edge_tts(self, text: str, persona_id: str, mp3_path: Path) -> bool:
        try:
            import edge_tts  # type: ignore

            p = PERSONAS.get(persona_id, PERSONAS["SESH_MEMORY"])

            async def _gen() -> None:
                comm = edge_tts.Communicate(
                    text=text,
                    voice=p["voice"],
                    rate=p["rate"],
                    pitch=p["pitch"],
                )
                await comm.save(str(mp3_path))

            asyncio.run(_gen())
            return mp3_path.exists() and mp3_path.stat().st_size > 400
        except Exception:
            return False

    def _try_sapi_fallback(self, text: str, wav_path: Path) -> bool:
        """Offline Windows SAPI speech fallback if edge-tts cannot reach network."""
        safe_txt = text.replace("'", " ").replace('"', " ")
        ps_cmd = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            f"$s.SetOutputToWaveFile('{str(wav_path)}'); "
            f"$s.Speak('{safe_txt}'); "
            "$s.Dispose();"
        )
        try:
            res = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_cmd],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=CREATE_NO_WINDOW,
                timeout=12,
            )
            return res.returncode == 0 and wav_path.exists()
        except Exception:
            return False

    def synthesize(self, text: str, persona_id: str) -> Dict:
        uid = uuid.uuid4().hex[:10]
        mp3_path = self.work_dir / f"coach_{uid}.mp3"
        wav_path = self.work_dir / f"coach_{uid}.wav"

        mp3_b64 = ""
        has_wav = False

        if self._try_custom_voice_hook(text, wav_path):
            has_wav = True
            # Compress compact MP3 copy for optional room broadcast under 140 KB
            subprocess.run(
                [
                    self.ffmpeg_exe, "-y", "-loglevel", "error", "-i", str(wav_path),
                    "-b:a", "48k", str(mp3_path),
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=CREATE_NO_WINDOW,
                timeout=8,
            )
        elif self._try_edge_tts(text, persona_id, mp3_path):
            has_wav = self._mp3_to_wav(mp3_path, wav_path)

        if not has_wav:
            has_wav = self._try_sapi_fallback(text, wav_path)

        if mp3_path.exists() and mp3_path.stat().st_size < 140_000:
            mp3_b64 = base64.b64encode(mp3_path.read_bytes()).decode("ascii")

        if has_wav:
            duration, envelope = self._compute_wav_envelope(wav_path)
        else:
            duration, envelope = max(2.2, len(text) * 0.06), [0.5, 0.25, 0.7] * 12

        return {
            "wavPath": str(wav_path) if has_wav else "",
            "mp3B64": mp3_b64,
            "duration": duration,
            "envelope": envelope,
        }

    def decode_broadcast_audio(self, mp3_b64: str, text: str, persona_id: str) -> Dict:
        """Decode base64 MP3 received from room broadcast or re-synthesize locally."""
        if mp3_b64:
            uid = uuid.uuid4().hex[:10]
            mp3_path = self.work_dir / f"rx_{uid}.mp3"
            wav_path = self.work_dir / f"rx_{uid}.wav"
            try:
                mp3_path.write_bytes(base64.b64decode(mp3_b64))
                if self._mp3_to_wav(mp3_path, wav_path):
                    duration, envelope = self._compute_wav_envelope(wav_path)
                    return {
                        "wavPath": str(wav_path),
                        "mp3B64": "",
                        "duration": duration,
                        "envelope": envelope,
                    }
            except Exception:
                pass
        return self.synthesize(text, persona_id)

    def play_wav(self, wav_path: str) -> None:
        if not wav_path or not Path(wav_path).exists():
            return
        try:
            winsound.PlaySound(
                wav_path, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT
            )
        except Exception:
            pass
