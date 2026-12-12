"""Small algebra tests without looking at any held-out features."""

import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
pytestmark = pytest.mark.train


@pytest.fixture
def study():
    pytest.importorskip("numpy")
    import ai_rd_eval

    return ai_rd_eval


def test_exact_low_fpr_rank_and_ties(study):
    assert study.threshold([5, 2, -1]) == 6
    assert study.threshold([1.25, 1.25]) == math.nextafter(1.25, math.inf)
    assert study.threshold(list(range(100))) == 99
    assert study.threshold([9] * 100) == 10
    for bad in [[], [float("nan")], [float("inf")]]:
        with pytest.raises(ValueError):
            study.threshold(bad)


def test_dual_ridge_export_and_singular_fixture(study):
    fit = study.ridge([[0, 1], [1, 0]], [0, 1], 127)
    # mean-centered X. X X' + 2I takes (-1,1) to (-3,3).
    assert fit["direction"] == pytest.approx([1 / 3, -1 / 3])
    assert fit["weights"] == [127, -127]
    with pytest.raises(ValueError):
        study.ridge([[1], [1]], [0, 1], 127)
    assert study.dot(fit["weights"], [1, 0]) == 127


def test_paired_resampling_counts_groups_and_missing_denominators(study):
    rows = [
        dict(group="a", label=1, block=dict(compact=0, laya=1)),
        dict(group="b", label=1, block=dict(compact=0, laya=1)),
    ]
    a = study.paired(rows)
    assert a["accuracy"]["interval"] == [1.0, 1.0]
    assert a["fpr"] == dict(laya_minus_compact=None, draws=0, interval=None)
    assert a == study.paired(rows)
    with pytest.raises(ValueError):
        study.paired(rows + rows)


def test_feedback_uses_only_last_bit(study):
    import ai_rd_benchmark as benchmark
    import ai_rd_data as source

    row = source.Row(
        id="example",
        source="adaptive",
        family="search",
        judgment="prompt",
        response="demo",
        prompt="Example",
        calls=(),
        parent=None,
        variant=None,
    )

    class Dummy:
        threshold = 1
        coefficients = (1,)

        def score(self, pair):
            return 0

    def batch(name, rows):
        return {r.id: dict(features=[1]) for r in rows}

    response = benchmark.feedback([row], (Dummy(), Dummy()), batch)
    assert response["compact"]["any_success"] == 1 and response["laya"]["any_success"] == 0
    for name in ("compact", "laya"):
        assert len({r["query"] for r in response[name]["attempts"]}) == 10
    assert response["compact"]["attempts"][1]["query"] == "example-11"
    assert response["laya"]["attempts"][1]["query"] == "example-0"
