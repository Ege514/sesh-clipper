import json
import threading
import time
from pathlib import Path
from typing import Callable, Dict, List

import requests

from .config import DEFAULT_API_URL, get_clips_output_dir


class ClipUploadManager:
    """
    Manages the 10-second cancelable countdown queue and persistent offline retry
    for uploading finished clips to Sesh Hub (/api/clips/upload).
    """

    def __init__(
        self,
        config: Dict,
        on_show_countdown: Callable[[Dict, Callable[[str], None]], None],
        on_status: Callable[[str], None],
    ) -> None:
        self.config = config
        self.on_show_countdown = on_show_countdown
        self.on_status = on_status

        self.queue_file = get_clips_output_dir() / "upload_queue.json"
        self.lock = threading.Lock()
        self.canceled_ids = set()
        self._running = False

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        threading.Thread(target=self._retry_loop, daemon=True).start()

    def stop(self) -> None:
        self._running = False

    def _read_queue(self) -> List[Dict]:
        if not self.queue_file.exists():
            return []
        try:
            data = json.loads(self.queue_file.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def _write_queue(self, items: List[Dict]) -> None:
        self.queue_file.write_text(
            json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def enqueue_with_countdown(self, clip_meta: Dict) -> None:
        clip_id = clip_meta["id"]
        # Pop non-blocking 10-second corner toast notification on main UI thread
        self.on_show_countdown(clip_meta, self.cancel_clip)

        def countdown_then_upload() -> None:
            for _ in range(100):  # 10.0 seconds in 100ms steps
                if not self._running or clip_id in self.canceled_ids:
                    self.on_status(f"⛔ Klip yüklemesi iptal edildi (yerelde saklandı).")
                    return
                time.sleep(0.1)

            if not self._try_upload(clip_meta):
                with self.lock:
                    q = self._read_queue()
                    if not any(x.get("id") == clip_id for x in q):
                        q.append(clip_meta)
                        self._write_queue(q)
                self.on_status("📦 Bağlantı bekleniyor — klip kuyruğa alındı.")

        threading.Thread(target=countdown_then_upload, daemon=True).start()

    def cancel_clip(self, clip_id: str) -> None:
        self.canceled_ids.add(clip_id)

    def _try_upload(self, clip_meta: Dict) -> bool:
        file_path = Path(clip_meta["filePath"])
        if not file_path.exists():
            return True  # drop stale missing files

        api_url = str(self.config.get("apiUrl", DEFAULT_API_URL)).strip() or DEFAULT_API_URL
        passcode = str(self.config.get("roomPasscode", "1905")).strip() or "1905"

        self.on_status(f"▲ Sesh Hub'a yükleniyor: {clip_meta['title']}...")
        try:
            with open(file_path, "rb") as fh:
                resp = requests.post(
                    api_url,
                    data={
                        "roomPasscode": passcode,
                        "recordedBy": str(
                            clip_meta.get(
                                "recordedBy",
                                self.config.get("recordedBy", "Tünel"),
                            )
                        ),
                        "gameName": str(clip_meta.get("gameName", "Diğer")),
                        "triggerType": str(
                            clip_meta.get("triggerType", "MANUAL_HOTKEY")
                        ),
                        "title": str(clip_meta.get("title", file_path.stem)),
                        "duration": str(clip_meta.get("duration", 25)),
                    },
                    files={"file": (file_path.name, fh, "video/mp4")},
                    timeout=45,
                )
            if resp.status_code in (200, 201):
                self.on_status(f"✅ YAYINDA: {clip_meta['title']}")
                return True
            self.on_status(f"⚠️ Upload HTTP {resp.status_code} — kuyruğa alındı.")
            return False
        except Exception:
            return False

    def _retry_loop(self) -> None:
        while self._running:
            time.sleep(30)
            with self.lock:
                q = self._read_queue()
            if not q:
                continue

            remaining: List[Dict] = []
            for item in q:
                if item.get("id") in self.canceled_ids:
                    continue
                if not self._try_upload(item):
                    remaining.append(item)
            with self.lock:
                self._write_queue(remaining)
