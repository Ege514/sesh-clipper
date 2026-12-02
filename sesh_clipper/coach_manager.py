import threading
import time
import uuid
from typing import Callable, Dict, Optional

from .coach_brain import CoachBrain
from .coach_memory import CoachMemoryStore
from .coach_voice import CoachVoiceEngine
from .game_observer import GameObserver
from .realtime_sync import SupabaseRealtimeRoom
from .replay_engine import ReplayEngine


class SeshCoachManager:
    """
    Coordinates Sesh Coach AI: live game observer, Discord RAG memory,
    anti-spam cooldown (>=35s), voice synthesis, MGS Codec overlay,
    multi-client Supabase Broadcast, and automatic #KoçRoast clips.
    """

    def __init__(
        self,
        config: Dict,
        engine: Optional[ReplayEngine],
        memory: CoachMemoryStore,
        on_show_codec: Callable[[Dict], None],
        on_status: Callable[[str], None],
    ) -> None:
        self.config = config
        self.engine = engine
        self.memory = memory
        self.on_show_codec = on_show_codec
        self.on_status = on_status

        self.voice = CoachVoiceEngine(config)
        self.brain = CoachBrain(config, memory)
        self.observer = GameObserver(config, self._on_mistake_event)
        self.realtime = SupabaseRealtimeRoom(
            config=config,
            on_remote_roast=self._on_remote_roast,
            on_status=on_status,
        )

        self._running = False
        self._last_roast_ts = 0.0
        self._roast_lock = threading.Lock()

    def attach_engine(self, engine: Optional[ReplayEngine]) -> None:
        self.engine = engine

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self.realtime.start()
        if self.config.get("coachEnabled", True):
            self.observer.start()
        self.on_status("🎙️ Sesh Koç // MGS Codec telsizi aktif.")

    def stop(self) -> None:
        self._running = False
        self.observer.stop()
        self.realtime.stop()

    def _on_mistake_event(self, category: str, situation_text: str, ctx: Dict) -> None:
        if not self._running or not self.config.get("coachEnabled", True):
            return
        cooldown = max(35, int(self.config.get("coachCooldownSec", 35) or 35))
        now = time.time()
        with self._roast_lock:
            if now - self._last_roast_ts < cooldown:
                return
            self._last_roast_ts = now

        threading.Thread(
            target=self._execute_roast,
            args=(category, situation_text, ctx),
            daemon=True,
        ).start()

    def _execute_roast(self, category: str, situation_text: str, ctx: Dict) -> None:
        persona = str(self.config.get("coachPersona", "SESH_MEMORY"))
        target = str(self.config.get("recordedBy", "Tünel"))
        text, severity = self.brain.generate_roast(
            persona_id=persona,
            target_member=target,
            category=category,
            situation_text=situation_text,
            ctx=ctx,
        )
        self._deliver_speech(
            persona_id=persona,
            target_member=target,
            text=text,
            severity=severity,
            record_clip=(severity == "HEAVY"),
        )

    def handle_ptt_question(self, question: str) -> None:
        if not self._running:
            return
        threading.Thread(
            target=self._execute_ptt_answer, args=(question,), daemon=True
        ).start()

    def _execute_ptt_answer(self, question: str) -> None:
        persona = str(self.config.get("coachPersona", "SESH_MEMORY"))
        target = str(self.config.get("recordedBy", "Tünel"))
        summary = self.observer.get_live_snapshot_summary()
        self.on_status(f"🗣️ Soru ({target}): {question}")
        answer = self.brain.answer_question(persona, target, question, summary)
        self._deliver_speech(
            persona_id=persona,
            target_member=target,
            text=answer,
            severity="NORMAL",
            record_clip=False,
        )

    def trigger_test_roast(self) -> None:
        threading.Thread(
            target=self._execute_roast,
            args=(
                "GREEDY_GOLD",
                "Test yayını: 3100 altınla base atmadan kule altında öldü.",
                {"gold": 3100, "kda": "1/6/2", "heavy": False, "summary": "altın base"},
            ),
            daemon=True,
        ).start()

    def _deliver_speech(
        self,
        persona_id: str,
        target_member: str,
        text: str,
        severity: str,
        record_clip: bool,
    ) -> None:
        audio_res = self.voice.synthesize(text, persona_id)
        roast_id = uuid.uuid4().hex[:12]

        # Broadcast to all friends in sesh-live-room
        self.realtime.broadcast_roast(
            {
                "id": roast_id,
                "roomPasscode": str(self.config.get("roomPasscode", "1905")).strip(),
                "personaId": persona_id,
                "targetMember": target_member,
                "text": text,
                "severity": severity,
                "mp3B64": audio_res.get("mp3B64", ""),
            }
        )

        # Pop local MGS Codec overlay & play voice
        self.on_show_codec(
            {
                "personaId": persona_id,
                "targetMember": target_member,
                "text": text,
                "duration": audio_res["duration"],
                "envelope": audio_res["envelope"],
                "customPortraitPath": str(self.config.get("customPortraitPath", "")),
            }
        )
        self.voice.play_wav(audio_res.get("wavPath", ""))
        self.on_status(f"🎙️ [{persona_id} -> {target_member}]: {text}")

        # Trigger automatic #KoçRoast clip archive if heavy fail
        if record_clip and self.engine is not None:
            self.engine.capture_clip_async(
                trigger_type="AUTO_GAME",
                title_tag="#KoçRoast",
                roast_wav_path=audio_res.get("wavPath", ""),
            )

    def _on_remote_roast(self, payload: Dict) -> None:
        if not self._running:
            return
        threading.Thread(
            target=self._play_remote_roast, args=(payload,), daemon=True
        ).start()

    def _play_remote_roast(self, payload: Dict) -> None:
        persona_id = str(payload.get("personaId", "SESH_MEMORY"))
        target = str(payload.get("targetMember", "Ekip"))
        text = str(payload.get("text", "")).strip()
        mp3_b64 = str(payload.get("mp3B64", ""))
        if not text:
            return

        audio_res = self.voice.decode_broadcast_audio(mp3_b64, text, persona_id)
        self.on_show_codec(
            {
                "personaId": persona_id,
                "targetMember": target,
                "text": text,
                "duration": audio_res["duration"],
                "envelope": audio_res["envelope"],
                "customPortraitPath": str(self.config.get("customPortraitPath", "")),
            }
        )
        self.voice.play_wav(audio_res.get("wavPath", ""))
        self.on_status(f"📡 [TELSİZ {target}]: {text}")
