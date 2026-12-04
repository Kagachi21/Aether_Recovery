"""Build an Aether image on the OrangeFox r8q base.

The theme lives inside the ramdisk, so the build takes the base image apart,
swaps the theme files in by name — keeping every other file's mode, owner and
time exactly as they were — and puts the image back together.

    python tools/aether_build.py --base OrangeFox-R12.0-Unofficial-r8q.img.tar \
        --theme theme/aether/twres --out dist/aether-r8q

The ramdisk is not the one the base image was signed over, so the build signs
the new one: `avbtool add_hash_footer` over the body, with the AOSP public test
key that the OrangeFox base and both r8q TWRP trees use. That key is public, so
the signature proves the image arrived intact, not that Samsung made it — a
bootloader with a locked, Samsung-keyed chain of trust still refuses it.
`--no-sign` writes the body padded to the partition instead, for debugging a
boot that never reaches AVB.
"""

import argparse
import gzip
import hashlib
import io
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import ramdisk
import samsung_bootimg

SAMSUNG = samsung_bootimg.SAMSUNG
ROOT = Path(__file__).resolve().parents[1]

AVB = ROOT / "tools" / "avb"
AVBTOOL = AVB / "avbtool.py"
AVB_KEY = AVB / "testkey_rsa4096.pem"
# Fixed, so that signing the same body twice gives the same image.
AVB_SALT = hashlib.sha256(b"aether-r8q recovery").hexdigest()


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


def footer_fields(image: bytes) -> tuple[int, int, int]:
    """The AVB footer's three numbers, read by the boot image reader."""
    probe = samsung_bootimg.Image(image[:1660])
    probe.raw = image
    return probe.footer()


def sign(body: bytes, partition: int, key: Path, rollback_index: int) -> bytes:
    """Sign the body as a recovery partition and return the whole partition.

    avbtool signs a file in place and resolves the partition name against that
    file's own name, so the work happens in a directory of its own. A footer it
    wrote is not a footer that verifies, so the result is checked separately
    rather than trusted from the exit status of the command that made it.
    """
    for needed in (AVBTOOL, key):
        if not needed.is_file():
            raise SystemExit(f"{needed} is missing: cannot sign the image")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        signed = work / "recovery.bin"
        signed.write_bytes(body)
        made = subprocess.run(
            [sys.executable, str(AVBTOOL), "add_hash_footer",
             "--image", str(signed), "--partition_size", str(partition),
             "--partition_name", "recovery", "--algorithm", "SHA256_RSA4096",
             "--key", str(key), "--rollback_index", str(rollback_index),
             "--salt", AVB_SALT],
            capture_output=True, text=True)
        if made.returncode != 0:
            raise SystemExit(f"avbtool add_hash_footer failed:\n{made.stdout}{made.stderr}")
        image = signed.read_bytes()
        checked = subprocess.run(
            [sys.executable, str(AVBTOOL), "verify_image", "--image", signed.name],
            cwd=work, capture_output=True, text=True)
        if checked.returncode != 0 or "Successfully verified" not in checked.stdout:
            raise SystemExit(f"avbtool verify_image failed:\n{checked.stdout}{checked.stderr}")
    if len(image) != partition:
        raise SystemExit(f"the signed image is {len(image)} bytes, the partition {partition}")
    return image


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True, type=Path, help="OrangeFox .img.tar, or a recovery.img")
    ap.add_argument("--theme", required=True, type=Path, help="the Aether twres tree")
    ap.add_argument("--overlay", type=Path, default=ROOT / "devices" / "overlay",
                    help="ramdisk files to replace besides the theme (default: devices/overlay)")
    ap.add_argument("--out", required=True, type=Path, help="output path, without extension")
    ap.add_argument("--work", type=Path, default=Path("work/build"))
    ap.add_argument("--no-sign", action="store_true",
                    help="write the body padded to the partition, with no AVB footer")
    ap.add_argument("--avb-key", type=Path, default=AVB_KEY,
                    help="AVB signing key (default: AOSP's public testkey_rsa4096)")
    ap.add_argument("--rollback-index", type=int, default=0,
                    help="AVB rollback index to write (default: 0, as the base image has)")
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
    body_path = args.out.with_suffix(".body")
    body_path.write_bytes(body)

    if args.no_sign:
        out_bytes = body.ljust(partition, b"\0")
        print(f"unsigned: {body_path.name} padded to the partition, no AVB footer")
    else:
        out_bytes = sign(body, partition, args.avb_key, args.rollback_index)
        original, vbmeta, vbmeta_size = footer_fields(out_bytes)
        print(f"signed: footer says the body is {original}, "
              f"vbmeta at {vbmeta} ({vbmeta_size} bytes), and it verifies")
        print(f"  key {args.avb_key.name}: AOSP's public test key, not Samsung's")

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
