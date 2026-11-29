"""Generate Windows icon resources from the original GridAgent brand asset."""
from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "desktop/branding/gridagent-logo.webp"
DESKTOP = ROOT / "vendor/proliferate/apps/desktop"
PRODUCT = ROOT / "vendor/proliferate/apps/packages/product-client"
ICONS = DESKTOP / "src-tauri/icons"


def main():
    original = SOURCE.read_bytes()
    for copy in (DESKTOP / "public/gridagent-logo.webp", PRODUCT / "src/assets/gridagent-logo.webp"):
        if copy.read_bytes() != original:
            raise RuntimeError(f"GridAgent brand asset differs from canonical logo: {copy}")
    with Image.open(SOURCE) as source:
        logo = source.convert("RGBA")
    ICONS.mkdir(parents=True, exist_ok=True)
    for name, size in (("32x32.png", 32), ("64x64.png", 64), ("128x128.png", 128),
                       ("128x128@2x.png", 256), ("icon.png", 512)):
        ImageOps.pad(logo, (size, size), method=Image.Resampling.LANCZOS,
                     color=(0, 0, 0, 0)).save(ICONS / name)
    native = ImageOps.pad(logo, (256, 256), method=Image.Resampling.LANCZOS, color=(0, 0, 0, 0))
    sizes = [(n, n) for n in (16, 24, 32, 48, 64, 128, 256)]
    native.save(ICONS / "icon.ico", format="ICO", sizes=sizes)
    with Image.open(ICONS / "icon.ico") as icon:
        if set(icon.ico.sizes()) != set(sizes):
            raise RuntimeError("Generated Windows icon is missing required sizes")
    print("GridAgent Windows icons generated from the canonical logo.")


if __name__ == "__main__":
    main()
