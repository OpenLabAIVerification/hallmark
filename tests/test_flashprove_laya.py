"""HLY1 enrollment and quantization. No downloads or large checkpoint for unit tests."""

import importlib.util
import json
import os
import struct
import subprocess
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

from hallmark.ai_rd import LayaReadout
from hallmark.errors import HallmarkError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import flashprove_laya as hly


@pytest.mark.skipif(
    not os.getenv("FLASHPROVE_SOURCE_ARCHIVE"),
    reason="requires the local pinned FlashProve archive",
)
def test_native_integer_boundaries_masks_and_products(tmp_path):
    tree = hly.fp.source_tree(tmp_path)
    assert hly.fp.source_digest(tree) == hly.fp.PIN["verifier_source_digest"]
    binary = tmp_path / "arithmetic"
    subprocess.run(
        [
            "c++",
            "-std=c++20",
            "-O2",
            "-DBLK_FIELD=2",
            "-fsanitize=undefined",
            "-fno-sanitize-recover=all",
            "-I",
            tree / "blocks",
            "-I",
            hly.PROFILE,
            Path(__file__).with_name("hly1_arithmetic.cpp"),
            "-o",
            binary,
        ],
        check=True,
        cwd=tmp_path,
        timeout=90,
    )
    subprocess.run([binary], check=True, cwd=tmp_path, timeout=30)


def test_sequence_has_two_ordered_markers_no_truncation_or_boolean_tokens():
    pair, expected, native = hly.fixture()
    x = native.request(pair, expected, lambda _: [2])
    t, a, b = struct.unpack_from("<3i", x, 2126)
    assert x[:4] == b"HLY1" and x[4:36] == native.commitment
    assert struct.unpack_from("<q", x, 68) == (1,)
    ids = struct.unpack(f"<{t}i", x[2138:])
    assert ids == (50281, 2, 50282, 50284, 2, 50284, 2, 50282, 2, 50282)
    assert (a, b) == (3, 5)
    assert x != native.request(
        pair, expected.model_copy(update={"nonce": bytes(32)}), lambda _: [2]
    )
    for tokens in [[True], [0], [-1], [50368], [50284], [50282], [], [9] * 31]:
        with pytest.raises(HallmarkError):
            native.request(pair, expected, lambda _, t=tokens: t)


def test_native_is_not_a_free_threshold_or_weight_choice():
    _, _, head = hly.fixture()
    assert LayaReadout.decode(head.encode()) == head
    for change in (
        dict(threshold=0),
        dict(coefficients=[False, *head.coefficients[1:]]),
        dict(coefficients=(0,) * 1025),
        dict(training=b"x"),
        dict(coefficients=(1,) * 1025),
        dict(coefficients=(2**13,) * 1025, training=bytes(32)),
    ):
        with pytest.raises(ValidationError):
            LayaReadout.model_validate(head.model_copy(update=change))
    base = dict(tokens=56, logits=[2, 2], score=0, allow=1, request="b" * 64, seconds=1.5)
    assert hly.decision(json.dumps(base).encode(), head) == base
    for changes in (
        dict(score=1, allow=0),
        dict(logits=[True, 1]),
        dict(allow=True),
        dict(allow=0),
        dict(request="no"),
        dict(tokens=129),
        dict(seconds=121),
        dict(foo=1),
    ):
        with pytest.raises(ValueError):
            hly.decision(json.dumps(base | changes).encode(), head)


def test_gpu_requires_allocation_and_pinned_tokenizer(tmp_path):
    result = subprocess.run(
        ["bash", hly.PROFILE / "run.sh"],
        cwd=tmp_path,
        env={"PATH": "/usr/bin:/bin"},
        capture_output=True,
    )
    assert result.returncode and b"Slurm allocation required" in result.stderr
    assert not (tmp_path / "results").exists()


@pytest.mark.train
def test_export_quantization_scales_and_source_checks(tmp_path):
    np = pytest.importorskip("numpy")
    spec = importlib.util.spec_from_file_location("choice_export", hly.PROFILE / "export.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    matrix = np.array([[0, 0], [1, -0.5], [-2, 1.5]], dtype=np.float16)
    shifts, w = m.rows(matrix)
    assert shifts.tolist() == [28, 14, 13]
    assert w.tolist() == [[0, 0], [16384, -8192], [-16384, 12288]]
    assert m.fixed(np.array([0.5, 1.5, -1.5]) / m.Q).tolist() == [0, 2, -2]
    for x in [
        matrix.astype(np.float32),
        matrix[0],
        np.array([[np.inf]], dtype=np.float16),
        np.array([[65504]], dtype=np.float16),
    ]:
        with pytest.raises(ValueError):
            m.rows(x)
    bad = tmp_path / "model.safetensors"
    bad.write_bytes(b"bad")
    with pytest.raises(ValueError):
        m.export(bad, tmp_path / "output")
    assert not (tmp_path / "output").exists()
