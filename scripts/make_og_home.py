#!/usr/bin/env python3
"""Generate the homepage OG card: static/og-home.jpg (1200x630).

Background: the store hero photo, darkened with a sage overlay so the
text reads. Text: brand name + what the store is, in the store's own
words. No prices or discounts in the image (they change daily).
"""
import os
from PIL import Image, ImageDraw, ImageFont

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERO = os.path.join(BASE, "static", "img", "hero-living-room.jpg")
OUT = os.path.join(BASE, "static", "og-home.jpg")

W, H = 1200, 630


def font(size, bold=False):
    paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
        if bold else
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for p in paths:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def main():
    bg = Image.open(HERO).convert("RGB")
    # Cover-crop to 1200x630.
    scale = max(W / bg.width, H / bg.height)
    bg = bg.resize((int(bg.width * scale) + 1, int(bg.height * scale) + 1),
                   Image.LANCZOS)
    x = (bg.width - W) // 2
    y = (bg.height - H) // 2
    bg = bg.crop((x, y, x + W, y + H))
    # Sage overlay for readability.
    overlay = Image.new("RGBA", (W, H), (46, 74, 54, 165))
    img = Image.alpha_composite(bg.convert("RGBA"), overlay).convert("RGB")
    d = ImageDraw.Draw(img)

    def center(text, fnt, cy, fill="white"):
        bbox = d.textbbox((0, 0), text, font=fnt)
        tw = bbox[2] - bbox[0]
        d.text(((W - tw) // 2, cy), text, font=fnt, fill=fill)

    center("HOME SHOPPING", font(92, bold=True), 190)
    center("Hand-picked AliExpress deals", font(44), 320)
    center("Big discounts  ·  Prices in USD", font(36), 395, fill="#e8efe4")
    img.save(OUT, "JPEG", quality=88, optimize=True)
    print("wrote", OUT, os.path.getsize(OUT), "bytes")


if __name__ == "__main__":
    main()
