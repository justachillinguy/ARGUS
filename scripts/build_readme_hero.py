#!/usr/bin/env python3
"""Build the original ARGUS README hero PNG/GIF from its selected artwork.

Requires Pillow in the backend development environment. Frames are original
vector overlays over the approved generated base artwork; no app screenshot is
simulated or represented as product UI.
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "docs" / "assets"
SOURCE = ASSETS / "argus-hero-source.png"
POSTER = ASSETS / "argus-hero.png"
GIF = ASSETS / "argus-hero.gif"
WIDTH = 720
FRAMES_PER_PHASE = 5


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    filename = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    candidates = (
        Path("/usr/share/fonts/truetype/dejavu") / filename,
        Path("/usr/share/fonts/truetype/liberation2") / ("LiberationSans-Bold.ttf" if bold else "LiberationSans-Regular.ttf"),
        Path("C:/Windows/Fonts") / ("arialbd.ttf" if bold else "arial.ttf"),
        Path("/System/Library/Fonts/Supplemental") / ("Arial Bold.ttf" if bold else "Arial.ttf"),
    )
    for candidate in candidates:
        if candidate.is_file():
            return ImageFont.truetype(str(candidate), size)
    return ImageFont.load_default(size=size)


def text_center(draw: ImageDraw.ImageDraw, y: int, text: str, typeface: ImageFont.FreeTypeFont,
                fill: tuple[int, int, int, int], width: int) -> None:
    bounds = draw.textbbox((0, 0), text, font=typeface, stroke_width=0)
    draw.text(((width - (bounds[2] - bounds[0])) / 2, y), text, font=typeface, fill=fill)


def render_frame(base: Image.Image, phase: int, step: int) -> Image.Image:
    width, height = base.size
    t = step / (FRAMES_PER_PHASE - 1)
    image = base.copy().convert("RGBA")
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay, "RGBA")

    # The opening and closing scene return to the exact dark base state.
    reveal = (1.0 - 0.88 * t) if phase == 5 else {0: 0.12, 1: 0.38, 2: 0.66, 3: 0.82, 4: 1.0}.get(phase, 1.0)
    if phase in (0, 5):
        alpha = int(185 * (1 - reveal))
        draw.rectangle((0, 0, width, height), fill=(2, 3, 7, alpha))

    # A calm scan beam makes detection readable without flashing.
    if phase in (1, 2):
        x = int((t if phase == 1 else 0.5 + 0.5 * t) * width)
        beam = Image.new("RGBA", image.size, (0, 0, 0, 0))
        beam_draw = ImageDraw.Draw(beam, "RGBA")
        beam_draw.rectangle((max(0, x - 34), 0, min(width, x + 34), height), fill=(175, 22, 48, 18))
        beam_draw.line((x, 0, x, height), fill=(245, 76, 94, 110), width=2)
        beam = beam.filter(ImageFilter.GaussianBlur(13))
        overlay.alpha_composite(beam)
        draw = ImageDraw.Draw(overlay, "RGBA")

    # Sparse, original signal paths appear in sequence; all labels are added here,
    # not baked into generated artwork, so the source stays reusable.
    design_nodes = [(104, 254), (260, 174), (350, 230), (486, 183), (615, 235),
                    (755, 176), (835, 310), (710, 403), (585, 329), (410, 392), (260, 342)]
    nodes = [(round(x * width / 900), round(y * height / 500)) for x, y in design_nodes]
    links = [(0, 1), (1, 2), (2, 3), (3, 4), (4, 5), (5, 6), (6, 7),
             (7, 8), (8, 9), (9, 10), (10, 0), (2, 8), (4, 8)]
    visible = max(0, min(len(links), int((phase - 1 + t) * len(links) / 3)))
    path_fade = (1.0 - t) if phase == 5 else 1.0
    if path_fade > 0:
        for index, (a, b) in enumerate(links[:visible]):
            base_color = (227, 54, 80, 174) if index in (2, 3, 4, 8) and phase >= 3 else (154, 170, 190, 92)
            color = (*base_color[:3], int(base_color[3] * path_fade))
            draw.line((nodes[a], nodes[b]), fill=color, width=2)
        point_count = 0 if phase == 0 else max(1, min(len(nodes), int((phase - 1 + t) * len(nodes) / 3) + 1))
        for index, (x, y) in enumerate(nodes[:point_count]):
            base_color = (245, 74, 96, 235) if index in (0, 3, 8) else (207, 217, 229, 215)
            color = (*base_color[:3], int(base_color[3] * path_fade))
            radius = 4 if index in (0, 3, 8) else 3
            draw.ellipse((x - radius - 4, y - radius - 4, x + radius + 4, y + radius + 4), fill=(220, 32, 59, 36))
            draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=color)

    # The final reveal uses restrained silver type in the clear lower third.
    if phase >= 4:
        fade = int(255 * ((1.0 - t) if phase == 5 else min(1.0, t * 1.35)))
        if fade > 0:
            text_center(draw, int(height * 0.755), "ARGUS", font(54, True), (245, 240, 241, fade), width)
            text_center(draw, int(height * 0.855), "EVERY SIGNAL HAS A STORY.", font(18, True), (228, 78, 99, fade), width)
            text_center(draw, int(height * 0.905), "EVIDENCE FIRST.  INTELLIGENCE CONNECTED.", font(11), (192, 199, 211, fade), width)

    image.alpha_composite(overlay)
    return image.convert("RGB")


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    source = Image.open(SOURCE).convert("RGB")
    source.thumbnail((WIDTH, 720), Image.Resampling.LANCZOS)
    # Keep exact aspect ratio and prepare a calm opening state.
    frames = []
    for phase in range(6):
        for step in range(FRAMES_PER_PHASE):
            frames.append(render_frame(source, phase, step))
    # Phase 5 fades paths and title back to the exact opening frame for a calm loop.
    if frames[0].tobytes() != frames[-1].tobytes():
        raise SystemExit("Hero loop does not return to its exact opening frame")
    quantized = [frame.quantize(colors=64, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE) for frame in frames]
    quantized[0].save(GIF, save_all=True, append_images=quantized[1:], duration=170, loop=0,
                       optimize=True, disposal=2)

    # A static, accessible fallback with the final title treatment.
    poster = Image.open(SOURCE).convert("RGBA")
    width, height = poster.size
    panel = Image.new("RGBA", poster.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(panel, "RGBA")
    draw.rectangle((0, int(height * .68), width, height), fill=(3, 3, 8, 155))
    text_center(draw, int(height * .72), "ARGUS", font(max(44, width // 24), True), (246, 242, 243, 255), width)
    text_center(draw, int(height * .825), "EVERY SIGNAL HAS A STORY.", font(max(17, width // 70), True), (232, 69, 92, 255), width)
    text_center(draw, int(height * .875), "EVIDENCE FIRST.  INTELLIGENCE CONNECTED.", font(max(11, width // 125), False), (206, 211, 221, 255), width)
    poster.alpha_composite(panel)
    poster.convert("RGB").save(POSTER, optimize=True)
    print(f"wrote {GIF} ({GIF.stat().st_size:,} bytes, {len(frames)} frames)")
    print(f"wrote {POSTER} ({POSTER.stat().st_size:,} bytes)")
    if GIF.stat().st_size > 4_000_000:
        raise SystemExit("GIF exceeds the 4 MB target; reduce frame size or colors")


if __name__ == "__main__":
    main()
