# Building Aether for r8q

There are two builds here. The one this repository ships is the **OrangeFox-base
build**, which runs on Python alone and was run here. The Rust/Skyward build
below is the path for a from-source recovery; it has not been run on this
machine, which has no Rust toolchain and no Android NDK.

## The OrangeFox-base build

```sh
python tools/aether_skin.py --base work/orangefox/rd/twres --out theme/aether/twres
python tools/aether_theme.py check --theme theme/aether/twres --base work/orangefox/rd/twres
python tools/aether_build.py \
  --base OrangeFox-R12.0-Unofficial-r8q.img.tar \
  --theme theme/aether/twres \
  --overlay devices/overlay \
  --out dist/aether-r8q
```

`--overlay` defaults to `devices/overlay`, so it can be left out. The overlay
replaces ramdisk files besides the theme; today it carries
`system/etc/twrp.flags`, which adds the `flashimg=1` flags on `/boot` and
`/recovery` that the two public TWRP trees have and the base omits. The theme
contributes 84 replaced files, the overlay one, and the image comes out at
82,694,144 bytes.

The build signs that image by default with `tools/avb/avbtool.py`, using the
AOSP public test key from `tools/avb/testkey_rsa4096.pem` — the key the base
and both TWRP trees use — and a fixed salt so a repeat build is identical. It
runs `avbtool verify_image` on the result before writing it, then prints the
footer's own account of the body. Check the shipped image again on its own:

```sh
python tools/avb/avbtool.py info_image --image dist/aether-r8q.img
cp dist/aether-r8q.img /tmp/recovery.bin
python tools/avb/avbtool.py verify_image --image /tmp/recovery.bin
# recovery.bin because avbtool resolves the hash descriptor's partition name
# (recovery) to <name>.bin
```

The signature is over the new ramdisk, not the base's, but the key is public and
a locked, Samsung-keyed bootloader still refuses the image. `--no-sign` writes
an unsigned, padded body for debugging; `--avb-key` and `--rollback-index`
override the key and index if you have a different one. See `docs/status.md`.

## What you need for the Rust build

- Rust 1.100.0 with the `aarch64-linux-android` target — what
  `rust-toolchain.toml` pins;
- Android NDK r29, and `cargo-ndk`;
- the phone's firmware, for the stock recovery the image is built on.

## 1. Take the stock recovery out of Samsung's firmware

Samsung ships an Odin package, not a payload dump, so `skyward-pack stock`
(which reads a full OTA package off a URL) does not apply here. Unpack the AP
file instead:

```sh
tar -xf AP_G781BXXU4DWA2_CL26154658_QB63859629_REV00_user_low_ship_MULTI_CERT_meta_OS13.tar.md5 recovery.img
```

Check it is the partition and not a stub — it must end in an AVB footer:

```sh
python tools/samsung_bootimg.py verify recovery.img
# recovery.img: header, sections and AVB footer agree
```

Keep its size: `skyward-pack` reads the partition size from that footer, and the
image it writes comes out exactly that large.

## 2. Build the recovery service

```sh
cargo ndk -t arm64-v8a --platform 30 build --release -p skyward
cargo build --release -p skyward-pack
```

The first program a second system starts before any library is there has to be
static:

```sh
RUSTFLAGS="-C target-feature=+crt-static" \
  cargo ndk -t arm64-v8a --platform 30 build --release -p skyward-system-init \
  --target-dir target/system-init
```

## 3. Pack the image

```sh
target/release/skyward-pack recovery \
  --stock recovery.img \
  --binary target/aarch64-linux-android/release/skyward \
  --system-init target/system-init/aarch64-linux-android/release/system-init \
  --config devices/r8q.toml \
  --font resources/fonts/MiSansVF.ttf \
  --mono resources/fonts/KirkMono-Regular.ttf \
  --mono-license resources/fonts/KirkMono-OFL.txt \
  --out target/aether-r8q.img
```

With the v2 support in `patch/` applied, this reads the Samsung image, swaps
`system/bin/recovery`, adds the fonts, the device file and the MTP rc, appends
`SEANDROIDENFORCE`, signs the result and pads it to 82,694,144 bytes.

Check the result before it goes near a phone:

```sh
python tools/samsung_bootimg.py verify target/aether-r8q.img
```

## 4. Wrap it for Odin

Odin takes a tar, and the `.md5` suffix is what makes it check the archive:

```sh
cd target && tar -cf aether-r8q.img.tar aether-r8q.img && md5sum aether-r8q.img.tar > aether-r8q.img.tar.md5
```

## 5. Flash

**Read this first.** r8q is a Samsung with Knox. Flashing a recovery that has
never booted, on a phone whose data is encrypted, can leave it in a state where
only a full firmware restore brings it back — and that erases everything.

1. Unlock the bootloader: **Settings → Developer options → OEM unlocking**, then
   power off, hold both volume keys and plug in USB, and confirm. This wipes the
   phone, and it trips Knox permanently: Samsung Pay, Secure Folder and some
   banking apps stop working.
2. Boot to Download mode (volume down + power, then volume up).
3. Odin: the tar in **AP**, `F. Reset Time` only, no repartition.
4. Let it reboot into recovery.

If it does not come up, flash the stock `recovery.img` back the same way, or the
whole AP file, and the phone is as it was — minus the data the unlock wiped.

## Building without a phone

The UI can be drawn on a computer, which is the fastest way to see a change:

```sh
cargo run --release -p skyward-preview -- target/preview --lang en
```

`--lang id` draws it in Indonesian, which is one of the fifteen locales the
upstream project ships.

## Building from the public TWRP trees

If you want a TWRP image built from source rather than the OrangeFox base, the
two trees in `docs/device-trees.md` are the starting point:

```sh
git clone https://github.com/ata-kaner/android_device_samsung_r8q-twrp.git \
  device/samsung/r8q
export ALLOW_MISSING_DEPENDENCIES=true
. build/envsetup.sh
lunch twrp_r8q-eng
make recoveryimage
```

bm0x's tree uses the same product name. Do **not** copy either tree's
`prebuilt/Image.gz`, dtb or dtbo into the OrangeFox-base build: they are
different builds from the sections that are known to boot here. The trees are
configuration evidence and a from-source reference, not a drop-in kernel.
