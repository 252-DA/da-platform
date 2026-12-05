#!/usr/bin/env python3
"""
Bộ chỉ số sư phạm kiểm bằng code (Code-Verified Pedagogical Metrics) &
Kiểm chứng Algorithm Fidelity (AF) tất định cho cả 7 mẫu Manim + đồng bộ lời–hình (TTS).

Thay thế việc chấm cảm tính/VLM cho các đại lượng đếm được trực tiếp từ kịch bản và mã nguồn:
  - Có cảnh `role = "predict"` không?
  - Có ít nhất 1 điểm dừng dự đoán (`checkpoint`) hợp lệ không?
  - Tỉ lệ cảnh thuần chữ (`SLIDE_STATIC` không có trang slide PDF / hoạt hình)?
  - Số từ tối đa trên màn hình mỗi cảnh (`title + bullets`)?
  - Tỉ lệ cảnh dùng văn phong trò chuyện gần gũi (`mình` / `bạn`)?
  - Độ lệch nghe–nhìn thực tế (`max_av_drift_ms`) khi tổng hợp lời đọc từng bước?
  - Algorithm Fidelity (`AF_code`) đối chiếu AST Guard + bước chạy + đáp án checkpoint
    với thuật toán Python tham chiếu chuẩn trên toàn bộ 7 mẫu trong `TEMPLATE_REGISTRY`.
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import re
import sys
import tempfile
import types
from collections import Counter
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR / "worker") not in sys.path:
    sys.path.insert(0, str(ROOT_DIR / "worker"))

# Stub nhẹ document_chunk chỉ khi chạy ngoài container (khi không có packages-ai trong sys.path)
try:
    import document_chunk.shared.result  # type: ignore[import-not-found]
except ImportError:
    if "document_chunk" not in sys.modules:
        _dc = types.ModuleType("document_chunk")
        _dcs = types.ModuleType("document_chunk.shared")
        _dcl = types.ModuleType("document_chunk.shared.logger")
        _dcr = types.ModuleType("document_chunk.shared.result")
        _dcd = types.ModuleType("document_chunk.domain")
        _dcdp = types.ModuleType("document_chunk.domain.ports")
        _dcdpl = types.ModuleType("document_chunk.domain.ports.llm_client")

        class _NoopLogger:
            def info(self, *a, **k): pass
            def warning(self, *a, **k): pass
            def error(self, *a, **k): pass

        class _Ok:
            def __init__(self, v): self._v = v
            def is_ok(self): return True
            def is_err(self): return False
            def unwrap(self): return self._v

        class _Err:
            def __init__(self, e): self.error = e
            def is_ok(self): return False
            def is_err(self): return True

        class _LLMUsage:
            def __init__(self, **k): pass

        _dcl.get_logger = lambda name: _NoopLogger()
        _dcr.Result = object
        _dcr.Ok = _Ok
        _dcr.Err = _Err
        _dcdpl.ILLMClient = object
        _dcdpl.LLMUsage = _LLMUsage
        sys.modules.update(
            {
                "document_chunk": _dc,
                "document_chunk.shared": _dcs,
                "document_chunk.shared.logger": _dcl,
                "document_chunk.shared.result": _dcr,
                "document_chunk.domain": _dcd,
                "document_chunk.domain.ports": _dcdp,
                "document_chunk.domain.ports.llm_client": _dcdpl,
            }
        )

from worker.services.checkpoint_suggester import build_template_checkpoint  # noqa: E402
from worker.services.manim_generator import (  # noqa: E402
    TEMPLATE_REGISTRY,
    validate_manim_source_code,
)
from worker.services.manim_step_sync import (  # noqa: E402
    build_template_step_plan,
    synthesize_step_synced_audio,
)
from worker.services.tts_client import MockTtsClient  # noqa: E402

_CONVERSATIONAL_RE = re.compile(r"\b(mình|bạn)\b", re.IGNORECASE | re.UNICODE)


def _is_valid_checkpoint(cp: Any) -> bool:
    if not isinstance(cp, dict):
        return False
    question = str(cp.get("question") or "").strip()
    options = cp.get("options")
    idx = cp.get("correct_index")
    if not question or not isinstance(options, list):
        return False
    clean_opts = [str(o or "").strip() for o in options if str(o or "").strip()]
    if len(clean_opts) < 2:
        return False
    if not isinstance(idx, int) or not (0 <= idx < len(clean_opts)):
        return False
    return True


def _is_text_only_scene(scene: dict[str, Any]) -> bool:
    mode = str(scene.get("visual_mode") or "SLIDE_STATIC").strip().upper()
    if mode in ("MANIM_TEMPLATE", "MANIM_AUTO", "MANIM_CUSTOM"):
        return False
    if scene.get("manim_template") or scene.get("manim_source_code") or scene.get("video_clip_path"):
        return False
    # SLIDE_STATIC chỉ có slide_page (ảnh trang slide gốc) thì không bị coi là thẻ chữ thuần
    return not bool(scene.get("slide_page"))


def compute_pedagogical_code_metrics(
    script: dict[str, Any],
    *,
    max_av_drift_ms: float | None = None,
) -> dict[str, Any]:
    """Tính các chỉ số sư phạm kiểm trực tiếp bằng code (deterministic, 0-100)."""
    scenes = list(script.get("scenes") or [])
    n = len(scenes)
    if n == 0:
        return {
            "scene_count": 0,
            "has_predict_scene": False,
            "roles_present": [],
            "checkpoint_count": 0,
            "has_checkpoint": False,
            "text_only_scene_count": 0,
            "text_only_scene_ratio": 1.0,
            "max_words_on_screen": 0,
            "avg_words_on_screen": 0.0,
            "conversational_pronoun_ratio": 0.0,
            "max_av_drift_ms": max_av_drift_ms,
            "pedagogical_code_score": 0.0,
        }

    roles_present: list[str] = []
    checkpoint_count = 0
    text_only_count = 0
    word_counts: list[int] = []
    conv_count = 0

    for sc in scenes:
        if not isinstance(sc, dict):
            continue
        role = str(sc.get("role") or "").strip().lower()
        if role and role not in roles_present:
            roles_present.append(role)

        if _is_valid_checkpoint(sc.get("checkpoint")):
            checkpoint_count += 1

        if _is_text_only_scene(sc):
            text_only_count += 1

        title = str(sc.get("title") or "").strip()
        bullets = sc.get("bullets") or []
        on_screen_text = " ".join([title, *[str(b or "") for b in bullets]]).strip()
        word_counts.append(len(on_screen_text.split()) if on_screen_text else 0)

        narration = str(sc.get("narration") or "")
        if _CONVERSATIONAL_RE.search(narration):
            conv_count += 1

    has_predict = "predict" in roles_present
    has_checkpoint = checkpoint_count > 0
    text_only_ratio = round(text_only_count / n, 3)
    max_words = max(word_counts) if word_counts else 0
    avg_words = round(sum(word_counts) / n, 1)
    conv_ratio = round(conv_count / n, 3)

    concise_score = (
        15.0
        if max_words <= 35
        else round(15.0 * max(0.0, (75.0 - max_words) / 40.0), 2)
    )
    score = (
        (25.0 if has_predict else 0.0)
        + (25.0 if has_checkpoint else 0.0)
        + (20.0 * (1.0 - text_only_ratio))
        + concise_score
        + (15.0 * conv_ratio)
    )

    return {
        "scene_count": n,
        "has_predict_scene": has_predict,
        "roles_present": roles_present,
        "checkpoint_count": checkpoint_count,
        "has_checkpoint": has_checkpoint,
        "text_only_scene_count": text_only_count,
        "text_only_scene_ratio": text_only_ratio,
        "max_words_on_screen": max_words,
        "avg_words_on_screen": avg_words,
        "conversational_pronoun_ratio": conv_ratio,
        "max_av_drift_ms": max_av_drift_ms,
        "pedagogical_code_score": round(score, 2),
    }


def _reference_insertion_insert_index(arr: list[int], focus_pass: int = 1) -> int:
    sim = list(arr)
    target = focus_pass
    for cur in range(1, focus_pass + 1):
        key_val = sim[cur]
        w = cur - 1
        while w >= 0 and sim[w] > key_val:
            sim[w + 1] = sim[w]
            w -= 1
        sim[w + 1] = key_val
        if cur == focus_pass:
            target = w + 1
    return target


def _reference_lomuto_pivot_index(arr: list[int]) -> int:
    pivot = arr[-1]
    return sum(1 for x in arr[:-1] if x <= pivot)


def _run_coro_sync(coro: Any) -> Any:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


def verify_template_algorithm_fidelity(work_dir: Path | None = None) -> dict[str, Any]:
    """
    Kiểm chứng Algorithm Fidelity (AF) bằng code + đo đồng bộ lời–hình (max_av_drift_ms)
    trên toàn bộ 7 mẫu trong `TEMPLATE_REGISTRY` đối chiếu với thuật toán Python chuẩn.
    """
    cases: list[tuple[str, dict[str, Any]]] = [
        ("insertion_sort", {"array": [23, 78, 45, 8, 32, 56], "focus_steps": [3], "theme": "warm", "fast_forward": True}),
        ("merge_sort", {"array": [38, 27, 43, 3, 9, 82], "theme": "warm", "fast_forward": True}),
        ("selection_sort", {"array": [29, 10, 14, 37, 13, 8], "theme": "warm", "fast_forward": True}),
        ("bubble_sort", {"array": [52, 18, 41, 9, 33, 24], "theme": "warm", "fast_forward": True}),
        ("quicksort", {"array": [38, 12, 45, 7, 29, 21], "theme": "warm", "fast_forward": True}),
        ("reservoir_sampling", {"k": 5, "theme": "warm", "fast_forward": True}),
        ("mapreduce_flow", {"lines": ["spark data", "spark stream"], "theme": "warm", "fast_forward": True}),
    ]

    def _run_all(base_dir: Path) -> dict[str, Any]:
        tts = MockTtsClient()
        records: list[dict[str, Any]] = []

        for tpl_name, params in cases:
            src = TEMPLATE_REGISTRY[tpl_name](params)
            ast_res = validate_manim_source_code(src)
            steps = build_template_step_plan(tpl_name, params) or []
            cp = build_template_checkpoint(tpl_name, params)

            checks: dict[str, bool] = {
                "ast_valid": bool(ast_res.valid),
                "steps_non_empty": len(steps) >= 3,
                "checkpoint_valid": _is_valid_checkpoint(cp),
                "source_has_finish_step": "finish_step(" in src,
            }

            cp_ans = (
                str(cp["options"][cp["correct_index"]])
                if isinstance(cp, dict) and _is_valid_checkpoint(cp)
                else ""
            )
            if tpl_name == "insertion_sort":
                arr = params["array"]
                exp_idx = _reference_insertion_insert_index(arr, focus_pass=3)
                checks["ground_truth_state"] = (cp_ans == f"Vị trí [{exp_idx}]") and (str(arr) in src)
            elif tpl_name == "merge_sort":
                arr = params["array"]
                mid = len(arr) // 2
                exp_first = min(min(arr[:mid]), min(arr[mid:]))
                checks["ground_truth_state"] = (cp_ans == str(exp_first)) and (str(arr) in src)
            elif tpl_name == "selection_sort":
                arr = params["array"]
                checks["ground_truth_state"] = (cp_ans == str(min(arr))) and (str(arr) in src)
            elif tpl_name == "bubble_sort":
                arr = params["array"]
                checks["ground_truth_state"] = (cp_ans == str(max(arr))) and (str(arr) in src)
            elif tpl_name == "quicksort":
                arr = params["array"]
                exp_p = _reference_lomuto_pivot_index(arr)
                checks["ground_truth_state"] = (cp_ans == f"Vị trí [{exp_p}]") and (str(arr) in src)
            elif tpl_name == "reservoir_sampling":
                k = int(params["k"])
                checks["steps_exact_6"] = len(steps) == 6
                checks["ground_truth_state"] = (
                    (cp_ans == f"{k}/{k + 1}")
                    and ("100" in src and "1000" in src)
                    and ("n/(n+1)" in src)
                )
            elif tpl_name == "mapreduce_flow":
                lines = params["lines"]
                word_counts = Counter(w for ln in lines for w in ln.split())
                hot_word, hot_cnt = word_counts.most_common(1)[0]
                checks["steps_exact_5"] = len(steps) == 5
                checks["ground_truth_state"] = (
                    (cp_ans == f"{hot_word}: {[1] * hot_cnt}")
                    and all(w in src for w in word_counts)
                )

            passed_checks = sum(1 for v in checks.values() if v)
            af_code = round(passed_checks / len(checks), 4)

            tpl_dir = base_dir / tpl_name
            tpl_dir.mkdir(parents=True, exist_ok=True)
            out_audio = tpl_dir / f"{tpl_name}_synced.mp3"
            sync_res = _run_coro_sync(
                synthesize_step_synced_audio(
                    tts_client=tts,
                    steps=steps,
                    work_dir=str(tpl_dir / "parts"),
                    output_audio_path=str(out_audio),
                )
            )
            drift_ms = float(sync_res.max_av_drift_ms)
            sync_av_code = round(max(0.0, min(1.0, 1.0 - (drift_ms / 1000.0) / 10.0)), 4)

            records.append(
                {
                    "template": tpl_name,
                    "step_count": len(steps),
                    "total_tts_duration_sec": round(sync_res.total_duration_seconds, 2),
                    "max_av_drift_ms": round(drift_ms, 2),
                    "sync_av_code": sync_av_code,
                    "af_code": af_code,
                    "checks": checks,
                    "checkpoint_answer": cp_ans,
                }
            )

        mean_af = round(sum(r["af_code"] for r in records) / len(records), 4)
        mean_drift = round(sum(r["max_av_drift_ms"] for r in records) / len(records), 2)
        mean_sync = round(sum(r["sync_av_code"] for r in records) / len(records), 4)
        return {
            "total_templates": len(records),
            "all_ast_valid": all(r["checks"]["ast_valid"] for r in records),
            "all_checkpoints_exact": all(r["checks"]["checkpoint_valid"] and r["checks"]["ground_truth_state"] for r in records),
            "mean_af_code": mean_af,
            "mean_max_av_drift_ms": mean_drift,
            "mean_sync_av_code": mean_sync,
            "templates": records,
        }

    if work_dir is not None:
        return _run_all(work_dir)
    with tempfile.TemporaryDirectory(prefix="af_verify_") as tmp:
        return _run_all(Path(tmp))
