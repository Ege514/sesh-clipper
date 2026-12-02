import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

DEFAULT_API_URL = "https://sesh-hub.vercel.app/api/clips/upload"

DEFAULT_CONFIG: Dict[str, Any] = {
    "recordedBy": "Tünel",
    "roomPasscode": "1905",
    "apiUrl": DEFAULT_API_URL,
    "micDeviceName": "",
    "loopbackDeviceName": "",
    "resolution": "1080p",
    "fps": 60,
    "hotkey": "F9",
    "voiceEnabled": True,
    "hybridEnabled": True,
    "coachEnabled": True,
    "coachPersona": "SESH_MEMORY",
    "coachCooldownSec": 35,
    "coachLlmBackend": "FALLBACK",
    "ollamaUrl": "http://localhost:11434",
    "ollamaModel": "llama3.2:3b",
    "groqApiKey": "",
    "geminiApiKey": "",
    "coachPttHotkey": "alt+v",
    "customPortraitPath": "",
    "customVoiceModelPath": "",
    "customVoiceRefWavPath": "",
    "customVoiceHookCmd": "",
    "discordNickMap": {"tunel": "Tünel", "bengal": "Bengal", "ysl": "YSL"},
    "githubRepo": "",
}


def get_app_base_dir() -> Path:
    """Return directory containing executable (or project root in dev)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_resource_path(relative_path: str) -> Path:
    """Resolve bundled PyInstaller _MEIPASS resources safely."""
    base = Path(getattr(sys, "_MEIPASS", get_app_base_dir()))
    return base / relative_path


def get_config_path() -> Path:
    """Use config.json beside executable if writable, else AppData fallback."""
    candidate = get_app_base_dir() / "config.json"
    try:
        candidate.parent.mkdir(parents=True, exist_ok=True)
        test_file = candidate.parent / ".sesh_write_test"
        test_file.write_text("ok", encoding="utf-8")
        test_file.unlink(missing_ok=True)
        return candidate
    except OSError:
        appdata = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "SeshClipper"
        appdata.mkdir(parents=True, exist_ok=True)
        return appdata / "config.json"


def get_clips_output_dir() -> Path:
    out = Path.home() / "Videos" / "SeshClips"
    out.mkdir(parents=True, exist_ok=True)
    return out


def load_config() -> Dict[str, Any]:
    path = get_config_path()
    cfg = dict(DEFAULT_CONFIG)
    if path.exists():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                cfg.update(loaded)
        except Exception:
            pass
    return cfg


def save_config(cfg: Dict[str, Any]) -> None:
    path = get_config_path()
    merged = dict(DEFAULT_CONFIG)
    merged.update(cfg)
    path.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")


def list_audio_devices() -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Return (microphones, wasapi_loopback_devices) using PyAudioWPatch."""
    mics: List[Dict[str, Any]] = []
    loopbacks: List[Dict[str, Any]] = []
    try:
        import pyaudiowpatch as pyaudio  # type: ignore

        p = pyaudio.PyAudio()
        try:
            wasapi_info = p.get_host_api_info_by_type(pyaudio.paWASAPI)
            wasapi_idx = wasapi_info.get("index", -1)
        except Exception:
            wasapi_idx = -1

        seen_mics = set()
        for i in range(p.get_device_count()):
            try:
                info = p.get_device_info_by_index(i)
            except Exception:
                continue
            name = str(info.get("name", f"Device {i}")).strip()
            max_in = int(info.get("maxInputChannels", 0))
            is_loopback = bool(info.get("isLoopbackDevice", False))
            host_idx = int(info.get("hostApi", -1))

            if is_loopback:
                loopbacks.append(
                    {
                        "index": i,
                        "name": name,
                        "channels": max(1, int(info.get("maxInputChannels", 2))),
                        "rate": int(info.get("defaultSampleRate", 48000)),
                    }
                )
            elif max_in > 0 and (wasapi_idx == -1 or host_idx == wasapi_idx):
                if name not in seen_mics:
                    seen_mics.add(name)
                    mics.append(
                        {
                            "index": i,
                            "name": name,
                            "channels": min(2, max_in),
                            "rate": int(info.get("defaultSampleRate", 48000)),
                        }
                    )

        # Fallback: also inspect explicit PyAudioWPatch loopback generator
        if not loopbacks and hasattr(p, "get_loopback_device_info_generator"):
            try:
                for info in p.get_loopback_device_info_generator():
                    loopbacks.append(
                        {
                            "index": int(info["index"]),
                            "name": str(info.get("name", "System Loopback")).strip(),
                            "channels": max(1, int(info.get("maxInputChannels", 2))),
                            "rate": int(info.get("defaultSampleRate", 48000)),
                        }
                    )
            except Exception:
                pass
        p.terminate()
    except Exception:
        pass
    return mics, loopbacks
