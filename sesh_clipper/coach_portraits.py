import io
from pathlib import Path
from typing import Dict, Optional, Tuple

from PIL import Image, ImageDraw, ImageEnhance, ImageOps

PORTRAIT_SIZE = (84, 84)

PERSONAS = {
    "SESH_MEMORY": {
        "id": "SESH_MEMORY",
        "name": "SESH KOÇ",
        "freq": "140.85 MHz",
        "voice": "tr-TR-AhmetNeural",
        "rate": "+8%",
        "pitch": "+2Hz",
    },
    "G_MAN": {
        "id": "G_MAN",
        "name": "G-MAN // HL",
        "freq": "141.12 MHz",
        "voice": "tr-TR-AhmetNeural",
        "rate": "-14%",
        "pitch": "-16Hz",
    },
    "ARTHUR_MORGAN": {
        "id": "ARTHUR_MORGAN",
        "name": "ARTHUR MORGAN",
        "freq": "140.15 MHz",
        "voice": "tr-TR-AhmetNeural",
        "rate": "-6%",
        "pitch": "-22Hz",
    },
    "XAVIER": {
        "id": "XAVIER",
        "name": "XAVIER // FİLOZOF",
        "freq": "141.80 MHz",
        "voice": "tr-TR-AhmetNeural",
        "rate": "+4%",
        "pitch": "-6Hz",
    },
}


def apply_mgs_crt_effect(img: Image.Image) -> Image.Image:
    """Convert any PIL image into crisp phosphor-green MGS Codec CRT scanlines."""
    base = ImageOps.fit(img.convert("RGB"), PORTRAIT_SIZE, Image.Resampling.BILINEAR)
    gray = ImageOps.grayscale(base)
    gray = ImageEnhance.Contrast(gray).enhance(1.75)

    # Pixelate slightly for authentic retro Codec feel
    small = gray.resize((42, 42), Image.Resampling.NEAREST)
    pix = small.resize(PORTRAIT_SIZE, Image.Resampling.NEAREST)

    # Colorize black -> dark moss -> phosphor green (#39FF14)
    colored = ImageOps.colorize(pix, black="#040D04", mid="#1B8F12", white="#39FF14")
    px = colored.load()
    w, h = colored.size
    for y in range(h):
        if y % 3 == 0:
            for x in range(w):
                r, g, b = px[x, y]
                px[x, y] = (r // 3, g // 3, b // 3)
    return colored


def _draw_sesh_coach(draw: ImageDraw.ImageDraw, mouth_open: bool) -> None:
    # Pirate headset + spiked silhouette + cyber visor
    draw.ellipse([22, 16, 62, 62], fill="#157A0E", outline="#39FF14", width=2)
    draw.rectangle([16, 28, 22, 46], fill="#39FF14")  # left earcup
    draw.rectangle([62, 28, 68, 46], fill="#39FF14")  # right earcup
    draw.line([(20, 26), (42, 10), (64, 26)], fill="#39FF14", width=3)  # headband
    draw.rectangle([28, 30, 56, 38], fill="#39FF14")  # glowing visor
    draw.rectangle([32, 32, 38, 35], fill="#040D04")
    draw.rectangle([46, 32, 52, 35], fill="#040D04")
    # Body / shoulders
    draw.polygon([(12, 84), (24, 60), (60, 60), (72, 84)], fill="#11660A", outline="#39FF14")
    # Mouth
    if mouth_open:
        draw.rectangle([36, 48, 48, 55], fill="#040D04", outline="#39FF14")
    else:
        draw.line([(36, 51), (48, 51)], fill="#39FF14", width=2)


def _draw_gman(draw: ImageDraw.ImageDraw, mouth_open: bool) -> None:
    # Sharp suit & tie + angular gaunt face + eerie eyes
    draw.polygon([(12, 84), (22, 60), (62, 60), (72, 84)], fill="#0B3B08", outline="#39FF14")
    draw.polygon([(38, 62), (46, 62), (44, 83), (40, 83)], fill="#39FF14")  # tie
    draw.polygon([(30, 14), (54, 14), (57, 46), (42, 60), (27, 46)], fill="#167D0E", outline="#39FF14")
    # Widow's peak hair
    draw.polygon([(27, 25), (32, 12), (52, 12), (57, 25), (42, 19)], fill="#040D04", outline="#39FF14")
    # Piercing glowing eyes
    draw.rectangle([32, 31, 39, 34], fill="#C8FFD0")
    draw.rectangle([45, 31, 52, 34], fill="#C8FFD0")
    if mouth_open:
        draw.rectangle([37, 48, 47, 54], fill="#040D04", outline="#39FF14")
    else:
        draw.line([(35, 50), (49, 50)], fill="#040D04", width=2)


def _draw_arthur(draw: ImageDraw.ImageDraw, mouth_open: bool) -> None:
    # Outlaw cowboy hat + beard + collar
    draw.polygon([(12, 84), (22, 60), (62, 60), (72, 84)], fill="#125E0C", outline="#39FF14")
    draw.ellipse([26, 22, 58, 60], fill="#198210", outline="#39FF14", width=2)
    # Hat crown & wide brim
    draw.polygon([(24, 24), (30, 8), (54, 8), (60, 24)], fill="#072205", outline="#39FF14")
    draw.rectangle([10, 22, 74, 27], fill="#39FF14")
    # Eyes under brim
    draw.rectangle([32, 32, 38, 35], fill="#39FF14")
    draw.rectangle([46, 32, 52, 35], fill="#39FF14")
    # Heavy beard
    draw.polygon([(27, 43), (57, 43), (50, 62), (34, 62)], fill="#072205", outline="#39FF14")
    if mouth_open:
        draw.rectangle([38, 47, 46, 53], fill="#39FF14")
    else:
        draw.line([(37, 49), (47, 49)], fill="#39FF14", width=2)


def _draw_xavier(draw: ImageDraw.ImageDraw, mouth_open: bool) -> None:
    # Surreal horned/braided philosopher + third eye
    draw.polygon([(14, 84), (24, 60), (60, 60), (70, 84)], fill="#186E10", outline="#39FF14")
    # Swept braids / horns
    draw.polygon([(20, 48), (12, 20), (26, 30)], fill="#39FF14")
    draw.polygon([(64, 48), (72, 20), (58, 30)], fill="#39FF14")
    draw.ellipse([26, 18, 58, 58], fill="#14750D", outline="#39FF14", width=2)
    # Beak-like nose & third-eye crystal
    draw.polygon([(42, 22), (46, 26), (42, 30), (38, 26)], fill="#C8FFD0")
    draw.rectangle([31, 33, 37, 36], fill="#39FF14")
    draw.rectangle([47, 33, 53, 36], fill="#39FF14")
    draw.polygon([(42, 36), (46, 46), (38, 46)], fill="#39FF14")
    if mouth_open:
        draw.ellipse([36, 48, 48, 56], fill="#040D04", outline="#39FF14", width=2)
    else:
        draw.line([(36, 51), (48, 51)], fill="#39FF14", width=2)


def build_portrait_pair(
    persona_id: str, custom_image_path: Optional[str] = None
) -> Tuple[Image.Image, Image.Image]:
    """Return (mouth_closed_img, mouth_open_img) processed with MGS CRT scanlines."""
    if custom_image_path:
        p = Path(custom_image_path)
        if p.exists():
            try:
                raw = Image.open(p)
                closed_img = apply_mgs_crt_effect(raw)
                open_img = ImageEnhance.Brightness(closed_img).enhance(1.22)
                d = ImageDraw.Draw(open_img)
                d.rectangle([1, 1, PORTRAIT_SIZE[0] - 2, PORTRAIT_SIZE[1] - 2], outline="#C8FFD0", width=2)
                return closed_img, open_img
            except Exception:
                pass

    frames = []
    for mouth_open in (False, True):
        canvas = Image.new("RGB", PORTRAIT_SIZE, "#040D04")
        draw = ImageDraw.Draw(canvas)
        # Background radar grid
        for gx in range(0, PORTRAIT_SIZE[0], 14):
            draw.line([(gx, 0), (gx, PORTRAIT_SIZE[1])], fill="#0A2209", width=1)
        for gy in range(0, PORTRAIT_SIZE[1], 14):
            draw.line([(0, gy), (PORTRAIT_SIZE[0], gy)], fill="#0A2209", width=1)

        if persona_id == "G_MAN":
            _draw_gman(draw, mouth_open)
        elif persona_id == "ARTHUR_MORGAN":
            _draw_arthur(draw, mouth_open)
        elif persona_id == "XAVIER":
            _draw_xavier(draw, mouth_open)
        else:
            _draw_sesh_coach(draw, mouth_open)

        # CRT horizontal scanlines
        px = canvas.load()
        for y in range(0, PORTRAIT_SIZE[1], 3):
            for x in range(PORTRAIT_SIZE[0]):
                r, g, b = px[x, y]
                px[x, y] = (r // 2, g // 2, b // 2)
        draw.rectangle([0, 0, PORTRAIT_SIZE[0] - 1, PORTRAIT_SIZE[1] - 1], outline="#39FF14", width=1)
        frames.append(canvas)

    return frames[0], frames[1]
