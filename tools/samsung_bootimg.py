"""Android boot image header v2, as Samsung ships it for r8q.

Skyward's own packer handles header v3/v4 only, so a device whose recovery is a
v2 image (kernel + ramdisk + recovery dtbo + dtb, then SEANDROIDENFORCE, then an
AVB footer) cannot be built by it. This is the format r8q uses, written out so
the Rust side has something checked against a real image.

    python tools/samsung_bootimg.py unpack <img> <dir>
    python tools/samsung_bootimg.py pack   <dir> <img>
    python tools/samsung_bootimg.py verify <img>      # unpack/pack round trip
"""

import struct
import sys
from pathlib import Path

MAGIC = b"ANDROID!"
FOOTER = b"AVBf"
SAMSUNG = b"SEANDROIDENFORCE"

# magic, kernel, ramdisk, second, tags, page size, header version, os version
HEAD = struct.Struct("<8s10I16s512s32s1024s")
# recovery dtbo size, recovery dtbo offset, header size, dtb size, dtb address
TAIL = struct.Struct("<IQIIQ")


class Image:
    def __init__(self, header: bytes):
        (magic, self.kernel_size, self.kernel_addr, self.ramdisk_size, self.ramdisk_addr,
         self.second_size, self.second_addr, self.tags_addr, self.page_size,
         self.header_version, self.os_version, self.name, self.cmdline, self.id,
         self.extra_cmdline) = HEAD.unpack_from(header)
        if magic != MAGIC:
            raise ValueError(f"not a boot image: {magic!r}")
        if self.header_version not in (1, 2):
            raise ValueError(f"header version {self.header_version}, not 1 or 2")
        (self.dtbo_size, self.dtbo_offset, self.header_size,
         self.dtb_size, self.dtb_addr) = TAIL.unpack_from(header, 1632)

        self.kernel = b""
        self.ramdisk = b""
        self.second = b""
        self.dtbo = b""
        self.dtb = b""

    def page(self, size: int) -> int:
        p = self.page_size
        return (size + p - 1) // p * p

    def header(self) -> bytes:
        out = HEAD.pack(MAGIC, len(self.kernel), self.kernel_addr, len(self.ramdisk),
                        self.ramdisk_addr, len(self.second), self.second_addr,
                        self.tags_addr, self.page_size, self.header_version,
                        self.os_version, self.name, self.cmdline, self.id,
                        self.extra_cmdline)
        # The dtbo sits where the header says, not where the sections before it
        # end: Samsung's images put it on a page boundary of its own.
        out += TAIL.pack(len(self.dtbo), self.dtbo_offset, self.header_size,
                         len(self.dtb), self.dtb_addr)
        return out.ljust(self.page_size, b"\0")

    def body(self) -> bytes:
        # The dtbo's place is written in the header, so it is decided before the
        # header is: it stays where it was while the sections before it fit, and
        # moves to the next page boundary once a larger ramdisk pushes past it.
        end = self.page_size + self.page(len(self.kernel)) + self.page(len(self.ramdisk))
        end += self.page(len(self.second))
        if self.dtbo and end > self.dtbo_offset:
            self.dtbo_offset = end
        out = bytearray(self.header())
        out += self.kernel.ljust(self.page(len(self.kernel)), b"\0")
        out += self.ramdisk.ljust(self.page(len(self.ramdisk)), b"\0")
        out += self.second.ljust(self.page(len(self.second)), b"\0")
        if self.dtbo:
            out += b"\0" * (self.dtbo_offset - len(out))
            out += self.dtbo.ljust(self.page(len(self.dtbo)), b"\0")
        out += self.dtb.ljust(self.page(len(self.dtb)), b"\0")
        return bytes(out)

    def at(self, offset: int, size: int, what: str) -> bytes:
        if offset + size > len(self.raw):
            raise ValueError(f"{what} runs past the end of the image")
        return self.raw[offset:offset + size]

    @classmethod
    def read(cls, path: Path) -> "Image":
        raw = path.read_bytes()
        img = cls(raw[:1660])
        img.raw = raw
        p = img.page_size
        img.kernel = img.at(p, img.kernel_size, "kernel")
        img.ramdisk = img.at(p + img.page(img.kernel_size), img.ramdisk_size, "ramdisk")
        if img.second_size:
            at = p + img.page(img.kernel_size) + img.page(img.ramdisk_size)
            img.second = img.at(at, img.second_size, "second")
        if img.dtbo_size:
            img.dtbo = img.at(img.dtbo_offset, img.dtbo_size, "recovery dtbo")
        if img.dtb_size:
            img.dtb = img.at(img.body_len(), img.dtb_size, "dtb")
        return img

    def body_len(self) -> int:
        """Where the dtb starts: after the dtbo, wherever `body()` would put it.

        Computed from the sections rather than from `self.dtbo_offset`, which
        `body()` moves: the answer must not depend on whether a repack has
        already happened.
        """
        end = self.page_size + self.page(self.kernel_size) + self.page(self.ramdisk_size)
        end += self.page(self.second_size)
        if self.dtbo_size:
            end = max(end, self.dtbo_offset) + self.page(self.dtbo_size)
        return end

    def footer(self) -> tuple[int, int, int]:
        """The size the image body is said to have, and where its vbmeta is."""
        if self.raw[-64:-60] != FOOTER:
            raise ValueError("no AVB footer: not a whole recovery partition")
        # AVB writes its structures big-endian: magic, two version words, then
        # the body's size and the vbmeta's place.
        return struct.unpack_from(">QQQ", self.raw, len(self.raw) - 64 + 12)

    def verify(self) -> None:
        """Every section is where the header says, and nothing is missing."""
        body = self.body()
        if body != self.raw[:len(body)]:
            raise ValueError("the image and its sections disagree")
        if self.raw[len(body):len(body) + len(SAMSUNG)] != SAMSUNG:
            raise ValueError("no SEANDROIDENFORCE after the dtb")
        original, vbmeta, vbmeta_size = self.footer()
        if original != len(body) + len(SAMSUNG):
            raise ValueError(f"the footer says the body is {original}, it is {len(body) + len(SAMSUNG)}")
        if vbmeta + vbmeta_size > len(self.raw):
            raise ValueError("the vbmeta runs past the partition")


def unpack(path: Path, out: Path) -> Image:
    img = Image.read(path)
    out.mkdir(parents=True, exist_ok=True)
    for name in ("kernel", "ramdisk", "dtbo", "dtb", "second"):
        data = getattr(img, name)
        if data:
            (out / name).write_bytes(data)
    (out / "header.toml").write_text(
        "".join(f"{k} = {v}\n" for k, v in {
            "page_size": img.page_size, "kernel_addr": hex(img.kernel_addr),
            "ramdisk_addr": hex(img.ramdisk_addr), "tags_addr": hex(img.tags_addr),
            "dtb_addr": hex(img.dtb_addr), "header_version": img.header_version,
            "os_version": hex(img.os_version), "dtbo_offset": img.dtbo_offset,
            "cmdline": repr(img.cmdline.rstrip(b"\0").decode()),
        }.items()))
    return img


def pack(src: Path, out: Path, base: Path) -> None:
    """Lay the sections in `src` back over the image they came from.

    The sections have to be the image's own. The vbmeta after them is signed
    over those exact bytes, so any change — of length or of content — leaves a
    signature that no longer covers what is there. Changing an image is a job
    for `body` and a signer, not for this.
    """
    img = Image.read(base)
    before = (img.kernel, img.ramdisk, img.dtbo, img.dtb)
    for name in ("kernel", "ramdisk", "dtbo", "dtb"):
        p = src / name
        if p.exists():
            setattr(img, name, p.read_bytes())
    after = (img.kernel, img.ramdisk, img.dtbo, img.dtb)
    body = img.body() + SAMSUNG
    if any(a != b for a, b in zip(before, after)):
        raise ValueError(
            "the sections are not the image's own: the vbmeta after them would "
            "still cover the old body, whatever the size. Write the body out "
            "and sign it instead:\n"
            f"  python tools/samsung_bootimg.py body {src} {base} body.bin\n"
            f"  sign body.bin for the 'recovery' partition (avbtool add_hash_footer "
            f"with --partition_size {len(img.raw)}), then write the result back")
    _, vbmeta, _ = img.footer()
    if len(body) > vbmeta:
        raise ValueError(f"the image grew to {len(body)}, past the vbmeta at {vbmeta}")
    tail = body + b"\0" * (vbmeta - len(body)) + img.raw[vbmeta:]
    out.write_bytes(tail.ljust(len(img.raw), b"\0"))


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(__doc__)
        return 2
    cmd, arg = argv[1], Path(argv[2])
    try:
        if cmd == "unpack":
            img = unpack(arg, Path(argv[3]))
            print(f"{arg.name}: {len(img.raw)} bytes, header v{img.header_version}, "
                  f"kernel {len(img.kernel)}, ramdisk {len(img.ramdisk)}, "
                  f"dtbo {len(img.dtbo)}, dtb {len(img.dtb)}")
        elif cmd == "verify":
            Image.read(arg).verify()
            print(f"{arg.name}: header, sections and AVB footer agree")
        elif cmd == "pack":
            pack(arg, Path(argv[3]), Path(argv[4]))
        elif cmd == "body":
            # What an image is signed over: the sections, then Samsung's mark,
            # and nothing of the vbmeta or the partition's padding.
            img = Image.read(Path(argv[3]))
            for name in ("kernel", "ramdisk", "dtbo", "dtb"):
                p = arg / name
                if p.exists():
                    setattr(img, name, p.read_bytes())
            body = img.body() + SAMSUNG
            Path(argv[4]).write_bytes(body)
            print(f"{argv[4]}: {len(body)} bytes to sign")
        else:
            print(__doc__)
            return 2
    except (ValueError, OSError) as e:
        print(f"{arg.name}: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
