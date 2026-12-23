"""Tests for the benchmark result/stats/sampler helpers and CLI surface."""

import json

import pytest

from hushsnap.benchmark import (
    BenchmarkResult,
    IterationResult,
    MemorySampler,
    classify_shape,
    mann_whitney_u,
)
from hushsnap.benchmark._sampler import _pvt_mb, _ws_mb
from hushsnap.benchmark._stats import _normal_cdf_approx


def _iter(duration=100.0, retention=0.9, profile=None):
    return IterationResult(
        duration_ms=duration,
        peak_ws_mb=200.0,
        peak_pv_mb=150.0,
        ws_after_mb=180.0,
        pv_after_mb=140.0,
        retention=retention,
        pf_delta=10,
        h_delta=0,
        text_chars=5,
        profile=profile,
    )


def test_iteration_result_defaults():
    ir = _iter()
    assert ir.profile is None
    assert ir.duration_ms == 100.0


def test_benchmark_result_summary_includes_profile_and_warnings():
    result = BenchmarkResult(
        image_name="sample.png",
        iterations=3,
        profile_enabled=True,
        engine_overrides={"Global.use_cls": False},
        iter_results=[_iter(), _iter(), _iter()],
        avg_duration_ms=95.0,
        best_duration_ms=90.0,
        cold_duration_ms=140.0,
        max_ws_mb=250.0,
        max_pv_mb=160.0,
        avg_retention=0.9,
        shape_classification="PLATEAU",
        text_consistency="identical",
        warnings=["w1"],
    )
    summary = result.summary()
    assert "profiled" in summary
    assert "Engine overrides" in summary
    assert "sample.png" in summary
    assert "Latency  warm avg=95ms" in summary
    assert "Text     identical" in summary
    assert "w1" in summary


def test_benchmark_result_summary_without_flags():
    result = BenchmarkResult(
        image_name="plain.png",
        iterations=1,
        profile_enabled=False,
        iter_results=[_iter()],
    )
    summary = result.summary()
    assert "profiled" not in summary
    assert "plain.png" in summary


def test_benchmark_result_to_json_strips_profile_ws_vals(tmp_path):
    profile = {"ws_vals": [1, 2, 3], "decay_lambda": 0.2}
    result = BenchmarkResult(
        image_name="sample.png",
        iterations=1,
        profile_enabled=True,
        iter_results=[_iter(profile=profile)],
    )
    out_path = tmp_path / "result.json"
    data = json.loads(result.to_json(out_path))
    assert out_path.exists()
    assert data["image_name"] == "sample.png"
    assert "ws_vals" not in data["iter_results"][0]["profile"]
    assert data["iter_results"][0]["profile"]["decay_lambda"] == 0.2


def test_mann_whitney_u_too_few_samples():
    res = mann_whitney_u([1.0, 2.0], [3.0, 4.0])
    assert res["u"] == -1
    assert res["p"] == -1
    assert res["significant"] is False
    assert "too few" in res["note"]


def test_mann_whitney_u_detects_separation_and_ties():
    a = [1.0, 2.0, 3.0, 4.0, 5.0]
    b = [20.0, 21.0, 22.0, 23.0, 24.0]
    res = mann_whitney_u(a, b)
    assert res["u"] == 0.0
    assert res["p"] < 0.05
    assert res["significant"] is True
    assert res["n1"] == 5 and res["n2"] == 5

    ties = mann_whitney_u([1.0, 1.0, 1.0, 1.0], [1.0, 1.0, 1.0, 1.0])
    assert ties["u"] == 8.0
    assert ties["p"] == 1.0
    assert ties["significant"] is False


def test_normal_cdf_approx_symmetry():
    assert _normal_cdf_approx(0.0) == pytest.approx(0.5)
    assert _normal_cdf_approx(1.0) + _normal_cdf_approx(-1.0) == pytest.approx(1.0)


@pytest.mark.parametrize(
    "retention,decay_lambda,r_squared,expected_prefix",
    [
        (0.9, 0.0, -1.0, "PLATEAU"),
        (0.49, 2.0, 0.9, "SPIKE"),
        (0.3, 0.5, -1.0, "SPIKE"),
        (0.3, -1.0, -1.0, "SPIKE"),
        (0.7, 0.8, 0.9, "MIXED"),
        (0.7, -1.0, -1.0, "PLATEAU"),
    ],
)
def test_classify_shape_branches(retention, decay_lambda, r_squared, expected_prefix):
    assert classify_shape(retention, decay_lambda, r_squared).startswith(expected_prefix)


def test_memory_sampler_stats_empty_and_populated():
    sampler = MemorySampler(interval_s=0.01)
    assert sampler.stats() == {}
    assert sampler.samples == []

    ws_values = [100.0, 120.0, 150.0, 200.0, 180.0, 140.0, 110.0, 105.0]
    sampler._samples = [
        (i * 0.01, ws, ws * 0.8) for i, ws in enumerate(ws_values)
    ]
    stats = sampler.stats()
    assert stats["ws_baseline"] == 100.0
    assert stats["ws_peak"] == 200.0
    assert stats["ws_final"] == 105.0
    assert stats["auc_mb_s"] > 0
    assert stats["auc_norm_mb"] > 0
    assert stats["decay_lambda"] > 0
    assert stats["decay_r2"] >= 0
    # samples property returns a copy, not the internal list.
    copy = sampler.samples
    copy.clear()
    assert len(sampler.samples) == len(ws_values)


def test_memory_sampler_lifecycle_records_samples():
    sampler = MemorySampler(interval_s=0.001)
    sampler.start()
    try:
        import time
        time.sleep(0.01)
    finally:
        sampler.stop()
    assert len(sampler.samples) >= 1
    stats = sampler.stats()
    assert "ws_peak" in stats


def test_memory_sampler_mb_helpers():
    assert _ws_mb() > 0
    # _pvt_mb may be unavailable on some platforms; it must never raise.
    assert isinstance(_pvt_mb(), (int, float))
