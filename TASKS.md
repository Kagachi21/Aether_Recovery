# Task board

Legend: **done** = built and checked here · **checked** = compiled by rustc here,
but its tests could not link or run · **unverified** = written but nothing could
run it (no phone, no linker or NDK) · **todo** = not started · **blocked** =
needs the phone or Samsung firmware.

Everything marked *unverified* has the command that settles it written under it,
so it can be finished at home without guessing.

## A. The OrangeFox base and the Aether theme

| | Task | Evidence |
| --- | --- | --- |
| done | Decode the r8q recovery image: header v2, 82,694,144 bytes, kernel / ramdisk / dtbo / dtb / `SEANDROIDENFORCE` / AVB footer, every offset measured | `docs/analysis.md` |
| done | Unpack and repack the image byte-identically | sha256 `eae2c4d6…8921c` before and after |
| done | Unpack and repack the 76,192,768-byte cpio byte-identically — 4,000 entries, trailer inode and 512-byte tail included | `python tools/ramdisk.py roundtrip` |
| done | Skin: OrangeFox theme → Aether theme, deterministic and idempotent | `tools/aether_skin.py` |
| done | Theme gate: 76 XML parse, no OrangeFox accent or warning amber left, 1,347 asset references resolve, contrast 16.3:1 and 7.9:1 | `python tools/aether_theme.py check` |
| done | The theme as one archive, 405 entries, all under `twres/`, no path escapes | `dist/aether-theme-r8q.zip` |
| done | Bake the theme and the device overlay into the image: 84 theme files and `twrp.flags` replaced, image exactly 82,694,144 bytes, kernel/dtbo/dtb byte-identical to the base | `dist/aether-r8q.img` |
| done | Sign the new ramdisk with the vendored `avbtool` and AOSP test key: SHA256_RSA4096, rollback 0, fixed salt; `verify_image` passes on the shipped image | `tools/avb/`, `python tools/avb/avbtool.py info_image --image dist/aether-r8q.img` |
| done | End-to-end suite: image, cpio, theme gate, rasters, skin fixed point, base claims, overlay, build, AVB signature and config — 28 tests | `python -m unittest tools.test_aether -v` |
| blocked | Flash it and look at it | needs the phone |

## B. The Rust path

| | Task | Command that settles it |
| --- | --- | --- |
| checked | Header v2 support, `patch/skyward-bootimg/src/v2.rs` — rustc 1.100.1 compiles the file and its test module without warnings; removed an unused `bail` import it found | `cd tools/rust-check && cargo check --all-targets` here; `cargo test -p skyward-bootimg` still needs a linker |
| unverified | The packer change in `docs/port.md` | `cargo build -p skyward-pack` |
| todo | Compile for the phone | `cargo ndk -t arm64-v8a --platform 30 build --release -p skyward` |
| todo | Prove the packed image keeps kernel, dtbo and dtb identical to stock | unpack both, `cmp` |

The type-check needs no NDK, no phone and no linker — `tools/rust-check` proves
the patch compiles. Running its three unit tests does need a linker: on Windows
`lld-link` ships with rustc but the Windows SDK libraries do not, so that is the
first thing to do at home where the C++ build tools are installed.

## C. Device gaps

Each needs something read off the phone that is not in the recovery partition.

| | Task | What is missing |
| --- | --- | --- |
| unverified | Reboot to Download mode (Odin) | both TWRP trees set `TW_HAS_DOWNLOAD_MODE := true`, the page button and the binary flag are there; needs the phone |
| unverified | Wipe `keydata` / `keyrefuge` | both are `wipeingui` in `twrp.flags`, so the base's wipe list shows them; needs the phone |
| done | Record the QCA6390 WLAN paths | the AERA tree's `wlan-start.sh` and init services give the firmware paths, writes, interface and library paths; `docs/device-trees.md` records them |
| todo | WLAN in the Rust port | Skyward's `[wlan]` also needs `supplicant`, `service` and `probe`; AERA answers those with its own wrapper and backend, and the shipped OrangeFox image has no WLAN UI |
| done | The shipped image's vibration path and the CS40L25A sysfs nodes | the base's `vendor/ueventd.rc` names `/sys/class/timed_output/vibrator/enable` and `/sys/class/sec_vib_inputff/control/f0_stored`, pinned by `BaseClaims.test_the_base_names_the_vibrator_nodes` |
| todo | Vibration in the Rust port | Skyward needs `[haptics] resonance` in tenths of a hertz; whether `f0_stored` uses that unit, plus `strength` and `scale_samples`, needs the driver or the phone |
| todo | Hold-to-confirm for destructive actions | the base has no such control; the theme cannot add one, the Rust UI can |
| todo | Flashable theme zip | the archive has no `META-INF`, and this build reads no theme from `/sdcard`; the theme goes into the image instead |

## D. Verification debt

Nothing here closes without hardware, and each is a prerequisite for the next.

1. It boots at all.
2. The panel comes up at 1080×2400 and the Aether palette is what shows.
3. Touch lands where the finger is (`hbtp`, and `hbtp_vm` must stay ignored).
4. Brightness works (`panel0-backlight`).
5. `/data` decrypts with the lock screen's password.
6. Install, backup, restore, wipe — in that order, each on data that can be lost.

## Bugs fixed in this change

| Bug | Where it was |
| --- | --- |
| A repack with a different ramdisk size kept a stale vbmeta and the wrong padding | `tools/samsung_bootimg.py` `pack()` |
| `body_len()` gave different answers before and after a repack | `tools/samsung_bootimg.py` |
| `is_v2()` compared `Option<&[u8]>` with `Option<&[u8; 4]>` — would not compile | `patch/.../v2.rs` |
| Header length check was `>` where the header is exactly the boundary | `patch/.../v2.rs` |
| The porting diff left `size` unused and called `write` with the wrong arity | `docs/port.md` |
| The cpio writer's trailer used inode 0 and mode 0, so a repack was 60 bytes short | `tools/ramdisk.py` |
| The skin's hue band started at 10°, leaving the splash's 9° bottom band and the icons' 47° edge orange | `tools/aether_skin.py` — band is now 5–50° |
| Low battery was mapped to a general amber (43°, still inside the orange band) instead of a warning red | `tools/aether_skin.py` — `#ffa244` → `#FF5D6C` in XML and PNGs, warning PNGs move to hue 354° |
| Two copies of the raster test class disagreed on what counted as orange, so seven tests failed against a stale theme | `tools/test_aether.py` — one raster class, one detector, plus a warning-tint regression test |
| The task board called Download mode and `keydata`/`keyrefuge` gaps; both are already in the base's reboot page and wipe flags | `TASKS.md`, `docs/features.md`, and four `BaseClaims` tests |
| Adding any theme file raised `KeyError: 'size'`, and a new theme directory had no cpio entry of its own | `tools/aether_build.py` — one entry constructor, parents created before the file |
| `themes/style.xml` declared `theme_style="Aether"`, but no `styles/Aether.xml` exists | `tools/aether_skin.py` — `style.xml` names `Dark`, the palette file it copies; only the base's five style names are written |
| `/boot` and `/recovery` could not be flashed as images; only `/dtbo` had `flashimg=1` | `devices/overlay/system/etc/twrp.flags` — both now match the TWRP trees |
| A build whose output directory did not exist yet wrote the `.body` before creating the directory | `tools/aether_build.py` — the parent is made before the body is written |
| `--with-avb` carried the base's vbmeta over, so its signature described the old ramdisk and was wrong by construction | `tools/aether_build.py` — replaced by real signing with vendored `avbtool`; `--no-sign` is now the explicit debug path |

## Known and deliberate, not bugs

- `twres/resources/styles.xml` and `twres/themes/sed/splash.xml` do not parse as
  XML, in the base image as well as in Aether: TWRP's dialect allows attributes
  that begin with a digit (`<states 100="battery100" …>`). The gate reports them
  as set aside rather than pretending they parsed.
- The built image's AVB signature uses AOSP's public test key, not Samsung's.
  It proves integrity and matches the base and both public TWRP trees, but a
  bootloader keyed to Samsung's production key will not accept it. `--no-sign`
  is available for debugging. See `docs/status.md`.
