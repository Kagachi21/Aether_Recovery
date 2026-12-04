//! Reachable by `cargo check`, so the real patch in `patch/` is compiled by
//! rustc rather than left unread. Include the same file Skyward will compile.
#[path = "../../../patch/skyward-bootimg/src/v2.rs"]
pub mod v2;
