import subprocess
from typing import List, Tuple
import imageio_ffmpeg

CREATE_NO_WINDOW = 0x08000000


def get_ffmpeg_exe() -> str:
    return imageio_ffmpeg.get_ffmpeg_exe()


def _test_encoder(ffmpeg_exe: str, encoder: str, extra_args: List[str]) -> bool:
    """Verify an encoder actually opens and encodes 1 frame on this machine."""
    cmd = [
        ffmpeg_exe,
        "-y",
        "-f",
        "lavfi",
        "-i",
        "color=c=black:s=640x360:d=0.1",
        "-frames:v",
        "2",
        "-c:v",
        encoder,
        *extra_args,
        "-f",
        "null",
        "-",
    ]
    try:
        res = subprocess.run(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=CREATE_NO_WINDOW,
            timeout=6,
        )
        return res.returncode == 0
    except Exception:
        return False


def detect_best_encoder(ffmpeg_exe: str) -> Tuple[str, str, List[str]]:
    """
    Auto-detect best video encoder:
    1. h264_nvenc (NVIDIA GPU)
    2. h264_amf (AMD GPU)
    3. libx264 -preset ultrafast -tune zerolatency (CPU fallback)
    """
    if _test_encoder(ffmpeg_exe, "h264_nvenc", ["-preset", "p4", "-rc", "vbr", "-cq", "23"]):
        return (
            "h264_nvenc",
            "NVIDIA NVENC (h264_nvenc)",
            ["-preset", "p4", "-rc", "vbr", "-cq", "23"],
        )

    if _test_encoder(ffmpeg_exe, "h264_amf", ["-quality", "speed", "-rc", "cqp"]):
        return (
            "h264_amf",
            "AMD AMF (h264_amf)",
            ["-quality", "speed"],
        )

    return (
        "libx264",
        "CPU ULTRAFAST (libx264)",
        ["-preset", "ultrafast", "-tune", "zerolatency", "-crf", "23"],
    )
