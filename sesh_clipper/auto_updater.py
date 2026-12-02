import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Callable, Dict, Optional, Tuple

import requests

from . import APP_VERSION
from .config import get_app_base_dir
from .gpu_ffmpeg import CREATE_NO_WINDOW

DEFAULT_GITHUB_REPO = "Ege514/sesh-clipper"
DETACHED_PROCESS = 0x00000008


def parse_version(tag: str) -> Tuple[int, ...]:
    nums = [int(x) for x in re.findall(r"\d+", str(tag))]
    return tuple(nums) if nums else (0,)


def is_newer_version(remote_tag: str, current_ver: str = APP_VERSION) -> bool:
    return parse_version(remote_tag) > parse_version(current_ver)


def detect_github_repo(config: Dict) -> str:
    """Resolve owner/repo from config.json, local git remote, or default."""
    cfg_repo = str(config.get("githubRepo", "")).strip()
    if "/" in cfg_repo:
        return cfg_repo.strip("/")

    # Inspect .git/config if running inside a cloned repo
    git_cfg = get_app_base_dir() / ".git" / "config"
    if git_cfg.exists():
        try:
            raw = git_cfg.read_text(encoding="utf-8", errors="ignore")
            m = re.search(
                r"github\.com[:/]([A-Za-z0-9_.\-]+/[A-Za-z0-9_.\-]+?)(?:\.git)?\s*$",
                raw,
                re.MULTILINE,
            )
            if m:
                return m.group(1)
        except Exception:
            pass

    return DEFAULT_GITHUB_REPO


def check_for_update(config: Dict) -> Optional[Dict]:
    """Query GitHub releases/latest and return update metadata if newer version exists."""
    repo = detect_github_repo(config)
    api_url = f"https://api.github.com/repos/{repo}/releases/latest"
    try:
        r = requests.get(
            api_url,
            headers={"Accept": "application/vnd.github+json"},
            timeout=8,
        )
        if not r.ok:
            return None
        data = r.json()
        tag = str(data.get("tag_name", "")).strip()
        if not tag or not is_newer_version(tag, APP_VERSION):
            return None

        assets = data.get("assets", [])
        exe_asset = None
        for a in assets:
            name = str(a.get("name", "")).lower()
            if name == "seshclipper.exe" or name.endswith(".exe"):
                exe_asset = a
                break
        if not exe_asset or not exe_asset.get("browser_download_url"):
            return None

        return {
            "version": tag,
            "downloadUrl": str(exe_asset["browser_download_url"]),
            "size": int(exe_asset.get("size", 0) or 0),
            "repo": repo,
        }
    except Exception:
        return None


def download_and_apply_update(
    download_url: str,
    on_status: Callable[[str], None],
) -> bool:
    """
    Download new SeshClipper.exe and spawn a tiny .bat script to swap the running
    binary cleanly without touching config.json or coach_memory.json.
    """
    tmp_dir = Path(tempfile.gettempdir())
    staged_exe = tmp_dir / "SeshClipper_update.exe"

    on_status("⬇️ Yeni sürüm indiriliyor...")
    try:
        with requests.get(download_url, stream=True, timeout=120) as resp:
            if not resp.ok:
                on_status(f"⚠️ Güncelleme indirilemedi (HTTP {resp.status_code}).")
                return False
            with open(staged_exe, "wb") as fh:
                for chunk in resp.iter_content(chunk_size=262144):
                    if chunk:
                        fh.write(chunk)
    except Exception as exc:
        on_status(f"⚠️ Güncelleme indirme hatası: {exc}")
        return False

    if not staged_exe.exists() or staged_exe.stat().st_size < 1_000_000:
        on_status("⚠️ İndirilen güncelleme dosyası eksik veya bozuk.")
        return False

    if not getattr(sys, "frozen", False):
        on_status(f"ℹ️ Dev modu: Güncelleme indirildi ({staged_exe}).")
        return False

    target_exe = Path(sys.executable).resolve()
    bat_path = tmp_dir / "sesh_apply_update.bat"
    bat_body = (
        "@echo off\n"
        "timeout /t 2 /nobreak > nul\n"
        ":retry\n"
        f'move /y "{staged_exe}" "{target_exe}" > nul 2>&1\n'
        "if errorlevel 1 (\n"
        "    timeout /t 1 /nobreak > nul\n"
        "    goto retry\n"
        ")\n"
        f'start "" "{target_exe}"\n'
        'del "%~f0"\n'
    )
    bat_path.write_text(bat_body, encoding="utf-8")

    on_status("🔄 Güncelleme uygulanıyor, Sesh Clipper yeniden başlatılıyor...")
    subprocess.Popen(
        ["cmd", "/c", str(bat_path)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=CREATE_NO_WINDOW | DETACHED_PROCESS,
    )
    return True
