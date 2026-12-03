"""Build an Aether image on the OrangeFox r8q base.

The theme lives inside the ramdisk, so the build takes the base image apart,
swaps the theme files in by name — keeping every other file's mode, owner and
time exactly as they were — and puts the image back together.

    python tools/aether_build.py --base OrangeFox-R12.0-Unofficial-r8q.img.tar \
        --theme theme/aether/twres --out dist/aether-r8q

What it does not do is sign. The AVB footer in the base image describes the
ramdisk that was there, and the moment the theme changes it that signature is
wrong. An unlocked bootloader does not check it; one that does will refuse the
image, and `avbtool add_hash_footer` is what fixes that. The script says so
rather than writing a signature it cannot make.
"""

import argparse
import gzip
import hashlib
import io
import sys
import tarfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import ramdisk
import samsung_bootimg

SAMSUNG = samsung_bootimg.SAMSUNG
ROOT = Path(__file__).resolve().parents[1]


def take_image(tar: Path, work: Path) -> Path:
    """The recovery.img inside an Odin tar, or the tar's own path if it is one."""
    if tar.suffix == ".img":
        return tar
    with tarfile.open(tar) as t:
        member = next((m for m in t.getmembers() if m.name.endswith("recovery.img")), None)
        if member is None:
            raise SystemExit(f"{tar.name} holds no recovery.img")
        work.mkdir(parents=True, exist_ok=True)
        out = work / "base-recovery.img"
        out.write_bytes(t.extractfile(member).read())
        return out


def theme_files(theme: Path) -> dict[str, Path]:
    """The theme tree keyed by where each file goes in the ramdisk."""
    return {f"twres/{p.relative_to(theme).as_posix()}": p for p in theme.rglob("*") if p.is_file()}


def overlay_files(overlay: Path) -> dict[str, Path]:
    """A ramdisk overlay keyed by the path each file already carries."""
    return {p.relative_to(overlay).as_posix(): p for p in overlay.rglob("*") if p.is_file()}


def apply(entries: list[ramdisk.Entry], files: dict[str, Path]) -> tuple[int, int]:
    """Put the theme's files into the archive, in place where they already are."""
    by_name = {e.name: e for e in entries}
    changed = added = 0
    next_ino = max(e.ino for e in entries) + 1

    def entry(name: str, data: bytes, mode: int, nlink: int) -> ramdisk.Entry:
        """A fresh entry, numbered after everything already in the archive."""
        nonlocal next_ino
        made = ramdisk.Entry(name, data, ino=next_ino, mode=mode, uid=0, gid=0,
                             nlink=nlink, mtime=0, size=len(data),
                             namesize=len(name.encode()) + 1, devmajor=0, devminor=0,
                             rdevmajor=0, rdevminor=0, check=0)
        entries.append(made)
        by_name[name] = made
        next_ino += 1
        return made

    def ensure_parents(name: str) -> None:
        """Give every ancestor of `name` an entry if it has none.

        Unpacking an initramfs creates a file only where its directory already
        exists, so a directory the base image does not have needs one of its
        own. Existing directories are never touched.
        """
        parts = name.split("/")[:-1]
        for depth in range(1, len(parts) + 1):
            directory = "/".join(parts[:depth])
            if directory not in by_name:
                entry(directory, b"", 0o040755, 2)

    for name, path in sorted(files.items()):
        data = path.read_bytes()
        old = by_name.get(name)
        if old is None:
            ensure_parents(name)
            entry(name, data, 0o100644, 1)
            added += 1
        elif old.data != data:
            old.data = data
            old.size = len(data)
            changed += 1
    return changed, added


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True, type=Path, help="OrangeFox .img.tar, or a recovery.img")
    ap.add_argument("--theme", required=True, type=Path, help="the Aether twres tree")
    ap.add_argument("--overlay", type=Path, default=ROOT / "devices" / "overlay",
                    help="ramdisk files to replace besides the theme (default: devices/overlay)")
    ap.add_argument("--out", required=True, type=Path, help="output path, without extension")
    ap.add_argument("--work", type=Path, default=Path("work/build"))
    ap.add_argument("--with-avb", action="store_true",
                    help="carry the base image's vbmeta over (its signature will be wrong)")
    args = ap.parse_args()

    image_path = take_image(args.base, args.work)
    img = samsung_bootimg.Image.read(image_path)
    img.verify()
    print(f"base: {image_path.name}, {len(img.raw)} bytes, header v{img.header_version}, "
          f"kernel {len(img.kernel)}, ramdisk {len(img.ramdisk)}")

    entries = ramdisk.parse(gzip.decompress(img.ramdisk))
    files = theme_files(args.theme)
    if not files:
        raise SystemExit(f"{args.theme} holds no theme files")
    changed, added = apply(entries, files)
    print(f"theme: {len(files)} files, {changed} replaced, {added} added")

    if args.overlay.is_dir():
        over = overlay_files(args.overlay)
        o_changed, o_added = apply(entries, over)
        print(f"overlay: {len(over)} files, {o_changed} replaced, {o_added} added")

    raw_cpio = ramdisk.write(entries)
    new_ramdisk = gzip.compress(raw_cpio, 9, mtime=0)
    img.ramdisk = new_ramdisk
    partition = len(img.raw)
    body = img.body() + SAMSUNG
    print(f"ramdisk: {len(img.ramdisk)} bytes gzipped, {len(raw_cpio)} raw")
    print(f"image body: {len(body)} bytes, partition {partition}")

    if len(body) > partition:
        raise SystemExit(f"the image is {len(body) - partition} bytes larger than the partition")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    if args.with_avb:
        _, vbmeta, _ = img.footer()
        old = img.raw[vbmeta:]
        out_bytes = (body + b"\0" * max(0, vbmeta - len(body)) + old).ljust(partition, b"\0")
        print("warning: the vbmeta is the base image's, so its signature does not match")
    else:
        out_bytes = body.ljust(partition, b"\0")
        body_path = args.out.with_suffix(".body")
        body_path.write_bytes(body)
        print("no AVB metadata: the image ends after SEANDROIDENFORCE")
        print("  an unlocked bootloader does not check it; to sign it, run on a machine with avbtool:")
        print(f"    avbtool add_hash_footer --image {body_path.name} --partition_name recovery "
              f"--partition_size {partition} --key testkey_rsa4096.pem "
              f"--algorithm SHA256_RSA4096 --rollback_index 1")

    out_img = args.out.with_suffix(".img")
    out_img.write_bytes(out_bytes)
    digest = hashlib.sha256(out_bytes).hexdigest()
    print(f"wrote {out_img} ({len(out_bytes)} bytes)\nsha256 {digest}")

    out_tar = args.out.with_suffix(".img.tar")
    with tarfile.open(out_tar, "w") as t:
        t.add(out_img, arcname="recovery.img")
    md5 = hashlib.md5(out_tar.read_bytes()).hexdigest()
    out_md5 = Path(str(out_tar) + ".md5")
    out_md5.write_text(f"{md5}  {out_tar.name}\n")
    print(f"wrote {out_tar} and {out_md5.name} (Odin: AP slot)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
