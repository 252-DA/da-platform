"""
Kịch bản Demo Chặng 3 (Before / After) cho chủ đề Reservoir Sampling (Big Data):
- BEFORE_SCRIPT: 6 thẻ chữ tĩnh nền tối, giọng đọc đều, không câu hỏi dự đoán.
- AFTER_SCRIPT : Kịch bản 6 cảnh chuẩn 7 thay đổi sư phạm (hook -> explain -> predict + checkpoint 5/6
                 -> reveal dùng mẫu Manim 'reservoir_sampling' đồng bộ lời-hình -> explain -> recap),
                 giọng trò chuyện 'mình'/'bạn', bảng màu ấm, nhịp điểm nhấn.

Chạy:
  python scripts/seed_reservoir_demo.py                # In đối chiếu Before / After ra stdout
  python scripts/seed_reservoir_demo.py --seed-local-db  # Chèn (idempotent) bài Demo vào DB local
"""
from __future__ import annotations

import argparse
import json
import subprocess
import uuid

COURSE_ID = "01a1f94a-71e6-7c70-97a8-eade510d71d2"
CREATOR_ID = "01a1f94a-71d0-743d-a8e5-74c456b01f70"
DEMO_TITLE = "Reservoir Sampling — Luồng & Hộp (Demo Chặng 3)"

BEFORE_SCRIPT: dict = {
    "theme": "dark",
    "voice": "vi-VN-HoaiMyNeural",
    "scenes": [
        {
            "title": "Làm sao xử lý luồng?",
            "bullets": [
                "Luồng dữ liệu liên tục không lưu toàn bộ được",
                "Cần chọn cách xử lý phù hợp với giới hạn bộ nhớ",
            ],
            "narration": "Làm sao để xử lý luồng dữ liệu khi không thể lưu toàn bộ vào bộ nhớ chính. Chúng ta cần một thuật toán chọn mẫu phù hợp với giới hạn bộ nhớ.",
            "visual_mode": "SLIDE_STATIC",
        },
        {
            "title": "Các nhóm thuật toán",
            "bullets": ["Sampling: tạo mẫu nhỏ đại diện", "Filtering & Counting distinct"],
            "narration": "Có ba nhóm thuật toán chính cho luồng dữ liệu là lấy mẫu, lọc phần tử và đếm số phần tử phân biệt.",
            "visual_mode": "SLIDE_STATIC",
        },
        {
            "title": "Lấy mẫu theo tỉ lệ cố định",
            "bullets": ["Fixed-proportion: lấy 1 trong 10", "Dùng hàm băm chia 10 ngăn"],
            "narration": "Kỹ thuật đầu tiên là lấy mẫu theo tỉ lệ cố định bằng cách dùng hàm băm chia đều vào 10 ngăn và giữ lại ngăn số 0.",
            "visual_mode": "SLIDE_STATIC",
        },
        {
            "title": "Reservoir sampling: hộp cố định",
            "bullets": ["Lưu s phần tử đầu tiên", "Phần tử thứ n giữ với xác suất s/n"],
            "narration": "Kỹ thuật thứ hai là Reservoir sampling giữ kích thước cố định bằng cách lưu s phần tử đầu rồi giữ phần tử thứ n với xác suất s trên n.",
            "visual_mode": "SLIDE_STATIC",
        },
        {
            "title": "Vì sao cho mẫu đúng?",
            "bullets": ["Giả thiết quy nạp s/n", "Sống sót với xác suất n/(n+1)"],
            "narration": "Theo giả thiết quy nạp ở bước n mỗi phần tử nằm trong hộp với xác suất s trên n và sống sót qua bước n cộng 1 với xác suất n trên n cộng 1.",
            "visual_mode": "SLIDE_STATIC",
        },
        {
            "title": "Tóm lại",
            "bullets": ["Fixed-proportion theo tỉ lệ", "Reservoir sampling giữ mẫu cố định"],
            "narration": "Tóm lại chúng ta có hai kỹ thuật lấy mẫu trên luồng tùy vào bài toán cần giữ tỉ lệ hay giữ kích thước hộp cố định.",
            "visual_mode": "SLIDE_STATIC",
        },
    ],
}

AFTER_SCRIPT: dict = {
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


def seed_local_db() -> str:
    check_sql = (
        "SELECT micro_content_id FROM micro_contents "
        f"WHERE course_id = '{COURSE_ID}' AND title = '{DEMO_TITLE}' AND deleted_at IS NULL LIMIT 1;"
    )
    existing = subprocess.run(
        ["docker", "exec", "-i", "da-postgres-1", "psql", "-U", "postgres", "-d", "chunking", "-tAc", check_sql],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    if existing:
        return existing

    mc_id = str(uuid.uuid4())
    script_json = json.dumps(AFTER_SCRIPT, ensure_ascii=False).replace("'", "''")
    insert_sql = (
        "INSERT INTO micro_contents "
        "(micro_content_id, course_id, title, description, video_source, video_status, "
        "ai_prompt, ai_script, script_status, status, created_by) VALUES ("
        f"'{mc_id}', '{COURSE_ID}', '{DEMO_TITLE}', "
        "'Video đối chiếu Chặng 3 (Before/After) theo 7 thay đổi sư phạm với mẫu Reservoir Sampling Luồng & Hộp.', "
        "'AI', 'NONE', 'Minh họa trực quan Reservoir Sampling Luồng & Hộp theo mạch Hook-Predict-Reveal-Explain-Recap', "
        f"'{script_json}'::jsonb, 'READY', 'DRAFT', '{CREATOR_ID}');"
    )
    subprocess.run(
        ["docker", "exec", "-i", "da-postgres-1", "psql", "-U", "postgres", "-d", "chunking", "-c", insert_sql],
        capture_output=True,
        text=True,
        check=True,
    )
    return mc_id


def main() -> None:
    parser = argparse.ArgumentParser(description="Before/After Demo Script cho Reservoir Sampling (Chặng 3)")
    parser.add_argument("--seed-local-db", action="store_true", help="Chèn bài Demo vào PostgreSQL local nếu chưa có")
    args = parser.parse_args()

    if args.seed_local_db:
        mc_id = seed_local_db()
        print(f"DEMO_MICRO_CONTENT_ID={mc_id}")
        print(f"EDIT_URL=http://localhost:3001/manage/micro-content/{mc_id}/edit?tab=video&sid=local-dev")
        return

    print("=== BEFORE (6 cảnh thẻ chữ tĩnh) ===")
    for i, sc in enumerate(BEFORE_SCRIPT["scenes"]):
        print(f"  [{i + 1}] {sc['title']} | visual={sc['visual_mode']}")
    print("\n=== AFTER (5 cảnh sư phạm Hook -> Explain -> Predict(Checkpoint) -> Reveal(Manim) -> Recap) ===")
    for i, sc in enumerate(AFTER_SCRIPT["scenes"]):
        extra = f" | template={sc['manim_template']}" if sc.get("manim_template") else ""
        cp = " | +checkpoint" if sc.get("checkpoint") else ""
        print(f"  [{i + 1}] role={sc.get('role')} | {sc['title']}{extra}{cp}")


if __name__ == "__main__":
    main()
