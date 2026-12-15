"""
Cloud Performance & Scalability Benchmark Suite for da-platform (Experiment 5).

Grounded in:
- ISO/IEC 25010:2023 (Time behavior, Resource utilization, Capacity)
- Papadopoulos et al., IEEE TSE 2021 (Repeatable cloud eval: warm-up, 3+ reps, percentiles)
- Dean & Barroso, CACM 2013 (Tail latency p95/p99 in microservice stacks)
- Beyer et al., O'Reilly 2016 (Four Golden Signals: Latency, Traffic, Errors, Saturation)
- Brendan Gregg, Systems Performance 2020 (USE Method: docker stats + memory/swap)
- Jakob Nielsen, 1993 (0.1s / 1.0s / 10s UX response-time thresholds)
- John D. C. Little, Operations Research 1961 (Little's Law L = lambda * W)
- Neil J. Gunther, 2007 (Universal Scalability Law X(N))
- IETF RFC 9110 & Dobrian et al., ACM SIGCOMM 2011 (HTTP 206 Range streaming & join time)

Standard-library only (runs identically on Windows and Linux EC2 without extra deps).

Usage examples:
  # End-to-end Vietnam -> AWS EC2 measurement (auto-creates & renders Reservoir demo unit):
  python scripts/benchmark_cloud_performance.py --base-url http://13.211.165.12 --label vn-to-sydney

  # Pure server-side loopback + 14-container docker stats on EC2 host (reusing existing unit):
  python scripts/benchmark_cloud_performance.py --base-url http://127.0.0.1 --label ec2-loopback --micro-content-id <UUID> --collect-docker-stats --skip-burst
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import math
import os
import statistics
import subprocess
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


RESERVOIR_5_SCENE_SCRIPT: dict[str, Any] = {
    "theme": "warm",
    "voice": "vi-VN-HoaiMyNeural",
    "scenes": [
        {
            "role": "hook",
            "title": "Chỉ có 5 ô nhớ cho cả luồng tweet",
            "bullets": [
                "Hàng nghìn tweet đi qua mỗi giây",
                "Bộ nhớ chỉ giữ đúng s = 5 ô",
                "Mục tiêu: mọi tweet công bằng như nhau",
            ],
            "narration": (
                "Mỗi giây có hàng nghìn tweet chạy qua trước mắt chúng ta, nhưng máy của bạn chỉ có đúng năm ô nhớ. "
                "Làm sao để năm tweet giữ lại là một mẫu công bằng của cả luồng dữ liệu?"
            ),
            "tts_rate": "-8%",
            "visual_mode": "SLIDE_STATIC",
        },
        {
            "role": "explain",
            "title": "Vấn đề của hàm băm theo tỉ lệ",
            "bullets": [
                "Giữ 1 trong 10 bằng hàm băm",
                "Công bằng, nhưng mẫu phình theo luồng",
            ],
            "narration": (
                "Cách đầu tiên là dùng hàm băm giữ một trong mười phần tử. "
                "Cách này công bằng đấy, nhưng luồng dài thêm bao nhiêu thì tập mẫu của mình cũng phình to ra bấy nhiêu, dễ tràn bộ nhớ."
            ),
            "tts_rate": "+0%",
            "visual_mode": "SLIDE_STATIC",
        },
        {
            "role": "predict",
            "title": "Tweet thứ 6 gõ cửa hộp 5 ô",
            "bullets": [
                "5 tweet đầu: giữ hết vào 5 ô",
                "Tweet thứ 6 tới: giữ với xác suất nào?",
            ],
            "narration": (
                "Vậy với Reservoir Sampling, năm tweet đầu tiên mình giữ hết vào hộp. "
                "Bây giờ tweet thứ sáu chạy tới. Theo bạn, ta nên giữ tweet thứ sáu với xác suất bao nhiêu để mọi tweet vẫn công bằng?"
            ),
            "tts_rate": "-8%",
            "visual_mode": "SLIDE_STATIC",
            "checkpoint": {
                "question": "Tweet thứ 6 đi tới hộp mẫu kích thước 5 ô. Theo bạn nên giữ nó với xác suất bao nhiêu để cả 6 tweet có cơ hội như nhau?",
                "options": ["1/6", "1/2", "5/6", "1/5"],
                "correct_index": 2,
                "explanation": "Giữ tweet thứ 6 với xác suất s/n = 5/6; nếu được giữ, nó thay thế ngẫu nhiên 1 trong 5 tweet cũ đang nằm trong hộp.",
            },
        },
        {
            "role": "reveal",
            "title": "Trực quan hóa Luồng & Hộp (s = 5)",
            "bullets": [
                "Giữ tweet thứ 6 với xác suất 5/6",
                "n tăng tới 1000: thanh s/n nhỏ dần nhưng > 0",
                "Sống sót: s/n × n/(n+1) = s/(n+1)",
            ],
            "narration": "Cùng quan sát trực quan cách luồng dữ liệu đi vào hộp năm ô, thay thế ngẫu nhiên và giữ công bằng s trên n.",
            "visual_mode": "MANIM_TEMPLATE",
            "manim_template": "reservoir_sampling",
            "manim_params": {
                "k": 5,
                "theme": "warm",
                "fast_forward": True,
                "sync_steps": True,
                "pace": 1.0,
            },
        },
        {
            "role": "recap",
            "title": "Chốt lại quy tắc vàng Reservoir Sampling",
            "bullets": [
                "Giữ s phần tử đầu vào hộp",
                "Phần tử thứ n giữ với xác suất s/n",
            ],
            "narration": (
                "Chốt lại một câu nhé: giữ hết s phần tử đầu, phần tử thứ n giữ với xác suất s trên n và thay ngẫu nhiên một ô cũ. "
                "Giờ bạn hãy làm nhanh câu hỏi củng cố bên dưới để kiểm tra lại nhé!"
            ),
            "tts_rate": "-8%",
            "visual_mode": "SLIDE_STATIC",
        },
    ],
}


def make_light_slide_script(index: int) -> dict[str, Any]:
    """Return a concise 2-scene SLIDE_STATIC script for queue burst testing."""
    return {
        "theme": "warm",
        "voice": "vi-VN-HoaiMyNeural",
        "scenes": [
            {
                "role": "hook",
                "title": f"Khởi động tải hàng đợi #{index}",
                "bullets": [
                    "Đẩy sự kiện qua Transactional Outbox",
                    "Xếp hàng BullMQ và xử lý bất đồng bộ",
                ],
                "narration": f"Đây là tác vụ kiểm thử hàng đợi số {index} chạy trên đám mây.",
                "tts_rate": "+0%",
                "visual_mode": "SLIDE_STATIC",
            },
            {
                "role": "recap",
                "title": f"Hoàn tất tác vụ #{index}",
                "bullets": ["Ghép khung hình và đồng bộ âm thanh", "Đẩy lên kho lưu trữ MinIO"],
                "narration": "Tác vụ kiểm thử hàng đợi đã render xong và sẵn sàng phát.",
                "tts_rate": "+0%",
                "visual_mode": "SLIDE_STATIC",
            },
        ],
    }


@dataclass
class HttpSample:
    status: int
    ttfb_ms: float
    total_ms: float
    bytes_read: int
    ok: bool
    headers: dict[str, str]
    body_preview: str = ""
    error: str = ""


def _http_call(
    base_url: str,
    path: str,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    extra_headers: dict[str, str] | None = None,
    timeout: float = 60.0,
) -> HttpSample:
    """Perform one HTTP call, measuring TTFB, total duration, status, and byte count."""
    url = base_url.rstrip("/") + path
    headers: dict[str, str] = {"Accept": "*/*"}
    data: bytes | None = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if method.upper() != "GET":
        headers["Origin"] = base_url.rstrip("/")
    if extra_headers:
        headers.update(extra_headers)

    req = urllib.request.Request(url, data=data, headers=headers, method=method.upper())
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ttfb_ms = (time.perf_counter() - t0) * 1000.0
            raw = resp.read()
            total_ms = (time.perf_counter() - t0) * 1000.0
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            preview = raw[:4096].decode("utf-8", errors="replace") if "json" in resp_headers.get("content-type", "") else ""
            return HttpSample(
                status=int(resp.status),
                ttfb_ms=ttfb_ms,
                total_ms=total_ms,
                bytes_read=len(raw),
                ok=200 <= int(resp.status) < 300,
                headers=resp_headers,
                body_preview=preview,
            )
    except urllib.error.HTTPError as exc:
        ttfb_ms = (time.perf_counter() - t0) * 1000.0
        raw = exc.read()
        total_ms = (time.perf_counter() - t0) * 1000.0
        return HttpSample(
            status=int(exc.code),
            ttfb_ms=ttfb_ms,
            total_ms=total_ms,
            bytes_read=len(raw),
            ok=False,
            headers={k.lower(): v for k, v in exc.headers.items()} if exc.headers else {},
            error=raw[:500].decode("utf-8", errors="replace"),
        )
    except Exception as exc:
        total_ms = (time.perf_counter() - t0) * 1000.0
        return HttpSample(
            status=0,
            ttfb_ms=total_ms,
            total_ms=total_ms,
            bytes_read=0,
            ok=False,
            headers={},
            error=str(exc),
        )


def _http_json(
    base_url: str,
    path: str,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    timeout: float = 60.0,
) -> tuple[int, Any, HttpSample]:
    """Issue an HTTP request and decode a full JSON response body."""
    url = base_url.rstrip("/") + path
    headers = {"Accept": "application/json"}
    data: bytes | None = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if method.upper() != "GET":
        headers["Origin"] = base_url.rstrip("/")
    req = urllib.request.Request(url, data=data, headers=headers, method=method.upper())
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ttfb_ms = (time.perf_counter() - t0) * 1000.0
            raw = resp.read()
            total_ms = (time.perf_counter() - t0) * 1000.0
            parsed = json.loads(raw.decode("utf-8")) if raw else {}
            sample = HttpSample(int(resp.status), ttfb_ms, total_ms, len(raw), True, {})
            return int(resp.status), parsed, sample
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        total_ms = (time.perf_counter() - t0) * 1000.0
        msg = raw.decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code} {method} {path}: {msg}") from exc


def percentile(sorted_vals: list[float], p: float) -> float:
    """Compute linear-interpolated percentile in [0, 100]."""
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    k = (len(sorted_vals) - 1) * (p / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return sorted_vals[int(k)]
    return sorted_vals[f] + (sorted_vals[c] - sorted_vals[f]) * (k - f)


def summarize_samples(samples: list[HttpSample], duration_s: float) -> dict[str, Any]:
    """Summarize throughput, error rate, and latency distribution (Four Golden Signals)."""
    ok_samples = [s for s in samples if s.ok]
    tot_ms = sorted(s.total_ms for s in ok_samples)
    ttfb_ms = sorted(s.ttfb_ms for s in ok_samples)
    total_bytes = sum(s.bytes_read for s in ok_samples)
    errors = len(samples) - len(ok_samples)
    return {
        "total_requests": len(samples),
        "ok_requests": len(ok_samples),
        "error_count": errors,
        "error_rate_pct": round(100.0 * errors / len(samples), 3) if samples else 0.0,
        "duration_s": round(duration_s, 3),
        "rps": round(len(ok_samples) / duration_s, 2) if duration_s > 0 else 0.0,
        "throughput_mb_s": round((total_bytes / (1024 * 1024)) / duration_s, 3) if duration_s > 0 else 0.0,
        "latency_ms": {
            "mean": round(statistics.mean(tot_ms), 2) if tot_ms else 0.0,
            "sd": round(statistics.stdev(tot_ms), 2) if len(tot_ms) > 1 else 0.0,
            "min": round(tot_ms[0], 2) if tot_ms else 0.0,
            "p50": round(percentile(tot_ms, 50), 2),
            "p95": round(percentile(tot_ms, 95), 2),
            "p99": round(percentile(tot_ms, 99), 2),
            "max": round(tot_ms[-1], 2) if tot_ms else 0.0,
        },
        "ttfb_ms": {
            "p50": round(percentile(ttfb_ms, 50), 2),
            "p95": round(percentile(ttfb_ms, 95), 2),
            "p99": round(percentile(ttfb_ms, 99), 2),
        },
    }


def fit_usl(points: list[tuple[int, float]]) -> dict[str, Any]:
    """Fit Gunther's Universal Scalability Law X(N) = gamma*N / (1 + alpha*(N-1) + beta*N*(N-1))."""
    if len(points) < 3 or max(y for _, y in points) <= 0:
        return {}

    def best_gamma(a: float, b: float) -> tuple[float, float]:
        xs = [n / (1.0 + a * (n - 1) + b * n * (n - 1)) for n, _ in points]
        ys = [y for _, y in points]
        denom = sum(x * x for x in xs)
        g = sum(x * y for x, y in zip(xs, ys)) / denom if denom > 0 else 1.0
        sse = sum((g * x - y) ** 2 for x, y in zip(xs, ys))
        return g, sse

    best = (1.0, 0.0, 0.0, float("inf"))
    # Coarse-to-fine grid search over contention (alpha) and coherency (beta)
    a_grid = [i * 0.01 for i in range(0, 61)]
    b_grid = [i * 0.0005 for i in range(0, 41)]
    for a in a_grid:
        for b in b_grid:
            g, sse = best_gamma(a, b)
            if sse < best[3]:
                best = (g, a, b, sse)

    g, a, b, _ = best
    # Fine refinement around coarse optimum
    for da in range(-10, 11):
        ca = max(0.0, a + da * 0.001)
        for db in range(-10, 11):
            cb = max(0.0, b + db * 0.00005)
            cg, csse = best_gamma(ca, cb)
            if csse < best[3]:
                best = (cg, ca, cb, csse)

    g, a, b, sse = best
    ys = [y for _, y in points]
    y_mean = statistics.mean(ys)
    sst = sum((y - y_mean) ** 2 for y in ys)
    r2 = 1.0 - (sse / sst) if sst > 0 else 1.0
    n_peak = math.sqrt((1.0 - a) / b) if b > 1e-9 and a < 1.0 else None
    max_x = (g * n_peak / (1.0 + a * (n_peak - 1) + b * n_peak * (n_peak - 1))) if n_peak else None
    return {
        "gamma_rps_at_1": round(g, 3),
        "alpha_contention": round(a, 4),
        "beta_coherency": round(b, 5),
        "r_squared": round(r2, 4),
        "predicted_peak_concurrency_n_star": round(n_peak, 1) if n_peak else None,
        "predicted_peak_rps": round(max_x, 2) if max_x else None,
    }


def _extract_id(obj: dict[str, Any]) -> str:
    for key in ("microContentId", "micro_content_id", "id"):
        val = obj.get(key)
        if isinstance(val, str) and val:
            return val
    raise KeyError(f"Cannot locate micro-content ID in response keys={list(obj.keys())}")


def _extract_video_status(obj: dict[str, Any]) -> str:
    for key in ("videoStatus", "video_status"):
        val = obj.get(key)
        if isinstance(val, str):
            return val
    return "UNKNOWN"


def create_and_render_unit(
    base_url: str,
    sid: str,
    title: str,
    script: dict[str, Any],
    poll_timeout_s: float = 240.0,
) -> tuple[str, float, float, dict[str, Any]]:
    """Create a micro-content unit, save script, trigger render, and wait until READY."""
    _, created, _ = _http_json(
        base_url,
        f"/api/micro-content?sid={sid}",
        method="POST",
        payload={
            "title": title,
            "description": "Cloud performance benchmark fixture (Reservoir Sampling)",
            "videoSource": "AI",
            "passingScore": 70,
            "requiredWatchPercent": 90,
        },
    )
    mc_id = _extract_id(created)

    _http_json(
        base_url,
        f"/api/micro-content/{mc_id}/ai?sid={sid}",
        method="POST",
        payload={"action": "save_script", "script": script},
    )

    _, _, ack_sample = _http_json(
        base_url,
        f"/api/micro-content/{mc_id}/ai?sid={sid}",
        method="POST",
        payload={"action": "request_render"},
    )

    t_start = time.perf_counter()
    deadline = t_start + poll_timeout_s
    final_obj: dict[str, Any] = {}
    while time.perf_counter() < deadline:
        _, info, _ = _http_json(base_url, f"/api/micro-content/{mc_id}?sid={sid}")
        status = _extract_video_status(info)
        if status in ("READY", "FAILED"):
            final_obj = info
            if status == "FAILED":
                raise RuntimeError(f"Render FAILED for {mc_id}: {info.get('videoError') or info.get('video_error')}")
            break
        time.sleep(1.5)
    else:
        raise TimeoutError(f"Timed out waiting for unit {mc_id} render after {poll_timeout_s}s")

    total_render_s = time.perf_counter() - t_start
    return mc_id, ack_sample.total_ms, total_render_s, final_obj


def ensure_benchmark_fixture(base_url: str, sid: str, existing_id: str | None) -> dict[str, Any]:
    """Verify an existing READY micro-content unit or build + render the 5-scene Reservoir fixture."""
    if existing_id:
        _, info, _ = _http_json(base_url, f"/api/micro-content/{existing_id}?sid={sid}")
        status = _extract_video_status(info)
        if status != "READY":
            raise RuntimeError(f"Unit {existing_id} is {status}, expected READY")
        return {"micro_content_id": existing_id, "created_new": False, "cold_render_s": None}

    print("[setup] Creating and rendering 5-scene Reservoir Sampling fixture on Cloud...")
    mc_id, ack_ms, render_s, info = create_and_render_unit(
        base_url,
        sid,
        title="[Cloud Benchmark] Reservoir Sampling (5 Scenes, Hybrid Manim)",
        script=RESERVOIR_5_SCENE_SCRIPT,
        poll_timeout_s=300.0,
    )
    print(f"[setup] Created {mc_id}: ack={ack_ms:.1f} ms, end-to-end render={render_s:.2f} s")
    return {
        "micro_content_id": mc_id,
        "created_new": True,
        "render_ack_ms": round(ack_ms, 2),
        "cold_render_s": round(render_s, 2),
        "video_duration_ms": info.get("videoDurationMs") or info.get("video_duration_ms"),
        "video_size_bytes": info.get("videoSizeBytes") or info.get("video_size_bytes"),
    }


def run_api_step_load(
    base_url: str,
    sid: str,
    mc_id: str,
    levels: list[int],
    requests_per_level: int,
    reps: int = 3,
) -> dict[str, Any]:
    """Scenario 1: Multi-level step-load scalability test across read + SSR routes."""
    paths = [
        f"/api/micro-content/{mc_id}?sid={sid}",
        f"/api/micro-content/{mc_id}/subtitles?sid={sid}",
        f"/manage/micro-content?sid={sid}",
    ]
    print("[scenario 1] Warm-up (15 requests)...")
    for i in range(15):
        _http_call(base_url, paths[i % len(paths)], timeout=30.0)

    level_results: list[dict[str, Any]] = []
    usl_points: list[tuple[int, float]] = []

    for n in levels:
        rep_summaries: list[dict[str, Any]] = []
        all_samples: list[HttpSample] = []
        total_dur = 0.0
        for rep in range(reps):
            tasks = [paths[i % len(paths)] for i in range(requests_per_level)]
            t0 = time.perf_counter()
            with concurrent.futures.ThreadPoolExecutor(max_workers=n) as pool:
                rep_samples = list(pool.map(lambda p: _http_call(base_url, p, timeout=30.0), tasks))
            dur = time.perf_counter() - t0
            total_dur += dur
            all_samples.extend(rep_samples)
            rep_summaries.append(summarize_samples(rep_samples, dur))

        agg = summarize_samples(all_samples, total_dur)
        rps_list = [r["rps"] for r in rep_summaries]
        agg["concurrency"] = n
        agg["rps_mean_across_reps"] = round(statistics.mean(rps_list), 2)
        agg["rps_sd_across_reps"] = round(statistics.stdev(rps_list), 2) if len(rps_list) > 1 else 0.0
        agg["reps"] = rep_summaries
        level_results.append(agg)
        usl_points.append((n, agg["rps_mean_across_reps"]))
        print(
            f"  N={n:>2d}: RPS={agg['rps_mean_across_reps']:>6.2f} "
            f"p50={agg['latency_ms']['p50']:>6.1f}ms p95={agg['latency_ms']['p95']:>6.1f}ms "
            f"p99={agg['latency_ms']['p99']:>6.1f}ms err={agg['error_rate_pct']}%"
        )

    return {"levels": level_results, "usl_fit": fit_usl(usl_points)}


def run_video_range_streaming(
    base_url: str,
    sid: str,
    mc_id: str,
    stream_levels: list[int],
    requests_per_level: int = 30,
) -> dict[str, Any]:
    """Scenario 2: Concurrent RFC 9110 HTTP 206 Partial Content seek/playback streaming."""
    video_path = f"/api/micro-content/{mc_id}/video?sid={sid}"
    probe = _http_call(base_url, video_path, extra_headers={"Range": "bytes=0-0"}, timeout=30.0)
    content_range = probe.headers.get("content-range", "")
    total_size = int(content_range.split("/")[-1]) if "/" in content_range and content_range.split("/")[-1].isdigit() else 0
    chunk_bytes = min(524288, max(65536, total_size // 4)) if total_size > 0 else 262144
    mid_start = total_size // 2 if total_size > chunk_bytes * 2 else 0
    ranges = [
        f"bytes=0-{chunk_bytes - 1}",
        f"bytes={mid_start}-{mid_start + chunk_bytes - 1}",
    ]
    print(f"[scenario 2] Video size={total_size} bytes, testing HTTP 206 chunks ({chunk_bytes} B)...")

    results: list[dict[str, Any]] = []
    for n in stream_levels:
        tasks = [ranges[i % 2] for i in range(requests_per_level)]
        t0 = time.perf_counter()
        with concurrent.futures.ThreadPoolExecutor(max_workers=n) as pool:
            samples = list(
                pool.map(
                    lambda r: _http_call(base_url, video_path, extra_headers={"Range": r}, timeout=30.0),
                    tasks,
                )
            )
        dur = time.perf_counter() - t0
        summary = summarize_samples(samples, dur)
        status_206_count = sum(1 for s in samples if s.status == 206)
        summary["concurrency"] = n
        summary["http_206_count"] = status_206_count
        results.append(summary)
        print(
            f"  Stream N={n:>2d}: 206={status_206_count}/{len(samples)} "
            f"TTFB_p50={summary['ttfb_ms']['p50']:>6.1f}ms TTFB_p95={summary['ttfb_ms']['p95']:>6.1f}ms "
            f"rate={summary['throughput_mb_s']:>5.2f} MB/s"
        )

    return {"video_total_bytes": total_size, "chunk_bytes": chunk_bytes, "levels": results}


def run_preview_cache_benchmark(base_url: str, sid: str, warm_runs: int = 10) -> dict[str, Any]:
    """Scenario 3: Cold Manim preview render vs. warm SHA-256 cached preview hit."""
    payload_base = {
        "visual_mode": "MANIM_TEMPLATE",
        "title": "Trực quan hóa Luồng & Hộp (s = 5)",
        "bullets": ["Giữ tweet thứ 6 với xác suất 5/6", "Sống sót: s/(n+1)"],
        "narration": "Cùng quan sát trực quan cách luồng dữ liệu đi vào hộp năm ô.",
        "manim_template": "reservoir_sampling",
        "manim_params": {"k": 5, "theme": "warm", "fast_forward": True, "sync_steps": True, "pace": 1.0},
    }
    print("[scenario 3] Running Cold Manim preview (no_cache=True)...")
    cold_status, cold_data, cold_sample = _http_json(
        base_url,
        f"/api/videos/manim-preview?sid={sid}",
        method="POST",
        payload={**payload_base, "no_cache": True},
        timeout=120.0,
    )

    print(f"[scenario 3] Running {warm_runs} Warm SHA-256 preview calls (no_cache=False)...")
    warm_samples: list[HttpSample] = []
    warm_cached_flags: list[bool] = []
    t0 = time.perf_counter()
    for _ in range(warm_runs):
        _, wdata, wsample = _http_json(
            base_url,
            f"/api/videos/manim-preview?sid={sid}",
            method="POST",
            payload={**payload_base, "no_cache": False},
            timeout=60.0,
        )
        warm_samples.append(wsample)
        warm_cached_flags.append(bool(wdata.get("cached")))
    warm_summary = summarize_samples(warm_samples, time.perf_counter() - t0)
    speedup = round(cold_sample.total_ms / warm_summary["latency_ms"]["p50"], 1) if warm_summary["latency_ms"]["p50"] > 0 else None
    print(
        f"  Cold={cold_sample.total_ms:.1f} ms (status={cold_status}) | "
        f"Warm p50={warm_summary['latency_ms']['p50']:.1f} ms, p95={warm_summary['latency_ms']['p95']:.1f} ms | "
        f"Speedup={speedup}x"
    )
    return {
        "cold_ms": round(cold_sample.total_ms, 2),
        "cold_worker_render_ms": cold_data.get("render_ms") or cold_data.get("duration_ms"),
        "warm": warm_summary,
        "warm_cached_hits": sum(1 for x in warm_cached_flags if x),
        "speedup_p50_x": speedup,
    }


def run_burst_render_queue(base_url: str, sid: str, burst_jobs: int = 3) -> dict[str, Any]:
    """Scenario 4: Simultaneous render submission to validate async 202 Ack and Little's Law."""
    print(f"[scenario 4] Submitting {burst_jobs} concurrent lightweight render jobs...")
    unit_ids: list[str] = []
    for idx in range(1, burst_jobs + 1):
        _, created, _ = _http_json(
            base_url,
            f"/api/micro-content?sid={sid}",
            method="POST",
            payload={
                "title": f"[Cloud Burst #{idx}] Queue Validation",
                "description": "Lightweight 2-scene unit for Little's Law queue benchmark",
                "videoSource": "AI",
            },
        )
        mc_id = _extract_id(created)
        _http_json(
            base_url,
            f"/api/micro-content/{mc_id}/ai?sid={sid}",
            method="POST",
            payload={"action": "save_script", "script": make_light_slide_script(idx)},
        )
        unit_ids.append(mc_id)

    def submit_one(mc_id: str) -> tuple[str, float, float]:
        t_sub = time.perf_counter()
        _, _, sample = _http_json(
            base_url,
            f"/api/micro-content/{mc_id}/ai?sid={sid}",
            method="POST",
            payload={"action": "request_render"},
            timeout=30.0,
        )
        return mc_id, t_sub, sample.total_ms

    t_burst_start = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=burst_jobs) as pool:
        acks = list(pool.map(submit_one, unit_ids))

    submit_times = {mc_id: t_sub - t_burst_start for mc_id, t_sub, _ in acks}
    ack_latencies = [ack_ms for _, _, ack_ms in acks]
    completion_times: dict[str, float] = {}
    deadline = t_burst_start + 300.0
    while len(completion_times) < len(unit_ids) and time.perf_counter() < deadline:
        for mc_id in unit_ids:
            if mc_id in completion_times:
                continue
            _, info, _ = _http_json(base_url, f"/api/micro-content/{mc_id}?sid={sid}", timeout=15.0)
            st = _extract_video_status(info)
            if st == "READY":
                completion_times[mc_id] = time.perf_counter() - t_burst_start
            elif st == "FAILED":
                raise RuntimeError(f"Burst job {mc_id} FAILED: {info.get('videoError') or info.get('video_error')}")
        if len(completion_times) < len(unit_ids):
            time.sleep(0.5)

    if len(completion_times) < len(unit_ids):
        raise TimeoutError("Timed out waiting for burst render jobs")

    makespan_s = max(completion_times.values())
    sojourns_s = sorted(completion_times[m] - submit_times[m] for m in unit_ids)
    mean_w_s = statistics.mean(sojourns_s)
    lambda_rps = len(unit_ids) / makespan_s
    l_little = lambda_rps * mean_w_s
    # Time-averaged number in system equals sum(W_i) / T_obs
    l_observed = sum(sojourns_s) / makespan_s
    print(
        f"  Ack p50={percentile(sorted(ack_latencies), 50):.1f}ms | Makespan={makespan_s:.2f}s | "
        f"Mean W={mean_w_s:.2f}s | lambda={lambda_rps:.4f} jobs/s | L_Little={l_little:.3f}"
    )
    return {
        "burst_jobs": burst_jobs,
        "unit_ids": unit_ids,
        "ack_ms": [round(x, 2) for x in ack_latencies],
        "sojourn_times_s": [round(x, 2) for x in sojourns_s],
        "makespan_s": round(makespan_s, 2),
        "mean_sojourn_w_s": round(mean_w_s, 2),
        "arrival_throughput_lambda_jobs_s": round(lambda_rps, 5),
        "little_l_in_system": round(l_little, 3),
        "observed_l_in_system": round(l_observed, 3),
    }


def collect_docker_use_snapshot() -> dict[str, Any]:
    """Scenario 5 (USE Method): Collect container CPU/RAM via docker stats & Linux /proc/meminfo."""
    proc_mem: dict[str, int] = {}
    if Path("/proc/meminfo").exists():
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            parts = line.split(":")
            if len(parts) == 2:
                val = parts[1].strip().split()[0]
                if val.isdigit():
                    proc_mem[parts[0]] = int(val)  # kB

    raw = subprocess.check_output(
        ["docker", "stats", "--no-stream", "--format", "{{json .}}"],
        text=True,
        timeout=30,
    )
    containers: list[dict[str, str]] = []
    for line in raw.splitlines():
        line = line.strip()
        if line:
            containers.append(json.loads(line))
    return {
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
        "host_mem_total_mib": round(proc_mem.get("MemTotal", 0) / 1024.0, 1),
        "host_mem_available_mib": round(proc_mem.get("MemAvailable", 0) / 1024.0, 1),
        "host_swap_total_mib": round(proc_mem.get("SwapTotal", 0) / 1024.0, 1),
        "host_swap_free_mib": round(proc_mem.get("SwapFree", 0) / 1024.0, 1),
        "containers": [
            {
                "name": c.get("Name"),
                "cpu_pct": c.get("CPUPerc"),
                "mem_usage": c.get("MemUsage"),
                "mem_pct": c.get("MemPerc"),
                "pids": c.get("PIDs"),
            }
            for c in sorted(containers, key=lambda item: str(item.get("Name", "")))
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Cloud Performance Benchmark for da-platform")
    parser.add_argument("--base-url", default="http://13.211.165.12")
    parser.add_argument("--sid", default="cloud-demo")
    parser.add_argument("--label", default="vn-to-sydney")
    parser.add_argument("--micro-content-id", default=None)
    parser.add_argument("--concurrency-levels", default="1,5,10,20,50")
    parser.add_argument("--requests-per-level", type=int, default=40)
    parser.add_argument("--reps", type=int, default=3)
    parser.add_argument("--stream-levels", default="5,10,25,50")
    parser.add_argument("--burst-jobs", type=int, default=3)
    parser.add_argument("--skip-burst", action="store_true")
    parser.add_argument("--collect-docker-stats", action="store_true")
    parser.add_argument("--output", default=None)
    args = parser.parse_args()

    levels = [int(x.strip()) for x in args.concurrency_levels.split(",") if x.strip()]
    stream_levels = [int(x.strip()) for x in args.stream_levels.split(",") if x.strip()]
    out_path = Path(args.output or f"scripts/cloud_benchmark_{args.label.replace('-', '_')}.json")

    report: dict[str, Any] = {
        "meta": {
            "label": args.label,
            "base_url": args.base_url,
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "concurrency_levels": levels,
            "requests_per_level": args.requests_per_level,
            "reps": args.reps,
        }
    }

    if args.collect_docker_stats:
        report["docker_use_baseline"] = collect_docker_use_snapshot()

    fixture = ensure_benchmark_fixture(args.base_url, args.sid, args.micro_content_id)
    report["fixture"] = fixture
    mc_id = fixture["micro_content_id"]

    report["scenario_1_api_step_load"] = run_api_step_load(
        args.base_url, args.sid, mc_id, levels, args.requests_per_level, reps=args.reps
    )
    report["scenario_2_video_range_streaming"] = run_video_range_streaming(
        args.base_url, args.sid, mc_id, stream_levels
    )
    report["scenario_3_preview_cache"] = run_preview_cache_benchmark(args.base_url, args.sid)

    if not args.skip_burst:
        report["scenario_4_burst_queue_little"] = run_burst_render_queue(
            args.base_url, args.sid, burst_jobs=args.burst_jobs
        )

    if args.collect_docker_stats:
        report["docker_use_post_load"] = collect_docker_use_snapshot()

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSaved full benchmark report -> {out_path}")


if __name__ == "__main__":
    main()
