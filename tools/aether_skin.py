"""OrangeFox's theme tree in, Aether's out.

    python tools/aether_skin.py --base work/orangefox/rd/twres --out theme/aether/twres

Every step is a fixed point: running the tool over its own output changes
nothing, so the theme can be regenerated from the base image at any time and
diffed against what shipped.
"""

import argparse
import colorsys
import re
import shutil
import sys
from pathlib import Path

from PIL import Image

ACCENT = "#7C5CFF"
ACCENT_DARK = "#5B3FE0"

# OrangeFox's palette -> Aether's. One pass is also the fixed point: no value
# here is also a key. Everything not listed is left alone, because the reds,
# greens and blues in this theme carry meaning.
COLOURS = {
    # The accent.
    "#ed6f02": "#7C5CFF",
    "#d86100": "#5B3FE0",
    "#fa7b2a": "#9B7BFF",
    # Surfaces, deepest first. The cream page becomes the night, and the
    # cream's cards and raised surfaces become the two steps above it.
    "#f9f1e7": "#0B0E14",
    "#fff8f2": "#141926",
    "#eedfc8": "#1C2233",
    "#f0e1cc": "#141926",
    "#1f1811": "#1C2233",
    "#100e0d": "#0B0E14",
    "#130e0b": "#0B0E14",
    "#202124": "#141926",
    # Text: warm brown on cream becomes cool light on night.
    "#413327": "#E8ECF5",
    "#ffe2bd": "#E8ECF5",
    "#271f17": "#E8ECF5",
    "#3c3125": "#9AA6BF",
    "#5f6368": "#9AA6BF",
    # Status, cooled but still told apart.
    "#ec4435": "#FF5D6C",
    "#31a952": "#34D399",
    "#1fc2e1": "#22D3EE",
    "#fbbc34": "#FBBF24",
    # Low battery is a warning, not the general amber used for status: it goes
    # to danger red in both the XML tints and the PNGs.
    "#ffa244": "#FF5D6C",
}

HEX = re.compile(rb"#(?:[0-9A-Fa-f]{8}|[0-9A-Fa-f]{6})\b")

# Aether's own colours, which the hue rule must not touch again: amber sits
# inside the orange band, so without this a second run would recolour what the
# first one wrote.
TARGETS = {value.upper() for value in COLOURS.values()}

# The brand as it appears in prose. Property keys are lowercase `fox_` and are
# matched by none of these.
BRANDS = {
    rb"OrangeFox": b"Aether",
    rb"orangefox": b"aether",
    rb"\bFOX\b": b"AETHER",
}
BRANDED = {"credits.txt", "changelog.txt", "ui.xml", "pages/recovery.xml",
           "themes/sed/splash.xml", "themes/sed/splash_orig.xml"}

# The accent is named, and the customiser draws the selection ring by comparing
# that name, so the name moves with the accent.
ACCENT_NAME = {
    rb"theme_accent_tmp=Fox": b"theme_accent_tmp=Aether",
    rb'var2="Fox"': b'var2="Aether"',
}

# The brand as it appears in the raster files. The lower edge has to include
# the splash's bottom band (#d95138 is hue 9) and the upper edge the icons'
# antialiased edge (hue 46): measuring the base image found both inside it.
# The warm greys and cream stay out on saturation, not on hue.
HUE_LO, HUE_HI, SAT_MIN = 5.0, 50.0, 0.30
AETHER_HUE = 258.0
DANGER_HUE = 354.0
WARNING = re.compile(r"battery15|battery5|battery_low|alert|warn", re.I)

# Portraits of people. Skin sits in the same band as the brand, so the rule
# would paint faces violet; artwork is not the palette.
ARTWORK = "images/Default/About/"

# Every brand style the customiser can name. Aether is one look, so each of
# them resolves to it: OrangeFox's other five palettes point at artwork drawn
# for a cream background, which a dark theme cannot use. Only the names the
# base already ships are written, because a name the customiser can set has to
# resolve to a file that exists, and a new one would add a file to the ramdisk.
STYLES = ("Black", "Cream", "Dark", "Gray", "Light")


def recolour_xml(data: bytes) -> tuple[bytes, int]:
    """Rewrite the palette literals in one file, keeping any alpha."""
    count = 0

    def swap(match: re.Match) -> bytes:
        nonlocal count
        literal = match.group(0)
        new = COLOURS.get(literal[:7].decode().lower())
        if new is None:
            return literal
        count += 1
        return new.encode() + literal[7:]

    return HEX.sub(swap, data), count


def brand(data: bytes) -> tuple[bytes, int]:
    count = 0
    for pattern, name in (*BRANDS.items(), *ACCENT_NAME.items()):
        data, hits = re.subn(pattern, name, data)
        count += hits
    return data, count


def set_variables(data: bytes, values: dict[str, str]) -> bytes:
    """Set named <variable> values, insisting each one is there exactly once."""
    for name, value in values.items():
        pattern = rb'(<variable name="' + name.encode() + rb'" value=")[^"]*(")'
        data, hits = re.subn(pattern, rb"\g<1>" + value.encode() + rb"\g<2>", data)
        if hits != 1:
            raise ValueError(f'expected one <variable name="{name}">, found {hits}')
    return data


def recolour_colour(
    r: int,
    g: int,
    b: int,
    hue_to: float = AETHER_HUE
) -> tuple[int, int, int] | None:
    """What one colour becomes, or None if it stays.

    A colour the map names becomes its target, so a baked bitmap and a tinted
    vector of the same colour come out the same. An exception is a warning
    bitmap: its brand-band pixels keep their brightness but move to danger
    red, instead of following the general accent map.
    """
    key = f"#{r:02X}{g:02X}{b:02X}"
    if hue_to == AETHER_HUE:
        known = COLOURS.get(key.lower())
        if known:
            return tuple(int(known[i:i + 2], 16) for i in (1, 3, 5))
    if key in TARGETS:
        return None
    hue, sat, val = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
    if HUE_LO <= hue * 360 <= HUE_HI and sat > SAT_MIN:
        return tuple(round(c * 255) for c in colorsys.hsv_to_rgb(hue_to / 360, sat, val))
    return None


def recolour_palette(img: Image.Image, hue_to: float = AETHER_HUE) -> bool:
    """Remap the palette of an indexed PNG, so it stays indexed."""
    palette = img.getpalette()
    changed = 0
    for i in range(0, len(palette), 3):
        new = recolour_colour(*palette[i:i + 3], hue_to=hue_to)
        if new:
            palette[i:i + 3] = list(new)
            changed += 1
    if changed:
        img.putpalette(palette)
    return bool(changed)


def recolour_pixels(img: Image.Image, hue_to: float = AETHER_HUE) -> bool:
    """Remap a truecolour PNG, one distinct colour at a time."""
    cache: dict[tuple[int, int, int], tuple[int, int, int]] = {}
    changed = False
    out = []
    for pixel in getattr(img, "get_flattened_data", img.getdata)():
        rgb = pixel[:3]
        if rgb not in cache:
            cache[rgb] = recolour_colour(*rgb, hue_to=hue_to) or rgb
        changed = changed or cache[rgb] != rgb
        out.append(cache[rgb] + tuple(pixel[3:]))
    if changed:
        img.putdata(out)
    return changed


def recolour_png(path: Path, hue_to: float = AETHER_HUE) -> bool:
    with Image.open(path) as src:
        img = src.copy()
    if img.mode == "P":
        done = recolour_palette(img, hue_to)
    else:
        opaque = "A" not in img.getbands()
        pixels = img.convert("RGBA")
        done = recolour_pixels(pixels, hue_to)
        if done:
            img = pixels.convert("RGB") if opaque else pixels
    if done:
        img.save(path)
    return done


def skin(base: Path, out: Path) -> dict[str, int]:
    if out.resolve().is_relative_to(base.resolve()):
        raise ValueError("--out must not be inside --base")
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(base, out)

    stats = {"files": 0, "literals": 0, "pngs": 0, "brands": 0}
    for path in sorted(out.rglob("*")):
        if not path.is_file():
            continue
        stats["files"] += 1
        rel = path.relative_to(out).as_posix()
        if path.suffix == ".png":
            if not rel.startswith(ARTWORK):
                hue_to = DANGER_HUE if WARNING.search(rel) else AETHER_HUE
                stats["pngs"] += recolour_png(path, hue_to)
        elif path.suffix == ".xml" or rel in BRANDED:
            data = path.read_bytes()
            literals = 0
            if path.suffix == ".xml":
                data, literals = recolour_xml(data)
            if rel in BRANDED:
                data, brands = brand(data)
                stats["brands"] += brands
            path.write_bytes(data)
            stats["literals"] += literals

    accent = out / "themes" / "accent.xml"
    accent.write_bytes(set_variables(accent.read_bytes(), {
        "accent": ACCENT,
        "theme_accent_light": ACCENT,
        "theme_accent_dark": ACCENT_DARK,
        "theme_accent": "Aether",
    }))

    # The one palette, taken from the only palette in the base that is already
    # dark, under every name the customiser can set. style.xml is the copy the
    # recovery loads at boot; it names the palette it holds.
    palette = (out / "themes" / "styles" / "Dark.xml").read_bytes()
    for style in STYLES:
        (out / "themes" / "styles" / f"{style}.xml").write_bytes(
            set_variables(palette, {"theme_style": style}))
    (out / "themes" / "style.xml").write_bytes(set_variables(palette, {"theme_style": "Dark"}))
    return stats


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", required=True, type=Path, help="OrangeFox theme tree")
    parser.add_argument("--out", required=True, type=Path, help="where the Aether theme goes")
    args = parser.parse_args(argv[1:])
    try:
        stats = skin(args.base, args.out)
    except (ValueError, OSError) as e:
        print(f"aether_skin: {e}", file=sys.stderr)
        return 1
    print(f"{args.out}: {stats['files']} files")
    print(f"  colour literals replaced: {stats['literals']}")
    print(f"  PNGs recoloured:          {stats['pngs']}")
    print(f"  brand names replaced:     {stats['brands']}")
    print(f"  accent {ACCENT}, brand styles {', '.join(STYLES)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
