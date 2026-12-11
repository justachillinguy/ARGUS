"""Render the 1280 × 640 GitHub social card from the ARGUS 3D eye."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

root = Path(__file__).resolve().parents[2]
assets = root / "assets" / "readme"
canvas = Image.new("RGB", (1280, 640), "#0c0d11")
iris = Image.open(assets / "hero-static.webp").convert("RGB")
iris = iris.resize((860, 453), Image.Resampling.LANCZOS)
mask = Image.new("L", iris.size, 0)
fade = ImageDraw.Draw(mask)
for x in range(iris.width):
    opacity = min(1.0, x / 215, (iris.width - 1 - x) / 92)
    fade.line((x, 0, x, iris.height), fill=round(255 * opacity))
canvas.paste(iris, (420, 91), mask)
draw = ImageDraw.Draw(canvas)
sans = "/usr/share/fonts/truetype/dejavu/DejaVuSans"
draw.rectangle((50, 50, 1229, 589), outline="#3b2b30", width=2)
draw.line((86, 207, 123, 207), fill="#ff304f", width=3)
draw.text((85, 228), "ARGUS", fill="#f3f1f0", font=ImageFont.truetype(sans + "-Bold.ttf", 99))
draw.text((92, 361), "Every clue has a connection.", fill="#ffc599", font=ImageFont.truetype(sans + ".ttf", 27))
draw.text((92, 411), "Open-source intelligence workstation", fill="#b9c0cc", font=ImageFont.truetype(sans + ".ttf", 19))
canvas.save(assets / "social-preview.png", optimize=True)
