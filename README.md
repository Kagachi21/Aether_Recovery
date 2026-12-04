# Aether Recovery — Samsung Galaxy S20 FE (r8q)

A recovery for the Snapdragon 865 S20 FE, built on the **OrangeFox R12.0 r8q
image** as its base, wearing an Aether theme instead of OrangeFox's, with a Rust
recovery being brought up alongside it.

`r8q` covers both Snapdragon models — **SM-G780G (4G)** and
**SM-G781B/W/U/U1/N (5G)**. The 4G model sold as SM-G780F is Exynos 990 on the
`r8s` board and is *not* this phone; nothing here applies to it.

> **Read `docs/status.md` before flashing anything.** The image builds, is
> AVB-signed with AOSP's public test key, and verifies — but it has never been
> booted on hardware, and a locked bootloader will not accept that key. That is
> stated plainly rather than papered over.

## Why the OrangeFox base

It is the one recovery known to boot on this board. Its kernel, dtbo, dtb and
`SEANDROIDENFORCE` marker are Samsung's own and they work; rebuilding them is
how a port ends up with a phone that shows nothing. So the base keeps all of
that, and this repository changes exactly one thing inside it: the theme.

The build proves it — the packed image's kernel, dtbo and dtb are byte-identical
to the base image's, and the image is exactly 82,694,144 bytes, the partition's
size.

The AERA tree and two public TWRP device trees are used as configuration
evidence, not as a kernel source: their prebuilt kernels, dtbs and dtbos are
different builds from the sections that boot here. What they settle — Download
mode, image flashing, brightness, the CS40L25A haptics firmware and sysfs
nodes, the qti super group, and the QCA6390 WLAN bring-up — is recorded in
`docs/device-trees.md`.

## What is here

| Path | What it is |
| --- | --- |
| `theme/aether/twres/` | the Aether theme: generated from the base, not hand-drawn |
| `tools/aether_skin.py` | OrangeFox theme → Aether theme: colour map over XML, hue shift over PNG |
| `tools/aether_theme.py` | the gate (`check`) and the theme as one archive (`build`) |
| `tools/aether_build.py` | base tar → theme and device overlay in the ramdisk → signed image → Odin tar |
| `tools/avb/` | vendored `avbtool.py` and the AOSP test key that signs the image |
| `tools/samsung_bootimg.py` | header v2, read and written; unpack→repack is byte-identical |
| `tools/ramdisk.py` | the cpio inside the ramdisk, read and written the same way |
| `tools/verify_config.py` | `devices/r8q.toml` checked without a Rust build |
| `devices/r8q.toml` | the device file for the Rust recovery |
| `devices/overlay/` | ramdisk files replaced besides the theme — currently `twrp.flags`, so boot and recovery images can be flashed |
| `patch/skyward-bootimg/src/v2.rs` | header v2 support for Skyward, which reads v3/v4 only |
| `tools/rust-check/` | compiles that patch under rustc without needing an NDK or a linker |
| `TASKS.md` | what is done, what is unverified, what is still missing |
| `docs/` | analysis, port, feature parity, design, build, status, device trees |

## Quick start

```sh
# the theme, checked and zipped
python tools/aether_skin.py --base work/orangefox/rd/twres --out theme/aether/twres
python tools/aether_theme.py check --theme theme/aether/twres --base work/orangefox/rd/twres
python tools/aether_theme.py build --theme theme/aether/twres --out dist/aether-theme-r8q.zip

# the image, from the OrangeFox base
python tools/aether_build.py --base OrangeFox-R12.0-Unofficial-r8q.img.tar \
    --theme theme/aether/twres --out dist/aether-r8q

# the proofs
python tools/samsung_bootimg.py verify work/orangefox/recovery.img
python tools/ramdisk.py roundtrip work/orangefox/ramdisk.cpio
python tools/avb/avbtool.py info_image --image dist/aether-r8q.img
python -m unittest tools.test_aether -v

# the Rust patch, with any Rust 1.100 toolchain (no linker or NDK needed)
cd tools/rust-check && cargo check --all-targets
```

The `.img`, `.img.tar` and `.tar.md5` outputs are build products and are ignored
by git: they are made here from your own OrangeFox base, not checked in. The
theme archive, the theme tree and every tool that produces them are tracked.

## The theme

OrangeFox's UI is TWRP's: XML naming resources, SVG icons tinted at load time,
and PNG assets. Nearly every colour is a `tint` attribute, so Aether is a
deterministic transform rather than a redraw — 82 distinct colours in 78 XML
files, of which the ones carrying a role are mapped:

| OrangeFox | Aether | Role |
| --- | --- | --- |
| `#ed6f02` | `#7C5CFF` | accent — 23 uses: 12 `tint` attributes, 11 in the customiser's accent variables and comparisons |
| `#413327` `#ffe2bd` | `#E8ECF5` | primary text |
| `#3c3125` | `#9AA6BF` | secondary text |
| `#f9f1e7` | `#0B0E14` | the page |
| `#fff8f2` `#eedfc8` | `#141926` `#1C2233` | cards, raised surfaces |
| `#ec4435` `#31a952` | `#FF5D6C` `#34D399` | danger, success — kept apart on purpose |
| `#ffa244` | `#FF5D6C` | low battery — a warning, never the accent or a general amber |

Raster assets are left alone unless they actually hold a brand colour: 67 of 144
PNGs moved hue into the violet band, with their dimensions and alpha channel
untouched. The band reaches from the splash's 9° bottom band to the icons' 47°
antialiased edge; low-battery PNGs go to 354° instead, and the two author
portraits are copied byte-for-byte. SVG assets are copied unchanged, because the
skin rewrites only PNG and XML; the cream keyboard caps are among them, but the
keyboard the theme actually draws uses the `_dark` variants.

The gate refuses a theme whose XML does not parse, whose asset references do not
resolve, which still carries an OrangeFox accent or the old warning amber, or
whose text does not clear 4.5:1 against its background.

`dist/aether-theme-r8q.zip` is that tree in one file — an archive for inspecting
or diffing, **not a flashable zip**: it has no `META-INF`, and the theme is not
read from `/sdcard` by this build. The way to install Aether is the way it is
built here: into the image.

## The one thing worth knowing

The base image ends in an AVB footer that signs the ramdisk. Change the theme and
that base signature is wrong, so the build signs the new ramdisk again with
`avbtool` and the public AOSP test key the base and both r8q TWRP trees use —
SHA256_RSA4096, rollback 0, a fixed salt, and a hash descriptor over the new
body. `avbtool verify_image` passes on the result. An unlocked bootloader does
not check the signature, which is how every custom recovery for this phone
works; a locked one keyed to Samsung's production key will still refuse it. The
key here proves integrity, not Samsung authorship. `--no-sign` writes an
unsigned, padded body for debugging, and `--avb-key` allows a different key.

## Credits and licence

GPL-3.0-or-later, as OrangeFox and Skyward are. Layout knowledge comes from
OrangeFox R12.0's r8q image,
[iljasrb/android_device_samsung_r8q-AERA](https://github.com/iljasrb/android_device_samsung_r8q-AERA),
[TeamWin/android_device_samsung_r8q](https://github.com/TeamWin/android_device_samsung_r8q)
and [kirklin/skyward](https://github.com/kirklin/skyward). No proprietary blobs
are redistributed here.

---

### Ringkasan (Bahasa Indonesia)

Aether dibangun **di atas image OrangeFox R12.0 untuk r8q** — kernel, dtbo, dtb,
dan penanda `SEANDROIDENFORCE`-nya tetap milik Samsung dan tidak disentuh, karena
itulah yang terbukti bisa boot di board ini. Yang diganti hanya temanya.

Sudah terbukti: image hasil build **persis 82.694.144 byte**, dan kernel, dtbo,
serta dtb-nya **identik byte-per-byte** dengan base. Tema lolos gate: tidak ada
aksen oranye tersisa, 1.347 referensi aset resolve, kontras 16,3:1.

Sudah pula: image ditandatangani AVB dengan kunci test AOSP yang sama seperti
base, dan `avbtool verify_image` lolos. Kuncinya publik, jadi tanda tangan itu
hanya membuktikan isi tidak berubah, bukan bukti dari Samsung.

Belum: image belum pernah di-boot (tidak ada HP). Bootloader unlocked tidak
memeriksa tanda tangan ini; bootloader terkunci dengan kunci produksi Samsung
tetap akan menolak. Baca `TASKS.md` untuk daftar yang sudah dan belum.
