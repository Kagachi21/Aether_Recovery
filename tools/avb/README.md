# AVB tools and the test key

`avbtool.py` is AOSP's Android Verified Boot tool, vendored so a build can sign
the recovery image without an Android tree or a network connection.

| File | sha256 | Source |
| --- | --- | --- |
| `avbtool.py` | `aa080bb3…ab92` | [platform/external/avb](https://android.googlesource.com/platform/external/avb/), mirrored at [LineageOS/android_external_avb](https://github.com/LineageOS/android_external_avb), branch `lineage-24.0` |
| `testkey_rsa4096.pem` | `6a224754…4121` | `test/data/testkey_rsa4096.pem` from the same tree |
| `testkey_rsa4096_pub.pem` | `6f897d4a…0d67` | `test/data/testkey_rsa4096_pub.pem` from the same tree |

`avbtool.py` is Apache-2.0. The test keys are AOSP's public test data, not
Samsung's production key and not a secret: every custom recovery built from an
AOSP-derived tree uses them, and the OrangeFox base this port starts from is
signed with the same key (`sha1 2597c218aae470a130f61162feaae70afd97f011`).

The private key is committed on purpose: it is the only key that matches the
base's AVB footer, so without it this build cannot produce a signed image. It
must never be used for a production device or a release that is expected to
pass a locked bootloader's production-key check.

Run it with the same Python that runs the build:

```sh
python tools/avb/avbtool.py version
# avbtool 1.4.0
```
