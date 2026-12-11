# Hướng dẫn Khảo sát Người dùng — 3 Phiên bản Đối chứng Micro-Content (*Reservoir Sampling*)

Bộ 3 bài học đối chứng (*Controlled Ablation*) trên cùng chủ đề **Reservoir Sampling (Lấy mẫu hồ chứa)** đã được tạo, render thật bằng `Edge-TTS` + `Manim v0.18.1` + `FFmpeg`, xuất bản (`PUBLISHED`) trên hệ thống web và mở công khai ra Internet qua Cloudflare Quick Tunnel với phiên học viên chỉ đọc (`sid=survey-learner`).

---

## 0. Link HTTPS Công khai gửi cho Người tham gia Khảo sát (Sẵn sàng ngay)

- **Phiên bản A — Slide tĩnh (Không Manim, Không Checkpoint):**
  https://plans-pose-loop-reservations.trycloudflare.com/learn/micro-content/61fc253a-3db6-49fe-8f73-816a483a54cd?sid=survey-learner
- **Phiên bản B — Hoạt ảnh Manim (Không Checkpoint):**
  https://plans-pose-loop-reservations.trycloudflare.com/learn/micro-content/814c490f-80f1-4130-a894-027ae5b48430?sid=survey-learner
- **Phiên bản C — Hoạt ảnh Manim + Điểm dừng Checkpoint (tự dừng ở `37.6 s`):**
  https://plans-pose-loop-reservations.trycloudflare.com/learn/micro-content/f2170818-3049-4316-8984-0c64df163163?sid=survey-learner

> **Lưu ý vận hành Tunnel:**
> - Máy tính và Docker phải **đang bật** trong suốt thời gian người dùng mở link công khai (`da-survey-tunnel` chạy nền cùng các container hệ thống).
> - Phiên `sid=survey-learner` có quyền `learner` (bị chặn khỏi `/manage/*`) và được cấu hình bỏ qua khôi phục đáp án cũ ở trình phát web (`player.tsx`), giúp mọi người khảo sát vào sau đều gặp popup Checkpoint mới nguyên ở mốc `37.6 s`.
> - Lệnh quản lý nhanh:
>   - Xem log / link hiện tại: `docker logs da-survey-tunnel`
>   - Tạm dừng tunnel sau khi khảo sát xong: `docker stop da-survey-tunnel`
>   - Xóa hẳn tunnel: `docker rm -f da-survey-tunnel`

---

## 1. Link truy cập Local (Nội bộ)

> **Lưu ý:** Nếu trình duyệt chuyển hướng về trang đăng nhập, hãy đăng nhập tại http://localhost:3001 trước rồi mở lại link bên dưới.

| Phiên bản | Đặc điểm thiết kế | Link Trình phát Học viên (`/learn`) | Link Studio Chỉnh sửa (`/manage`) |
|---|---|---|---|
| **A — Slide tĩnh (Baseline)** | 6 slide nền tối, chữ đều, không Manim, không Checkpoint | http://localhost:3001/learn/micro-content/61fc253a-3db6-49fe-8f73-816a483a54cd | http://localhost:3001/manage/micro-content/61fc253a-3db6-49fe-8f73-816a483a54cd/edit |
| **B — Manim (Không Checkpoint)** | 5 cảnh sư phạm bảng màu ấm + hoạt ảnh `reservoir_sampling` đồng bộ giọng đọc, không Checkpoint | http://localhost:3001/learn/micro-content/814c490f-80f1-4130-a894-027ae5b48430 | http://localhost:3001/manage/micro-content/814c490f-80f1-4130-a894-027ae5b48430/edit |
| **C — Manim + Điểm dừng Checkpoint** | Đầy đủ bản B + **tự động dừng video tại mốc `37.6 s`** hỏi dự đoán xác suất giữ tweet thứ 6 (`5/6`) trước khi sang cảnh Reveal Manim | http://localhost:3001/learn/micro-content/f2170818-3049-4316-8984-0c64df163163 | http://localhost:3001/manage/micro-content/f2170818-3049-4316-8984-0c64df163163/edit |

---

## 2. Danh sách file MP4 & Phụ đề WebVTT đã xuất sẵn

Tất cả các file nằm tại thư mục [D:\DATN\DA\exports\survey_reservoir](file:///D:/DATN/DA/exports/survey_reservoir):

| File Video MP4 | Phụ đề `.vtt` | Thời lượng | Dung lượng MP4 | Mốc Checkpoint |
|---|---|---|---|---|
| [A_reservoir_slide_only.mp4](file:///D:/DATN/DA/exports/survey_reservoir/A_reservoir_slide_only.mp4) | [A_reservoir_slide_only.vtt](file:///D:/DATN/DA/exports/survey_reservoir/A_reservoir_slide_only.vtt) | `49.45 s` (`49,446 ms`) | `1,196,468 bytes` (`~1.14 MB`) | Không có |
| [B_reservoir_manim_only.mp4](file:///D:/DATN/DA/exports/survey_reservoir/B_reservoir_manim_only.mp4) | [B_reservoir_manim_only.vtt](file:///D:/DATN/DA/exports/survey_reservoir/B_reservoir_manim_only.vtt) | `101.68 s` (`101,678 ms`) | `3,079,537 bytes` (`~2.94 MB`) | Không có |
| [C_reservoir_manim_checkpoint.mp4](file:///D:/DATN/DA/exports/survey_reservoir/C_reservoir_manim_checkpoint.mp4) | [C_reservoir_manim_checkpoint.vtt](file:///D:/DATN/DA/exports/survey_reservoir/C_reservoir_manim_checkpoint.vtt) | `105.98 s` (`105,983 ms`) | `3,211,043 bytes` (`~3.06 MB`) | Cảnh 3 (*"Tweet thứ 6 gõ cửa hộp 5 ô"*, `23.16 s – 37.60 s`, dừng tại `37.60 s`, đáp án `5/6`) |

Thông số đầy đủ dạng JSON xem tại [survey_units_manifest.json](file:///D:/DATN/DA/exports/survey_reservoir/survey_units_manifest.json).

---

## 3. Tạo Google Form tự động trong 5 giây

File script chuẩn đã tạo sẵn tại [create_google_form.gs](file:///D:/DATN/DA/exports/survey_reservoir/create_google_form.gs).

### Các bước thực hiện
1. Mở https://script.google.com và bấm **New project** (Dự án mới).
2. Xóa toàn bộ code mặc định trong `Code.gs`, sao chép & dán nội dung của [create_google_form.gs](file:///D:/DATN/DA/exports/survey_reservoir/create_google_form.gs) vào và bấm `Ctrl+S` để lưu.
3. Trên thanh công cụ, chọn hàm **`createMicroContentSurveyForm`** rồi bấm **Run** (lần đầu bấm **Review permissions** → chọn tài khoản Google → **Allow**).
4. Xem **Execution Log** ở bên dưới để lấy:
   - **Edit URL**: Mở trang chỉnh sửa Google Form.
   - **Published URL**: Link gửi cho sinh viên / người tham gia khảo sát.

### Gắn 3 video vào Form khi gửi online
- **Cách 1 (Khuyên dùng cho khảo sát từ xa):** Upload 3 file `.mp4` ở Bảng mục 2 lên YouTube ở chế độ **Không công khai (Unlisted)**, sau đó trong trang chỉnh sửa Google Form bấm nút **Add video (Thêm video)** ngay dưới tiêu đề Phần 2 (Video A), Phần 3 (Video B), và Phần 4 (Video C).
- **Cách 2 (Khảo sát trực tiếp / Demo qua tunnel):** Dán thẳng 3 link `/learn/micro-content/...` vào chỗ đánh dấu `👉 [DÁN LINK ...]` ở mỗi phần để người khảo sát bấm xem phụ đề WebVTT và tương tác trực tiếp với màn hình **tự dừng Checkpoint tại `37.6 s`** ở Phiên bản C (hoặc dùng kết hợp: Video C vừa xem web vừa thử trải nghiệm dừng thật, còn nếu gửi online không mở được local thì người khảo sát vẫn trả lời được câu hỏi Checkpoint giả lập ngay trong Phần 4 của Form).
