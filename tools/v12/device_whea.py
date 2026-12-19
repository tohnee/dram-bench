"""Parse one publicly redacted DDR5 platform incident without device attribution."""

import csv
import itertools
import re
import struct
import zipfile
from datetime import datetime
from uuid import UUID

from v10.core import require, sha, unique

MEMORY = UUID("a5bc1114-6f64-4ede-b863-3e83ed7c83b1")


def memory_validity(blob):
    """UEFI 2.10 Appendix N. Strictly for this primary v1 memory section."""
    require(len(blob) >= 128 and blob[:4] == b"CPER" and blob[6:10] == b"\xff" * 4)
    n, severity, _, size = struct.unpack_from("<HIII", blob, 10)
    require(severity == 2 and size == len(blob) and 128 + 72 * n <= size)
    end = 128 + 72 * n
    sections = []
    primary = []
    for i in range(n):
        base = 128 + i * 72
        off, length = struct.unpack_from("<II", blob, base)
        require(off >= end and length > 0 and off + length <= size)
        sections.append((off, off + length))
        (flags,) = struct.unpack_from("<I", blob, base + 12)
        if flags & 1:
            require(
                UUID(bytes_le=bytes(blob[base + 16 : base + 32])) == MEMORY
                and length >= 8
            )
            primary.append(struct.unpack_from("<Q", blob, off)[0])
    sections.sort()
    require(
        len(primary) == 1 and all(a[1] <= b[0] for a, b in itertools.pairwise(sections))
    )
    return primary[0]


def replay(path):
    with zipfile.ZipFile(path) as z:
        require(sum(f.file_size for f in z.infolist()) < 2_000_000)
        files = unique([(f.filename, z.read(f)) for f in z.infolist()])

    def rows(name):
        return list(csv.DictReader(files[name].decode("utf-8-sig").splitlines()))

    manifest = rows("manifest-sha256.csv")
    require({r["File"] for r in manifest} == set(files) - {"manifest-sha256.csv"})
    for row in manifest:
        raw = files[row["File"]]
        require(len(raw) == int(row["Bytes"]) and sha(raw) == row["SHA256"].lower())
    report = files["MemTest86-Report-20260815-035808_175107-redacted.html"]
    text = " ".join(re.sub("<[^>]+>", " ", report.decode()).split())
    require(
        text.count("32GB DDR5 2Rx8 ECC PC5-38400 SODIMM") == 2
        and "ECC Polling Enabled" in text
    )
    tests = re.search(r"# Tests Passed (\d+)/(\d+)", text)
    require(tests is not None)
    events = rows("whea-id2-history-20260815-through-20260904.csv")
    require(len({r["RecordId"] for r in events}) == len(events))
    require(len({(r["MCAStatus"], r["Bank"]) for r in events}) == 1)
    require(
        all(
            r["Severity"] == "Corrected"
            and r["DIMMChannelRankLocator"]
            == r["PhysicalAddress"]
            == "Not valid/present"
            for r in events
        )
    )
    last = max(events, key=lambda r: r["TimeCreatedAEST"])
    blob = files["whea-event-26595-20260904-041335-cper.bin"]
    require(last["RecordId"] == "26595" and int(last["BlobBytes"]) == len(blob))
    require(struct.pack("<Q", int(last["MCAStatus"], 16)) in blob)
    valid = memory_validity(blob)
    require(valid == 0)
    hw = rows("hwinfo-whea-window-20260904-041335.csv")
    ts = [datetime.fromisoformat(r["Timestamp [AEST]"]) for r in hw]
    require(ts == sorted(set(ts)))
    event = datetime.fromisoformat(last["TimeCreatedAEST"])
    idx = sum(t < event for t in ts)
    require(0 < idx < len(hw))
    local = hw[idx - 1 : idx + 1]
    return {
        "evidence": "single publicly reported DDR5 ECC host, unadjudicated",
        "memtest_passed": int(tests[1]),
        "memtest_total": int(tests[2]),
        "corrected_history_rows": len(events),
        "raw_cper_records": 1,
        "primary_memory_validity": valid,
        "samples": len(hw),
        "bracketing_offsets_ms": [
            round((t - event).total_seconds() * 1000) for t in ts[idx - 1 : idx + 1]
        ],
        "total_error_counts": [int(r["HWiNFO Total Errors [count]"]) for r in local],
        "dimm_spd_celsius": {
            k: [
                float(r[f"DIMM Channel {k} SPD Hub Temperature [deg C]"]) for r in local
            ]
            for k in "AB"
        },
        "dimm_attribution_supported": False,
        "confirmed_die_failures": None,
    }
