# The two r8q recovery device trees

Two TWRP device trees for r8q are public. They are not the base of this image —
Aether is built on the OrangeFox R12.0 recovery partition, whose kernel, dtbo
and dtb are the ones known to boot — but they are the best written record of how
this phone's recovery is configured, and several of this port's open questions
are answered by them.

| Tree | Commit read | What it is |
| --- | --- | --- |
| [ata-kaner/android_device_samsung_r8q-twrp](https://github.com/ata-kaner/android_device_samsung_r8q-twrp) | `d7a3f2e`, 2024-07-12 | TWRP tree, Android 12 / SDK 32, FBE decryption, keymaster/gatekeeper libraries in `recovery/root` |
| [bm0x/twrp_device_samsung_r8q](https://github.com/bm0x/twrp_device_samsung_r8q) | `01ac662`, 2022-06-13 | Older TWRP tree, Android 11, `TW_INCLUDE_CRYPTO := false`, ships the CS40L25A haptics firmware |

## Do not swap their prebuilts into this image

Both trees ship `prebuilt/Image.gz`, a dtb and a dtbo. They are **not** the
sections in the OrangeFox base:

| Section | OrangeFox base | ata-kaner | bm0x |
| --- | --- | --- | --- |
| kernel | 24,226,343 B, `cfc00301…` | 17,813,913 B, `74b41c58…` | 17,620,098 B, `3f4412dc…` |
| dtb | 1,417,921 B, `e285ec33…` | 1,580,090 B, `60876f17…` | 1,579,994 B, `825e5052…` |
| dtbo | 5,062,462 B, `6bc1e93c…` | 4,530,027 B, `33309d16…` | 3,284,506 B, `8105c984…` |

Replacing them would throw away the combination that boots. This port keeps the
base's sections and uses the trees for configuration evidence and as a reference
for a future from-source build. Building from either tree needs the full Android
build tree (`lunch twrp_r8q-eng && make recoveryimage`), which this machine does
not have.

## What the trees settle

| Fact | ata-kaner | bm0x | Where it lands here |
| --- | --- | --- | --- |
| Download mode is enabled | `TW_HAS_DOWNLOAD_MODE := true` | same | the theme's Download button is live; `BaseClaims` pins the page and the binary |
| Bootloader reboot is hidden | `TW_NO_REBOOT_BOOTLOADER := true` | same | the reboot page's bootloader item stays off |
| `keydata` / `keyrefuge` are wipeable | `twrp.flags` `wipeingui` | partitions named, lines commented in `recovery.fstab` | the wipe list builds them from `twrp.flags` |
| Boot and recovery images can be flashed | `/boot` and `/recovery` carry `flashimg=1` | same | `devices/overlay/system/etc/twrp.flags` adds the flags the base omits |
| Brightness | `/sys/class/backlight/panel0-backlight/brightness`, max 486, default 128 | same path, max 486, default 255 | the base binary already carries a path; the values agree |
| Touch | `TW_INPUT_BLACKLIST := "hbtp_vm"` | same | `devices/r8q.toml` already ignores `hbtp_vm` |
| Panel offsets | `TW_Y_OFFSET := 89`, `TW_H_OFFSET := -89` | 100 / -100 | the theme's 1080×1920 space is the 89 offset one |
| Dynamic partitions | `qti_dynamic_partitions`, 10,288,627,712 B of a 10,292,822,016 B super | `samsung_dynamic_partitions`, 8,179,421,184 B | the qti group matches the OrangeFox base and `docs/analysis.md` |
| AVB | recovery signed with `testkey_rsa4096.pem`, SHA256_RSA4096, rollback 1 | same | the base's signature is the one this port cannot reproduce |
| Decryption | `TW_INCLUDE_CRYPTO := true`, keymaster 4.0 and gatekeeper 1.0 in `recovery/root` | crypto off | the base already carries `qseecomd`, `sec_nvm`, `spdaemon` and the same HALs |
| Haptics | vibrator HALs declared in the vendor manifest; `vendor/ueventd.rc` names `/sys/class/timed_output/vibrator` and `/sys/class/sec_vib_inputff/control` | ships `vendor/firmware/cs40l25a.wmfw` and `cs40l25a_exc.bin` | the motor is a Cirrus CS40L25A; the base names both the timed-output `enable` node and force-feedback nodes such as `f0_stored`. Pinned by `BaseClaims.test_the_base_names_the_vibrator_nodes`. Whether Skyward's `[haptics] resonance` (tenths of a hertz) matches `f0_stored` is still unproven |

The two trees disagree on the dynamic-partition group and on crypto. ata-kaner
is newer, matches the base's header v2 and AVB settings, and keeps decryption
on, so it is the primary reference. bm0x is used only where it carries something
ata-kaner does not: the CS40L25A firmware files.

## What the trees do not settle

- **WLAN in recovery.** The two TWRP trees do not configure it, but the AERA
  tree does. Its `BoardConfig.mk` sets `AERA_ENABLE_WLAN := 1`;
  `recovery/root/init.recovery.qcom.rc` declares `qrtr-ns`, `cnss-daemon`,
  `macloader`, `wpa_supplicant` and `wlan-bootstrap`, started by
  `sys.aera.wlan.up=1`. `recovery/root/system/bin/wlan-start.sh` is the whole
  QCA6390 bring-up: mount vendor privately at `/tmp/wlan-vendor`, overlay
  `/vendor/firmware_mnt/image` with the apnhlos images and
  `$VENDOR/firmware/qca6390`, copy `WCNSS_qcom_cfg.ini` and write a minimal
  `wpa_supplicant.conf` with `sae_pwe=2`, write `/dev/ipa=1` and
  `/sys/kernel/cnss/fs_ready=1`, start the daemons, ask the resident driver to
  load with `ON > /dev/wlan`, then wait for `wlan0`. The tree also carries WLAN
  patches. So the firmware paths no longer have to be read off the phone.
  Mapping the sequence onto Skyward's `[wlan]` is what is left: `modules` is
  empty (monolithic kernel), the `writes`, `firmware`, `interface = "wlan0"`
  and library paths are known, but `supplicant`, `service` and `probe` are
  AERA-specific and still unsettled.
- **CS40L25A control for Skyward.** The OrangeFox base's own `vendor/ueventd.rc`
  names the nodes: `/sys/class/timed_output/vibrator/enable` and the force-
  feedback control at `/sys/class/sec_vib_inputff/control/` with `f0_stored`,
  `f0_measured`, `f0_offset`, `pwle` and others. So the path is no longer a gap.
  What is still unknown is whether `f0_stored` reports tenths of a hertz as
  Skyward's `[haptics] resonance` expects, what `strength` values a CS40L25A
  needs, and whether `scale_samples` applies. Those need the driver or the phone;
  `devices/r8q.toml` leaves the section out rather than guesses.
- **Whether any of it works on hardware.** These are build-time declarations.
  Only the phone settles boot, panel, touch, brightness and decryption.

## Checks that produced the table

```sh
git -C work/repos/ata-kaner-r8q log -1 --format='%h %ad %s' --date=short
git -C work/repos/bm0x-r8q log -1 --format='%h %ad %s' --date=short

grep -n 'TW_HAS_DOWNLOAD_MODE\|TW_NO_REBOOT_BOOTLOADER\|TW_BRIGHTNESS_PATH\|TW_MAX_BRIGHTNESS\|TW_INPUT_BLACKLIST\|TW_Y_OFFSET' \
  work/repos/*/BoardConfig.mk

grep -n 'flashimg\|keydata\|keyrefuge' \
  work/repos/*/recovery/root/system/etc/twrp.flags
```

The section hashes come from `tools/samsung_bootimg.py` on the real recovery
image, not from the trees.
