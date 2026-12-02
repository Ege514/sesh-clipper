import random
from typing import Dict, List, Optional, Tuple

import requests

from .coach_memory import CoachMemoryStore

# 160+ ready sarcastic Turkish fallback lines (40+ per persona across game situations)
FALLBACK_LINES: Dict[str, Dict[str, List[str]]] = {
    "SESH_MEMORY": {
        "GREEDY_GOLD": [
            "{target}, cebindeki {gold} altınla mezara mı gideceksin, base atsana be adam!",
            "Oğlum {target}, üzerinde {gold} gold birikmiş dükkan mı açıyorsun base'e dön!",
            "{target} yine {gold} altınla ölüp karşıya bayram harçlığı dağıttı!",
            "Harbi diyorum {target}, {gold} gold harcamadan ölmek Sesh tarihine geçer!",
            "{target} bu gidişle kredi çekip yine item almadan tek yiyecek!",
            "Kanka {target}, elindeki {gold} goldla kuleyi satın alırdın niye base atmadın?",
            "{target} ekonomiyi canlandırmak için {gold} altınla intihar şov yaptı!",
            "Lügatlık hareket {target}: {gold} goldla ekranı griye boyadın helal!",
            "{target}, base tuşu 'B' harfinde kanka, {gold} altın taşıyorsun farkında mısın?",
            "Bak {target}, o {gold} altınla ölmek takımın sinir sistemine ağır hasar verdi!",
        ],
        "FEED_OR_DEATH": [
            "{target} yine haritayı kararttı, {kda} skoruyla düşmana sponsor oluyor!",
            "Kanka {target}, rakip seni kesmekten klavyeyi bıraktı {kda} nedir ya!",
            "{target} solo kahramanlık denedi ve sonuç: yine siyah-beyaz ekran!",
            "Discord'da konuşması kolaydı {target}, {kda} ile kimi taşıyorsun acaba?",
            "{target} az önce beynini AFK bırakıp kule altına koştu galiba!",
            "Beyler {target} yine feed rekorunu kırmaya oynuyor, {kda} yakıyor!",
            "Oğlum {target}, kaç kere dedik yalnız girme diye, yine tek kaldın!",
            "{target}, rakip ormancı senin konumunu canlı takip ediyor bence!",
            "Bu ölüm kesin ping yüzündendir dimi {target}, hiç suçun yok zaten!",
            "{target} ekran başında kesin 'nereden geldi bu' diye bağırıyor şu an!",
        ],
        "BAD_ITEM_OR_OBJ": [
            "{target}, o aldığın item ne alaka Allah aşkına, rastgele mi tıkladın?",
            "Takım objektif verirken {target} ormanda mantar topluyor, harika!",
            "{target} build'i yapay zekaya değil zar atarak seçmiş kesin!",
            "Ejder gidiyor baron gidiyor bizim {target} hala minyon kesme peşinde!",
            "{target}, o item kombinasyonuyla anca minyonlara korku salarsın kanka!",
            "Kule düştü {target}, uyandığında haber ver de maça devam edelim!",
            "Senin build yüzünden mağaza sahibi bile istifa edecek {target}!",
            "Rakip objektifi bedavaya aldı, {target} harita okumayı yarın deneyecek!",
            "O kadar altını bu çöp itema mı gömdün {target}, yazıklar olsun!",
            "{target} yine meta dışı değil direkt oyun dışı bir build deniyor!",
        ],
        "CS2_OR_GENERIC": [
            "{target} yine aynı açıdan pikleyip tek yedi, şaşırdık mı hayır!",
            "Round gitti {target}, AWP'yi düşmana hediye paketi yaptın!",
            "{target} kör flash yiyip duvara koştu, tam bir Sesh klasiği!",
            "Oğlum {target}, elinde bomba var site'a değil mezara giriyorsun!",
            "Yine mi öldün {target}, bu gidişle maçı izleyici koltuğundan bitireceğiz!",
            "{target} ekonomiyi batırdı şimdi tabancayla mucize bekliyor!",
            "Reaksiyon süren internet explorer gibi {target}, vurulunca fark ediyorsun!",
            "{target} arkayı tutacağım dedi, üç kişi arkasından geçti haberi yok!",
            "Kanka {target}, nişangahı gökyüzüne değil adamın kafasına tutacağız!",
            "Büyük rezalet {target}, klip alındıysa CH-09'da günün olayı olur!",
        ],
    },
    "G_MAN": {
        "GREEDY_GOLD": [
            "Bay {target}... Cebinizdeki {gold} altını harcamadan ölmeniz... işverenlerim tarafından pek hoş karşılanmadı.",
            "Zamanı... ve {gold} altını... böylesine pervasızca harcamanız, Bay {target}... oldukça talihsiz.",
            "Üzerinizde {gold} altın birikmişken üsse dönmemek... cesurca değil, Bay {target}, sadece verimsiz.",
            "Doğru anda alınan bir eşya... bütün farkı yaratabilirdi, Bay {target}.",
            "Görüyorum ki {gold} altınla ölmeyi seçtiniz... Beklenmedik... bir fedakarlık.",
            "Bay {target}... ekonomi yönetimi konusunda... küçük bir düzeltmeye ihtiyacımız olacak.",
            "{gold} altın... artık yalnızca rakibin zafer istatistiklerinde bir dipnot.",
            "İşverenlerim bu {gold} altınlık kaybı... sözleşmenize eksi olarak işledi.",
            "Üsse dönme fırsatı sunulduğunda... siz yine siyah ekranı seçtiniz, Bay {target}.",
            "Sabrım... tıpkı kuleleriniz gibi... yavaş yavaş tükeniyor.",
        ],
        "FEED_OR_DEATH": [
            "Bay {target}... {kda} performansınız... ne yazık ki beklediğimiz standartların biraz altında.",
            "Yine... yanlış zamanda... yanlış yerde bulundunuz, Bay {target}.",
            "Korkarım tek başınıza yaptığınız bu dalış... evrende hiçbir şeyi değiştirmedi.",
            "Ah, Bay {target}... Ölümleriniz arasındaki süre... giderek kısalıyor.",
            "Ekip arkadaşlarınız... sizin aksinize... hala hayatta kalmaya çalışıyorlar.",
            "İşverenlerim {kda} skorunu görünce... sizi geçici olarak dondurmayı düşündüler.",
            "Haritada görüş olmadan ilerlemek... sizin için pek iyi sonuçlanmadı, değil mi?",
            "Her ölümünüzle... zaman çizelgemiz biraz daha kararıyor, Bay {target}.",
            "Uyanın ve kokuyu alın, Bay {target}... yine yalnız yakalandınız.",
            "Bu... pek de profesyonelce bir hamle değildi.",
        ],
        "BAD_ITEM_OR_OBJ": [
            "Seçtiğiniz eşya... matematiksel olarak ilginç... ama pratikte tamamen işlevsiz, Bay {target}.",
            "Siz eşya açıklamasını okumazken... rakip çoktan büyük hedefi aldı.",
            "Bay {target}, bu build... boyutlar arası bile çalışmaz.",
            "Tarafsız hedefler kaybedildi... ve siz başka bir koridorda meşguldünüz.",
            "Korkarım bu alışveriş... stratejik bir hata olarak kayıtlara geçti.",
            "Haritanın diğer ucunda ne aradığınızı... kimse çözemedi, Bay {target}.",
            "Takımınız ejderha için savaşırken... sizin katkınız yalnızca manevi oldu.",
            "Bu eşya seçimi... tam bir anomali.",
            "Görünüşe göre... temel oyun kurallarını yeniden müzakere etmemiz gerekecek.",
            "Sonuçlar... beklendiği gibi felaket.",
        ],
        "CS2_OR_GENERIC": [
            "Bay {target}... aynı köşeden üçüncü kez vurulmanız... ilginç bir deney.",
            "Zamanınız... bu round için de doldu, Bay {target}.",
            "Korkarım refleksleriniz... gerçekliğin yarım saniye gerisinden geliyor.",
            "Ekonomi kaybedildi... silah düşürüldü... ve işverenlerim not alıyor.",
            "Yanlış noktaya bakmak... genellikle erken emeklilikle sonuçlanır.",
            "Siz kendi bombanızın sesini dinlerken... site çoktan kaybedildi.",
            "Bay {target}... bu rounddaki varlığınız... neredeyse hissedilmedi.",
            "Bir sonraki roundda... belki gözlerinizi açık tutmayı denersiniz.",
            "Talihsiz bir zamanlama... her zamanki gibi.",
            "Kayıt cihazı bu anı ölümsüzleştirdi, Bay {target}.",
        ],
    },
    "ARTHUR_MORGAN": {
        "GREEDY_GOLD": [
            "Evlat {target}, cebinde {gold} altınla vurulup düşmenin ne alemi vardı ha?",
            "Bak {target}, o {gold} altın çantanda ağırlaştı diye mi kampa dönmedin?",
            "Vahşi Batı'da bile {gold} dolarla kasabaya uğramayan adama deli derler, {target}!",
            "Elinin altında {gold} altın varken eşya almamak düpedüz inatçılık, evlat.",
            "Yine mi {gold} altınla toz oldun {target}, atın üstünde uyuyorsun herhalde!",
            "O {gold} altını kefen parası mı yaptın kendine be {target}?",
            "Bir işe yarayacaksan önce şu {gold} altını harca da eli yüzü düzgün vur!",
            "Kafan nerede bilmem ama {gold} altın çöpe gitti bile, {target}.",
            "Ben Dutch'tan bile böyle boş inat görmedim, {gold} altınla ölmek nedir?",
            "Kalk ayağa {target}, dükkan kapandı senin yüzünden!",
        ],
        "FEED_OR_DEATH": [
            "Sana kaç defa dedim {target}, tek başına pusu kurulmaz diye, {kda} ne hal böyle?",
            "Evlat, {kda} skorla bu çeteyi sırtlayamazsın, aklını başına topla.",
            "Yine kafa göz daldın, yine çamurun içine yattın {target}!",
            "Atı sürerken hiç mi etrafa bakmazsın sen, dört kişi üstüne çöktü!",
            "İyi niyetlisin {target} ama nişan almadan ateş etmekle olmuyor bu işler.",
            "Bıktım senin bu boş cesaretinden, takım arkanda bile değildi!",
            "Biraz nefes al evlat, {kda} gidişle akşamı göremeyiz.",
            "Kendi mezarını kazmakta üstüne yok {target}, yine yalnız kaldın.",
            "Silahını temizlemeden düelloya çıkarsan böyle serilirsin yere.",
            "Sırtını kollayan yokken öne fırlamayı bırak artık!",
        ],
        "BAD_ITEM_OR_OBJ": [
            "O aldığın ıvır zıvır ne {target}, kasaba pazarından çürük elma mı seçtin?",
            "Çete baron başında can veriyor, bizim {target} ormanda tavşan kovalıyor!",
            "Yanlış mühimmatla savaşa girersen böyle eli boş dönersin evlat.",
            "Kuleler tek tek yıkılıyor, sen hala dükkan vitrinine bakıyorsun!",
            "Bu ekipmanla ayıya bile yaklaşma {target}, gülerler adama.",
            "Haritada işareti gördün ama görmezden geldin, aferin sana.",
            "Planımız vardı ama senin build o planın içine etti {target}!",
            "Ejderha gitti, gururumuz gitti, senin eşya hala yarım!",
            "Kafana göre takılmayı bırakıp ekibe katıl artık evlat.",
            "Böyle alışveriş yapacaksan parayı bana ver daha hayırlı olur.",
        ],
        "CS2_OR_GENERIC": [
            "Aynı tepeden iki kere kafanı çıkarırsan kurşunu yersin {target}, akıllan biraz!",
            "Evlat, flash bombasını düşmana atacaktın kendi gözüne değil!",
            "Bu round da elimizden kayıp gitti {target}, tüfeği tutmayı unutma.",
            "Yeter artık be adam, her el ilk sen yere seriliyorsun!",
            "Arkana bakmadan yürürsen sırtından vurulursun tabii {target}.",
            "Cephane bitti şansın bitti {target}, bir dahakine siper al!",
            "Kayıt makinesi dönüyor {target}, bu rezilliği kimseye izletmeyelim bence.",
            "Bıçak elde koşarken yakalandın yine, acele işe şeytan karışır.",
            "Bir kere de sürpriz yapıp adamı sen vur be evlat!",
            "Güzel denemeydi... şaka yapıyorum, berbattı {target}.",
        ],
    },
    "XAVIER": {
        "GREEDY_GOLD": [
            "{target}, cebindeki {gold} altını harcamayarak kapitalizmi mi protesto ettin yoksa sadece üşendin mi?",
            "Maddi yüklerden arınmak istedin galiba {target}, ama {gold} altın ruhunu üsse taşıyamadı.",
            "{gold} altın sanal bir yanılsama olabilir ama senin ölümün %100 gerçekti, {target}!",
            "Altını biriktirip eşya almamak: tıpkı açken yemek fotoğrafına bakıp bayılmak gibi!",
            "{target} kendi içindeki cimri ejderhayı beslerken {gold} altınla kül oldu!",
            "Para mutluluk getirmez derler {target}, ama en azından kule altında tek yemeni önlerdi!",
            "Cebindeki {gold} altın aslında evrene ödediğin bir aptallık vergisiydi dostum.",
            "Base atmak kaderi değiştirmekti, sen ise {gold} altınla trajediyi seçtin!",
            "Zengin öldün {target}, ama takımın fakirliği derinleşti!",
            "O {gold} altını toprağa gömsen ağaç çıkardı, sen rakibe verdin!",
        ],
        "FEED_OR_DEATH": [
            "{target}, {kda} skoruyla minyonların ruhsal dengesini bile bozdun!",
            "Kule altına yürürken aslında düşmanı değil kendi geçici varoluşunu farmladın {target}!",
            "Ölüm bir son değil başlangıçtır ama sende biraz fazla seri başlangıç oluyor {target}!",
            "Beş kişinin arasına atlamak cesaret değil {target}, acı verici bir özgüven deneyidir!",
            "{kda} rakam değil, senin evrenle kurduğun tek taraflı çarpışma istatistiğidir!",
            "Beynin tatile çıktı ve klavyeni içgüdülerin devraldı, sonuç ortada!",
            "Sana göre öldün, bana göre respawn süresini test eden cesur bir filozofsunsun {target}!",
            "Haritanın karanlık tarafında ışık aradın, sadece gri ekran buldun!",
            "Acı geçicidir {target}, ama bu {kda} skoru takımının hafızasına kazındı!",
            "Kendini bulmaya çıkıp yanlış ormanda gank yedin, tebrikler!",
        ],
        "BAD_ITEM_OR_OBJ": [
            "Bu eşya seçimi postmodern bir sanat eseri {target}: kimse anlamıyor ve hiçbir işe yaramıyor!",
            "Ejderha doğarken sen varoluşunu sorguladın, bu yüzden objektif uçtu gitti!",
            "{target}, build'in mantık sınırlarını aşıp surrealizm akımına geçmiş!",
            "Kuleler yıkılırken sen iç huzurunu minyon dalgalarında arıyorsun değil mi?",
            "Yanlış eşya almak hayatın metaforudur, ama şu an sadece hasarın yok {target}!",
            "Harita farkındalığın kapalı bir perde gibi, arkasında neler döndüğünü bilmiyorsun!",
            "Bu alışverişle mağaza dükkanının felsefesini çökerttin dostum!",
            "Takım savaşırken senin solo maceran başlı başına bir tiyatro trajedisi!",
            "Statların birbirine küsmüş {target}, eşyalar uyumsuz dans ediyor!",
            "Zamanı büktün ve hiçbir işe yaramayan bir item çıkardın, bravo!",
        ],
        "CS2_OR_GENERIC": [
            "Aynı pikselden bakıp aynı kaderi yaşamak: sonsuz döngüye hoş geldin {target}!",
            "Kör olunca gerçeği ruhunla göreceğini sandın ama sadece mermi yedin {target}!",
            "Reflekslerin zamanın dışında yüzüyor dostum, düşman ateş ettiğinde sen hala dündesin!",
            "Bu round yenilgisi aslında zihnindeki kazanma arzusunun yan ürünüydü!",
            "Duvara bakarak düşmanı beklemek sabır işidir, arkanı kollamamak ise gaflet!",
            "Nişangahın evrenin merkezini gösteriyor ama düşman iki santim soldaydı {target}!",
            "Klibe giren bu rezalet an gelecek nesillere felsefi ibret olarak aktarılacak!",
            "Sis bombasının içinde kendini gizledin, ama düşman radarını değil ruhunu okudu!",
            "Bir round daha kaybettik çünkü yerçekimi bile senin eğiminden hızlı!",
            "Silahını düşürüp aydınlandın {target}, şimdi tabancayla nirvanaya yürü!",
        ],
    },
}


class CoachBrain:
    """Generates short 1-2 sentence Turkish roasts/answers via Ollama, Groq, Gemini Flash, or offline fallback."""

    def __init__(self, config: Dict, memory: CoachMemoryStore) -> None:
        self.config = config
        self.memory = memory

    def _persona_system_prompt(self, persona_id: str) -> str:
        if persona_id == "G_MAN":
            return (
                "Sen Half-Life evrenindeki G-Man'sin. Türkçe konuşurken kelimeleri hafif uzatan, "
                "duraksamalı ('...'), tekinsiz, ciddi kurumsal bir ton kullan ('Bay Tünel... İşverenlerim...'). "
                "Oyuncunun hatasıyla soğukkanlı şekilde dalga geç."
            )
        if persona_id == "ARTHUR_MORGAN":
            return (
                "Sen Red Dead Redemption 2'den Arthur Morgan'sın. Türkçe konuşurken bıkkın, babacan ama sert, "
                "Vahşi Batı ağzıyla ('evlat', 'bu çete', 'atını sür') konuş ve oyuncunun hatasını yüzüne vur."
            )
        if persona_id == "XAVIER":
            return (
                "Sen absürt filozof Xavier gibisin. Türkçe konuşurken oyun hatalarını varoluşsal, saçma ve "
                "derin görünümlü komik benzetmelerle tiye al."
            )
        return (
            "Sen Sesh Hub ekibinin ('Tünel', 'Bengal', 'YSL') eski Discord muhabbetlerinden ve Sesh Lügati'nden "
            "beslenen acımasız ama samimi koçusun. Küfürlü/argo dozunu tadında tutarak doğrudan arkadaş üslubuyla dalga geç."
        )

    def _build_user_prompt(
        self,
        target_member: str,
        situation_text: str,
        question_text: Optional[str] = None,
    ) -> str:
        memories = self.memory.search_memories(
            target_member, f"{situation_text} {question_text or ''}", limit=3
        )
        mem_block = "\n".join(
            f"- [{m.get('member')}]: {m.get('text')}" for m in memories
        )
        slang = ", ".join(self.memory.get_random_slang_terms(4))
        parts = [
            f"Hedef Oyuncu: {target_member}",
            f"Canlı Oyun Durumu: {situation_text}",
        ]
        if mem_block:
            parts.append(f"Eski Discord/Sesh Hafızası:\n{mem_block}")
        if slang:
            parts.append(f"Sesh Lügati Deyimleri: {slang}")
        if question_text:
            parts.append(f"Oyuncunun Sorusu (Alt+V): {question_text}")
            parts.append("Soruya canlı maç verisine göre karakterin üslubuyla 1-2 cümle Türkçe cevap ver.")
        else:
            parts.append(
                "Bu olaya maksimum 1-2 kısa ve vurucu Türkçe cümleyle alaycı yorum yap. Asla 220 karakteri geçme."
            )
        return "\n".join(parts)

    def _call_llm(self, system_prompt: str, user_prompt: str) -> Optional[str]:
        backend = str(self.config.get("coachLlmBackend", "FALLBACK")).upper()
        if backend == "OLLAMA":
            url = str(self.config.get("ollamaUrl", "http://localhost:11434")).rstrip("/")
            model = str(self.config.get("ollamaModel", "llama3.2:3b")).strip() or "llama3.2:3b"
            try:
                r = requests.post(
                    f"{url}/api/chat",
                    json={
                        "model": model,
                        "stream": False,
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ],
                    },
                    timeout=6,
                )
                if r.ok:
                    txt = str(r.json().get("message", {}).get("content", "")).strip()
                    return txt[:240] if txt else None
            except Exception:
                return None

        if backend == "GROQ":
            key = str(self.config.get("groqApiKey", "")).strip()
            if not key:
                return None
            try:
                r = requests.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={"Authorization": f"Bearer {key}"},
                    json={
                        "model": "llama-3.1-8b-instant",
                        "max_tokens": 110,
                        "temperature": 0.9,
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ],
                    },
                    timeout=6,
                )
                if r.ok:
                    choices = r.json().get("choices", [])
                    if choices:
                        txt = str(choices[0]["message"]["content"]).strip()
                        return txt[:240] if txt else None
            except Exception:
                return None

        if backend == "GEMINI":
            key = str(self.config.get("geminiApiKey", "")).strip()
            if not key:
                return None
            try:
                r = requests.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={key}",
                    json={
                        "contents": [
                            {"parts": [{"text": f"{system_prompt}\n\n{user_prompt}"}]}
                        ],
                        "generationConfig": {"maxOutputTokens": 110, "temperature": 0.9},
                    },
                    timeout=6,
                )
                if r.ok:
                    cands = r.json().get("candidates", [])
                    if cands:
                        txt = str(cands[0]["content"]["parts"][0]["text"]).strip()
                        return txt[:240] if txt else None
            except Exception:
                return None

        return None

    def _fallback_line(
        self, persona_id: str, category: str, target_member: str, ctx: Dict
    ) -> str:
        pool = FALLBACK_LINES.get(persona_id, FALLBACK_LINES["SESH_MEMORY"]).get(
            category, FALLBACK_LINES["SESH_MEMORY"]["FEED_OR_DEATH"]
        )
        template = random.choice(pool)
        line = template.format(
            target=target_member,
            gold=int(ctx.get("gold", 2600)),
            kda=str(ctx.get("kda", "0/4/1")),
        )
        # Occasionally weave in a real Discord inside-joke snippet if available
        mems = self.memory.search_memories(target_member, str(ctx.get("summary", "")), limit=1)
        if mems and random.random() < 0.45:
            snippet = mems[0]["text"][:52]
            line = f"{line} (Discord anısı: '{snippet}')"
        return line[:235]

    def generate_roast(
        self,
        persona_id: str,
        target_member: str,
        category: str,
        situation_text: str,
        ctx: Dict,
    ) -> Tuple[str, str]:
        """Return (reply_text, severity: 'NORMAL' | 'HEAVY')."""
        sys_p = self._persona_system_prompt(persona_id)
        usr_p = self._build_user_prompt(target_member, situation_text)
        llm_reply = self._call_llm(sys_p, usr_p)
        reply = llm_reply or self._fallback_line(persona_id, category, target_member, ctx)
        severity = "HEAVY" if ctx.get("heavy", False) else "NORMAL"
        return " ".join(reply.split()), severity

    def answer_question(
        self,
        persona_id: str,
        target_member: str,
        question: str,
        live_summary: str,
    ) -> str:
        sys_p = self._persona_system_prompt(persona_id)
        usr_p = self._build_user_prompt(target_member, live_summary, question_text=question)
        llm_reply = self._call_llm(sys_p, usr_p)
        if llm_reply:
            return " ".join(llm_reply.split())

        ql = question.lower()
        if "eşya" in ql or "item" in ql or "build" in ql:
            return f"{target_member}, mevcut oyuna göre önce hayatta kalma / zırh delme çek, gidip önerilen troll itemi alma!"
        if "kim" in ql or "satıyor" in ql or "feed" in ql:
            return f"{target_member}, istatistiklere bakınca herkes biraz satıyor ama ilk suçlu şu an koridoru itmeyen sen gibisin!"
        return f"{target_member}, canlı veri okundu: {live_summary[:110]} — kısacası dikkatli oyna!"
