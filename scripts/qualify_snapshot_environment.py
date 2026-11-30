"""Qualify the bound snapshot API on one disposable native Linux Docker volume.

Run via the reviewed owner procedure. Stdin is a JSON object containing 'docker'
(selected pre-start inspect fields) and 'prior' (ordered earlier stdout reports).
No path arguments. Reports and the trusted reference identities live with the
operator, outside the volume. Each phase runs once in a new isolated container.
"""

import argparse
import csv
import ctypes
import errno
import hashlib
import io
import json
import os
import platform
import re
import stat
import sys
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from uuid import UUID
from zipfile import ZIP_STORED, ZipFile, ZipInfo

BASE = Path("/qualification")
CHECKOUT = Path("/checkout")
PARENT = BASE / "protected"
STORE = PARENT / "store"
LAB = BASE / "substitution"
GOOD = LAB / "real" / "store"
TRAP = LAB / "objects"
SCRATCH = BASE / "parser"
INPUT = BASE / "publisher"
MARK = BASE / "run-id"
PUB, READER, GROUP = 10001, 10002, 10003
PHASES = ("provision", "inventory", "publish", "parse-rw", "parse-ro", "verify")
RO_PHASES = {"parse-ro", "verify"}
HEADER = (
    "Invoice",
    "StockCode",
    "Description",
    "Quantity",
    "InvoiceDate",
    "Price",
    "Customer ID",
    "Country",
)
ROWS = (
    ("I01", "S1", "Mug", 2, "2026-01-02", 1.25, 41, "PK"),
    ("C02", "S2", "Dish, blue", -1, "2026-01-03", 2.5, 42, "PK"),
    ("I03", "S3", "Lamp", 3, "2026-01-04", 4.75, 43, "PK"),
)
DENIALS = (
    "write-open",
    "append",
    "truncate",
    "create",
    "unlink",
    "rename",
    "replace",
    "chmod",
    "chown",
    "insert-link",
    "rename-root",
    "exchange-root",
    "rename-ancestor",
    "exchange-ancestor",
)
CASES = {
    "provision": ("environment", "layout"),
    "inventory": ("environment", "layout-and-empty-store"),
    "publish": (
        "environment",
        "csv-publication",
        "xlsx-publication",
        "substitution-control",
        "preservation",
    ),
    "parse-rw": (
        "environment",
        "preservation-before",
        "read-before",
        "interrupt-csv",
        "interrupt-xlsx",
        "reopen",
        "canary-write",
        "exchange-control",
        *DENIALS,
        "symlink-control",
        "symlink-root",
        "symlink-ancestor",
        "symlink-object",
        "read-after",
        "preservation",
    ),
    "parse-ro": (
        "environment",
        "preservation-before",
        "read-before",
        "canary-readonly",
        "read-after",
        "preservation",
    ),
    "verify": ("environment", "preservation-before", "final-read", "preservation"),
}


class Blocked(Exception):
    pass


def need(condition, message):
    if not condition:
        raise Blocked(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def file_id(path):
    s = path.lstat()
    return dict(
        dev=s.st_dev,
        ino=s.st_ino,
        uid=s.st_uid,
        gid=s.st_gid,
        mode=stat.S_IMODE(s.st_mode),
        size=s.st_size,
    )


def node(path, kind, uid, gid, mode):
    s = path.lstat()
    need(
        stat.S_IFMT(s.st_mode) == kind
        and (s.st_uid, s.st_gid, stat.S_IMODE(s.st_mode)) == (uid, gid, mode),
        "Unexpected type, owner or mode: " + path.name,
    )
    need(s.st_dev == BASE.stat().st_dev and s.st_ino != 0, "Unexpected filesystem identity")
    return file_id(path)


def csv_bytes():
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerows([HEADER, *ROWS])
    return buf.getvalue().encode("utf-8")


def workbook_bytes():
    import openpyxl

    book = openpyxl.Workbook()
    book.remove(book.active)
    for name, rows in (("Later", ROWS[2:]), ("Excluded", ROWS[:1]), ("First", ROWS[:2])):
        sheet = book.create_sheet(name)
        for row in (HEADER, *rows):
            sheet.append(row)
    book.properties.created = datetime(2000, 1, 1)
    raw = io.BytesIO()
    book.save(raw)
    book.close()
    # openpyxl sets modified at save time; fix this and ZIP member timestamps.
    result = io.BytesIO()
    with ZipFile(raw) as src, ZipFile(result, "w", ZIP_STORED) as dst:
        for key in sorted(src.namelist()):
            data = src.read(key)
            if key == "docProps/core.xml":
                data, count = re.subn(
                    rb"(<dcterms:modified\b[^>]*>)[^<]+", rb"\g<1>2000-01-01T00:00:00Z", data
                )
                need(count == 1, "Unexpected workbook property representation")
            dst.writestr(ZipInfo(key), data)
    return result.getvalue()


def layout():
    return {
        BASE: (0, 0, 0o755),
        PARENT: (0, 0, 0o755),
        STORE: (PUB, GROUP, 0o2750),
        LAB: (0, 0, 0o755),
        LAB / "real": (0, 0, 0o755),
        GOOD: (PUB, GROUP, 0o2750),
        TRAP: (PUB, GROUP, 0o2750),
        SCRATCH: (READER, READER, 0o700),
        INPUT: (PUB, GROUP, 0o750),
    }


def check_layout(run):
    entries = {}
    for path, owner in layout().items():
        info = node(path, stat.S_IFDIR, *owner)
        entries[str(path)] = {k: v for k, v in info.items() if k != "size"}
    node(MARK, stat.S_IFREG, 0, 0, 0o444)
    need(
        MARK.stat().st_nlink == 1 and MARK.read_bytes() == run.encode(),
        "Disposable marker mismatch",
    )
    need(set(BASE.iterdir()) == {PARENT, LAB, SCRATCH, INPUT, MARK}, "Unexpected volume layout")
    need(set(PARENT.iterdir()) == {STORE}, "Unexpected protected entry")
    return entries


def provision(run):
    node(BASE, stat.S_IFDIR, 0, 0, 0o755)
    need(not list(BASE.iterdir()), "Provisioning requires an empty new volume")
    for path, (uid, gid, mode) in layout().items():
        if path != BASE:
            path.mkdir()
            if path == TRAP:
                name = digest(csv_bytes())
                (TRAP / name).symlink_to(GOOD / name)
            os.chown(path, uid, gid)
            os.chmod(path, mode)
    (LAB / "root-link").symlink_to(GOOD, target_is_directory=True)
    (LAB / "ancestor-link").symlink_to(LAB / "real", target_is_directory=True)
    with MARK.open("xb") as marker:
        marker.write(run.encode())
    MARK.chmod(0o444)
    return check_layout(run)


def mounts():
    found = {}
    for line in Path("/proc/self/mountinfo").read_text().splitlines():
        left, right = line.split(" - ")
        dev, root, dest, flags = left.split()[2:6]
        if dest in ("/", str(BASE), str(CHECKOUT)) or dest.startswith(
            (str(BASE) + "/", str(CHECKOUT) + "/")
        ):
            need(dest not in found, "Stacked mount")
            found[dest] = dict(device=dev, root=root, flags=flags.split(","), fs=right.split()[0])
    need(set(found) == {"/", str(BASE), str(CHECKOUT)}, "Missing or nested qualification mount")
    return found


def runtime():
    from django.conf import settings

    need(
        not settings.configured and "DJANGO_SETTINGS_MODULE" not in os.environ,
        "Expected isolated settings",
    )
    settings.configure(
        BASE_DIR=CHECKOUT,
        STATIC_ROOT=CHECKOUT / "staticfiles",
        MEDIA_ROOT=CHECKOUT / "media",
        STATICFILES_DIRS=[],
        ETL_SNAPSHOT_ROOT=STORE,
        INSTALLED_APPS=[],
    )
    sys.path.insert(0, str(CHECKOUT / "apps"))
    import django
    import numpy
    import openpyxl
    import pandas
    import rest_framework
    import sqlalchemy

    from etl import source_snapshots

    need(
        Path(source_snapshots.__file__).resolve() == CHECKOUT / "apps/etl/source_snapshots.py",
        "Wrong service import",
    )
    packages = dict(
        django=django.get_version(),
        pandas=pandas.__version__,
        numpy=numpy.__version__,
        openpyxl=openpyxl.__version__,
        sqlalchemy=sqlalchemy.__version__,
        djangorestframework=rest_framework.VERSION,
    )

    for key, low, high in (
        ("django", "5.2", "5.3"),
        ("pandas", "2.2", "3"),
        ("openpyxl", "3.1", "4"),
        ("sqlalchemy", "2", "3"),
        ("djangorestframework", "3.15", "3.16"),
    ):
        release = packages[key].split(".")
        need(
            all(part.isdecimal() for part in release)
            and tuple(map(int, low.split(".")))
            <= tuple(map(int, release))
            < tuple(map(int, high.split("."))),
            "Expected a supported stable release of " + key,
        )
    return source_snapshots, packages


def environment(args, host, phase):
    need(
        sys.platform == "linux"
        and sys.version_info[:2] == (3, 12)
        and platform.machine() == "x86_64",
        "Expected Linux amd64 Python 3.12",
    )
    need(
        Path(__file__).resolve() == CHECKOUT / "scripts/qualify_snapshot_environment.py",
        "Wrong checkout",
    )
    need(host["script_sha256"] == digest(Path(__file__).read_bytes()), "Harness hash mismatch")
    need(
        re.fullmatch(r"sha256:[0-9a-f]{64}", host["image_id"])
        and host["volume"] == "dataxai-48-" + args.run_id
        and host["driver"] == "local"
        and host["volume_label"] == args.run_id,
        "Invalid Docker inspection",
    )
    need(host["candidate"] == args.candidate and host["phase"] == phase, "Host inspection mismatch")
    container = host["container"]
    need(
        re.fullmatch(r"[0-9a-f]{64}", container["id"])
        and container["network"] == "none"
        and container["pid_mode"] in ("", "private")
        and container["privileged"] is False
        and container["root_readonly"] is True
        and container["cpu_nanos"] == 1_000_000_000
        and container["memory_bytes"] == 1_073_741_824
        and container["ports"] == 0
        and container["mount_policy_checked"] is True,
        "Unsafe Docker inspection",
    )
    need(
        isinstance(host["image_digests"], list)
        and all(
            isinstance(d, str) and re.fullmatch(r"[^\s@]+@sha256:[0-9a-f]{64}", d)
            for d in host["image_digests"]
        ),
        "Invalid image registry digest",
    )
    m = mounts()
    volume = m[str(BASE)]
    need(
        "ro" in m[str(CHECKOUT)]["flags"] and "ro" in m["/"]["flags"],
        "Writable checkout or container filesystem",
    )
    mode = "ro" if phase in RO_PHASES else "rw"
    need(
        mode in volume["flags"]
        and host["volume_rw"] is (mode == "rw")
        and bool(os.statvfs(BASE).f_flag & os.ST_RDONLY) == (mode == "ro"),
        "Mount mode mismatch",
    )
    need(
        volume["fs"] in {"ext4", "xfs", "btrfs"}
        and volume["root"].endswith("/volumes/" + host["volume"] + "/_data"),
        "Cannot attest native Docker local-volume backing path",
    )
    root = Path("/").stat()
    need(
        root.st_uid == root.st_gid == 0 and not root.st_mode & 0o022 and os.access("/", os.X_OK),
        "Unsafe container root",
    )
    status = dict(line.split(":", 1) for line in Path("/proc/self/status").read_text().splitlines())
    proc = {
        k: status[k].strip()
        for k in (
            "Uid",
            "Gid",
            "Groups",
            "CapEff",
            "CapPrm",
            "CapInh",
            "CapAmb",
            "CapBnd",
            "NoNewPrivs",
        )
    }
    uid = 0 if phase == "provision" else READER if phase.startswith("parse-") else PUB
    need(
        set(map(int, proc["Uid"].split())) == set(map(int, proc["Gid"].split())) == {uid}
        and os.geteuid() == os.getegid() == uid,
        "Unexpected role credentials",
    )
    need(os.access(BASE, os.X_OK), "Volume mountpoint cannot be traversed")
    groups = set(os.getgroups())
    need(GROUP in groups and groups <= {uid, GROUP}, "Unexpected supplementary groups")
    caps = 0x19 if phase == "provision" else 0  # CHOWN, FOWNER, FSETID for bounded initialization
    need(
        all(int(proc[k], 16) == caps for k in ("CapPrm", "CapEff", "CapBnd"))
        and all(int(proc[k], 16) == 0 for k in ("CapAmb", "CapInh"))
        and proc["NoNewPrivs"] == "1",
        "Unexpected process privileges",
    )
    need(
        set(os.listdir("/sys/class/net")) == {"lo"} and not Path("/var/run/docker.sock").exists(),
        "Unexpected network or Docker access",
    )
    return dict(
        process=proc,
        mounts=m,
        os=platform.freedesktop_os_release()["PRETTY_NAME"],
        kernel=platform.release(),
        architecture=platform.machine(),
        python=platform.python_version(),
    )


def identities(fixtures):
    result = {}
    for kind, data in fixtures.items():
        key = digest(data)
        path = STORE / key
        info = node(path, stat.S_IFREG, PUB, GROUP, 0o440)
        need(
            info["size"] == len(data) and path.read_bytes() == data,
            "Original snapshot bytes changed",
        )
        result[kind] = dict(sha256=key, **info)
    need(
        {p.name for p in STORE.iterdir()} == {v["sha256"] for v in result.values()},
        "Unexpected snapshot or capture temporary",
    )
    return result


@contextmanager
def observe_calls(callback):
    need(sys.getprofile() is None, "Profiler already installed")
    sys.setprofile(callback)
    try:
        yield
    finally:
        sys.setprofile(None)


def publish(api, kind, data):
    path = INPUT / ("orders." + kind)
    with path.open("xb") as target:
        target.write(data)
    expected = api.SourceSnapshot(digest(data), len(data))
    events = []
    synced_files = []
    verified_reuse = []

    def observe(frame, event, fn):
        if event == "return" and frame.f_code is api._check_identity.__code__:
            stream = frame.f_locals["stream"]
            raw = frame.f_locals["raw"]
            need(
                frame.f_locals["snapshot"] == expected
                and raw.length == len(data)
                and raw.digest.hexdigest() == expected.sha256
                and os.path.samestat(os.fstat(stream.fileno()), obj.stat()),
                "Reuse did not verify existing object bytes",
            )
            verified_reuse.append(expected.sha256)
        if event not in ("c_return", "c_exception"):
            return
        if fn is os.fsync:
            fd = frame.f_locals["fd"]
            info = os.fstat(fd)
            tag = "directory" if stat.S_ISDIR(info.st_mode) else "file"
            if tag == "directory":
                need(os.path.samestat(info, STORE.stat()), "Wrong directory synchronized")
            else:
                need(
                    stat.S_ISREG(info.st_mode) and info.st_size == len(data),
                    "Wrong file synchronized",
                )
                synced_files.append((info.st_dev, info.st_ino))
            events.append((tag, event))
        elif fn is os.link:
            events.append(("link", event))

    states = []
    obj = STORE / expected.sha256
    need(not os.path.lexists(obj), "Expected a fresh digest name")
    for _ in range(2):
        with observe_calls(observe):
            actual = api.capture_snapshot(path)
        need(actual == expected, "Published identity differs from input")
        need(len(verified_reuse) == len(states), "Missing or unexpected existing-object check")
        states.append(node(obj, stat.S_IFREG, PUB, GROUP, 0o440))
        need(
            obj.read_bytes() == data and not list(STORE.glob(".capture-*")),
            "Publication bytes or cleanup",
        )
    need(states[0] == states[1], "Reuse replaced object")
    need(
        synced_files[0] == (states[0]["dev"], states[0]["ino"]),
        "Published an unsynchronized object",
    )
    need(
        events
        == [
            ("file", "c_return"),
            ("link", "c_return"),
            ("directory", "c_return"),
            ("file", "c_return"),
            ("link", "c_exception"),
            ("directory", "c_return"),
        ],
        "Unexpected native publication sequence",
    )
    return dict(
        sha256=expected.sha256,
        object=states[0],
        native_calls=events,
        reused_digest=verified_reuse[0],
    )


@contextmanager
def use_store(path):
    from django.conf import settings

    previous = settings.ETL_SNAPSHOT_ROOT
    try:
        settings.ETL_SNAPSHOT_ROOT = path
        yield
    finally:
        settings.ETL_SNAPSHOT_ROOT = previous


def control_store(api, data):
    with use_store(GOOD):
        identity = api.capture_snapshot(INPUT / "orders.csv")
    need(identity == api.SourceSnapshot(digest(data), len(data)), "Bad control identity")
    obj = GOOD / identity.sha256
    node(obj, stat.S_IFREG, PUB, GROUP, 0o440)
    need(obj.read_bytes() == data, "Bad control bytes")
    return dict(sha256=identity.sha256)


def open_batches(api, kind, data):
    snapshot = api.SourceSnapshot(digest(data), len(data))
    if kind == "csv":
        return api.open_snapshot_csv(snapshot, filename="orders.csv", batch_size=1)
    return api.open_snapshot_excel(
        snapshot, filename="orders.xlsx", sheet_names=("First", "Later"), batch_size=1
    )


def target_fds(path):
    target = path.stat()
    matches = []
    for fd in Path("/proc/self/fd").iterdir():
        try:
            info = fd.stat()
        except FileNotFoundError:  # directory enumeration descriptor has already closed
            continue
        if os.path.samestat(info, target):
            matches.append(fd.name)
    return matches


def read_fixture(api, kind, data, interrupted=False, store=STORE):
    path = store / digest(data)
    need(not target_fds(path), "Prior target descriptor still open")
    batches = []
    with open_batches(api, kind, data) as traversal:
        for batch in traversal:
            i = len(batches)
            source = (
                "csv:orders.csv"
                if kind == "csv"
                else "xlsx:orders.xlsx:" + ("First" if i < 2 else "Later")
            )
            need(
                i < len(ROWS)
                and type(batch.batch_number) is int
                and batch.batch_number == i
                and batch.source_name == source,
                "Batch identity",
            )
            need(
                tuple(batch.data.columns) == HEADER
                and list(batch.data.itertuples(index=False, name=None)) == [ROWS[i]]
                and batch.data.index.tolist() == [i if kind == "csv" else 0],
                "Batch content or position",
            )
            need(
                isinstance(batch.extracted_at, datetime)
                and batch.extracted_at.utcoffset() == timedelta(0),
                "Missing UTC extraction provenance",
            )
            batches.append(source)
            if i == 0:
                need(target_fds(path), "Parser never held fixture descriptor")
            if interrupted:
                break
        need(not traversal.verified_exhausted, "Premature traversal attestation")
    need(
        traversal.verified_exhausted is (not interrupted)
        and len(batches) == (1 if interrupted else 3),
        "Unexpected traversal completion",
    )
    need(not target_fds(path), "Retained snapshot descriptor")
    if not interrupted:
        sheets = ("First", "Later") if kind == "xlsx" else ()
        counts = ((2, 2), (1, 1)) if kind == "xlsx" else ()
        need(
            traversal.selected_sheets
            == traversal.entered_sheets
            == traversal.completed_sheets
            == sheets
            and traversal.sheet_counts == counts,
            "Incorrect worksheet coverage",
        )
    return dict(
        batches=batches,
        verified=traversal.verified_exhausted,
        sheet_counts=traversal.sheet_counts,
        descriptors_after=0,
    )


def link_case(api, fixtures, case):
    data = fixtures["csv"]
    key = digest(data)
    roots = {
        "symlink-control": GOOD,
        "symlink-root": LAB / "root-link",
        "symlink-ancestor": LAB / "ancestor-link" / "store",
        "symlink-object": TRAP,
    }
    root = roots[case]
    obj = root / key
    need(
        obj.resolve(strict=True) == GOOD / key and obj.read_bytes() == data,
        "Unusable symlink referent",
    )
    links = [p for p in (*reversed(obj.parents), obj) if p.is_symlink()]
    expected = {
        "symlink-control": [],
        "symlink-root": [root],
        "symlink-ancestor": [root.parent],
        "symlink-object": [obj],
    }
    need(links == expected[case], "Incorrect symlink fixture")
    opens = []

    def observe(frame, event, arg):
        if event == "call" and frame.f_code is api.CsvSource._open.__code__:
            opens.append(1)

    with use_store(root), observe_calls(observe):
        if case == "symlink-control":
            read_fixture(api, "csv", data, store=GOOD)
            need(opens == [1], "Control parser did not open")
        else:
            try:
                with open_batches(api, "csv", data):
                    raise Blocked("Substituted path admitted")
            except api.SnapshotError as exc:
                need(
                    str(exc) == "Links and reparse points are unsupported." and not opens,
                    "Incorrect rejection boundary",
                )
    return dict(link=[str(p) for p in links], parser_opens=len(opens))


def denied(expected, operation):
    try:
        operation()
    except OSError as exc:
        need(exc.errno == expected, f"Expected errno {expected}, observed {exc.errno}")
        return dict(expected_errno=expected, actual_errno=exc.errno)
    raise Blocked("Unauthorized operation succeeded")


def write_canary(path):
    fd = os.open(path, os.O_WRONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, "wb") as stream:
        # pwrite reverses the state on RO if enforcement is broken.
        before = path.read_bytes()
        need(before in (b"A", b"B"), "Incorrect canary state")
        need(
            os.pwrite(stream.fileno(), b"B" if before == b"A" else b"A", 0) == 1,
            "Incomplete canary write",
        )


def canary(readonly):
    path = SCRATCH / "canary"
    if not readonly:
        with path.open("xb") as stream:
            stream.write(b"A")
    info = node(path, stat.S_IFREG, READER, READER, 0o600)
    need(path.stat().st_nlink == 1 and info["size"] == 1, "Unsafe canary")
    need(path.read_bytes() == (b"B" if readonly else b"A"), "Wrong canary precondition")
    result = denied(errno.EROFS, lambda: write_canary(path)) if readonly else {}
    if not readonly:
        write_canary(path)
    need(path.read_bytes() == b"B" and file_id(path) == info, "Canary bytes or identity mismatch")
    return dict(object=info, readback="B", **result)


def exchange(left, right):
    # Linux RENAME_EXCHANGE supports even non-empty directory destinations.
    fn = ctypes.CDLL(None, use_errno=True).renameat2
    fn.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
    if fn(-100, os.fsencode(left), -100, os.fsencode(right), 2) != 0:
        number = ctypes.get_errno()
        raise OSError(number, os.strerror(number))


def prepare_replacements():
    left, right = SCRATCH / "one", SCRATCH / "two"
    for path in (left, right):
        path.mkdir()
        (path / "entry").touch(exist_ok=False)
    before = [file_id(left), file_id(right)]
    exchange(left, right)
    need([file_id(right), file_id(left)] == before, "Directory exchange positive control")
    file = SCRATCH / "replacement"
    with file.open("xb") as writer:
        writer.write(b"replacement")
    return dict(directory=file_id(left), replacement=file_id(file))


def mutation(name, obj, original, directories, replacements):
    need(
        file_id(obj) == original and digest(obj.read_bytes()) == obj.name, "Wrong protected object"
    )
    for path in (BASE, PARENT, STORE, SCRATCH):
        actual = file_id(path)
        need(
            all(actual[k] == v for k, v in directories[str(path)].items()),
            "Directory target changed",
        )
    src, folder = SCRATCH / "replacement", SCRATCH / "one"
    need(
        file_id(src) == replacements["replacement"]
        and file_id(folder) == replacements["directory"]
        and src.stat().st_uid == folder.stat().st_uid == READER
        and src.read_bytes() == b"replacement"
        and src.stat().st_dev == folder.stat().st_dev == original["dev"],
        "Invalid replacement source",
    )
    for new in (STORE / "new", STORE / "moved", PARENT / "moved", BASE / "moved"):
        need(not os.path.lexists(new), "Expected unused destination")

    def open_write():
        os.close(os.open(obj, os.O_WRONLY | os.O_NOFOLLOW))

    def append():
        with obj.open("ab") as stream:
            stream.write(b"!")

    ops = {
        "write-open": open_write,
        "append": append,
        "truncate": lambda: os.truncate(obj, 0),
        "create": lambda: (STORE / "new").touch(exist_ok=False),
        "unlink": obj.unlink,
        "rename": lambda: obj.rename(STORE / "moved"),
        "replace": lambda: src.replace(obj),
        "chmod": lambda: obj.chmod(0o640),
        "chown": lambda: os.chown(obj, READER, READER),
        "insert-link": lambda: (STORE / "new").symlink_to(src),
        "rename-root": lambda: STORE.rename(PARENT / "moved"),
        "rename-ancestor": lambda: PARENT.rename(BASE / "moved"),
        "exchange-root": lambda: exchange(folder, STORE),
        "exchange-ancestor": lambda: exchange(folder, PARENT),
    }
    return denied(errno.EPERM if name in ("chmod", "chown") else errno.EACCES, ops[name])


def canonical(value):
    return json.dumps(value, separators=(",", ":"), sort_keys=True).encode("ascii")


def previous_reports(reports, current):
    phases = PHASES[: PHASES.index(current["phase"])]
    need(
        isinstance(reports, list) and [r["phase"] for r in reports] == list(phases),
        "Missing, duplicate or unordered phase",
    )
    chain = None
    ids = {current["docker"]["container"]["id"]}
    for phase, report in zip(phases, reports, strict=True):
        need(
            report["status"] == "phase-passed"
            and report["previous_sha256"] == chain
            and all(report[k] == current[k] for k in ("run_id", "candidate", "script_sha256")),
            "Prior report mismatch",
        )
        need(
            all(
                report["docker"][k] == current["docker"][k]
                for k in (
                    "image_id",
                    "volume",
                    "driver",
                    "volume_label",
                    "candidate",
                    "script_sha256",
                )
            ),
            "External resource identity changed",
        )
        need(
            report["docker"]["phase"] == phase
            and report["expected"] == list(CASES[phase])
            and [row["id"] for row in report["results"]] == list(CASES[phase])
            and all(row["status"] == "passed" for row in report["results"]),
            "Missing or duplicate case evidence",
        )
        container_id = report["docker"]["container"]["id"]
        need(container_id not in ids, "Reused phase container")
        ids.add(container_id)
        chain = digest(canonical(report))
    return chain


def prior_detail(prior, phase, case):
    report = prior[PHASES.index(phase)]
    return next(row["evidence"] for row in report["results"] if row["id"] == case)


def execute(args, report, prior):
    phase = report["phase"]

    def case(name, action, *params):
        need(name == CASES[phase][len(report["results"])], "Unexpected case order")
        report["active"] = name
        detail = action(*params)
        report["results"].append(dict(id=name, status="passed", evidence=detail))
        return detail

    env = case("environment", environment, args, report["docker"], phase)
    if phase == "provision":
        case("layout", provision, args.run_id)
        return
    directories = check_layout(args.run_id)
    ref = prior_detail(prior, "provision", "layout")
    need(directories == ref, "Provisioned directory identity changed")
    api, versions = runtime()
    env["imports"] = versions
    if phase != "inventory":
        need(
            versions == prior_detail(prior, "inventory", "environment")["imports"],
            "Different runtime",
        )
    if phase == "inventory":

        def fresh():
            need(
                not list(STORE.iterdir())
                and not list(GOOD.iterdir())
                and not list(INPUT.iterdir()),
                "Expected unused store and inputs",
            )
            return directories

        case("layout-and-empty-store", fresh)
        return
    fixtures = {"csv": csv_bytes(), "xlsx": workbook_bytes()}

    def preserve():
        now = identities(fixtures)
        if phase != "publish":
            need(
                now == prior_detail(prior, "publish", "preservation"),
                "Published snapshot identity changed",
            )
        return now

    if phase == "publish":
        need(not list(STORE.iterdir()), "Expected untouched store")
        records = {k: case(k + "-publication", publish, api, k, v) for k, v in fixtures.items()}
        case("substitution-control", control_store, api, fixtures["csv"])
        state = case("preservation", preserve)
        need(
            state == {k: dict(sha256=r["sha256"], **r["object"]) for k, r in records.items()},
            "Object replaced after capture",
        )
        return
    state = case("preservation-before", preserve)

    def read_all():
        return {k: read_fixture(api, k, v) for k, v in fixtures.items()}

    if phase == "verify":
        case("final-read", read_all)
    else:
        case("read-before", read_all)
        if phase == "parse-rw":
            for k, v in fixtures.items():
                case("interrupt-" + k, read_fixture, api, k, v, True)
            case("reopen", read_all)
            case("canary-write", canary, False)
            replacements = case("exchange-control", prepare_replacements)
            key = state["csv"]["sha256"]
            original = {k: v for k, v in state["csv"].items() if k != "sha256"}
            for name in DENIALS:
                case(name, mutation, name, STORE / key, original, directories, replacements)
            for name in ("symlink-control", "symlink-root", "symlink-ancestor", "symlink-object"):
                case(name, link_case, api, fixtures, name)
        else:
            same = prior_detail(prior, "parse-rw", "canary-write")["object"]
            need(file_id(SCRATCH / "canary") == same, "Canary replaced between mounts")
            case("canary-readonly", canary, True)
        case("read-after", read_all)
    case("preservation", preserve)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("provision", "inventory", "publish", "parse", "verify"))
    parser.add_argument("--run-id", required=True, help="Canonical lowercase disposable UUID4")
    parser.add_argument("--candidate", required=True, help="Owner-inspected 40-character Git HEAD")
    parser.add_argument("--mount-mode", choices=("rw", "ro"), help="Required only for parse")
    parser.add_argument(
        "--authorize-disposable-writes",
        action="store_true",
        help="Required for provision, publish and both parse phases (including the RO probe)",
    )
    args = parser.parse_args()
    if bool(args.mount_mode) != (args.phase == "parse"):
        parser.error("Specify --mount-mode exactly for parse")
    phase = "parse-" + args.mount_mode if args.phase == "parse" else args.phase
    report = dict(
        run_id=args.run_id,
        candidate=args.candidate,
        phase=phase,
        expected=CASES[phase],
        results=[],
        status="failed",
        active="preflight",
    )
    try:
        run = UUID(args.run_id)
        need(
            str(run) == args.run_id
            and run.version == 4
            and re.fullmatch(r"[0-9a-f]{40}", args.candidate),
            "Invalid run or candidate identity",
        )
        need(
            args.authorize_disposable_writes
            == (phase in ("provision", "publish", "parse-rw", "parse-ro")),
            "Disposable-write authorization mismatch",
        )
        need(all(len(ids) == len(set(ids)) for ids in CASES.values()), "Duplicate declared case")
        os.umask(0o077)
        raw = sys.stdin.buffer.read(1024 * 1024 + 1)
        need(len(raw) <= 1024 * 1024, "Oversize evidence input")
        packet = json.loads(raw)
        host = packet["docker"]
        keys = (
            "candidate",
            "phase",
            "image_id",
            "image_digests",
            "volume",
            "volume_label",
            "driver",
            "volume_rw",
            "script_sha256",
            "container",
        )
        need(set(host) == set(keys), "Unexpected Docker inspection fields")
        report.update(docker=host, script_sha256=digest(Path(__file__).read_bytes()))
        prior = packet["prior"]
        report["previous_sha256"] = previous_reports(prior, report)
        execute(args, report, prior)
        need(tuple(row["id"] for row in report["results"]) == CASES[phase], "Incomplete phase")
        if phase == "verify":
            expected = Counter((p, n) for p in PHASES for n in CASES[p])
            observed = Counter(
                (r["phase"], row["id"]) for r in [*prior, report] for row in r["results"]
            )
            need(expected == observed, "Incorrect complete-run case inventory")
            report["complete_case_count"] = sum(observed.values())
        report["status"] = "run-passed" if phase == "verify" else "phase-passed"
        report.pop("active")
    except Exception as exc:
        report["failure"] = str(exc) if isinstance(exc, Blocked) else type(exc).__name__
        if isinstance(exc, OSError):
            report["errno"] = exc.errno
        report["outstanding"] = list(CASES[phase][len(report["results"]) :])
        report["later_phases_not_executed"] = PHASES[PHASES.index(phase) + 1 :]
    print(json.dumps(report, sort_keys=True))
    return int(report["status"] == "failed")


if __name__ == "__main__":
    sys.exit(main())
