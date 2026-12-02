import json
import os
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import requests

DEFAULT_NICK_MAP: Dict[str, str] = {
    "tunel": "Tünel",
    "tünel": "Tünel",
    "tunnel": "Tünel",
    "p1": "Tünel",
    "bengal": "Bengal",
    "p2": "Bengal",
    "ysl": "YSL",
    "p3": "YSL",
}

PLAYER_ID_TO_NAME = {
    "p1": "Tünel",
    "p2": "Bengal",
    "p3": "YSL",
    "Tünel": "Tünel",
    "Bengal": "Bengal",
    "YSL": "YSL",
}

STOPWORDS = {
    "ve", "bir", "bu", "da", "de", "mi", "mu", "ne", "ben", "sen", "biz",
    "ama", "çok", "cok", "var", "yok", "gibi", "daha", "en", "her", "kadar",
    "için", "icin", "ile", "olarak", "zaten", "falan", "filan", "yani", "olan",
}


def get_memory_file_path() -> Path:
    appdata = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "SeshClipper"
    appdata.mkdir(parents=True, exist_ok=True)
    return appdata / "coach_memory.json"


def _tokenize(text: str) -> List[str]:
    words = re.findall(r"[a-zA-ZçğıöşüÇĞİÖŞÜ0-9]+", text.lower())
    return [w for w in words if len(w) > 2 and w not in STOPWORDS]


class CoachMemoryStore:
    """Local Discord Chatlog + Sesh Lexicon/Quotes RAG retrieval memory."""

    def __init__(self, nick_map: Optional[Dict[str, str]] = None) -> None:
        self.path = get_memory_file_path()
        self.nick_map: Dict[str, str] = dict(DEFAULT_NICK_MAP)
        if nick_map:
            for k, v in nick_map.items():
                if k.strip():
                    self.nick_map[k.strip().lower()] = v.strip()

        self.entries: List[Dict] = []
        self.lexicon: List[Dict] = []
        self.load()

    def set_nick_map(self, nick_map: Dict[str, str]) -> None:
        merged = dict(DEFAULT_NICK_MAP)
        for k, v in nick_map.items():
            if k.strip() and v.strip():
                merged[k.strip().lower()] = v.strip()
        self.nick_map = merged

    def resolve_member(self, raw_author: str) -> str:
        clean = raw_author.strip().lower()
        if clean in self.nick_map:
            return self.nick_map[clean]
        for alias, member in self.nick_map.items():
            if alias and alias in clean:
                return member
        return raw_author.strip() or "Ekip"

    def load(self) -> None:
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                self.entries = data.get("entries", [])
                self.lexicon = data.get("lexicon", [])
        except Exception:
            pass

    def save(self) -> None:
        payload = {
            "entries": self.entries[-2500:],  # cap cleanly at 2500 high-signal lines
            "lexicon": self.lexicon[-400:],
        }
        self.path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def _add_entry(self, member: str, text: str, source: str) -> bool:
        clean = " ".join(text.split()).strip()
        if len(clean) < 6 or len(clean) > 260:
            return False
        if clean.startswith("http"):
            return False
        tokens = _tokenize(clean)
        if not tokens:
            return False
        sig = f"{member}:{clean[:60].lower()}"
        if any(e.get("sig") == sig for e in self.entries[-300:]):
            return False
        self.entries.append(
            {
                "sig": sig,
                "member": member,
                "text": clean,
                "source": source,
                "tokens": tokens[:20],
            }
        )
        return True

    def ingest_discord_file(self, file_path: str) -> Tuple[int, str]:
        """Parse DiscordChatExporter JSON or raw TXT chatlog into memory."""
        p = Path(file_path)
        if not p.exists():
            return 0, "Dosya bulunamadı."

        added = 0
        raw = p.read_text(encoding="utf-8", errors="ignore")

        if p.suffix.lower() == ".json":
            try:
                data = json.loads(raw)
                msgs = data.get("messages", []) if isinstance(data, dict) else data
                if isinstance(msgs, list):
                    for m in msgs:
                        if not isinstance(m, dict):
                            continue
                        content = str(m.get("content", "")).strip()
                        author_obj = m.get("author", {})
                        author_name = (
                            str(
                                author_obj.get("nickname")
                                or author_obj.get("name")
                                or "Ekip"
                            )
                            if isinstance(author_obj, dict)
                            else str(author_obj or "Ekip")
                        )
                        member = self.resolve_member(author_name)
                        if self._add_entry(member, content, "discord_json"):
                            added += 1
            except Exception as exc:
                return 0, f"JSON okuma hatası: {exc}"
        else:
            # Parse common TXT formats:
            # [2026-12-01 23:10] tunel: olm napıyoz
            # tunel — 23:10  OR  tunel: text
            current_author = "Ekip"
            pat_bracket = re.compile(r"^\[[^\]]+\]\s*([^:]{2,32}):\s*(.+)$")
            pat_dash = re.compile(r"^([A-Za-z0-9_çğıöşüÇĞİÖŞÜ.\- ]{2,28})\s+[—\-]\s+.+$")
            pat_colon = re.compile(r"^([A-Za-z0-9_çğıöşüÇĞİÖŞÜ.\-]{2,24}):\s+(.+)$")

            for line in raw.splitlines():
                line = line.strip()
                if not line:
                    continue
                m1 = pat_bracket.match(line)
                if m1:
                    member = self.resolve_member(m1.group(1))
                    if self._add_entry(member, m1.group(2), "discord_txt"):
                        added += 1
                    continue
                m2 = pat_dash.match(line)
                if m2:
                    current_author = self.resolve_member(m2.group(1))
                    continue
                m3 = pat_colon.match(line)
                if m3:
                    member = self.resolve_member(m3.group(1))
                    if self._add_entry(member, m3.group(2), "discord_txt"):
                        added += 1
                    continue
                if self._add_entry(current_author, line, "discord_txt"):
                    added += 1

        self.save()
        return added, f"{added} yeni Discord mesajı hafızaya işlendi (Toplam: {len(self.entries)})."

    def sync_from_sesh_hub(self, base_url: str = "https://sesh-hub.vercel.app") -> Tuple[int, str]:
        """Fetch /api/lexicon and /api/quotes from Sesh Hub cleanly."""
        base = base_url.rstrip("/")
        added = 0
        try:
            r_lex = requests.get(f"{base}/api/lexicon", timeout=10)
            if r_lex.ok and isinstance(r_lex.json(), list):
                new_lex = []
                for item in r_lex.json():
                    word = str(item.get("word", "")).strip()
                    meaning = str(item.get("seshMeaning", "")).strip()
                    ex = str(item.get("exampleUsage", "")).strip()
                    member = PLAYER_ID_TO_NAME.get(str(item.get("addedBy", "p1")), "Tünel")
                    if word:
                        new_lex.append({"word": word, "meaning": meaning, "example": ex})
                        if self._add_entry(member, f"{word}: {meaning} {ex}", "sesh_lexicon"):
                            added += 1
                self.lexicon = new_lex

            r_quotes = requests.get(f"{base}/api/quotes", timeout=10)
            if r_quotes.ok and isinstance(r_quotes.json(), list):
                for q in r_quotes.json():
                    text = str(q.get("text", "")).strip()
                    member = PLAYER_ID_TO_NAME.get(str(q.get("authorId", "p1")), "Tünel")
                    if self._add_entry(member, text, "sesh_quote"):
                        added += 1

            self.save()
            return added, f"Sesh Hub senkronizasyonu tamamlandı (+{added} kayıt, toplam {len(self.entries)} anı)."
        except Exception as exc:
            return 0, f"Sesh Hub senkron hatası: {exc}"

    def search_memories(
        self, target_member: str, query_text: str, limit: int = 3
    ) -> List[Dict]:
        """Lightweight keyword + member relevance scoring for RAG prompts."""
        if not self.entries:
            return []
        q_tokens = set(_tokenize(query_text))
        scored: List[Tuple[float, Dict]] = []
        for entry in self.entries:
            score = 0.0
            if entry.get("member", "").lower() == target_member.lower():
                score += 2.2
            etoks = set(entry.get("tokens", []))
            score += 1.8 * len(q_tokens.intersection(etoks))
            if entry.get("source") in ("sesh_quote", "sesh_lexicon"):
                score += 0.6
            if score > 0.5:
                scored.append((score, entry))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [item for _, item in scored[:limit]]

    def get_random_slang_terms(self, limit: int = 4) -> List[str]:
        return [
            f"{x['word']} ({x.get('meaning', '')[:45]})"
            for x in self.lexicon[:limit]
        ]

    def summary_stats(self) -> str:
        counts = {"Tünel": 0, "Bengal": 0, "YSL": 0}
        for e in self.entries:
            m = e.get("member", "")
            if m in counts:
                counts[m] += 1
        return (
            f"Toplam Anı: {len(self.entries)} | Lügat: {len(self.lexicon)} | "
            f"Tünel: {counts['Tünel']} • Bengal: {counts['Bengal']} • YSL: {counts['YSL']}"
        )
