# Where this stands

## Verified here

| Claim | How |
| --- | --- |
| The r8q recovery image is header v2, 82,694,144 bytes, with a 24.2 MB kernel, a 28.5 MB gzip ramdisk, a 5.0 MB dtbo at offset 52,781,056, a 1.4 MB dtb, then `SEANDROIDENFORCE` and a big-endian AVB footer | `tools/samsung_bootimg.py verify` on the real image, and a hexdump of the footer |
| The ramdisk is Android 12 / SDK 32 TWRP with OrangeFox on top, 4,000 cpio entries, 76,192,768 bytes | unpacked and listed |
| r8q is single-slot, has a dedicated recovery partition, dynamic partitions in a 10,292,822,016-byte super, and FBE v2 with hardware-wrapped keys | `recovery.fstab` and `twrp.flags` from the image, `BoardConfig.mk` from the tree it was built from |
| A self-signed AVB image is what boots on this phone | the image that works is signed with `testkey_rsa4096`, not Samsung's key |
| Unpack → repack is byte-identical | `sha256` of the original and the rebuild match |
| A ramdisk grown by 3 MiB relocates the dtbo and leaves the dtb intact | the growth case, run |
| `devices/r8q.toml` is structurally valid for `skyward-config` | `tools/verify_config.py`, which mirrors the Rust's own checks |
| Skyward's packer cannot build for this phone as it stands | `BootImage::parse` bails on header v2; `docs/analysis.md` quotes it |

## Not verified

| Claim | Why not |
| --- | --- |
| The Rust in `patch/` compiles | no linker and no NDK on the machine this was written on; WSL is blocked by policy. It mirrors tested Python and carries unit tests, and has not seen `rustc` |
| The packed image boots | no phone. Samsung's bootloader is the only thing that can answer this |
| Decryption works | needs the phone's keymaster and the installed system's own init scripts |
| The dtbo relocation is accepted | Samsung's bootloader may care where the dtbo sits; the header says it moved, and only a boot proves it reads the header |
| Touch, panel, brightness | `hbtp` and `panel0-backlight` are named from the device tree, not tried |

## The risk, plainly

Flashing this on an r8q that has not been unlocked will fail and do nothing.
Flashing it on one that has been unlocked, and that this port has a mistake in,
can leave the phone booting neither system nor recovery — recoverable by
flashing Samsung's own firmware back, which erases the phone. Unlocking at all
trips Knox permanently.

That is why the image is not in this repository. It has to be built from your
own phone's firmware, on your own machine, and the first flash should be done
with the stock `recovery.img` already downloaded and ready to put back.

## Next, in order

1. Build it, run `tools/samsung_bootimg.py verify` on the result, and compare
   its kernel, dtbo and dtb byte-for-byte with the stock ones. Those three must
   be identical; only the ramdisk may differ.
2. Flash, and watch whether it reaches the UI. If it does not, the failure is in
   the image layer, not the UI.
3. If it reaches the UI: touch, then brightness, then decryption, then install.
   That order, because each one is the next one's prerequisite.
4. Fill the three gaps in `docs/features.md` that need the phone in hand:
   Download-mode reboot, `keydata`/`keyrefuge` wiping, and the vendor partition's
   WLAN paths.
