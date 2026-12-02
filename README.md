# Sesh Clipper // Korsan Reji & Sesh Koç (MGS Codec AI)

Sesh Hub (`CH-09`) için geliştirilmiş kurulumsuz Windows masaüstü otomatik klip kaydedici ve canlı MGS Codec oyun koçu.

## Tek Dosyalık Kurulumsuz İndirme
Ekip üyeleriyle (`Tünel`, `Bengal`, `YSL`) doğrudan paylaşmak için **Releases** bölümünden `SeshClipper.exe` dosyasını indirin ve çift tıklayarak çalıştırın.

## Özellikler
- **Otomatik Ekran Kartı Tespiti:** NVIDIA (`h264_nvenc`) → AMD (`h264_amf`) → CPU (`libx264 ultrafast`).
- **3'lü Akıllı Klip Tetikleyici:**
  - Çevrimdışı Türkçe Vosk sesli komut (`"Klip al"`, `"Klip kaydet"`, `"Ses kaydet"`).
  - Hibrit Oyun Aksiyonu + Sesli Reaksiyon (LoL Live Client API / OpenCV ekran aksiyonu + kahkaha dBFS algılama -> 45 saniyeye kadar otomatik uzatma).
  - Kısayol Tuşu (`F9`) + 10 saniyelik iptal edilebilir sağ alt köşe bildirimi.
- **Sesh Koç (MGS Codec Overlay):**
  - Tıklama geçirgen (`WS_EX_TRANSPARENT`) sol üst köşe telsiz penceresi + kodla üretilmiş yeşil CRT pixel-art portreler (`Sesh Koç`, `G-Man`, `Arthur Morgan`, `Xavier`).
  - Discord chatlog (`.json`/`.txt`) + Sesh Hub (`/api/lexicon`, `/api/quotes`) hafızasıyla kişiye özel roast + `Alt+V` bas-konuş soru sorma.
  - Supabase Realtime Broadcast (`sesh-live-room`) ile odadaki tüm açık istemcilere aynı anda telsiz ve ses yayını + ağır roast anlarında `#KoçRoast` otomatik klibi.
