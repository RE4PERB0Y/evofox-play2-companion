"""Generate a multi-resolution Windows .ico icon for EvoFox Play 2 Companion."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw


def generate_icon(output_path: Path) -> Path:
    """Draw a sleek dark-slate controller badge with a glowing cyan Light Bar."""
    size = 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Rounded dark background tile
    draw.rounded_rectangle([12, 12, 244, 244], radius=54, fill=(15, 21, 32, 255), outline=(0, 168, 255, 255), width=6)

    # Controller grips
    draw.ellipse([36, 102, 110, 208], fill=(32, 42, 60, 255), outline=(71, 85, 105, 255), width=4)
    draw.ellipse([146, 102, 220, 208], fill=(32, 42, 60, 255), outline=(71, 85, 105, 255), width=4)
    # Center bridge
    draw.rounded_rectangle([64, 82, 192, 162], radius=24, fill=(32, 42, 60, 255), outline=(71, 85, 105, 255), width=4)
    draw.ellipse([104, 134, 152, 174], fill=(15, 21, 32, 255))

    # Glowing Light Bar strip
    draw.rounded_rectangle([92, 74, 164, 90], radius=6, fill=(0, 190, 255, 255))
    # Touchpad
    draw.rounded_rectangle([96, 94, 160, 128], radius=6, fill=(20, 27, 38, 255), outline=(59, 73, 99, 255), width=3)

    # D-Pad (left)
    draw.rectangle([66, 102, 78, 134], fill=(148, 163, 184, 255))
    draw.rectangle([56, 112, 88, 124], fill=(148, 163, 184, 255))

    # Face buttons (right)
    draw.ellipse([178, 98, 190, 110], fill=(52, 211, 153, 255))   # Triangle
    draw.ellipse([192, 112, 204, 124], fill=(248, 113, 113, 255)) # Circle
    draw.ellipse([178, 126, 190, 138], fill=(96, 165, 250, 255))  # Cross
    draw.ellipse([164, 112, 176, 124], fill=(244, 114, 182, 255)) # Square

    # Analog sticks
    draw.ellipse([88, 138, 118, 168], fill=(17, 24, 39, 255), outline=(0, 168, 255, 220), width=3)
    draw.ellipse([138, 138, 168, 168], fill=(17, 24, 39, 255), outline=(0, 168, 255, 220), width=3)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(output_path, format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    return output_path


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    out = generate_icon(root / "assets" / "evofox_play2.ico")
    print(f"Generated icon: {out}")
