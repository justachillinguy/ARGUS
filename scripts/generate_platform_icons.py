"""Generate official ARGUS eye icons and splash assets for Android and Windows desktop."""
from __future__ import annotations

from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SRC_ICON = ROOT / "frontend" / "public" / "icon-512.png"
ANDROID_RES = ROOT / "mobile" / "android" / "app" / "src" / "main" / "res"
TAURI_ICONS = ROOT / "desktop" / "src-tauri" / "icons"
BG_COLOR = (7, 8, 12, 255)


def make_square_icon(src: Image.Image, size: int, padding_ratio: float = 0.0) -> Image.Image:
    canvas = Image.new("RGBA", (size, size), BG_COLOR)
    inner = max(1, int(round(size * (1.0 - padding_ratio * 2))))
    resized = src.resize((inner, inner), Image.Resampling.LANCZOS)
    offset = ((size - inner) // 2, (size - inner) // 2)
    canvas.paste(resized, offset, resized)
    return canvas


def make_splash(src: Image.Image, width: int, height: int) -> Image.Image:
    canvas = Image.new("RGBA", (width, height), BG_COLOR)
    logo_size = max(96, int(min(width, height) * 0.28))
    resized = src.resize((logo_size, logo_size), Image.Resampling.LANCZOS)
    canvas.paste(resized, ((width - logo_size) // 2, (height - logo_size) // 2), resized)
    return canvas


def main() -> None:
    src = Image.open(SRC_ICON).convert("RGBA")

    # Android mipmaps
    densities = {
        "mdpi": (48, 108),
        "hdpi": (72, 162),
        "xhdpi": (96, 216),
        "xxhdpi": (144, 324),
        "xxxhdpi": (192, 432),
    }
    for density, (launcher_px, fg_px) in densities.items():
        d = ANDROID_RES / f"mipmap-{density}"
        d.mkdir(parents=True, exist_ok=True)
        make_square_icon(src, launcher_px, 0.08).save(d / "ic_launcher.png")
        make_square_icon(src, launcher_px, 0.08).save(d / "ic_launcher_round.png")
        # Adaptive foreground with safe-zone padding
        fg = Image.new("RGBA", (fg_px, fg_px), (0, 0, 0, 0))
        inner = int(round(fg_px * 0.62))
        resized = src.resize((inner, inner), Image.Resampling.LANCZOS)
        fg.paste(resized, ((fg_px - inner) // 2, (fg_px - inner) // 2), resized)
        fg.save(d / "ic_launcher_foreground.png")

    # Android splash images
    splashes = {
        "drawable/splash.png": (480, 320),
        "drawable-port-mdpi/splash.png": (320, 480),
        "drawable-port-hdpi/splash.png": (480, 800),
        "drawable-port-xhdpi/splash.png": (720, 1280),
        "drawable-port-xxhdpi/splash.png": (960, 1600),
        "drawable-port-xxxhdpi/splash.png": (1280, 1920),
        "drawable-land-mdpi/splash.png": (480, 320),
        "drawable-land-hdpi/splash.png": (800, 480),
        "drawable-land-xhdpi/splash.png": (1280, 720),
        "drawable-land-xxhdpi/splash.png": (1600, 960),
        "drawable-land-xxxhdpi/splash.png": (1920, 1280),
    }
    for rel, (w, h) in splashes.items():
        target = ANDROID_RES / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        make_splash(src, w, h).save(target)

    # Tauri desktop icons
    TAURI_ICONS.mkdir(parents=True, exist_ok=True)
    for size, name in [(32, "32x32.png"), (128, "128x128.png"), (256, "128x128@2x.png"), (512, "icon.png")]:
        make_square_icon(src, size, 0.04).save(TAURI_ICONS / name)
    icon_base = make_square_icon(src, 256, 0.04)
    icon_base.save(
        TAURI_ICONS / "icon.ico",
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print("Generated Android and Tauri icons successfully.")


if __name__ == "__main__":
    main()
