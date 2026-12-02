# Aether Recovery — Samsung Galaxy S20 FE (r8q)

A recovery written in Rust, for the Snapdragon 865 S20 FE. It is a port of
[Skyward](https://github.com/kirklin/skyward) to this board, plus the part
Skyward does not have: Samsung's boot image layout.

`r8q` covers both Snapdragon models — **SM-G780G (4G)** and
**SM-G781B/W/U/U1/N (5G)**. The 4G model sold as SM-G780F is Exynos 990 on the
`r8s` board and is *not* this phone; nothing here applies to it.

> **Read `docs/status.md` before flashing anything.** This port has never booted
> on hardware. The image is deliberately not in this repository.

## What is here

| Path | What it is |
| --- | --- |
| `devices/r8q.toml` | the device file: panel, partitions, what a backup takes, what a wipe erases |
| `patch/skyward-bootimg/src/v2.rs` | header v2 support — the blocker, and the fix |
| `tools/samsung_bootimg.py` | the same layout in Python, checked against a real image |
| `tools/verify_config.py` | the device file checked without a Rust build |
| `docs/analysis.md` | what the r8q recovery partition actually contains, measured |
| `docs/port.md` | the port, with the diff |
| `docs/features.md` | OrangeFox R12.0 → Aether, feature by feature, gaps included |
| `docs/design.md` | the UI: colour, type, motion, and the rules that keep it safe |
| `docs/build.md` | building it, and the flash procedure with its warnings |

## Quick start

```sh
# check the device file, no toolchain needed
python tools/verify_config.py devices/r8q.toml

# look at a real r8q recovery partition
python tools/samsung_bootimg.py verify recovery.img
python tools/samsung_bootimg.py unpack recovery.img out/

# build — see docs/build.md for the toolchain and the stock image
cargo ndk -t arm64-v8a --platform 30 build --release -p skyward
```

## The one thing worth knowing

Skyward builds a recovery by laying a new ramdisk over the phone's **stock**
recovery image. It reads that image with a parser that understands header v3 and
v4, the layout Android moved to when the ramdisk left the boot image. r8q is
header **v2**: kernel, ramdisk, recovery dtbo, dtb, `SEANDROIDENFORCE`, AVB
footer — all in one 82,694,144-byte partition. So no device file, however
careful, can make Skyward build for this phone. `patch/` is that missing layer,
and `tools/samsung_bootimg.py` is the proof it matches the real thing: unpack
and repack the working OrangeFox image and the SHA-256 does not change.

## Credits and licence

Skyward is GPL-3.0-or-later, and so is this. The layout knowledge comes from
OrangeFox R12.0's r8q image, from
[iljasrb/android_device_samsung_r8q-AERA](https://github.com/iljasrb/android_device_samsung_r8q-AERA),
from [TeamWin/android_device_samsung_r8q](https://github.com/TeamWin/android_device_samsung_r8q),
and from [LineageOS/android_kernel_samsung_sm8250](https://github.com/LineageOS/android_kernel_samsung_sm8250).
No proprietary blobs are redistributed here.

---

### Ringkasan (Bahasa Indonesia)

Ini port recovery Rust **Skyward** ke Galaxy S20 FE chipset Snapdragon (r8q),
mencakup varian 4G (SM-G780G) dan 5G (SM-G781B). Varian 4G Exynos (SM-G780F)
berbeda board (r8s) dan tidak didukung.

Yang sudah terbukti: struktur image recovery r8q (header v2, 82.694.144 byte,
kernel + ramdisk + dtbo + dtb + `SEANDROIDENFORCE` + footer AVB) terbaca benar —
unpack lalu repack menghasilkan file yang **identik byte-per-byte**. Yang belum:
kode Rust belum pernah dikompilasi (mesin ini tidak punya linker/NDK), dan image
belum pernah di-boot ke HP. Baca `docs/status.md` dulu sebelum flashing.
