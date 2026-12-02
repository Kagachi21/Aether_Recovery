# Porting Skyward to r8q

## Why a device file is not enough

Skyward's packer takes a stock recovery partition and lays a new ramdisk over
it. It reads that partition with `skyward-bootimg`, which understands header v3
and v4 — the layout Android moved to when the ramdisk left the boot image. r8q
is header v2: one image holding a kernel, a ramdisk, a recovery dtbo and a dtb,
with a Samsung marker and an AVB footer after them. `BootImage::parse` refuses
it outright:

```
header version 2 predates the ramdisk-only layout
```

So the port is three things, in this order: teach the image layer v2, teach the
packer that Samsung's marker and the partition's exact size are part of the
image, and describe the phone. Only the third is a device file.

## 1. The image layer

`patch/skyward-bootimg/src/v2.rs` is a drop-in module. It parses and writes the
layout `docs/analysis.md` describes, and it keeps three things that a naive
repack loses:

- the recovery dtbo, at the **absolute** offset the header names, moved to the
  next page boundary only when a larger ramdisk grows past it;
- `SEANDROIDENFORCE`, after the dtb and before the vbmeta, which is what the
  bootloader looks for;
- the partition size from the AVB footer, which a recovery has to fill exactly.

Add it to the crate root:

```diff
--- a/crates/skyward-bootimg/src/lib.rs
+++ b/crates/skyward-bootimg/src/lib.rs
@@
 pub mod image;
 pub mod ramdisk;
+pub mod v2;
```

## 2. The packer

`skyward-pack` reads the stock image, decodes its ramdisk, swaps the recovery
binary in, and writes the image back. The v2 branch differs only in how the
bytes come out. This is the whole change, against
`crates/skyward-pack/src/main.rs`:

```diff
     Cmd::Recovery { stock, binary, system_init, config, font, mono, mono_license, out } => {
         let size = partition_size(&stock)?;
-        let mut img = BootImage::read(&stock)?;
-        let mut rd = Ramdisk::decode(&img.ramdisk)?;
+        // Samsung's recovery is header v2, which the boot image type does not
+        // read: the ramdisk is taken from whichever layout the image has, and
+        // the image is put back together the same way.
+        let raw = std::fs::read(&stock).with_context(|| format!("read {}", stock.display()))?;
+        let samsung = skyward_bootimg::v2::is_v2(&raw);
+        let mut img = (!samsung).then(|| BootImage::read(&stock)).transpose()?;
+        let mut v2 = samsung.then(|| skyward_bootimg::v2::V2Image::parse(&raw)).transpose()?;
+        let stock_ramdisk = match (&img, &v2) {
+            (Some(i), _) => i.ramdisk.clone(),
+            (_, Some(i)) => i.ramdisk.clone(),
+            _ => unreachable!("an image is one layout or the other"),
+        };
+        let mut rd = Ramdisk::decode(&stock_ramdisk)?;
@@
-        img.ramdisk = rd.encode()?;
-        let bytes = img.to_bytes()?;
-        write(&out, &img, &avb::footed(&bytes, "recovery", size, &Sha256::digest(&bytes))?)
+        let ramdisk = rd.encode()?;
+        // Both layouts sign the same thing — the body the partition holds, to
+        // the size the footer gives it — so `size` is used by either branch.
+        let bytes = match (&mut img, &mut v2) {
+            (Some(img), _) => {
+                img.ramdisk = ramdisk;
+                let bytes = img.to_bytes()?;
+                avb::footed(&bytes, "recovery", size, &Sha256::digest(&bytes))?
+            }
+            (_, Some(img)) => {
+                img.ramdisk = ramdisk;
+                // The body ends in SEANDROIDENFORCE; the signer covers it whole
+                // and the result fills the partition the footer gave.
+                let body = img.body();
+                let signed = avb::footed(&body, "recovery", size, &Sha256::digest(&body))?;
+                img.to_partition(&signed)?
+            }
+            _ => unreachable!("an image is one layout or the other"),
+        };
+        write(&out, &bytes)
     }
```

`write` currently takes the image as well as the bytes; with two layouts there
is no single image type to hand it, so it takes the bytes and prints their
length instead. The signature is the only thing that changes:

```diff
-fn write(out: &Path, img: &BootImage, bytes: &[u8]) -> Result<()> {
+fn write(out: &Path, bytes: &[u8]) -> Result<()> {
     std::fs::write(out, bytes).with_context(|| format!("write {}", out.display()))?;
-    println!("{}: {} bytes, header v{}", out.display(), bytes.len(), img.header_version());
+    println!("{}: {} bytes", out.display(), bytes.len());
     Ok(())
 }
```

## 3. The device

`devices/r8q.toml`, described in its own comments, and checked without a Rust
build:

```sh
python tools/verify_config.py devices/r8q.toml
```

## What was checked, and how

`tools/samsung_bootimg.py` is the same layout written a second time, in Python,
so the Rust can be compared against something that has been run. Against the
real 82,694,144-byte image:

```
$ python tools/samsung_bootimg.py verify work/orangefox/recovery.img
recovery.img: header, sections and AVB footer agree

$ python tools/samsung_bootimg.py pack work/of-unpacked work/roundtrip.img work/orangefox/recovery.img
$ sha256sum work/orangefox/recovery.img work/roundtrip.img
eae2c4d6f36cb0da357a68f465c3642e4740685f01470e5c7944d2a84d88921c  work/orangefox/recovery.img
eae2c4d6f36cb0da357a68f465c3642e4740685f01470e5c7944d2a84d88921c  work/roundtrip.img
```

Unpack and repack is byte-identical, so the offsets, the page arithmetic, the
dtbo's absolute position, the marker and the footer are all read correctly. A
ramdisk grown by 3 MiB moves the dtbo from 52,781,056 to 55,926,784 and leaves
the dtb where it was, which is the case that matters when the recovery binary
is replaced.

## What is not verified

- **The Rust does not compile here.** This machine has no C linker and no
  Android NDK, and WSL is blocked by policy, so `cargo` was never run. The
  module mirrors tested Python line for line, and carries three unit tests, but
  it has not been through `rustc`.
- **The image has never booted.** No r8q was attached. Everything above is
  static analysis of a working image, which is a strong check on layout and no
  check at all on whether Samsung's bootloader accepts the result.
- **The stock recovery is not in this repo.** `skyward-pack` builds on
  Samsung's own recovery, and that has to come from the phone's firmware.
