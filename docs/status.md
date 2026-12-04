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
| The built image is AVB-signed with the same AOSP test key as the base: SHA256_RSA4096, rollback 0, a fixed salt, and a hash descriptor over the new 59,265,040-byte body. `avbtool verify_image` passes on the shipped image | `tools/avb/avbtool.py info_image` and `verify_image` on a copy named `recovery.bin`, plus `Build.test_the_built_image_has_a_verifying_avb_footer` and `test_the_signature_matches_the_keys_the_base_and_trees_use` |
| `/boot` and `/recovery` carry `flashimg=1` in the built ramdisk, so the Install Image page can write them | `devices/overlay/system/etc/twrp.flags`, pinned by `Build.test_the_overlay_enables_boot_and_recovery_image_flashing` |
| Only PNGs that actually hold a brand colour were recoloured — 67 of 144, dimensions and alpha untouched; the 9–47° band → 258°, low battery → 354°, author artwork byte-identical | `python -m unittest tools.test_aether` plus a pixel-level comparison against the base |
| The low-battery warning is red in both the PNGs and the XML tints, and the splash is a single violet hue | the warning-tint, warning-hue and splash tests in `tools/test_aether.py` |
| The base names the vibration nodes: `/sys/class/timed_output/vibrator/enable` and the CS40L25A force-feedback control at `/sys/class/sec_vib_inputff/control/` including `f0_stored` | `vendor/ueventd.rc` in the base ramdisk, pinned by `BaseClaims.test_the_base_names_the_vibrator_nodes` |
| The AERA tree documents a complete recovery WLAN bring-up for this board, so the QCA6390 paths are known rather than guessed | `AERA_ENABLE_WLAN := 1`, the services in `recovery/root/init.recovery.qcom.rc`, and `recovery/root/system/bin/wlan-start.sh`; recorded in `docs/device-trees.md` |
| `devices/r8q.toml` is structurally valid for `skyward-config` | `tools/verify_config.py`, which mirrors the Rust's own checks |
| Skyward's packer cannot build for this phone as it stands | upstream `BootImage::parse` refuses header v2, quoted in `docs/analysis.md`; upstream is not vendored here, so it was not re-run |
| The Rust v2 patch compiles under rustc 1.100.1, including its test module, with no warnings | `cd tools/rust-check && cargo check --all-targets` — that crate includes the real `patch/skyward-bootimg/src/v2.rs` as a module. An unused `bail` import it exposed was removed |

## Not verified

| Claim | Why not |
| --- | --- |
| The image boots | no phone. Nothing in a file can answer this |
| A bootloader will accept this signature | `info_image` confirms the key's sha1 is `2597c218aae470a130f61162feaae70afd97f011`, the AOSP test key named by the AERA and both TWRP trees. That is a public key: it proves integrity, not Samsung authorship, and only a phone can say whether a given bootloader trusts it |
| The Aether theme looks right on a 1080×2400 panel | the theme's coordinate space is 1080×1920 with a ±89 offset; only the phone shows how that lands |
| The Rust in `patch/` runs its three unit tests, or cross-compiles for Android | type-checking is proven, but linking is not: `lld-link.exe` ships with rustc, while `kernel32.lib` and the rest of the Windows SDK do not. `cargo test` needs those, and the phone build needs the NDK |
| Decryption works | needs the phone's keymaster and the installed system's own init scripts |
| Touch, panel, brightness | `hbtp` and `panel0-backlight` are named from the device tree, not tried |

## The risk, plainly

The image is **AVB-signed with AOSP's public test key**, the same key the base
and both public TWRP trees use. That signature covers the new ramdisk and
verifies with `avbtool`, but the key is public: it proves the bytes arrived
intact, not that Samsung made them. An unlocked bootloader does not check it —
that is how every custom recovery for this phone boots — and a locked one with
Samsung's production keys in ROM will refuse the image outright. `--no-sign`
exists for debugging a boot that never reaches AVB; it writes a padded body with
no footer.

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
