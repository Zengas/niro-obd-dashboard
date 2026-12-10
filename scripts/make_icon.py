"""Generate assets/nirodash.ico (multi-size) and assets/nirodash.png with Pillow.

Design: dark rounded square (app background colour) with a teal battery outline,
four charge bars and a small terminal - matches the app's dark theme accent.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
BG, ACCENT, ACCENT_DIM = (14, 17, 22, 255), (46, 196, 182, 255), (46, 196, 182, 90)


def draw(size: int) -> Image.Image:
    s = size * 4                                   # supersample for smooth edges
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, s - 1, s - 1), radius=int(s * 0.22), fill=BG)
    # battery body (vertical)
    bw, bh = s * 0.40, s * 0.62
    x0, y0 = (s - bw) / 2, s * 0.24
    lw = max(4, int(s * 0.045))
    d.rounded_rectangle((x0, y0, x0 + bw, y0 + bh), radius=int(s * 0.06), outline=ACCENT, width=lw)
    # terminal
    tw = bw * 0.42
    d.rounded_rectangle(((s - tw) / 2, y0 - s * 0.07, (s + tw) / 2, y0 + lw * 0.3), radius=int(s * 0.02), fill=ACCENT)
    # charge bars (bottom three lit, top one dim)
    pad = lw * 1.9
    inner_h = bh - 2 * pad
    gap = inner_h * 0.07
    bar_h = (inner_h - 3 * gap) / 4
    for i in range(4):
        top = y0 + pad + i * (bar_h + gap)
        d.rounded_rectangle((x0 + pad, top, x0 + bw - pad, top + bar_h), radius=int(s * 0.015),
                            fill=ACCENT_DIM if i == 0 else ACCENT)
    return img.resize((size, size), Image.LANCZOS)


def main() -> None:
    out = ROOT / "assets"
    out.mkdir(exist_ok=True)
    big = draw(256)
    big.save(out / "nirodash.png")
    big.save(out / "nirodash.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("wrote", out / "nirodash.ico")


if __name__ == "__main__":
    main()
