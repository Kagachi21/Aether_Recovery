"""The cpio a recovery ramdisk is made of, read and written back unchanged.

The theme lives inside the ramdisk, so putting a new one in means taking the
archive apart and putting it back together with the same inode numbers, modes,
owners, times and device numbers. Anything dropped here changes files the phone
needs, which is why the round trip is checked before the theme is applied.

    python tools/ramdisk.py list  <ramdisk.cpio>
    python tools/ramdisk.py roundtrip <ramdisk.cpio>
"""

import gzip
import sys
from pathlib import Path

MAGIC = b"070701"
HEADER = 110
TRAILER = "TRAILER!!!"

# The fields of a newc header, in the order they are written, each eight hex
# digits. The name and the data follow, each padded to four bytes.
FIELDS = ("ino", "mode", "uid", "gid", "nlink", "mtime", "size",
          "devmajor", "devminor", "rdevmajor", "rdevminor", "namesize", "check")


class Entry:
    __slots__ = ("name", "data", *FIELDS)

    def __init__(self, name: str, data: bytes, **fields):
        self.name = name
        self.data = data
        for f in FIELDS:
            setattr(self, f, fields[f])
        self.namesize = len(name.encode()) + 1
        self.size = len(data)

    @property
    def is_dir(self) -> bool:
        return self.mode & 0o170000 == 0o040000

    @property
    def is_link(self) -> bool:
        return self.mode & 0o170000 == 0o120000

    def __repr__(self) -> str:
        return f"<{oct(self.mode)[-4:]} {self.size:>8} {self.name}>"


def _pad(n: int) -> int:
    return (4 - n % 4) % 4


def read(path: Path) -> list[Entry]:
    raw = path.read_bytes()
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    return parse(raw)


def parse(raw: bytes) -> list[Entry]:
    entries: list[Entry] = []
    at = 0
    while at + HEADER <= len(raw):
        if raw[at:at + 6] != MAGIC:
            raise ValueError(f"no newc header at {at}: {raw[at:at + 6]!r}")
        fields = {f: int(raw[at + 6 + i * 8:at + 14 + i * 8], 16) for i, f in enumerate(FIELDS)}
        name_at = at + HEADER
        name = raw[name_at:name_at + fields["namesize"] - 1].decode("utf-8", "surrogateescape")
        data_at = name_at + fields["namesize"]
        data_at += _pad(data_at)
        if name == TRAILER:
            break
        entries.append(Entry(name, raw[data_at:data_at + fields["size"]], **fields))
        at = data_at + fields["size"]
        at += _pad(at)
    return entries


def write(entries: list[Entry]) -> bytes:
    out = bytearray()
    for e in entries:
        name = e.name.encode() + b"\0"
        out += MAGIC
        for f in FIELDS:
            out += f"{getattr(e, f):08x}".encode()
        out += name
        out += b"\0" * _pad(len(out))
        out += e.data
        out += b"\0" * _pad(len(out))
    # The trailer closes the archive: the next free inode, a plain mode, and
    # the fixed name. The archive in the image is numbered that way.
    next_ino = max((e.ino for e in entries), default=0) + 1
    out += MAGIC
    for f, v in zip(FIELDS, (next_ino, 0o755, 0, 0, 1, 0, 0, 0, 0, 0, 0, len(TRAILER) + 1, 0)):
        out += f"{v:08x}".encode()
    out += TRAILER.encode() + b"\0"
    out += b"\0" * _pad(len(out))
    # The archives the build produces are rounded to 512 bytes; the one in the
    # image ends that way, so this does too.
    out += b"\0" * (-len(out) % 512)
    return bytes(out)


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(__doc__)
        return 2
    cmd, path = argv[1], Path(argv[2])
    entries = read(path)
    if cmd == "list":
        for e in entries[:40]:
            print(e)
        print(f"… {len(entries)} entries, {sum(e.size for e in entries)} bytes of data")
    elif cmd == "roundtrip":
        raw = gzip.decompress(path.read_bytes()) if path.read_bytes()[:2] == b"\x1f\x8b" else path.read_bytes()
        rebuilt = write(entries)
        if rebuilt == raw:
            print(f"{path.name}: {len(entries)} entries, {len(raw)} bytes, identical")
        else:
            first = next((i for i in range(min(len(raw), len(rebuilt))) if raw[i] != rebuilt[i]), min(len(raw), len(rebuilt)))
            print(f"{path.name}: differs at byte {first} ({len(raw)} vs {len(rebuilt)})")
            return 1
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
