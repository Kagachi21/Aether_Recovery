"""Check a device file against what skyward-config accepts.

The Rust side refuses a file it cannot deserialize, and then refuses some of
what it can: a log folder outside /data, a partition name with a slash in it, a
oneshot program that waits for something. This is the same set of rules, so a
file can be checked without a Rust build.

    python tools/verify_config.py devices/r8q.toml
"""

import re
import sys
import tomllib
from pathlib import Path

# name: (required, type) for every field skyward-config deserializes.
SCHEMA = {
    "device": {"codename": (True, str), "brand": (False, str), "model": (False, str),
               "ab": (False, bool), "soc": (False, dict), "os_version_prop": (False, str)},
    "display": {"width": (False, int), "height": (False, int), "density": (False, int),
                "diagonal": (False, float), "corner_radius": (False, int)},
    "modules": {"sources": (False, list), "load": (False, list)},
    "touch": {"writes": (False, list)},
    "partitions": {"mounted": (False, list)},
    "firmware": {"partition": (True, str)},
    "wipe": {"logs": (False, list)},
    "backup": {"efs": (False, list), "data_skipped": (False, list)},
    "wlan": {"modules": (True, list), "writes": (False, list), "firmware": (False, list),
             "interface": (True, str), "supplicant": (True, str),
             "libraries": (False, list), "service": (True, str), "probe": (True, str)},
    "update": {"server": (True, str)},
    "stock": {"version": (True, str), "package": (True, str), "recovery": (True, str)},
    "haptics": {"click": (False, int), "resonance": (True, str),
                "strength": (True, dict), "scale_samples": (False, bool)},
    "logd": {"libraries": (True, list)},
}

SERVICE = {"path": (True, str), "args": (False, list), "libraries": (False, list),
           "oneshot": (False, bool), "ready_property": (False, str),
           "ready_service": (False, str), "registers": (False, list),
           "ready_hardware_service": (False, str), "when": (False, dict),
           "user": (False, str), "groups": (False, list), "capabilities": (False, list)}

# The kernel's capabilities, in the order init numbers them.
CAPABILITIES = ("CHOWN AUDIT_WRITE DAC_OVERRIDE DAC_READ_SEARCH FOWNER FSETID KILL "
                "SETGID SETUID SETPCAP LINUX_IMMUTABLE NET_BIND_SERVICE NET_BROADCAST "
                "NET_ADMIN NET_RAW IPC_LOCK IPC_OWNER SYS_MODULE SYS_RAWIO SYS_CHROOT "
                "SYS_PTRACE SYS_PACCT SYS_ADMIN SYS_BOOT SYS_NICE SYS_RESOURCE SYS_TIME "
                "SYS_TTY_CONFIG MKNOD LEASE AUDIT_CONTROL SETFCAP MAC_OVERRIDE MAC_ADMIN "
                "SYSLOG WAKE_ALARM BLOCK_SUSPEND AUDIT_READ PERFMON BPF "
                "CHECKPOINT_RESTORE").split()

# The names the Rust struct is given in the file, where they differ.
RENAMED = {"service": "services"}


def fields(where: str, table: dict, schema: dict, errors: list[str]) -> None:
    for name, (required, kind) in schema.items():
        if name not in table:
            if required:
                errors.append(f"{where}: {name} is required")
            continue
        value = table[name]
        # TOML has one number type; the Rust side takes an f32 where asked.
        ok = isinstance(value, kind) or (kind is float and isinstance(value, int) and not isinstance(value, bool))
        if not ok:
            errors.append(f"{where}.{name}: {type(value).__name__}, not {kind.__name__}")
        elif kind is list and not all(isinstance(item, str) for item in value):
            errors.append(f"{where}.{name}: holds something that is not a string")
    known = set(schema) | {"service", "services"}
    for name in table:
        if name not in known:
            errors.append(f"{where}.{name}: not a field skyward-config reads")


def check(cfg: dict) -> list[str]:
    errors: list[str] = []
    if "device" not in cfg:
        return ["root: [device] is required"]
    for name in cfg:
        if name not in SCHEMA and name not in RENAMED:
            errors.append(f"root.{name}: not a section skyward-config reads")
    fields("device", cfg["device"], SCHEMA["device"], errors)

    for section in ("display", "modules", "touch", "partitions", "wipe", "backup",
                    "wlan", "update", "stock", "haptics", "logd", "firmware"):
        if section in cfg:
            fields(section, cfg[section], SCHEMA[section], errors)

    for n, log in enumerate(cfg.get("wipe", {}).get("logs", [])):
        if not isinstance(log, str):
            continue
        # Paths in the file are the phone's, so they are read as posix ones.
        parts = [p for p in log.split("/") if p]
        if not log.startswith("/data/") or ".." in parts or len(parts) < 2:
            errors.append(f"wipe.logs[{n}]: {log} is not a folder inside /data")

    for n, name in enumerate(cfg.get("backup", {}).get("efs", [])):
        if not isinstance(name, str):
            continue
        if not name or "/" in name:
            errors.append(f"backup.efs[{n}]: {name!r} is not a partition's name")

    for n, name in enumerate(cfg.get("partitions", {}).get("mounted", [])):
        if not isinstance(name, str):
            continue
        if not name or "/" in name:
            errors.append(f"partitions.mounted[{n}]: {name!r} is not a partition's name")

    for n, folder in enumerate(cfg.get("backup", {}).get("data_skipped", [])):
        if not isinstance(folder, str):
            continue
        if not folder or folder.startswith("/") or ".." in Path(folder).parts:
            errors.append(f"backup.data_skipped[{n}]: {folder!r} is not a path from /data")

    if "firmware" in cfg:
        name = cfg["firmware"].get("partition", "")
        if not name or "/" in name:
            errors.append(f"firmware.partition: {name!r} is not a partition's name")

    if "haptics" in cfg:
        haptics = cfg["haptics"]
        if not str(haptics.get("resonance", "")).startswith("/"):
            errors.append("haptics.resonance: not an absolute path")
        strength = haptics.get("strength", {})
        lightest, strongest = strength.get("lightest"), strength.get("strongest")
        if not (isinstance(lightest, (int, float)) and isinstance(strongest, (int, float))):
            errors.append("haptics.strength: lightest and strongest are both needed")
        elif not 0.0 < lightest < strongest <= 1.0:
            errors.append("haptics.strength: needs 0 < lightest < strongest <= 1")

    for n, svc in enumerate(cfg.get("service", []) + cfg.get("services", [])):
        where = f"service[{n}]"
        fields(where, svc, SERVICE, errors)
        oneshot = svc.get("oneshot", False)
        waits = any(k in svc for k in ("ready_property", "ready_service", "ready_hardware_service"))
        if oneshot and (waits or svc.get("registers")):
            errors.append(f"{where}: a program run once is ready when it ends, and registers nothing")
        if "user" in svc and not svc.get("groups"):
            errors.append(f"{where}: a program given a user is given its group too")
        for name in [svc.get("user", "")] + svc.get("groups", []):
            if name and re.search(r"\s", name):
                errors.append(f"{where}: {name!r} is not an account's name")
        for name in svc.get("capabilities", []):
            if name not in CAPABILITIES:
                errors.append(f"{where}: {name} is not a capability init knows")
    return errors


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    failed = False
    for name in argv[1:]:
        path = Path(name)
        try:
            cfg = tomllib.loads(path.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as e:
            print(f"{path}: {e}")
            failed = True
            continue
        errors = check(cfg)
        if errors:
            failed = True
            print(f"{path}: {len(errors)} problem(s)")
            for e in errors:
                print(f"  {e}")
        else:
            print(f"{path}: ok — {cfg.get('device', {}).get('codename', '?')}, "
                  f"{len(cfg.get('service', []))} service(s)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
