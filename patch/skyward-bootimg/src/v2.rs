//! Android boot image header v2, as Samsung ships it for r8q.
//!
//! `image.rs` reads header v3 and v4, the layout Android moved to when the
//! ramdisk left the boot image; a stock recovery of a Samsung phone is older
//! than that, and holds a kernel, a ramdisk, a recovery dtbo and a dtb in one
//! image, followed by the marker Samsung's bootloader looks for and then an
//! AVB footer. `BootImage::parse` refuses it, so the packer has no way to build
//! a recovery for such a phone.
//!
//! The layout, as a real r8q recovery partition has it:
//!
//! ```text
//! 0x00000000  header, 1660 bytes, padded to the page size
//! 0x00001000  kernel
//!             ramdisk
//!             second stage (empty on r8q)
//! 0x03258000  recovery dtbo, at the absolute offset the header names
//!             dtb
//!             SEANDROIDENFORCE
//! 0x03886000  vbmeta, then padding to the end of the partition
//! ```
//!
//! Offsets and sizes in the header are little-endian. The AVB footer is not:
//! AVB writes its own structures big-endian.

use anyhow::{bail, ensure, Context, Result};
use std::fs;
use std::path::Path;

const MAGIC: &[u8] = b"ANDROID!";
/// What Samsung's bootloader looks for after the dtb, before the vbmeta.
pub const SAMSUNG_MARK: &[u8] = b"SEANDROIDENFORCE";
const FOOTER: &[u8] = b"AVBf";

/// Where the v1 and v2 header ends: 1632 bytes of it, then the five fields
/// only they have. The real r8q image says 1660 here, and so does this.
const HEADER_LEN: usize = 1660;
const TAIL_AT: usize = 1632;

pub struct V2Image {
    pub page_size: usize,
    pub kernel_addr: u32,
    pub ramdisk_addr: u32,
    pub tags_addr: u32,
    pub dtb_addr: u64,
    pub os_version: u32,
    pub name: [u8; 16],
    pub cmdline: [u8; 512],
    pub id: [u8; 32],
    pub extra_cmdline: [u8; 1024],
    /// Where the dtbo is, which the header names outright. It moves when a
    /// larger ramdisk grows past it.
    pub dtbo_offset: u64,
    pub kernel: Vec<u8>,
    pub ramdisk: Vec<u8>,
    pub second: Vec<u8>,
    pub dtbo: Vec<u8>,
    pub dtb: Vec<u8>,
    /// The partition the image fills, from the AVB footer: a recovery must come
    /// out exactly this large.
    pub partition_size: usize,
}

fn u32_at(b: &[u8], at: usize) -> Result<u32> {
    b.get(at..at + 4).map(|s| u32::from_le_bytes(s.try_into().unwrap())).context("a u32 past the end of the header")
}

fn u64_at(b: &[u8], at: usize) -> Result<u64> {
    b.get(at..at + 8).map(|s| u64::from_le_bytes(s.try_into().unwrap())).context("a u64 past the end of the header")
}

fn array<const N: usize>(b: &[u8], at: usize) -> Result<[u8; N]> {
    b.get(at..at + N).map(|s| s.try_into().unwrap()).context("a field past the end of the header")
}

/// `n` rounded up to whole pages.
fn pad(page: usize, n: usize) -> usize {
    n.div_ceil(page) * page
}

impl V2Image {
    pub fn read(path: &Path) -> Result<Self> {
        let raw = fs::read(path).with_context(|| format!("read {}", path.display()))?;
        Self::parse(&raw).with_context(|| format!("read {}", path.display()))
    }

    pub fn parse(raw: &[u8]) -> Result<Self> {
        ensure!(raw.len() >= HEADER_LEN, "the image is shorter than a v2 header");
        ensure!(raw.get(..8) == Some(MAGIC), "not a boot image");
        let version = u32_at(raw, 40)?;
        ensure!(version == 2, "header version {version}, not 2");

        let page_size = u32_at(raw, 36)? as usize;
        ensure!(page_size.is_power_of_two() && page_size >= 512, "{page_size} is not a page size");
        let kernel_size = u32_at(raw, 8)? as usize;
        let ramdisk_size = u32_at(raw, 16)? as usize;
        let second_size = u32_at(raw, 24)? as usize;
        let dtbo_size = u32_at(raw, TAIL_AT)? as usize;
        let dtbo_offset = u64_at(raw, TAIL_AT + 4)?;
        let dtb_size = u32_at(raw, TAIL_AT + 16)? as usize;

        let pages = |n: usize| n.div_ceil(page_size) * page_size;
        let kernel_at = page_size;
        let ramdisk_at = kernel_at + pages(kernel_size);
        let second_at = ramdisk_at + pages(ramdisk_size);
        let dtb_at = if dtbo_size > 0 { dtbo_offset as usize + pages(dtbo_size) } else { second_at + pages(second_size) };

        let section = |at: usize, len: usize, what: &str| -> Result<Vec<u8>> {
            raw.get(at..at + len).map(<[u8]>::to_vec).with_context(|| format!("the {what} runs past the end of the image"))
        };

        let end = raw.len();
        ensure!(end >= 64 && &raw[end - 64..end - 60] == FOOTER, "no AVB footer: not a whole recovery partition");
        // magic, two version words, then the body's size and the vbmeta's place.
        let footer = &raw[end - 64..];
        let original = u64::from_be_bytes(footer[12..20].try_into().unwrap()) as usize;
        let vbmeta = u64::from_be_bytes(footer[20..28].try_into().unwrap()) as usize;
        ensure!(vbmeta >= original && vbmeta <= end, "the footer's vbmeta at {vbmeta} is outside the image");

        Ok(V2Image {
            page_size,
            kernel_addr: u32_at(raw, 12)?,
            ramdisk_addr: u32_at(raw, 20)?,
            tags_addr: u32_at(raw, 32)?,
            dtb_addr: u64_at(raw, TAIL_AT + 20)?,
            os_version: u32_at(raw, 44)?,
            name: array(raw, 48)?,
            cmdline: array(raw, 64)?,
            id: array(raw, 576)?,
            extra_cmdline: array(raw, 608)?,
            dtbo_offset,
            kernel: section(kernel_at, kernel_size, "kernel")?,
            ramdisk: section(ramdisk_at, ramdisk_size, "ramdisk")?,
            second: section(second_at, second_size, "second stage")?,
            dtbo: section(dtbo_offset as usize, dtbo_size, "recovery dtbo")?,
            dtb: section(dtb_at, dtb_size, "dtb")?,
            partition_size: end,
        })
    }

    fn header(&self) -> Vec<u8> {
        let mut out = vec![0u8; self.page_size];
        out[..8].copy_from_slice(MAGIC);
        let mut put = |at: usize, v: &[u8]| out[at..at + v.len()].copy_from_slice(v);
        put(8, &(self.kernel.len() as u32).to_le_bytes());
        put(12, &self.kernel_addr.to_le_bytes());
        put(16, &(self.ramdisk.len() as u32).to_le_bytes());
        put(20, &self.ramdisk_addr.to_le_bytes());
        put(24, &(self.second.len() as u32).to_le_bytes());
        put(28, &0u32.to_le_bytes());
        put(32, &self.tags_addr.to_le_bytes());
        put(36, &(self.page_size as u32).to_le_bytes());
        put(40, &2u32.to_le_bytes());
        put(44, &self.os_version.to_le_bytes());
        put(48, &self.name);
        put(64, &self.cmdline);
        put(576, &self.id);
        put(608, &self.extra_cmdline);
        put(TAIL_AT, &(self.dtbo.len() as u32).to_le_bytes());
        put(TAIL_AT + 4, &self.dtbo_offset.to_le_bytes());
        // header_size, which the header's own length is for a v2 image.
        put(TAIL_AT + 12, &(HEADER_LEN as u32).to_le_bytes());
        put(TAIL_AT + 16, &(self.dtb.len() as u32).to_le_bytes());
        put(TAIL_AT + 20, &self.dtb_addr.to_le_bytes());
        out
    }

    /// The sections and Samsung's mark: what the image is signed over, without
    /// the vbmeta or the padding that fills the partition.
    pub fn body(&mut self) -> Vec<u8> {
        let page = self.page_size;
        // The dtbo's place is written in the header, so it is decided first: it
        // stays where it was while the sections before it fit, and moves to the
        // next page boundary once a larger ramdisk grows past it.
        let end = page + pad(page, self.kernel.len()) + pad(page, self.ramdisk.len()) + pad(page, self.second.len());
        if !self.dtbo.is_empty() && end as u64 > self.dtbo_offset {
            self.dtbo_offset = end as u64;
        }

        let mut out = self.header();
        for data in [&self.kernel, &self.ramdisk, &self.second] {
            out.extend_from_slice(data);
            out.resize(pad(page, out.len()), 0);
        }
        if !self.dtbo.is_empty() {
            out.resize(self.dtbo_offset as usize, 0);
            out.extend_from_slice(&self.dtbo);
            out.resize(pad(page, out.len()), 0);
        }
        out.extend_from_slice(&self.dtb);
        out.resize(pad(page, out.len()), 0);
        out.extend_from_slice(SAMSUNG_MARK);
        out
    }

    /// The partition, as the phone holds it: the signed body, then the vbmeta
    /// the signer wrote, padded to the size the footer gave.
    pub fn to_partition(&self, signed: &[u8]) -> Result<Vec<u8>> {
        ensure!(signed.len() <= self.partition_size, "the image grew to {}, past the partition's {}", signed.len(), self.partition_size);
        let mut out = signed.to_vec();
        out.resize(self.partition_size, 0);
        Ok(out)
    }
}

/// Whether an image is one this module reads, so the packer can pick.
pub fn is_v2(raw: &[u8]) -> bool {
    raw.get(..8) == Some(MAGIC) && raw.get(40..44) == Some(&[2u8, 0, 0, 0][..])
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A v2 header with nothing in it but what the parser checks.
    fn header(page: u32) -> Vec<u8> {
        let mut h = vec![0u8; HEADER_LEN];
        h[..8].copy_from_slice(MAGIC);
        h[36..40].copy_from_slice(&page.to_le_bytes());
        h[40..44].copy_from_slice(&2u32.to_le_bytes());
        h
    }

    #[test]
    fn a_header_that_is_not_v2_is_refused() {
        let mut h = header(4096);
        h[40..44].copy_from_slice(&3u32.to_le_bytes());
        assert!(V2Image::parse(&h).is_err());
    }

    #[test]
    fn an_image_without_a_footer_is_refused() {
        let mut h = header(4096);
        h.resize(8192, 0);
        assert!(V2Image::parse(&h).is_err());
    }

    #[test]
    fn the_body_ends_in_the_mark_samsung_looks_for() {
        let mut h = header(4096);
        h[8..12].copy_from_slice(&1u32.to_le_bytes()); // kernel size
        h.resize(4096 * 3 + 64, 0);
        let at = h.len() - 64;
        h[at..at + 4].copy_from_slice(FOOTER);
        h[at + 12..at + 20].copy_from_slice(&(4096u64 * 3).to_be_bytes());
        h[at + 20..at + 28].copy_from_slice(&(4096u64 * 3).to_be_bytes());
        let mut img = V2Image::parse(&h).expect("parse");
        let body = img.body();
        assert!(body.ends_with(SAMSUNG_MARK));
    }
}
