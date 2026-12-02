"""Pack the Aether theme for r8q, and hold it to its rules.

    python tools/aether_theme.py build --theme theme/aether/twres --out dist/aether-theme-r8q.zip
    python tools/aether_theme.py check --theme theme/aether/twres --base work/orangefox/rd/twres

`check` is the gate: it parses the theme, looks for the palette it replaced,
follows every filename it names, measures the two text contrasts, and builds
the archive to prove the archive is safe to unzip over an install.
"""

import argparse
import sys
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree

# What Aether replaced. Any of these left behind means the skin did not run
# over the whole tree.
GONE = ("#ed6f02", "#d86100", "#f9f1e7", "#413327", "#ffa244")

# Text on the night: primary and secondary, both have to be readable.
TEXT, MUTED, NIGHT = "#E8ECF5", "#9AA6BF", "#0B0E14"
MIN_CONTRAST = 4.5

# Where a `filename` attribute is looked up: theme-relative, then the two asset
# trees. Bitmaps are named without their extension in the XML.
ROOTS = ("", "images", "fonts")

# Two files in the base image are not XML and cannot be made so: TWRP's parser
# accepts attribute names that start with a digit, and the splash template is
# markup with #PLACEHOLDER#s until the splash generator fills it in.
NOT_XML = {"resources/styles.xml", "themes/sed/splash.xml"}


def luminance(colour: str) -> float:
    def channel(value: int) -> float:
        value /= 255
        return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4

    r, g, b = (int(colour[i:i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast(a: str, b: str) -> float:
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def resolve(name: str, roots: list[Path], frames: bool = False) -> bool:
    for root in roots:
        path = root / name
        if path.is_file() or path.is_dir() or path.with_name(path.name + ".png").is_file():
            return True
        # An animation names a frame set: indeterminate -> indeterminate001.png.
        if frames and path.with_name(path.name + "001.png").is_file():
            return True
    return False


def build(theme: Path, out: Path) -> int:
    """Write the theme as a zip of twres/, so it unpacks over an install."""
    if not (theme / "ui.xml").is_file():
        raise ValueError(f"{theme} has no ui.xml: not a theme tree")
    out.parent.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in theme.rglob("*") if p.is_file())
    # A fixed timestamp keeps the archive the same for the same tree, so a
    # build can be compared against the one that shipped.
    stamp = (1980, 1, 1, 0, 0, 0)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            entry = zipfile.ZipInfo("twres/" + path.relative_to(theme).as_posix(), stamp)
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = 0o644 << 16
            archive.writestr(entry, path.read_bytes())
    return len(files)


def check(theme: Path, base: Path) -> list[str]:
    problems: list[str] = []
    roots = [theme / part for part in ROOTS]
    # The archive is twres/ alone and is unpacked over an install, so a name it
    # carries has to resolve inside itself. The base is only consulted to say
    # whether a missing file is one the skin dropped or one upstream never had.
    upstream = [base / part for part in ROOTS]

    parsed = 0
    skipped = 0
    references = 0
    for path in sorted(theme.rglob("*.xml")):
        rel = path.relative_to(theme).as_posix()
        if rel in NOT_XML:
            skipped += 1
            continue
        data = path.read_bytes()
        try:
            tree = ElementTree.fromstring(data)
        except ElementTree.ParseError as e:
            problems.append(f"{rel}: does not parse: {e}")
            continue
        parsed += 1

        lowered = data.lower()
        for colour in GONE:
            if colour.encode() in lowered:
                problems.append(f"{rel}: still uses {colour}")

        for element in tree.iter():
            name = element.get("filename")
            if name is None or "#" in name or "%" in name:
                continue  # a variable the recovery fills in, not a path
            references += 1
            if name.startswith("/twres/"):
                name = name[len("/twres/"):]
            elif name.startswith("/"):
                name = name[1:]
            frames = element.tag == "animation"
            if not resolve(name, roots, frames):
                fate = "the base has it, so the skin dropped it" if resolve(name, upstream, frames) \
                    else "the base has not got it either"
                problems.append(f"{rel}: {element.get('name') or element.tag} names {name!r}, "
                                f"which the theme does not carry: {fate}")

    for label, colour in (("text", TEXT), ("secondary text", MUTED)):
        ratio = contrast(colour, NIGHT)
        if ratio < MIN_CONTRAST:
            problems.append(f"{label} {colour} on {NIGHT} is {ratio:.2f}:1, under {MIN_CONTRAST}:1")

    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / "theme.zip"
        entries = build(theme, archive)
        with zipfile.ZipFile(archive) as zipped:
            names = zipped.namelist()
        for name in names:
            entry = PurePosixPath(name)
            if entry.is_absolute() or ".." in entry.parts or not name.startswith("twres/"):
                problems.append(f"archive entry {name!r} is not under twres/")
        if "twres/ui.xml" not in names:
            problems.append("the archive has no twres/ui.xml at its root")

    if not problems:
        print(f"{theme}: {parsed} theme XML files parse ({skipped} not well-formed upstream), "
              f"none of {', '.join(GONE)} left in them, {references} references resolve, "
              f"contrast {contrast(TEXT, NIGHT):.1f}:1 and {contrast(MUTED, NIGHT):.1f}:1, "
              f"{entries} entries under twres/")
    return problems


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("build", "check"))
    parser.add_argument("--theme", required=True, type=Path)
    parser.add_argument("--base", type=Path, help="the OrangeFox tree the theme came from")
    parser.add_argument("--out", type=Path, help="the zip to write")
    args = parser.parse_args(argv[1:])
    try:
        if args.command == "build":
            if args.out is None:
                parser.error("build needs --out")
            count = build(args.theme, args.out)
            print(f"{args.out}: {count} files under twres/, {args.out.stat().st_size} bytes")
            return 0
        if args.base is None:
            parser.error("check needs --base")
        problems = check(args.theme, args.base)
    except (ValueError, OSError) as e:
        print(f"aether_theme: {e}", file=sys.stderr)
        return 1
    for problem in problems:
        print(f"aether_theme: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
