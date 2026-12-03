# What the r8q recovery partition actually contains

Everything below was read out of `OrangeFox-R12.0-Unofficial-r8q.img.tar`, the
one working custom recovery for this board, and out of the trees the port is
built on. Numbers are exact; nothing here is inferred from a similar phone.

## The image

`tar tf` gives one member, `recovery.img`, 82,694,144 bytes. The first four
bytes are `ANDROID!`, so it is a boot image, not a filesystem.

| Offset | Size | What |
| --- | --- | --- |
| `0x0` | 4,096 | header, version 2 |
| `0x1000` | 24,226,343 | kernel (`Image.gz`, Samsung's own) |
| `0x171B000` | 28,545,999 | ramdisk, gzip |
| `0x3258000` | 5,062,462 | recovery dtbo, at the absolute offset the header names |
| `0x372C000` | 1,417,921 | dtb |
| `0x3885000` | 16 | `SEANDROIDENFORCE` |
| `0x3886010` | 33,792 | vbmeta |
| … | 23,426,048 | padding to the end of the partition |

Header fields worth naming: page size 4,096, kernel at `0x8000`, ramdisk at
`0x02000000`, tags at `0x01e00000`, dtb at `0x01f00000`. The command line is
Samsung's, and includes `androidboot.hardware=qcom`, `firmware_class.path=/vendor/firmware_mnt/image`
and `video=vfb:640x400` — the last one is a dummy framebuffer, not the panel.

The AVB footer is the only structure in the image written big-endian. It says
the body is 59,265,040 bytes and the vbmeta sits at 59,268,096, which is how
those two rows above were found rather than guessed.

## The ramdisk

28,545,999 gzip bytes become 76,192,768 of cpio, 4,000 entries. It is an
Android 12 recovery ramdisk (`ro.build.version.sdk=32`, `SP2A.220405.004`) with
TWRP laid over it.

- `system/bin/recovery` is 2,850,712 bytes of aarch64 ELF, dynamically linked
  against `libminuitwrp.so`, `libtwrpmtp-ffs.so`, `libtwrpdigest.so`,
  `libgpt_twrp.so`, and it carries FreeType (`gr_ttf_*`). This is the TWRP
  recovery binary, and OrangeFox is a fork of it with a theme engine on top.
- `system/etc/recovery.fstab` is a *first-stage* table: `system`, `vendor`,
  `product`, `odm`, `system_ext` are all `logical`, and `userdata` is f2fs with
  `fileencryption=aes-256-xts:aes-256-cts:v2+inlinecrypt_optimized`. That is
  FBE v2 with hardware-wrapped keys, not FDE.
- `system/etc/twrp.flags` is the table the recovery UI uses, and it names the
  partitions the phone actually has: `boot`, `dtbo`, `recovery`, `system`,
  `vendor`, `product`, `odm`, `system_ext`, `cache`, `efs`, `sec_efs`, `omr`,
  `optics`, `prism`, `persist`, `keydata`, `keyrefuge`, plus microSD and OTG.
- `sbin/` holds `magiskboot`, `bash`, `nano`, `fix_date`, `set_media_rw`,
  `setgovernor`, `decrypt`, and `foxstart.sh` (17,705 bytes of shell that starts
  the whole thing).
- `FFiles/` holds the OrangeFox add-on zips: `OF_DelFRP`, `OF_DelFiles`,
  `OF_DelThemes`, `OF_Del_Survival`, `OF_Dynamic`, `OF_avb10`, `OF_avb20`,
  `OF_backup_settings`, `OF_bind_internal`, `OF_reset`, `OF_verity_crypt`,
  `Tools/system_sar_mount`.
- `twres/ui.xml` declares `1080x1920` — the *theme's* coordinate space, not the
  panel's. The panel is 1080x2400 and the theme is letterboxed by
  `TW_Y_OFFSET=89`/`TW_H_OFFSET=-89`, which the device tree confirms.

## What the device tree adds

`iljasrb/android_device_samsung_r8q-AERA` is the tree this image is built from,
and it settles the questions the image alone cannot:

- `BOARD_BOOT_HEADER_VERSION := 2`, `BOARD_RECOVERYIMAGE_PARTITION_SIZE :=
  82694144` — the same number as the file above, to the byte.
- `BOARD_AVB_ENABLE := true` with `testkey_rsa4096.pem`. A self-signed vbmeta is
  what boots on this phone once the bootloader is unlocked; it is not Samsung's
  key.
- `AB_OTA_UPDATER := false`, single slot, dedicated recovery partition.
- `BOARD_SUPER_PARTITION_SIZE := 10292822016`, one group
  `qti_dynamic_partitions` over `system system_ext odm product vendor`.
- Panel: 1080x2400, backlight `/sys/class/backlight/panel0-backlight/brightness`
  (max 486), thermal zone 17.
- The kernel is monolithic, and the touchscreen is Samsung's `hbtp` driver,
  which makes `/dev/hbtp_input` and a `/dev/hbtp_vm` virtual mouse that a
  recovery has to ignore or every touch arrives twice.

Two more public trees, ata-kaner's and bm0x's, corroborate the header, AVB key,
super group, brightness path and the `hbtp_vm` blacklist, and add the facts the
AERA tree does not carry: `TW_HAS_DOWNLOAD_MODE := true`, `flashimg=1` on boot
and recovery, and the CS40L25A haptics firmware. `docs/device-trees.md` compares
them and records which values this port uses. Their prebuilt kernels and dtbs
are different builds and are not used here.

## What this means for a Rust recovery

`kirklin/skyward` is a real recovery written in Rust, and its packer is built
around header v3/v4: `BootImage::parse` bails with *"header version N predates
the ramdisk-only layout"*. r8q is header v2, so **no device file alone can make
Skyward build for this phone** — the image handling has to grow a v2 path, and
the Samsung marker and the dtbo's absolute offset have to survive the repack.
`patch/` and `tools/samsung_bootimg.py` are that work.
