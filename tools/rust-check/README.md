# Type-check the Rust patch

`patch/skyward-bootimg/src/v2.rs` is written to be dropped into Skyward's
`skyward-bootimg` crate. This little crate pulls that exact file in as a module
so rustc compiles it — including its `#[cfg(test)]` module — on a machine that
has Rust but has no NDK, no Android SDK and no C linker.

```sh
cd tools/rust-check
cargo check --all-targets
```

`anyhow-stub/` supplies only `Result`, `Error`, `Context`, `ensure!` and `bail!`,
the pieces the patch uses. It exists because the real `anyhow` crate has a build
script, and on Windows a build script must link a native executable before
`cargo check` can continue. Skyward itself uses the real crate; the stub is
never part of a recovery build.

This checks syntax, types, borrows and the test code. It does **not** run the
three unit tests: running them needs a linker, and on Windows an MSVC linker
needs the Visual Studio C++ build tools and the Windows SDK. It also does not
cross-compile to Android — that needs the NDK. Both remain for a machine that
has them:

```sh
cargo test -p skyward-bootimg
cargo ndk -t arm64-v8a --platform 30 build --release -p skyward
```
