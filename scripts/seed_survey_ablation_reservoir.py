#!/usr/bin/env python3
r"""
Seed, render, publish, and export 3 controlled-ablation Micro-Content units
on Reservoir Sampling for the user evaluation survey:
  - Unit A: Slide-Only Baseline (BEFORE_SCRIPT: 6 static slides, no Manim, no checkpoint)
  - Unit B: Hybrid Manim without Checkpoint (AFTER_SCRIPT copy without checkpoint & recap quiz prompt)
  - Unit C: Hybrid Manim + Interactive Prediction Checkpoint (full AFTER_SCRIPT)

Usage:
  python scripts/seed_survey_ablation_reservoir.py
  python scripts/seed_survey_ablation_reservoir.py --wait-and-export D:\DATN\DA\exports\survey_reservoir
  python scripts/seed_survey_ablation_reservoir.py --force-rerender --wait-and-export D:\DATN\DA\exports\survey_reservoir
"""
from __future__ import annotations

import argparse
import base64
import copy
import json
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "scripts"))

from seed_reservoir_demo import (  # noqa: E402
    AFTER_SCRIPT,
    BEFORE_SCRIPT,
    COURSE_ID,
    CREATOR_ID,
)

POSTGRES_CONTAINER = "da-postgres-1"
MINIO_CONTAINER = "da-minio-1"
WEB_BASE_URL = "http://localhost:3001"


def _build_unit_scripts() -> list[dict[str, Any]]:
    script_a = copy.deepcopy(BEFORE_SCRIPT)

    script_b = copy.deepcopy(AFTER_SCRIPT)
    for scene in script_b.get("scenes", []):
        scene.pop("checkpoint", None)
        if scene.get("role") == "predict":
            scene["narration"] = (
                "Vậy với Reservoir Sampling, năm tweet đầu tiên mình giữ hết vào hộp. "
                "Khi tweet thứ sáu chạy tới, ta giữ nó với xác suất bao nhiêu để mọi tweet vẫn công bằng? "
                "Hãy cùng xem phần minh họa ngay sau đây."
            )
        if scene.get("role") == "recap":
            scene["narration"] = (
                "Chốt lại một câu nhé: giữ hết s phần tử đầu, phần tử thứ n giữ với xác suất "
                "s trên n và thay ngẫu nhiên một ô cũ."
            )

    script_c = copy.deepcopy(AFTER_SCRIPT)

    return [
        {
            "key": "A",
            "title": "[Khảo sát A] Reservoir Sampling — Slide tĩnh (Không Manim)",
            "description": (
                "Phiên bản đối chứng A cho khảo sát người dùng: 6 slide tĩnh nền tối, "
                "không hoạt ảnh Manim, không điểm dừng checkpoint."
            ),
            "ai_prompt": "Khảo sát đối chứng A — Slide tĩnh Reservoir Sampling (Baseline)",
            "script": script_a,
            "mp4_name": "A_reservoir_slide_only.mp4",
            "vtt_name": "A_reservoir_slide_only.vtt",
        },
        {
            "key": "B",
            "title": "[Khảo sát B] Reservoir Sampling — Hoạt ảnh Manim (Không Checkpoint)",
            "description": (
                "Phiên bản đối chứng B cho khảo sát người dùng: 5 cảnh sư phạm bảng màu ấm "
                "kèm hoạt ảnh Manim đồng bộ giọng đọc, không điểm dừng checkpoint."
            ),
            "ai_prompt": "Khảo sát đối chứng B — Hybrid Manim Reservoir Sampling (Không Checkpoint)",
            "script": script_b,
            "mp4_name": "B_reservoir_manim_only.mp4",
            "vtt_name": "B_reservoir_manim_only.vtt",
        },
        {
            "key": "C",
            "title": "[Khảo sát C] Reservoir Sampling — Hoạt ảnh Manim + Điểm dừng Checkpoint",
            "description": (
                "Phiên bản đầy đủ C cho khảo sát người dùng: 5 cảnh sư phạm bảng màu ấm, "
                "hoạt ảnh Manim đồng bộ giọng đọc và điểm dừng dự đoán Checkpoint 5/6."
            ),
            "ai_prompt": "Khảo sát đối chứng C — Hybrid Manim + Checkpoint Reservoir Sampling",
            "script": script_c,
            "mp4_name": "C_reservoir_manim_checkpoint.mp4",
            "vtt_name": "C_reservoir_manim_checkpoint.vtt",
        },
    ]


def _psql(sql: str, *, tuples_only: bool = True) -> str:
    cmd = [
        "docker",
        "exec",
        "-i",
        POSTGRES_CONTAINER,
        "psql",
        "-U",
        "postgres",
        "-d",
        "chunking",
    ]
    if tuples_only:
        cmd.append("-tAc")
    else:
        cmd.extend(["-v", "ON_ERROR_STOP=1", "-c"])
    cmd.append(sql)
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
    if proc.returncode != 0:
        raise RuntimeError(f"psql failed ({proc.returncode}): {proc.stderr.strip()}")
    return proc.stdout.strip()


def _b64_utf8(text: str) -> str:
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


def _find_existing_unit(title: str) -> dict[str, Any] | None:
    title_b64 = _b64_utf8(title)
    sql = (
        "SELECT json_build_object("
        "'micro_content_id', mc.micro_content_id, "
        "'video_asset_id', mc.video_asset_id, "
        "'video_status', mc.video_status, "
        "'status', mc.status, "
        "'video_object_key', mc.video_object_key, "
        "'video_duration_ms', mc.video_duration_ms, "
        "'video_size_bytes', mc.video_size_bytes, "
        "'vtt_subtitles_key', va.vtt_subtitles_key, "
        "'scene_timeline', va.scene_timeline"
        ")::text "
        "FROM micro_contents mc "
        "LEFT JOIN video_assets va ON va.asset_id = mc.video_asset_id "
        f"WHERE mc.course_id = '{COURSE_ID}' "
        f"AND mc.title = convert_from(decode('{title_b64}', 'base64'), 'UTF8') "
        "AND mc.deleted_at IS NULL "
        "ORDER BY mc.created_at DESC LIMIT 1;"
    )
    out = _psql(sql, tuples_only=True)
    if not out:
        return None
    return json.loads(out)


def _seed_and_enqueue_unit(spec: dict[str, Any], *, force_rerender: bool) -> dict[str, Any]:
    existing = _find_existing_unit(spec["title"])
    if existing and existing.get("video_status") == "READY" and existing.get("video_asset_id") and not force_rerender:
        if existing.get("status") != "PUBLISHED":
            _psql(
                f"UPDATE micro_contents SET status = 'PUBLISHED', updated_at = now() "
                f"WHERE micro_content_id = '{existing['micro_content_id']}';",
                tuples_only=False,
            )
            existing["status"] = "PUBLISHED"
        print(f"[{spec['key']}] Reusing existing READY unit {existing['micro_content_id']}")
        return {
            "key": spec["key"],
            "title": spec["title"],
            "micro_content_id": existing["micro_content_id"],
            "asset_id": existing["video_asset_id"],
            "mp4_name": spec["mp4_name"],
            "vtt_name": spec["vtt_name"],
        }

    mc_id = existing["micro_content_id"] if existing else str(uuid.uuid4())
    asset_id = str(uuid.uuid4())
    render_id = str(uuid.uuid4())

    title_b64 = _b64_utf8(spec["title"])
    desc_b64 = _b64_utf8(spec["description"])
    prompt_b64 = _b64_utf8(spec["ai_prompt"])
    script_b64 = _b64_utf8(json.dumps(spec["script"], ensure_ascii=False))

    outbox_payload = {
        "micro_content_id": mc_id,
        "course_id": COURSE_ID,
        "asset_id": asset_id,
        "render_id": render_id,
        "script": spec["script"],
    }
    payload_b64 = _b64_utf8(json.dumps(outbox_payload, ensure_ascii=False))

    if existing:
        mc_stmt = (
            "UPDATE micro_contents SET "
            f"description = convert_from(decode('{desc_b64}', 'base64'), 'UTF8'), "
            "video_source = 'AI', "
            "video_status = 'PROCESSING', "
            "video_error = NULL, "
            f"video_asset_id = '{asset_id}', "
            f"ai_prompt = convert_from(decode('{prompt_b64}', 'base64'), 'UTF8'), "
            f"ai_script = convert_from(decode('{script_b64}', 'base64'), 'UTF8')::jsonb, "
            "script_status = 'READY', "
            "status = 'PUBLISHED', "
            "updated_at = now() "
            f"WHERE micro_content_id = '{mc_id}';"
        )
    else:
        mc_stmt = (
            "INSERT INTO micro_contents ("
            "micro_content_id, course_id, title, description, video_source, video_status, "
            "video_asset_id, ai_prompt, ai_script, script_status, status, created_by"
            ") VALUES ("
            f"'{mc_id}', '{COURSE_ID}', "
            f"convert_from(decode('{title_b64}', 'base64'), 'UTF8'), "
            f"convert_from(decode('{desc_b64}', 'base64'), 'UTF8'), "
            "'AI', 'PROCESSING', "
            f"'{asset_id}', "
            f"convert_from(decode('{prompt_b64}', 'base64'), 'UTF8'), "
            f"convert_from(decode('{script_b64}', 'base64'), 'UTF8')::jsonb, "
            f"'READY', 'PUBLISHED', '{CREATOR_ID}'"
            ");"
        )

    asset_stmt = (
        "INSERT INTO video_assets ("
        "asset_id, title, description, source_type, status, transcript_status, "
        "visibility, ai_prompt, ai_script, ai_render_id, owner_id, course_id, usage_count"
        ") VALUES ("
        f"'{asset_id}', "
        f"convert_from(decode('{title_b64}', 'base64'), 'UTF8'), "
        f"convert_from(decode('{desc_b64}', 'base64'), 'UTF8'), "
        "'AI_STUDIO', 'PROCESSING', 'PENDING', 'COURSE', "
        f"convert_from(decode('{prompt_b64}', 'base64'), 'UTF8'), "
        f"convert_from(decode('{script_b64}', 'base64'), 'UTF8')::jsonb, "
        f"'{render_id}', '{CREATOR_ID}', '{COURSE_ID}', 1"
        ");"
    )

    outbox_stmt = (
        "INSERT INTO outbox_events ("
        "event_type, aggregate_type, aggregate_id, payload, status"
        ") VALUES ("
        "'MICRO_CONTENT_RENDER_REQUESTED', 'micro_content', "
        f"'{mc_id}', "
        f"convert_from(decode('{payload_b64}', 'base64'), 'UTF8')::jsonb, "
        "'PENDING'"
        ");"
    )

    tx_sql = "BEGIN; " + asset_stmt + " " + mc_stmt + " " + outbox_stmt + " COMMIT;"
    _psql(tx_sql, tuples_only=False)
    print(f"[{spec['key']}] Seeded & enqueued render: mc_id={mc_id}, asset_id={asset_id}, render_id={render_id}")
    return {
        "key": spec["key"],
        "title": spec["title"],
        "micro_content_id": mc_id,
        "asset_id": asset_id,
        "render_id": render_id,
        "mp4_name": spec["mp4_name"],
        "vtt_name": spec["vtt_name"],
    }


def _fetch_unit_state(mc_id: str) -> dict[str, Any]:
    sql = (
        "SELECT json_build_object("
        "'micro_content_id', mc.micro_content_id, "
        "'title', mc.title, "
        "'status', mc.status, "
        "'video_status', mc.video_status, "
        "'video_error', mc.video_error, "
        "'video_object_key', mc.video_object_key, "
        "'video_duration_ms', mc.video_duration_ms, "
        "'video_size_bytes', mc.video_size_bytes, "
        "'asset_id', va.asset_id, "
        "'asset_status', va.status, "
        "'vtt_subtitles_key', va.vtt_subtitles_key, "
        "'scene_timeline', va.scene_timeline"
        ")::text "
        "FROM micro_contents mc "
        "LEFT JOIN video_assets va ON va.asset_id = mc.video_asset_id "
        f"WHERE mc.micro_content_id = '{mc_id}';"
    )
    out = _psql(sql, tuples_only=True)
    return json.loads(out)


def _wait_until_ready(seeded: list[dict[str, Any]], timeout_sec: int = 600) -> list[dict[str, Any]]:
    deadline = time.monotonic() + timeout_sec
    last_summary = ""
    while time.monotonic() < deadline:
        states = [_fetch_unit_state(item["micro_content_id"]) for item in seeded]
        summary = ", ".join(f"{item['key']}:{st.get('video_status')}" for item, st in zip(seeded, states))
        if summary != last_summary:
            print(f"[wait] {summary}")
            last_summary = summary

        failed = [
            (item["key"], st.get("video_error"))
            for item, st in zip(seeded, states)
            if st.get("video_status") == "FAILED"
        ]
        if failed:
            raise RuntimeError(f"One or more renders FAILED: {failed}")

        if all(st.get("video_status") == "READY" for st in states):
            return states

        time.sleep(4)
    raise TimeoutError(f"Timed out after {timeout_sec}s waiting for survey renders: {last_summary}")


def _minio_download(object_key: str, dest_path: Path) -> None:
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_remote = f"/tmp/export_{uuid.uuid4().hex}"
    py_fetch = (
        "import os; from minio import Minio; "
        "ep = os.environ.get('MINIO__ENDPOINT', 'minio:9000'); "
        "ak = os.environ.get('MINIO__ACCESS_KEY', 'minioadmin'); "
        "sk = os.environ.get('MINIO__SECRET_KEY', 'minioadmin'); "
        "sec = os.environ.get('MINIO__SECURE', 'false').lower() in ('1', 'true', 'yes'); "
        "bk = os.environ.get('MINIO__BUCKET_NAME', 'documents'); "
        "c = Minio(ep, access_key=ak, secret_key=sk, secure=sec); "
        f"c.fget_object(bk, {object_key!r}, {tmp_remote!r})"
    )
    proc = subprocess.run(
        ["docker", "exec", "da-micro-content-video-worker-1", "/app/worker/.venv/bin/python3", "-c", py_fetch],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"MinIO download failed for {object_key}: {proc.stderr.strip()}")
    try:
        subprocess.run(
            ["docker", "cp", f"da-micro-content-video-worker-1:{tmp_remote}", str(dest_path)],
            check=True,
            capture_output=True,
            text=True,
        )
    finally:
        subprocess.run(
            ["docker", "exec", "da-micro-content-video-worker-1", "rm", "-f", tmp_remote],
            capture_output=True,
            text=True,
        )


def _extract_checkpoint_info(state: dict[str, Any]) -> dict[str, Any] | None:
    timeline = state.get("scene_timeline")
    if not isinstance(timeline, list):
        return None
    for entry in timeline:
        if isinstance(entry, dict) and isinstance(entry.get("checkpoint"), dict):
            return {
                "scene_index": entry.get("scene_index"),
                "title": entry.get("title"),
                "start_ms": entry.get("start_ms"),
                "end_ms": entry.get("end_ms"),
                "checkpoint": entry.get("checkpoint"),
            }
    return None


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Seed, render, publish, and export 3 ablation Micro-Content units on Reservoir Sampling."
    )
    parser.add_argument(
        "--wait-and-export",
        type=Path,
        default=None,
        help="Wait until all 3 units reach READY and export MP4/VTT + manifest into this directory.",
    )
    parser.add_argument(
        "--force-rerender",
        action="store_true",
        help="Re-enqueue rendering even if a matching READY unit already exists.",
    )
    parser.add_argument(
        "--timeout-sec",
        type=int,
        default=600,
        help="Maximum wait time in seconds (default: 600).",
    )
    args = parser.parse_args()

    specs = _build_unit_scripts()
    seeded = [_seed_and_enqueue_unit(spec, force_rerender=args.force_rerender) for spec in specs]

    if args.wait_and_export is None:
        return

    states = _wait_until_ready(seeded, timeout_sec=args.timeout_sec)

    export_dir: Path = args.wait_and_export.resolve()
    export_dir.mkdir(parents=True, exist_ok=True)

    manifest_units: list[dict[str, Any]] = []
    for item, state in zip(seeded, states):
        if item["key"] in ("B", "C") and state.get("video_error"):
            raise RuntimeError(
                f"Unit {item['key']} triggered fallback or warning ({state.get('video_error')}); "
                "Manim render did not succeed cleanly!"
            )

        mp4_key = state.get("video_object_key")
        vtt_key = state.get("vtt_subtitles_key")
        if not mp4_key:
            raise RuntimeError(f"Unit {item['key']} missing video_object_key")

        mp4_path = export_dir / item["mp4_name"]
        _minio_download(mp4_key, mp4_path)

        vtt_path_str: str | None = None
        if vtt_key:
            vtt_path = export_dir / item["vtt_name"]
            _minio_download(vtt_key, vtt_path)
            vtt_path_str = str(vtt_path)

        cp_info = _extract_checkpoint_info(state)
        if item["key"] == "C" and cp_info is None:
            raise RuntimeError("Unit C rendered READY but scene_timeline has no checkpoint!")

        mc_id = item["micro_content_id"]
        manifest_units.append(
            {
                "key": item["key"],
                "title": item["title"],
                "micro_content_id": mc_id,
                "asset_id": state.get("asset_id"),
                "status": state.get("status"),
                "video_status": state.get("video_status"),
                "duration_ms": state.get("video_duration_ms"),
                "size_bytes": state.get("video_size_bytes"),
                "mp4_object_key": mp4_key,
                "vtt_object_key": vtt_key,
                "exported_mp4": str(mp4_path),
                "exported_vtt": vtt_path_str,
                "learn_url": f"{WEB_BASE_URL}/learn/micro-content/{mc_id}",
                "edit_url": f"{WEB_BASE_URL}/manage/micro-content/{mc_id}/edit",
                "checkpoint_info": cp_info,
            }
        )

    manifest_path = export_dir / "survey_units_manifest.json"
    manifest_path.write_text(
        json.dumps({"course_id": COURSE_ID, "units": manifest_units}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"Exported all 3 survey units + manifest to {manifest_path}")


if __name__ == "__main__":
    main()
