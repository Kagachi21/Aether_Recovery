"""Tests for the r8q recovery build pipeline.

    python -m unittest tools.test_aether -v
"""

import gzip
import hashlib
import io
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import aether_build
import aether_skin
import aether_theme
import ramdisk
import samsung_bootimg
import verify_config

BASE_IMG = ROOT / "work" / "orangefox" / "recovery.img"
BASE_CPIO = ROOT / "work" / "orangefox" / "ramdisk.cpio"
BASE_THEME = ROOT / "work" / "orangefox" / "rd" / "twres"
THEME = ROOT / "theme" / "aether" / "twres"
OVERLAY = ROOT / "devices" / "overlay"
BASE_TAR = ROOT / "OrangeFox-R12.0-Unofficial-r8q.img.tar"

PARTITION = 82694144
IMAGE_SHA256 = "eae2c4d6f36cb0da357a68f465c3642e4740685f01470e5c7944d2a84d88921c"

ARTWORK = "images/Default/About/"
BATTERY = ("images/Default/Battery/battery15.png",
           "images/Default/Battery/battery5.png",
           "images/Default/Battery/battery_low_p.png")


def bands(path: Path) -> tuple:
    """Hue, saturation, value and opacity of one image, one 8-bit band each."""
    with Image.open(path) as src:
        img = src.convert("RGBA")
    return img.convert("RGB").convert("HSV").split() + (img.getchannel("A"),)


def coloured(s: Image.Image, v: Image.Image, a: Image.Image) -> Image.Image:
    """The pixels that are opaque and saturated enough to read as a colour."""
    mask = ImageChops.multiply(a.point(lambda x: 255 if x == 255 else 0),
                               s.point(lambda x: 255 if x > 76 else 0))
    return ImageChops.multiply(mask, v.point(lambda x: 255 if x > 38 else 0))


def orange_pixels(path: Path) -> int:
    """How many opaque pixels sit in the brand band: hue 5-50, sat > .30, val > .15."""
    h, s, v, a = bands(path)
    mask = ImageChops.multiply(coloured(s, v, a), h.point(lambda x: 255 if 4 <= x <= 35 else 0))
    return mask.histogram()[255]


def dominant_hue(path: Path) -> tuple[float, int]:
    """The modal hue in degrees of the coloured pixels, and how many there were."""
    h, s, v, a = bands(path)
    counts = h.histogram(coloured(s, v, a))
    return counts.index(max(counts)) * 360 / 255, sum(counts)


def hues(path: Path) -> set[int]:
    """The distinct rounded hue angles among the coloured pixels."""
    h, s, v, a = bands(path)
    counts = h.histogram(coloured(s, v, a))
    return {round(i * 360 / 255) for i, n in enumerate(counts) if n}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def digests(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): sha256(p)
            for p in sorted(root.rglob("*")) if p.is_file()}


class BootImage(unittest.TestCase):
    def test_unpack_then_pack_is_byte_identical(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            samsung_bootimg.unpack(BASE_IMG, out / "sections")
            samsung_bootimg.pack(out / "sections", out / "repacked.img", BASE_IMG)
            self.assertEqual(sha256(out / "repacked.img"), IMAGE_SHA256)

    def test_dtbo_moves_to_a_page_boundary_when_the_ramdisk_outgrows_it(self):
        img = samsung_bootimg.Image.read(BASE_IMG)
        page = img.page_size
        end = page + img.page(img.kernel_size) + img.page(img.ramdisk_size)
        end += img.page(img.second_size)
        # The base image has no slack: the ramdisk's last page ends where the
        # dtbo begins, so any growth past that page moves it.
        self.assertEqual(end, img.dtbo_offset)
        slack = img.page(img.ramdisk_size) - img.ramdisk_size
        dtbo, dtb = img.dtbo, img.dtb

        img.ramdisk += b"\0" * (slack + 1)
        body = img.body()

        self.assertGreater(img.dtbo_offset, end)
        self.assertEqual(img.dtbo_offset % page, 0)
        self.assertEqual(img.dtbo_offset, end + page)
        with tempfile.TemporaryDirectory() as tmp:
            grown = Path(tmp) / "grown.img"
            grown.write_bytes(body)
            moved = samsung_bootimg.Image.read(grown)
        self.assertEqual(moved.dtbo_offset, img.dtbo_offset)
        self.assertEqual(moved.dtbo, dtbo)
        self.assertEqual(moved.dtb, dtb)


class Cpio(unittest.TestCase):
    def test_parse_then_write_is_byte_identical(self):
        raw = BASE_CPIO.read_bytes()
        entries = ramdisk.parse(raw)
        self.assertEqual(len(entries), 4000)
        self.assertEqual(ramdisk.write(entries), raw)


class Theme(unittest.TestCase):
    def test_gate_passes_on_the_shipped_theme(self):
        with redirect_stdout(io.StringIO()):
            problems = aether_theme.check(THEME, BASE_THEME)
        self.assertEqual(problems, [])

    def test_gate_reports_a_colour_it_replaced(self):
        with tempfile.TemporaryDirectory() as tmp:
            theme = Path(tmp) / "twres"
            shutil.copytree(THEME, theme)
            style = theme / "themes" / "style.xml"
            style.write_bytes(style.read_bytes().replace(
                b"</variables>",
                b'<variable name="probe_old_accent" value="#ed6f02"/></variables>'))
            with redirect_stdout(io.StringIO()):
                problems = aether_theme.check(theme, BASE_THEME)
        self.assertTrue(any("#ed6f02" in p for p in problems), problems)

    def test_gate_reports_a_filename_in_neither_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            theme = Path(tmp) / "twres"
            shutil.copytree(THEME, theme)
            style = theme / "themes" / "style.xml"
            style.write_bytes(style.read_bytes().replace(
                b"</resources>",
                b'<image name="probe_missing" filename="probe_missing_asset"/></resources>'))
            with redirect_stdout(io.StringIO()):
                problems = aether_theme.check(theme, BASE_THEME)
        self.assertTrue(any("probe_missing_asset" in p for p in problems), problems)

    def test_warning_tints_are_danger_red(self):
        for path in sorted(THEME.rglob("*.xml")):
            with self.subTest(name=path.relative_to(THEME).as_posix()):
                self.assertNotIn(b"#ffa244", path.read_bytes().lower())
        style = (THEME / "themes" / "style.xml").read_text()
        self.assertIn('name="battery_android_alert"', style)
        self.assertIn('tint="#FF5D6C"', style)
        status = (THEME / "resources" / "styles.xml").read_text()
        self.assertIn('colorLow="#FF5D6C"', status)
        self.assertNotIn('colorLow="#FBBF24"', status)


class Raster(unittest.TestCase):
    """The colour work on the bitmaps, where a wrong rule is invisible in XML."""

    def test_artwork_is_copied_untouched(self):
        for path in sorted((BASE_THEME / ARTWORK).iterdir()):
            with self.subTest(name=path.name):
                self.assertEqual((THEME / ARTWORK / path.name).read_bytes(), path.read_bytes(),
                                 f"{ARTWORK}{path.name} was rewritten")

    def test_no_orange_survives_outside_artwork(self):
        offenders = {}
        for path in sorted((THEME / "images").rglob("*.png")):
            rel = path.relative_to(THEME).as_posix()
            if rel.startswith(ARTWORK):
                continue
            count = orange_pixels(path)
            if count:
                offenders[rel] = count
        self.assertEqual(offenders, {}, "opaque pixels left in the brand orange band")

    def test_the_low_battery_icons_stay_a_warning(self):
        for rel in BATTERY:
            with self.subTest(name=rel):
                hue, pixels = dominant_hue(THEME / rel)
                self.assertGreater(pixels, 0, f"{rel} has no coloured pixels")
                self.assertTrue(hue > 340 or hue < 15,
                                f"{rel}: dominant hue {hue:.1f} is not a warning")
                self.assertGreater(abs(hue - 258), 10,
                                   f"{rel}: dominant hue {hue:.1f} is the accent")

    def test_the_splash_is_one_colour(self):
        found = hues(THEME / "images" / "Splash" / "original.png")
        self.assertTrue(found)
        self.assertEqual(len(found), 1, f"splash holds {sorted(found)}")

    def test_the_rules_can_fail(self):
        swatches = {"orange": 0xD85038, "accent": 0x7C5CFF, "danger": 0xFB243A, "warning": 0xFFA244}
        with tempfile.TemporaryDirectory() as tmp:
            paths = {}
            for name, rgb in swatches.items():
                paths[name] = Path(tmp) / f"{name}.png"
                Image.new("RGBA", (4, 4), (rgb >> 16, rgb >> 8 & 0xFF, rgb & 0xFF, 255)).save(paths[name])
            self.assertEqual(orange_pixels(paths["orange"]), 16)
            self.assertEqual(orange_pixels(paths["accent"]), 0)
            danger, _ = dominant_hue(paths["danger"])
            warning, _ = dominant_hue(paths["warning"])
        self.assertTrue(danger > 340 or danger < 15)
        self.assertFalse(warning > 340 or warning < 15)


class Skin(unittest.TestCase):
    def test_two_runs_over_the_base_agree_and_a_third_changes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            aether_skin.skin(BASE_THEME, tmp / "a")
            aether_skin.skin(BASE_THEME, tmp / "b")
            once = digests(tmp / "a")
            self.assertEqual(once, digests(tmp / "b"))
            aether_skin.skin(tmp / "a", tmp / "c")
            self.assertEqual(once, digests(tmp / "c"))

    def test_the_shipped_theme_is_what_the_skin_produces(self):
        with tempfile.TemporaryDirectory() as tmp:
            aether_skin.skin(BASE_THEME, Path(tmp) / "fresh")
            fresh = digests(Path(tmp) / "fresh")
        shipped = digests(THEME)
        self.assertEqual(sorted(shipped), sorted(fresh))
        stale = sorted(k for k in fresh if fresh[k] != shipped[k])
        self.assertEqual(stale, [], f"{len(stale)} files in {THEME} predate the tool")


class Build(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        out = Path(cls.tmp.name) / "aether-r8q"
        result = subprocess.run(
            [sys.executable, "tools/aether_build.py", "--base", str(BASE_TAR),
             "--theme", str(THEME), "--out", str(out), "--work", str(Path(cls.tmp.name) / "work")],
            cwd=ROOT, capture_output=True, text=True)
        if result.returncode != 0:
            raise RuntimeError(result.stdout + result.stderr)
        cls.image = out.with_suffix(".img")
        cls.built = samsung_bootimg.Image.read(cls.image)
        cls.base = samsung_bootimg.Image.read(BASE_IMG)
        cls.entries = {e.name: e for e in ramdisk.parse(gzip.decompress(cls.built.ramdisk))}
        cls.base_entries = {e.name: e for e in ramdisk.parse(gzip.decompress(cls.base.ramdisk))}

    def test_image_fills_the_recovery_partition_exactly(self):
        self.assertEqual(self.image.stat().st_size, PARTITION)

    def test_the_built_image_has_a_verifying_avb_footer(self):
        self.assertEqual(aether_build.footer_fields(self.built.raw),
                         (59265040, 59269120, 2112))
        with tempfile.TemporaryDirectory() as tmp:
            # avbtool resolves the hash descriptor's partition name against
            # <name>.bin, so the copy has to carry that name.
            named = Path(tmp) / "recovery.bin"
            named.write_bytes(self.image.read_bytes())
            checked = subprocess.run(
                [sys.executable, str(aether_build.AVBTOOL), "verify_image",
                 "--image", named.name], cwd=tmp, capture_output=True, text=True)
        self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)
        self.assertIn("Successfully verified", checked.stdout)

    def test_the_signature_matches_the_keys_the_base_and_trees_use(self):
        info = subprocess.run(
            [sys.executable, str(aether_build.AVBTOOL), "info_image",
             "--image", str(self.image)], capture_output=True, text=True)
        self.assertEqual(info.returncode, 0, info.stdout + info.stderr)
        for line in ("Public key (sha1):        2597c218aae470a130f61162feaae70afd97f011",
                     "Algorithm:                SHA256_RSA4096",
                     "Partition Name:        recovery",
                     f"Salt:                  {aether_build.AVB_SALT}"):
            with self.subTest(line=line):
                self.assertIn(line, info.stdout)

    def test_kernel_dtbo_and_dtb_are_the_base_images(self):
        self.assertEqual(self.built.kernel, self.base.kernel)
        self.assertEqual(self.built.dtbo, self.base.dtbo)
        self.assertEqual(self.built.dtb, self.base.dtb)

    def test_header_fields_are_the_base_images(self):
        for name in ("page_size", "header_version", "os_version", "kernel_addr",
                     "ramdisk_addr", "tags_addr", "dtb_addr", "dtbo_offset",
                     "name", "cmdline", "extra_cmdline", "id"):
            self.assertEqual(getattr(self.built, name), getattr(self.base, name), name)

    def test_the_theme_in_the_ramdisk_is_the_one_in_the_tree(self):
        name = "twres/themes/style.xml"
        self.assertIn(name, self.entries)
        self.assertNotEqual(self.entries[name].data, self.base_entries[name].data)
        for path in THEME.rglob("*"):
            if path.is_file():
                name = "twres/" + path.relative_to(THEME).as_posix()
                self.assertEqual(self.entries[name].data, path.read_bytes(), name)

    def test_the_overlay_enables_boot_and_recovery_image_flashing(self):
        name = "system/etc/twrp.flags"
        self.assertEqual(self.entries[name].data, (OVERLAY / name).read_bytes())
        flags = self.entries[name].data.decode()
        for partition in ("/boot", "/dtbo", "/recovery"):
            with self.subTest(partition=partition):
                line = next(line for line in flags.splitlines() if line.startswith(partition))
                self.assertIn("flashimg=1", line)


class Config(unittest.TestCase):
    DEVICE = '[device]\ncodename = "r8q"\n'

    def test_device_file_passes(self):
        cfg = tomllib.loads((ROOT / "devices" / "r8q.toml").read_text(encoding="utf-8"))
        self.assertEqual(verify_config.check(cfg), [])

    def test_broken_files_are_rejected(self):
        cases = [
            ("log", '[wipe]\nlogs = ["/sdcard/log"]\n', "wipe.logs[0]"),
            ("partition", '[firmware]\npartition = "apnhlos/foo"\n', "firmware.partition"),
            ("oneshot", '[[service]]\npath = "/system/bin/probe"\noneshot = true\n'
                        'ready_property = "vendor.probe.ready"\n', "ready when it ends"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            for name, extra, expected in cases:
                with self.subTest(name):
                    path = Path(tmp) / f"{name}.toml"
                    path.write_text(self.DEVICE + extra, encoding="utf-8")
                    out = io.StringIO()
                    with redirect_stdout(out):
                        code = verify_config.main(["verify_config.py", str(path)])
                    self.assertEqual(code, 1)
                    self.assertIn(expected, out.getvalue())


class BaseClaims(unittest.TestCase):
    """The two device gaps the task board lists, as the base already carries them.

    These read files, so they prove the OrangeFox base ships the flags, the
    button and the string. They do not prove either feature works on a phone:
    `tw_download_mode` is a variable the bootloader sets at runtime, and a
    `wipeingui` flag only decides what the wipe list shows. Presence here is the
    half of the claim that a file can settle.
    """

    RD = BASE_THEME.parent

    def test_keydata_and_keyrefuge_are_flagged_wipeable_in_the_base(self):
        lines = [line for line in (self.RD / "system/etc/twrp.flags").read_text().splitlines()
                 if line.startswith(("/keydata", "/keyrefuge"))]
        self.assertEqual(len(lines), 2, "the base names both partitions, once each")
        for line in lines:
            self.assertIn("flags=", line)
            self.assertIn("wipeingui", line)

    def test_the_wipe_page_draws_the_list_the_flags_build(self):
        for tree in (BASE_THEME, THEME):
            with self.subTest(tree=tree.name, parent=tree.parent.name):
                page = (tree / "pages/wipe.xml").read_text()
                self.assertIn("tw_wipe_list", page)
                self.assertIn('<listtype name="wipe"/>', page)

    def test_the_reboot_page_offers_download_mode(self):
        for tree in (BASE_THEME, THEME):
            with self.subTest(tree=tree.name, parent=tree.parent.name):
                page = (tree / "pages/reboot.xml").read_text()
                self.assertIn('var1="tw_download_mode" var2="1"', page)
                self.assertIn("tw_action_param=download", page)

    def test_the_recovery_binary_carries_the_download_flag(self):
        self.assertIn(b"tw_download_mode", (self.RD / "system/bin/recovery").read_bytes())

    def test_the_base_names_the_vibrator_nodes(self):
        rc = (self.RD / "vendor/ueventd.rc").read_text()
        nodes = {tuple(parts[:2]) for parts in
                 (line.split() for line in rc.splitlines() if line.startswith("/sys/class/"))}
        for class_path, node in (("/sys/class/timed_output/vibrator", "enable"),
                                 ("/sys/class/sec_vib_inputff/control", "f0_stored")):
            with self.subTest(class_path=class_path, node=node):
                self.assertIn((class_path, node), nodes)
