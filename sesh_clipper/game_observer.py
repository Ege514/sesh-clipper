import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Callable, Dict, Optional

import requests
import urllib3

from .game_detector import detect_active_game

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


class GameObserver:
    """
    Zero-GPU live observer for LoL/Arena (Live Client Data 1Hz) + CS2 GSI (port 3005).
    Emits high-signal mistake triggers while preserving snapshots for Alt+V Q&A.
    """

    def __init__(
        self,
        config: Dict,
        on_mistake_detected: Callable[[str, str, Dict], None],
    ) -> None:
        self.config = config
        self.on_mistake_detected = on_mistake_detected

        self._running = False
        self._httpd: Optional[HTTPServer] = None
        self._snapshot_lock = threading.Lock()
        self._live_summary = "Aktif maç verisi bekleniyor."

        # LoL diff state
        self._prev_deaths = -1
        self._prev_item_count = -1
        self._seen_event_ids = set()

        # CS2 diff state
        self._cs_prev_deaths = -1
        self._cs_prev_round_phase = ""

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        threading.Thread(target=self._poll_lol_loop, daemon=True).start()
        threading.Thread(target=self._run_cs2_gsi_server, daemon=True).start()

    def stop(self) -> None:
        self._running = False
        if self._httpd is not None:
            try:
                self._httpd.shutdown()
                self._httpd.server_close()
            except Exception:
                pass
            self._httpd = None

    def get_live_snapshot_summary(self) -> str:
        with self._snapshot_lock:
            return self._live_summary

    def _set_summary(self, txt: str) -> None:
        with self._snapshot_lock:
            self._live_summary = txt

    def _poll_lol_loop(self) -> None:
        while self._running:
            game = detect_active_game()
            if game == "LoL":
                try:
                    r = requests.get(
                        "https://127.0.0.1:2999/liveclientdata/allgamedata",
                        verify=False,
                        timeout=1.0,
                    )
                    if r.ok:
                        self._inspect_lol_data(r.json())
                except Exception:
                    pass
            else:
                self._prev_deaths = -1
                self._seen_event_ids.clear()
            time.sleep(1.0)

    def _inspect_lol_data(self, data: Dict) -> None:
        ap = data.get("activePlayer", {})
        all_players = data.get("allPlayers", [])
        events = data.get("events", {}).get("Events", [])

        summoner = str(ap.get("summonerName", "")).strip()
        gold = int(float(ap.get("currentGold", 0) or 0))
        level = int(ap.get("level", 1) or 1)

        me = None
        for p in all_players:
            if p.get("summonerName") == summoner or p.get("riotIdGameName") == summoner:
                me = p
                break
        if me is None and all_players:
            me = all_players[0]

        scores = me.get("scores", {}) if me else {}
        kills = int(scores.get("kills", 0))
        deaths = int(scores.get("deaths", 0))
        assists = int(scores.get("assists", 0))
        kda = f"{kills}/{deaths}/{assists}"
        champ = str(me.get("championName", "Şampiyon")) if me else "Şampiyon"
        items = me.get("items", []) if me else []
        item_names = [str(it.get("displayName", "")) for it in items if it.get("displayName")]

        self._set_summary(
            f"LoL ({champ}): KDA {kda} | Seviye {level} | Elde {gold} Altın | Eşyalar: {', '.join(item_names[:5]) or 'Yok'}"
        )

        # 1. Detect Death + Unspent Gold (>= 2500) or Feed Streak
        if self._prev_deaths >= 0 and deaths > self._prev_deaths:
            if gold >= 2500:
                self.on_mistake_detected(
                    "GREEDY_GOLD",
                    f"{champ} ile elinde {gold} altın varken base atmadan öldü (KDA: {kda}).",
                    {"gold": gold, "kda": kda, "heavy": True, "summary": f"altın gold base ölüm {champ}"},
                )
            elif deaths >= 3 and (deaths - kills) >= 2:
                self.on_mistake_detected(
                    "FEED_OR_DEATH",
                    f"{champ} tek başına yakalanıp öldü, mevcut KDA {kda} (seviye {level}).",
                    {"gold": gold, "kda": kda, "heavy": deaths >= 5, "summary": f"ölüm feed {champ}"},
                )
        self._prev_deaths = deaths

        # 2. Detect lost major objective (Dragon / Baron / Turret) while player is behind
        for ev in events:
            eid = ev.get("EventID")
            if eid in self._seen_event_ids:
                continue
            self._seen_event_ids.add(eid)
            ename = ev.get("EventName", "")
            if ename in {"DragonKill", "BaronKill", "HeraldKill"} and str(ev.get("KillerName", "")) != summoner:
                self.on_mistake_detected(
                    "BAD_ITEM_OR_OBJ",
                    f"Tarafsız hedef ({ename}) rakibe verildi, oyuncu {kda} skorunda.",
                    {"gold": gold, "kda": kda, "heavy": False, "summary": f"ejder baron hedef {champ}"},
                )
                break

        # 3. Late level (>= 10) with < 2 completed items check on new purchase
        if len(item_names) != self._prev_item_count and self._prev_item_count >= 0:
            if level >= 10 and len(items) <= 2 and gold < 500:
                self.on_mistake_detected(
                    "BAD_ITEM_OR_OBJ",
                    f"Seviye {level} olmasına rağmen garip/eksik eşya dizilimi ({', '.join(item_names)}).",
                    {"gold": gold, "kda": kda, "heavy": False, "summary": f"item eşya build {champ}"},
                )
        self._prev_item_count = len(item_names)

    def _run_cs2_gsi_server(self) -> None:
        observer = self

        class GSIHandler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0") or 0)
                body = self.rfile.read(length) if length > 0 else b"{}"
                self.send_response(200)
                self.end_headers()
                try:
                    data = json.loads(body.decode("utf-8", errors="ignore"))
                    observer._inspect_cs2_gsi(data)
                except Exception:
                    pass

            def log_message(self, format, *args) -> None:  # noqa: A002
                return

        try:
            self._httpd = HTTPServer(("127.0.0.1", 3005), GSIHandler)
            self._httpd.serve_forever()
        except Exception:
            pass

    def _inspect_cs2_gsi(self, data: Dict) -> None:
        player = data.get("player", {})
        match_stats = player.get("match_stats", {})
        state = player.get("state", {})
        rnd = data.get("round", {})

        kills = int(match_stats.get("kills", 0))
        deaths = int(match_stats.get("deaths", 0))
        assists = int(match_stats.get("assists", 0))
        money = int(state.get("money", 0))
        phase = str(rnd.get("phase", ""))
        kda = f"{kills}/{deaths}/{assists}"

        self._set_summary(f"CS2: KDA {kda} | Para: ${money} | Round: {phase}")

        if self._cs_prev_deaths >= 0 and deaths > self._cs_prev_deaths:
            if deaths >= 3 and (deaths - kills) >= 2:
                self.on_mistake_detected(
                    "CS2_OR_GENERIC",
                    f"CS2'de art arda ölüm! Skor {kda}, para ${money}.",
                    {"gold": money, "kda": kda, "heavy": deaths >= 5, "summary": "cs2 ölüm round"},
                )
        self._cs_prev_deaths = deaths
        self._cs_prev_round_phase = phase
