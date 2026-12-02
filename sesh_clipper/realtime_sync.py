import asyncio
import json
import queue
import threading
import time
from typing import Callable, Dict, Set

# Public Supabase client values matching Sesh Hub web app
DEFAULT_SUPABASE_URL = "https://cwhgzzycfkyrnxgaitmz.supabase.co"
DEFAULT_SUPABASE_ANON_KEY = "sb_publishable_9hEhHuNi9BOt0aHoxT__bg_nSUtZmi9"


class SupabaseRealtimeRoom:
    """
    Lightweight Supabase Realtime Broadcast client ('sesh-live-room') using pure websockets.
    Synchronizes Sesh Coach roasts & voices across all online teammates in milliseconds.
    """

    def __init__(
        self,
        config: Dict,
        on_remote_roast: Callable[[Dict], None],
        on_status: Callable[[str], None],
    ) -> None:
        self.config = config
        self.on_remote_roast = on_remote_roast
        self.on_status = on_status

        self._send_queue: "queue.Queue[Dict]" = queue.Queue()
        self._seen_ids: Set[str] = set()
        self._running = False
        self._connected = False
        self._ref = 1

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        threading.Thread(target=self._thread_entry, daemon=True).start()

    def stop(self) -> None:
        self._running = False
        self._connected = False

    def broadcast_roast(self, payload: Dict) -> None:
        rid = str(payload.get("id", ""))
        if rid:
            self._seen_ids.add(rid)
        self._send_queue.put(payload)

    def _ws_endpoint(self) -> str:
        base = str(self.config.get("supabaseUrl", DEFAULT_SUPABASE_URL)).strip().rstrip("/")
        key = str(self.config.get("supabaseAnonKey", DEFAULT_SUPABASE_ANON_KEY)).strip()
        ws_base = base.replace("https://", "wss://").replace("http://", "ws://")
        return f"{ws_base}/realtime/v1/websocket?apikey={key}&vsn=1.0.0"

    def _next_ref(self) -> str:
        self._ref += 1
        return str(self._ref)

    def _thread_entry(self) -> None:
        asyncio.run(self._run_loop())

    async def _run_loop(self) -> None:
        try:
            import websockets  # type: ignore
        except Exception:
            return

        while self._running:
            try:
                uri = self._ws_endpoint()
                async with websockets.connect(uri, ping_interval=None, open_timeout=10) as ws:
                    join_msg = {
                        "topic": "realtime:sesh-live-room",
                        "event": "phx_join",
                        "payload": {
                            "config": {
                                "broadcast": {"ack": False, "self": False},
                                "presence": {"key": ""},
                            }
                        },
                        "ref": self._next_ref(),
                    }
                    await ws.send(json.dumps(join_msg))
                    self._connected = True
                    last_hb = time.time()

                    while self._running:
                        # 1. Drain outbound broadcasts
                        while not self._send_queue.empty():
                            item = self._send_queue.get_nowait()
                            msg = {
                                "topic": "realtime:sesh-live-room",
                                "event": "broadcast",
                                "payload": {
                                    "type": "broadcast",
                                    "event": "coach-roast",
                                    "payload": item,
                                },
                                "ref": self._next_ref(),
                            }
                            await ws.send(json.dumps(msg))

                        # 2. Heartbeat every 25s
                        if time.time() - last_hb > 25.0:
                            hb = {
                                "topic": "phoenix",
                                "event": "heartbeat",
                                "payload": {},
                                "ref": self._next_ref(),
                            }
                            await ws.send(json.dumps(hb))
                            last_hb = time.time()

                        # 3. Poll incoming broadcast
                        try:
                            raw = await asyncio.wait_for(ws.recv(), timeout=0.15)
                            data = json.loads(raw)
                            if (
                                data.get("topic") == "realtime:sesh-live-room"
                                and data.get("event") == "broadcast"
                            ):
                                outer_p = data.get("payload", {})
                                if outer_p.get("event") == "coach-roast":
                                    inner = outer_p.get("payload", {})
                                    rid = str(inner.get("id", ""))
                                    my_pin = str(self.config.get("roomPasscode", "1905")).strip()
                                    if (
                                        inner.get("roomPasscode", "1905") == my_pin
                                        and rid
                                        and rid not in self._seen_ids
                                    ):
                                        self._seen_ids.add(rid)
                                        self.on_remote_roast(inner)
                        except asyncio.TimeoutError:
                            continue
            except Exception:
                self._connected = False
                if self._running:
                    await asyncio.sleep(4.0)
