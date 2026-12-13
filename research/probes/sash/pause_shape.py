"""Reproduce the caller's single-block integer bounds and shape enrollment (0111)."""

import argparse
import hashlib
import json
import struct
from operator import mul
from pathlib import Path

from check_response import require, shape_key

HERE = Path(__file__).parent


def bounds(layer, fractions):
    """Mirror the pinned IntExp causal keys and attention output remainder window."""
    manifest = json.loads((layer / "manifest.json").read_bytes())
    require(manifest["frac_per_head"] == fractions and len(fractions) == 32, "calibration")

    def array(name, fmt):
        data = (layer / name).read_bytes()
        require(hashlib.sha256(data).hexdigest()[:16] == manifest["files"][name]["sha256"], name)
        return struct.unpack("<" + fmt, data)

    queries = array("qq.i16", "65536h")
    keys = array("kkc.i16", "65536h")
    maxima = array("mm.i32", "1024i")
    z = array("zz.i32", "1024i")
    jv = array("jv.i32", "2048i")
    jo = array("jo.i32", "32i")
    shifted = hashlib.sha256()
    max_key, max_error = 1, 2
    for head in range(32):
        shift = int(max(fractions) - fractions[head])
        low = min(jv[64 * head : 64 * (head + 1)])
        start = 32 * head
        columns = [keys[64 * i : 64 * (i + 1)] for i in range(start, start + 32)]
        for token in range(32):
            i = start + token
            query = queries[64 * i : 64 * (i + 1)]
            row = [maxima[i] - sum(map(mul, query, k)) for k in columns]
            # The manifest hashes the full rectangle. Only visible keys index the table.
            shifted.update(struct.pack("<32i", *row))
            max_key = max(max_key, max(row[: token + 1]) << shift)
            max_error = max(max_error, 2 * z[i] << max(jo[token] - low, 0))
    require(shifted.hexdigest()[:16] == manifest["files"]["ddc.i32"]["sha256"], "shift matrix")
    return max_key.bit_length(), max_error.bit_length()


def plan(native):
    case = json.loads((HERE / "response-case.json").read_bytes())
    lines = (HERE / "response-plan.txt").read_text().splitlines()
    require(len(lines) == 23, "incomplete plan")
    for index in range(22):
        witness = native / f"witness_B0_L{index}"
        bits = bounds(witness, case["expected_roots"][index]["frac_per_head"])
        fields = lines[index].split()
        for name, needed in zip(("--table-bits", "--ao-rem-bits"), bits, strict=True):
            pos = fields.index(name) + 1
            fields[pos] = str(max(int(fields[pos]), needed))
        lines[index] = " ".join(fields)
    return "\n".join(lines) + "\n"


def profile(roots, cache):
    """Extract public statement parameters and changes to shape-only metadata."""
    original = json.loads((HERE / "response-case.json").read_bytes())["expected_roots"]
    segments = {}
    for old, row in zip(original, roots, strict=True):
        tags = ("log_table", "master_table_bits", "shape_key", "pre_root")
        changes = {k: row[k] for k in tags if row[k] != old[k]}
        require(old | changes == row, "changed model or calibration")
        key = row["shape_key"]
        require(len(key) == 64 and bytes.fromhex(key).hex() == key, "invalid shape key")
        entry = json.loads((cache / f"{key}.json").read_bytes())
        params = entry["inputs"]["params"]
        require(
            entry["pre_root"] == row["pre_root"]
            and key == entry["key"] == shape_key(params, row["frac_per_head"])
            and params["log_table"] == row["log_table"],
            "wrong shape",
        )
        segments[row["tag"]] = dict(changes=changes, params=params)
    require(len(segments) == 23, "incomplete shapes")
    return segments


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--plan", type=Path, metavar="NATIVE")
    mode.add_argument("--profile", nargs=2, type=Path, metavar=("ROOTS", "CACHE"))
    args = parser.parse_args()
    if args.plan:
        print(plan(args.plan), end="")
    else:
        path, directory = args.profile
        print(
            json.dumps(profile(json.loads(path.read_bytes()), directory), sort_keys=True, indent=2)
        )
