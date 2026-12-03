# Where this stands

## Verified here

| Claim | How |
| --- | --- |
| The r8q recovery image is header v2, 82,694,144 bytes, with a 24.2 MB kernel, a 28.5 MB gzip ramdisk, a 5.0 MB dtbo at offset 52,781,056, a 1.4 MB dtb, then `SEANDROIDENFORCE` and a big-endian AVB footer | `tools/samsung_bootimg.py verify` on the real image, and a hexdump of the footer |
| The ramdisk is Android 12 / SDK 32 TWRP with OrangeFox on top, 4,000 cpio entries, 76,192,768 bytes | unpacked and listed |
| r8q is single-slot, has a dedicated recovery partition, dynamic partitions in a 10,292,822,016-byte super under `qti_dynamic_partitions`, and FBE v2 with hardware-wrapped keys | `recovery.fstab` and `twrp.flags` from the image; the AERA and ata-kaner `BoardConfig.mk`, recorded in `docs/device-trees.md` |
| Unpack → repack of the image is byte-identical | `sha256 eae2c4d6…8921c` before and after |
| Unpack → repack of the cpio is byte-identical, trailer inode and 512-byte tail included | `tools/ramdisk.py roundtrip` |
| A ramdisk grown past the base's last page — 3,122 bytes, because the dtbo has no slack at all — moves the dtbo to the next page boundary and leaves the dtb intact | the growth case, run |
| The Aether theme has no OrangeFox accent left, 1,347 asset references resolve, and its text clears 16.3:1 and 7.9:1 | `tools/aether_theme.py check` |
| The built image is exactly the partition's size and its kernel, dtbo and dtb are byte-identical to the base's | `tools/aether_build.py`, then compared section by section |
| `/boot` and `/recovery` carry `flashimg=1` in the built ramdisk, so the Install Image page can write them | `devices/overlay/system/etc/twrp.flags`, pinned by `Build.test_the_overlay_enables_boot_and_recovery_image_flashing` |
| Only PNGs that actually hold a brand colour were recoloured — 67 of 144, dimensions and alpha untouched; the 9–47° band → 258°, low battery → 354°, author artwork byte-identical | `python -m unittest tools.test_aether` plus a pixel-level comparison against the base |
| The low-battery warning is red in both the PNGs and the XML tints, and the splash is a single violet hue | the warning-tint, warning-hue and splash tests in `tools/test_aether.py` |
| `devices/r8q.toml` is structurally valid for `skyward-config` | `tools/verify_config.py`, which mirrors the Rust's own checks |
| Skyward's packer cannot build for this phone as it stands | upstream `BootImage::parse` refuses header v2, quoted in `docs/analysis.md`; upstream is not vendored here, so it was not re-run |

## Not verified

| Claim | Why not |
| --- | --- |
| The image boots | no phone. Nothing in a file can answer this |
| The base is signed with `testkey_rsa4096`, not Samsung's key | the AERA and both TWRP `BoardConfig.mk` files set `BOARD_AVB_RECOVERY_KEY_PATH` to `testkey_rsa4096.pem`, but the vbmeta stores a key blob rather than its name and `avbtool` is absent here, so the image cannot be asked |
| The Aether theme looks right on a 1080×2400 panel | the theme's coordinate space is 1080×1920 with a ±89 offset; only the phone shows how that lands |
| The Rust in `patch/` compiles | no linker and no NDK on this machine, and WSL is blocked by policy. It mirrors tested Python and carries unit tests, and has not seen `rustc` |
| Decryption works | needs the phone's keymaster and the installed system's own init scripts |
| Touch, panel, brightness | `hbtp` and `panel0-backlight` are named from the device tree, not tried |

## The risk, plainly

The image carries **no AVB signature**. The base's signature covers the ramdisk
that was there before the theme replaced it, and no re-signing is possible
without Samsung's key. An unlocked bootloader does not check it — that is how
every custom recovery for this phone boots — and a locked one will refuse the
image outright.

Flashing on a phone that has not been unlocked fails and does nothing. Flashing
on one that has, where this port has a mistake, can leave it booting neither
system nor recovery; Samsung's own firmware puts that right, and erases the
phone. Unlocking at all trips Knox permanently.

That is why the image is built from your base, on your machine, and why the
stock `recovery.img` should be downloaded and ready before the first flash.

## Next, in order

1. Flash `dist/aether-r8q.img.tar` from the AP slot and watch whether it reaches
   the UI. If it does not, the fault is in the image layer, not the theme.
2. If it reaches the UI: does the palette show, is the panel 1080×2400, does
   touch land where the finger is.
3. Then brightness, then decryption, then install — each is the next one's
   prerequisite.
4. At home, on a machine with `rustup`: `cargo test -p skyward-bootimg`, which
   needs no phone and settles whether the Rust path is real.
