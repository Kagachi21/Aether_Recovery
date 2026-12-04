# OrangeFox R12.0 → Aether, feature by feature

The left column is what the extracted ramdisk actually carries, named by the
file that carries it. The right column says where the equivalent comes from:
`skyward` means the upstream crate already does it, `r8q.toml` means the device
file is enough, `code` means it needs the work in `patch/`, and `gap` means it
does not exist yet and this port does not pretend otherwise.

## Recovery core

| Feature | OrangeFox, as found | Aether |
| --- | --- | --- |
| Install a zip | `system/bin/recovery`, `twres/pages/install.xml` | skyward — four package kinds from three places, with `7za`, `zstd`, `unzip -p` for scripts |
| Install an image | `twrp.flags` `flashimg=1` on every `*_image` entry | skyward — an image is routed by what it holds, sparse expanded as written |
| ADB sideload | `twres/pages/install.xml`, `init.recovery.usb.rc` | skyward — `adb` is a root shell with no authorization prompt |
| MTP | `system/lib64/libtwrpmtp-ffs.so` | skyward — `skyward-mtp` over FunctionFS, rc added by the packer |
| Fastboot | `ro.twrp.fastbootd` in the recovery binary | skyward |
| Decrypt /data | `system/bin/prepdecrypt.sh`, `qseecomd`, `keymaster@4.0`, `gatekeeper` | skyward — reads the installed system's own init scripts for those programs |
| Backup / restore | `twres/pages/backup.xml`, `restore.xml` | skyward — plus IMEI from the partitions `r8q.toml` names |
| Wipe | `twres/pages/wipe.xml` | skyward, with `/data/log`, `/data/anr`, `/data/tombstones`, `/data/system/dropbox` from `r8q.toml` |
| Format /data | `FFiles/OF_Dynamic/dynamic-partition-functions.sh` | skyward |
| Mount / unmount | `twres/pages/mount.xml` | skyward |
| File manager | `twres/pages/files.xml`, `rmmanager.xml` | skyward |
| Terminal | `sbin/bash`, `sbin/nano` | skyward |
| Reboot to system / recovery / bootloader / EDL | `twres/pages/reboot.xml` | skyward — EDL is there; **Download mode is a gap in Skyward**, but both TWRP trees set `TW_HAS_DOWNLOAD_MODE := true` and the base has the page |
| Logs | `sbin/printlog`, `prune_historic_logs.sh` | skyward |
| Screen brightness | `panel0-backlight` in `system/bin/recovery` | skyward; both trees name `/sys/class/backlight/panel0-backlight/brightness`, max 486 |
| Vibration | `timed_output/vibrator` in `vendor/ueventd.rc` | the shipped image uses the base's timed-output `enable` node, not a Skyward gap; the same file names the Cirrus CS40L25A force-feedback nodes (`/sys/class/sec_vib_inputff/control/f0_stored` and friends), so a sysfs path is known, but Skyward's `[haptics] resonance` contract is not proven to accept them |

## OrangeFox extras

| Feature | OrangeFox, as found | Aether |
| --- | --- | --- |
| Magisk / boot patching | `sbin/magiskboot` | skyward — installs a package that patches boot itself |
| Disable AVB 1.0 / 2.0 | `FFiles/OF_avb10`, `OF_avb20` | skyward — `avbctl` is in the install scripts' path |
| Disable verity / forceencrypt | `FFiles/OF_verity_crypt` | skyward — `avbctl` and `resetprop` |
| Delete FRP | `FFiles/OF_DelFRP` | **gap** — Samsung-specific; needs the `persistent`/`frp` partition named |
| Delete survival / OTA | `FFiles/OF_Del_Survival` | skyward — "flash Skyward again" covers the same ground |
| Settings backup | `FFiles/OF_backup_settings` | skyward — settings live on `/data`, so a data backup takes them |
| System-as-root mount | `FFiles/Tools/system_sar_mount` | skyward — logical partitions are mounted from `super` |
| Theme engine | `twres/`, `OF_DelThemes`, `clearthemes` | **replaced** — Aether's own UI, see `docs/design.md` |
| Language packs | `twres/languages` | skyward — 15 locales upstream; the base itself carries 32 language files |
| Date fix | `sbin/fix_date`, `setdate` | skyward |
| CPU governor | `sbin/setgovernor` | skyward — a `[[service]]` runs the phone's own post-boot script |
| Media RW | `sbin/set_media_rw` | skyward — `/data/media` is mounted as the system does |

## Samsung-specific, and what is missing

| Feature | Status |
| --- | --- |
| Boot image header v2 | `patch/skyward-bootimg/src/v2.rs`, checked against the real image by `tools/samsung_bootimg.py` |
| `SEANDROIDENFORCE` before the vbmeta | same |
| Recovery dtbo at its absolute offset | same — it moves when the ramdisk grows |
| Odin `.tar.md5` output | `docs/build.md` |
| Download mode reboot | enabled — both TWRP trees set `TW_HAS_DOWNLOAD_MODE := true`; the base's page and binary flag follow; not tried on hardware |
| `keydata` / `keyrefuge` wipe entries | enabled — both are `wipeingui` in `system/etc/twrp.flags`, and `wipe.xml` draws `listtype="wipe"`; not tried on hardware |
| Boot / recovery image flashing | enabled by `devices/overlay/system/etc/twrp.flags`, which adds the `flashimg=1` flags both trees carry and the base omits |
| WLAN in recovery | the shipped OrangeFox base has no supplicant or WLAN UI; the AERA tree carries the full QCA6390 bring-up (`wlan-start.sh` plus init services), so the paths are known. Skyward's `[wlan]` still needs `supplicant`, `service` and `probe` settled |

The gaps are listed rather than filled with a guess: a recovery that boots and
then reboots into the wrong mode, or wipes a partition the phone needs to
decrypt itself, is worse than one that says it cannot. `docs/device-trees.md`
records what the two public TWRP trees settle and what they do not.
