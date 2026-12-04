# BÁO CÁO KỸ THUẬT PHỤC VỤ BẢO VỆ HỘI ĐỒNG: QUY TRÌNH LẬP CHỈ MỤC TÀI LIỆU VÀ PHÂN TÁCH SLIDE BÀI GIẢNG THÀNH CÁC BÀI HỌC VI MÔ (MICRO-CONTENT)

> **Phạm vi tài liệu**: Mô tả toàn bộ luồng dữ liệu, kiến trúc tách biệt trách nhiệm, thuật toán phân đoạn lai (*Hybrid LLM + Deterministic Guardrails*) và cơ chế bảo toàn bản nháp khi biến một tệp slide/PDF được giảng viên tải lên thành các bài học vi mô (*Micro-Content*).  
> **Các phân hệ tham gia**: `web` (Next.js App Router & BFF), `core-api` (NestJS + Prisma + BullMQ + Transactional Outbox), `worker` (`document-worker`, `enrichment-worker`, `content-generation-worker`), PostgreSQL, MinIO và Qdrant.  
> **Tài liệu liên quan**: [Báo cáo tổng kết Micro-Content Lai & Khung Đánh giá 3 chiều](bao-cao-tong-ket-micro-content-manim-hybrid.md) · [Kế hoạch Video Micro-Content](ke-hoach-video-micro-content.md) · [Thiết kế lại Chunking](chunking-redesign.md)

---

## 1. Bối cảnh Nghiệp vụ & Cơ sở Sư phạm

Khi giảng viên tải lên một bộ slide bài giảng hoàn chỉnh (thường dài 30–80 trang bao gồm trang bìa, mục lục, nhiều tiểu mục kiến thức, hình minh họa và trang cảm ơn), hệ thống **không tạo ngay một video dài cho cả tệp** và cũng **không cắt cứng theo số trang cố định** (ví dụ cứ 5 trang thành một bài). Việc tách nội dung phải giải quyết đồng thời 4 bài toán nghiệp vụ – sư phạm:

1. **Đúng dung lượng nhận thức của Micro-Learning (1,5–4 phút/bài)**: Mỗi Micro-Content cần tương ứng với một đơn vị kiến thức độc lập, đủ ý (khoảng `1.000–2.500` ký tự nội dung gốc). Nếu cắt quá nhỏ, người học bị phân mảnh mạch tư duy và video bị hụt ý; nếu gộp quá dài, bài học mất tính vi mô.
2. **Gắn kết chặt chẽ với Chuẩn đầu ra lá (*Leaf Learning Outcome — LO*)**: Hệ thống đào tạo dựa trên chuẩn đầu ra (OBE). Mỗi Micro-Content phải ánh xạ tới đúng một **LO lá** cụ thể thay vì gán chung chung cho cả chương.
3. **Bền vững trước đặc thù của slide bài giảng thực tế**: Slide đại học thường có nhiều trang hầu như chỉ chứa hình ảnh, sơ đồ thuật toán hoặc công thức, ít văn bản thuần; đồng thời có các trang thủ tục (*boilerplate*) như trang bìa, mục lục, cảm ơn/hỏi đáp. Bộ tách phải **giữ nguyên mạch số trang `1..N`** kể cả trang ít chữ và **loại bỏ trang thủ tục**.
4. **Mô hình *Human-in-the-Loop* (Giảng viên làm chủ quyết định)**: Quá trình tách từ file upload được tách khỏi quá trình sinh kịch bản/render video tốn kém. AI chỉ đóng vai trò đề xuất dàn ý nháp (`DRAFT`), giảng viên toàn quyền sửa tiêu đề, điều chỉnh dải trang `page_from..page_to`, đổi LO trước khi kích hoạt sinh kịch bản và video.

---

## 2. Kiến trúc Tổng thể Đầu–Cuối & Phân định Ranh giới Dữ liệu

Toàn bộ luồng từ lúc chọn tệp trên trình duyệt đến khi hình thành các bài Micro-Content nháp đi qua **4 giai đoạn bất đồng bộ**, tuân thủ nguyên tắc **Single Writer / Event-Driven Result**: các worker Python chỉ tính toán và phát sự kiện kết quả (`DOCUMENT_PROCESSING_RESULT`, `CONTENT_GENERATION_RESULT`), tuyệt đối **không tự ý ghi vào các bảng nghiệp vụ lõi** (`documents`, `micro_contents`), mọi cập nhật trạng thái đều đi qua handler giao dịch tập trung tại `core-api`.

```mermaid
flowchart TD
    U["Giảng viên trên Web UI"] --> Up1["1. Xin URL upload qua DocumentService.createUploadSession"]
    Up1 --> MinIO[("MinIO Object Storage")]
    U --> Up2["2. Xác nhận upload qua confirmUpload"]
    Up2 --> DB_Doc[("PostgreSQL: documents status=QUEUED")]
    Up2 --> Q_Doc["BullMQ: process_document"]

    Q_Doc --> W_Doc["document-worker: RunPipelineUseCase"]
    W_Doc --> CorePipe["PipelineCore: Parse theo trang, Chunk, Embed"]
    CorePipe --> Qdrant[("Qdrant Vector Store")]
    CorePipe --> DB_Chunks[("PostgreSQL: chunks có page_number, heading_path")]
    W_Doc --> MapLO["_map_chunks_to_los_best_effort -> chunk_lo_mappings"]
    W_Doc --> Enrich["enrichment-worker: Làm giàu ngữ nghĩa tài liệu"]

    U2["Giảng viên trên /manage/micro-content"] --> ReqOut["3. Bấm Đề xuất tách slide -> requestOutline"]
    ReqOut --> Outbox[("PostgreSQL: content_generation_requests + outbox_events")]
    Outbox --> W_Gen["content-generation-worker: GenerateMicroOutlineUseCase"]

    W_Gen --> StepA["3.1 Chuẩn hóa trang 1..N và gắn cờ boilerplate"]
    StepA --> StepB["3.2 Tuyển chọn LO lá và ưu tiên LO cùng chương"]
    StepB --> StepC["3.3 LLM phân đoạn theo schema JSON _OutlinePayload"]
    StepC --> StepD["3.4 Hậu xử lý tất định và gộp đoạn thưa chữ"]
    StepD --> ResEvt["Phát sự kiện CONTENT_GENERATION_RESULT"]

    ResEvt --> Handler["core-api: ContentGenerationResultHandler.applyMicroOutline"]
    Handler --> DB_MC[("PostgreSQL: Tạo các bản nháp micro_contents status=DRAFT")]
    DB_MC --> Poll["Web UI polling mỗi 3 giây: Xem, sửa dải trang/LO, sinh kịch bản"]
```

### Bảng Phân định Trách nhiệm & Tệp Hiện thực

| Giai đoạn | Thành phần / Lớp / Hàm chính | Vai trò trong quy trình | Tệp mã nguồn hiện thực |
| :--- | :--- | :--- | :--- |
| **1. Upload & Lập chỉ mục** | `DocumentService.createUploadSession`, `confirmUpload` | Cấp presigned URL lên MinIO, tăng `processing_generation`, đẩy job `process_document`. | `core-api/src/modules/document/document.service.ts` |
| **1. Upload & Lập chỉ mục** | `RunPipelineUseCase.execute`, `PipelineCore.run` | Parse PDF/slide theo từng trang, tạo `chunks`, tính embedding, map LO và kích hoạt enrichment. | `worker/worker/use_cases/run_pipeline.py` |
| **2. Yêu cầu tách đề cương** | `MicroContentService.requestOutline` | Kiểm tra quyền `MC_STAFF_ROLES`, kiểm tra `role = lecture` và `chunks > 0`, chống gửi trùng, ghi `outbox_events`. | `core-api/src/modules/micro-content/services/micro-content.service.ts` |
| **3. Thuật toán tách trang** | `GenerateMicroOutlineUseCase.execute` | Chuẩn hóa dải trang `1..N`, lấy LO lá, gọi LLM theo JSON schema, chạy hậu xử lý và ghi log telemetry. | `worker/worker/use_cases/generate_micro_outline.py` |
| **3. Thuật toán tách trang** | `outline_suggestion` | Tạo prompt sư phạm yêu cầu gộp 3–10 trang/bài, bỏ bìa/cảm ơn, gắn đúng 1 `suggested_lo_id`. | `worker/worker/prompts/micro_content.py` |
| **4. Lưu bản nháp & Duyệt UI** | `ContentGenerationResultHandler.applyMicroOutline` | Khóa dòng request, bảo toàn các bài đã chỉnh/sinh kịch bản, xóa mềm nháp cũ chưa đụng, tạo mới `micro_contents`. | `core-api/src/modules/content-generation/handlers/content-generation-result.handler.ts` |
| **4. Lưu bản nháp & Duyệt UI** | `ManageMicroContentClient` | Polling trạng thái 3s, hiển thị theo bộ slide, cho phép sửa inline tiêu đề/trang/LO trước khi sinh kịch bản. | `web/src/app/manage/micro-content/manage-micro-content-client.tsx` |

---

## 3. Phân tích Chi tiết 4 Giai đoạn Xử lý

### 3.1. Giai đoạn 1 — Tải tệp lên & Lập chỉ mục Tài liệu theo Từng trang

1. **Khởi tạo phiên tải lên trực tiếp lên Object Storage**:
   - `DocumentService.createUploadSession` kiểm tra quyền `STAFF_ROLES` trên khóa học, sinh mã `document_id` bằng `uuidv7()`, làm sạch tên file (`safeFileName`) thành khóa lưu trữ `documents/{courseId}/{documentId}/{cleanName}`, tạo presigned upload URL từ `DocumentStorageService` (MinIO) và tạo bản ghi `documents` với trạng thái `UPLOADING`.
2. **Xác nhận & Chống ghi đè lượt xử lý cũ (`NEXT_PROCESSING_GENERATION`)**:
   - Khi trình duyệt tải file lên MinIO xong và gọi `confirmUpload`, `core-api` chuyển trạng thái sang `QUEUED`, đồng thời tăng `processing_generation` lên `1` và đặt `processing_seq = 0`.
   - Cơ chế bộ đếm thế hệ này giúp `DOCUMENT_PROCESSING_RESULT` handler loại bỏ hoàn toàn các thông điệp kết quả đến trễ nếu giảng viên kích hoạt xử lý lại tài liệu.
3. **Pipeline xử lý của `document-worker` (`RunPipelineUseCase`)**:
   - Tải tệp tạm từ MinIO và gọi `self._pipeline.run(...)` (`PipelineCore`) để thực hiện tuần tự **Parse → Chunk → Embed → Upsert Vector & Metadata**. Mỗi chunk sinh ra đều lưu vết tọa độ trang (`page_number`) và đường dẫn tiêu đề (`heading_path`) trong PostgreSQL, đồng thời đẩy vector ngữ nghĩa vào Qdrant.
   - Sau khi `PipelineCore` hoàn tất, worker chạy best-effort `_map_chunks_to_los_best_effort(document_id)` để điền bảng `chunk_lo_mappings` (nếu tài liệu đã gắn vào học phần có đề cương LO), sau đó gọi `_enqueue_enrichment` đưa tài liệu vào hàng đợi `enrichment-worker`.
   - **Ý nghĩa cho bước tách Micro-Content**: Quy trình tách đề cương sau này không phải đọc lại file PDF gốc từ MinIO mà khai thác trực tiếp tập `chunks` đã chuẩn hóa theo từng trang trong PostgreSQL.

### 3.2. Giai đoạn 2 — Kích hoạt Yêu cầu Tách Đề cương (Deduplication & Transactional Outbox)

Khi giảng viên chọn một bộ slide trên giao diện `/manage/micro-content` và bấm đề xuất tách nội dung (`POST /api/micro-content/outline`), `MicroContentService.requestOutline` thực hiện các bước kiểm soát chặt chẽ:

1. **Xác thực ngữ cảnh đầu vào**:
   - Kiểm tra quyền `MC_STAFF_ROLES` trên khóa học và tính hợp lệ của `documentId`.
   - Xác minh tài liệu tồn tại, thuộc đúng khóa học, có `role === 'lecture'` (*"Chỉ đề xuất nội dung từ bộ slide bài giảng"*), và bắt buộc đã có ít nhất `1` chunk chưa bị xóa mềm (`chunkCount > 0`).
2. **Chống gửi trùng (*Deduplication*)**:
   - Truy vấn tối đa `10` yêu cầu `micro_outline` gần nhất của khóa học đang ở trạng thái `QUEUED` hoặc `PROCESSING`. Nếu tìm thấy yêu cầu trùng `document_id`, hệ thống trả về ngay `{ requestId, status, deduplicated: true }` mà không đẩy thêm job mới cho LLM.
3. **Ghi nguyên tử theo mẫu *Transactional Outbox***:
   - Trong cùng một `$transaction`, `core-api` tạo bản ghi `content_generation_requests` (`type: 'micro_outline'`, `status: 'QUEUED'`, `scope: { document_id, document_title, chapter_code }`) và tạo sự kiện `outbox_events` (`event_type: CONTENT_GENERATION_REQUESTED`). Nhờ đó không bao giờ xảy ra tình trạng DB đã ghi nhận request mà hàng đợi message bị thất lạc (hoặc ngược lại).

### 3.3. Giai đoạn 3 — Thuật toán Tách Trang & Gắn Chuẩn đầu ra (Hybrid LLM + Deterministic Guardrails)

Đây là phần lõi trí tuệ của quy trình, chạy trong `GenerateMicroOutlineUseCase` (`content-generation-worker`), kết hợp **chuẩn hóa dữ liệu trang + suy luận ngữ nghĩa bằng LLM + bộ kiểm soát và gộp tất định bằng code**.

#### Bước 3.3.1 — Chuẩn hóa danh sách trang `1..N` (`_normalize_pages`) & Nhận diện trang thủ tục (`_is_boilerplate_page`)

- Thay vì chỉ lấy danh sách các trang có chữ (dễ làm mất số thứ tự trang nếu có slide thuần hình vẽ/đồ thị), `_normalize_pages` dựng đầy đủ dải liên tục từ `1` đến `max_page`.
- Với mỗi trang `pno`:
  - Ghép văn bản từ các chunk cùng `page_number` (`format_page_chunks_text`) và trích `heading` đầu tiên từ `heading_path`.
  - Cắt đoạn trích hiển thị `text_snippet` giới hạn tối đa `_PAGE_SNIPPET_LIMIT = 450` ký tự để tối ưu ngữ cảnh gửi LLM, đồng thời lưu `char_count = len(combined)` làm trọng số độ đậm đặc chữ cho bước hậu xử lý.
  - Nếu trang không có chữ, prompt thay thế bằng nhãn tường minh `"[slide ít chữ / chỉ hình ảnh]"`.
- Hàm `_is_boilerplate_page(pno, text, total_pages)` (chỉ áp dụng khi `total_pages >= 4`) tự động đánh dấu cờ `is_boilerplate` cho:
  - **Trang đầu (`pno == 1`)**: nếu ít hơn `110` ký tự, hoặc ít hơn `280` ký tự đồng thời khớp biểu thức `_COVER_KEYWORDS_RE` (`instructor`, `lecturer`, `professor`, `giảng viên`, `phòng thí nghiệm`, `laboratory`, `department`, `faculty`, `university`, `trường`, `khoa`, `agenda`, `outline`, `mục lục`).
  - **Trang cuối (`pno == total_pages`)**: nếu ít hơn `180` ký tự đồng thời khớp biểu thức `_CLOSING_KEYWORDS_RE` (`thank you`, `thanks`, `q&a`, `questions`, `cảm ơn`, `hỏi đáp`, `references`, `tài liệu tham khảo`).

#### Bước 3.3.2 — Tuyển chọn Chuẩn đầu ra lá (`_leaf_los`) & Ưu tiên mềm theo chương

- Hàm `_leaf_los` lọc tập LO của học phần bằng cách loại bỏ toàn bộ các LO đóng vai trò làm `parent_code` của LO khác. Việc chỉ giữ **LO lá** giúp mỗi bài Micro-Content gắn với một mục tiêu đánh giá cụ thể thay vì LO cấp chương/môn học quá rộng.
- Nếu bộ slide nguồn đã gắn `chapter_code`, worker gọi `list_los_by_chapter(course_id, chapter_code)` để đánh dấu `preferred = True` (hiển thị nhãn `[ƯU TIÊN - LO của chương này]` trong prompt). Đây là **ưu tiên mềm**: định hướng cho LLM nhưng vẫn giữ toàn bộ LO lá khác của học phần trong danh sách ứng viên phòng trường hợp slide nhắc lại kiến thức liên chương.

#### Bước 3.3.3 — Phân đoạn có cấu trúc bằng LLM (`outline_suggestion` & `_OutlinePayload`)

Prompt `outline_suggestion` truyền toàn bộ danh sách LO lá và danh sách trang `1..N` cho LLM với các ràng buộc sư phạm rõ ràng:
- Số lượng tối đa **`MAX_OUTLINE_SECTIONS = 20`** bài Micro-Content cho một bộ slide.
- Thời lượng mục tiêu **1,5–4 phút/video** (~`1.000–2.500` ký tự/bài, thường gộp **3–10 trang** liên tiếp nếu slide thưa chữ hoặc nhiều hình ảnh), tuyệt đối không cắt vụn dưới ~`450` ký tự chỉ để chia đều trang.
- Bỏ qua trang bìa, mục lục/agenda thuần túy và trang cảm ơn/hỏi đáp cuối bài, không để sót trang kiến thức chính.
- Dải trang tăng dần, không gối trang, `1 <= page_from <= page_to <= total_pages`.

Đầu ra của LLM được ép kiểu qua `generate_structured_payload` theo Pydantic schema `_OutlinePayload` (có cơ chế tự sửa lỗi JSON `repair_schema_name="MicroOutlinePayload"`), mỗi mục gồm 7 trường:
- `title`: tiêu đề tiếng Việt ngắn gọn, rõ nghĩa khi đứng độc lập (cắt tối đa `255` ký tự ở validator).
- `summary`: 1 câu tóm tắt nội dung người học nắm được.
- `page_from`, `page_to`: cặp số nguyên `>= 1`.
- `suggested_lo_id`: UUID của LO lá phù hợp nhất (hoặc `null`).
- `lo_rationale`: 1 câu giải thích lý do chọn LO đó.
- `low_text`: cờ boolean cho biết dải trang chủ yếu là hình ảnh/sơ đồ/ít chữ.

Mọi lần gọi đều được ghi nhận token, chi phí ước tính (`cost_usd`) và độ trễ (`latency_ms`) về kho metadata qua `_log_usage` (`use_case="micro_outline_suggestion"`).

#### Bước 3.3.4 — Hậu xử lý tất định (`validate_and_normalize_sections`) & Thuật toán Gộp đoạn thưa chữ (`_merge_sparse_sections`)

Do LLM có thể vi phạm biên trang, bịa UUID hoặc vẫn chia một vài đoạn quá ngắn ở cuối chương, toàn bộ mảng `sections` từ LLM phải đi qua bộ lọc tất định trong Python:

```mermaid
flowchart TD
    Raw["Danh sách sections từ LLM"] --> Sort["Sắp xếp theo cặp (page_from, page_to), cắt tối đa 20 mục"]
    Sort --> Bounds["Ép biên trong [1, total_pages]; nắn lệch 1 trang (p_from = last_end + 1)"]
    Bounds --> RejectOverlap{"p_to < p_from hoặc chồng lấn toàn phần?"}
    RejectOverlap -- "Có" --> Err["Ném ValueError, báo lỗi xử lý"]
    RejectOverlap -- "Không" --> StripBoiler["Loại/cắt cứng trang 1 và trang N nếu is_boilerplate = True"]
    StripBoiler --> CheckLO["Kiểm định suggested_lo_id nằm trong valid_lo_ids (sai -> null)"]
    CheckLO --> FlagLow["Bật low_text = True nếu tổng chữ đoạn < 200"]
    FlagLow --> MergeCheck{"len(sections) > 1 và total_chars >= 600?"}
    MergeCheck -- "Không" --> Done["Trả về tuple OutlineSection"]
    MergeCheck -- "Có" --> MergeLoop["Chạy _merge_sparse_sections: gộp mục dưới ngưỡng min_chars"]
    MergeLoop --> Done
```

Cụ thể, quy trình kiểm định và gộp chạy theo 5 luật sau:

1. **Sắp xếp, nắn biên và từ chối chồng lấn**:
   - Sắp xếp theo `(page_from, page_to)` và lấy tối đa `MAX_OUTLINE_SECTIONS = 20` phần tử.
   - Ép `p_from`, `p_to` vào `[1, total_pages]`. Nếu `p_to < p_from`, hệ thống ném `ValueError`.
   - Nếu mục hiện tại giao nhẹ với mục trước (`p_from <= last_end`), nhưng vẫn vươn qua được `last_end` (`p_to > last_end`), code tự nắn biên `p_from = last_end + 1`. Ngược lại, nếu bị nuốt chửng hoàn toàn (`p_to <= last_end`), code từ chối bằng `ValueError` thay vì âm thầm tạo dữ liệu sai.
2. **Cắt cứng trang bìa và trang kết boilerplate**:
   - Nếu trang `1` có `_is_boilerplate_page == True`: bỏ luôn mục nếu mục chỉ gồm đúng trang `1` (và còn mục khác), hoặc đẩy `p_from = 2` nếu mục kéo từ trang `1` sang các trang kiến thức.
   - Tương tự với trang cuối `total_pages`: bỏ mục nếu mục chỉ chứa đúng trang cuối (khi đã có ít nhất `1` mục hợp lệ trước đó), hoặc kéo `p_to = total_pages - 1`.
3. **Chống bịa đặt Chuẩn đầu ra (LO Whitelisting)**:
   - Kiểm tra `suggested_lo_id in valid_lo_ids`. Nếu LLM trả về UUID sai hoặc bịa chuỗi, giá trị bị ép về `None` và `lo_rationale` cũng bị xóa theo.
4. **Đánh cờ `low_text` tự động**:
   - Tính tổng ký tự thực tế trên dải `[p_from, p_to]`. Đặt `low_text = bool(item.low_text) or (section_chars < 200)` (`_LOW_TEXT_CHAR_THRESHOLD = 200`).
5. **Thuật toán Gộp đoạn thưa chữ (`_merge_sparse_sections`)**:
   - Chỉ kích hoạt khi có nhiều hơn `1` mục và tổng chữ toàn tài liệu `>= 600`.
   - Đặt ngưỡng tối thiểu: `min_chars = 550` (`_MIN_SECTION_CHAR_THRESHOLD`) nếu tài liệu dài (`total_pages >= 6` hoặc `total_chars >= 1500`), ngược lại `min_chars = 250`.
   - Ở mỗi vòng lặp, chọn **mục có tổng số ký tự nhỏ nhất** chưa đạt `min_chars` và xét tối đa 2 hàng xóm liền kề `(idx - 1, idx + 1)`:
     - Điều kiện được phép gộp: dải trang sau gộp không vượt quá **`_MAX_MERGED_SECTION_PAGES = 15` trang** và tổng chữ sau gộp không vượt quá **`_MAX_MERGED_SECTION_CHARS = 2600` ký tự**.
     - Hàm mục tiêu chọn hàng xóm ưu tiên theo tuple khóa `(same_lo, comb_chars, nb_idx)`, trong đó `same_lo = 0` nếu hai mục cùng `suggested_lo_id` khác rỗng (ưu tiên cao nhất), `same_lo = 1` nếu khác LO; hòa thì chọn hàng xóm tạo ra tổng ký tự nhỏ hơn.
   - Khi gộp 2 mục trong `_merge_two_sections`: mục có nhiều chữ hơn được chọn làm `dominant` để giữ `title` (cắt `120` ký tự), `summary` (cắt `240` ký tự), `lo_id` và `lo_rationale` (lấy của `secondary` nếu `dominant` chưa có LO); dải trang mở rộng thành `[min(p_from), max(p_to)]` và cờ `low_text` được tính lại theo tổng ký tự mới.

### 3.4. Giai đoạn 4 — Lưu Bản nháp An toàn & Vòng lặp Giảng viên Duyệt (`applyMicroOutline` → UI)

1. **Lưu giao dịch và chống xử lý lặp (`ContentGenerationResultHandler`)**:
   - Khi `content-generation-worker` phát `CONTENT_GENERATION_RESULT` (`content_type: 'micro_outline'`), handler tại `core-api` mở transaction (`TX_OPTIONS: maxWait = 10s, timeout = 30s`), khóa dòng `content_generation_requests` (`lockRequest`) và chỉ áp dụng nếu trạng thái còn nằm trong `ACTIVE_STATUSES = ['QUEUED', 'RUNNING']` — bảo đảm tính lũy đẳng nếu thông điệp bị gửi lại.
   - Kiểm tra lại `validLoIds` ở phía `core-api` (`is_current = true, deleted_at = null`) một lần nữa trước khi ghi DB.
2. **Chính sách bảo toàn công sức biên soạn của giảng viên**:
   - Trước khi chèn danh sách bài mới, `applyMicroOutline` thực hiện xóa mềm (`deleted_at = now`) các bản ghi `micro_contents` cũ của cùng `source_document_id`, **nhưng chỉ xóa những bản nháp thực sự chưa đụng tới** (thỏa mãn đồng thời tất cả điều kiện):
     - `status = 'DRAFT'`
     - `video_status = 'NONE'`
     - `ai_script IS NULL`
     - `questions` (chưa bị xóa mềm) rỗng
     - `attempts` (lượt học sinh viên) rỗng
   - Nhờ chính sách này, nếu giảng viên đã lỡ bấm *"Tách lại đề cương"*, mọi bài Micro-Content đã sinh kịch bản, đã render video hoặc đã có câu hỏi củng cố đều được giữ nguyên vẹn.
3. **Tạo hàng loạt bản ghi `micro_contents` nháp**:
   - Mỗi section trở thành một dòng `micro_contents` với `position = idx + 1`, `status = 'DRAFT'`, `video_source = 'AI'`, `video_status = 'NONE'`, `script_status = 'NONE'`, lưu rõ `source_document_id`, `source_page_from`, `source_page_to`, `lo_id`, và `ai_options = { low_text, lo_rationale }`.
   - Đồng thời cập nhật `content_generation_requests` sang `SUCCEEDED` với `generated_count = result.sections.length`.
4. **Rà soát và tinh chỉnh trên Web UI (`/manage/micro-content`)**:
   - Client `ManageMicroContentClient` tự động thăm dò trạng thái mỗi `3000 ms` (`3` giây) trong khi có yêu cầu outline đang `QUEUED` / `RUNNING` / `PROCESSING`.
   - Khi hoàn tất, các bài được gom nhóm theo từng bộ slide (`slideGroups`). Giảng viên có thể sửa trực tiếp (*inline*) tiêu đề, `pageFrom`, `pageTo`, `loId`, thêm bài mới thủ công hoặc xóa bớt trước khi bấm **Sinh kịch bản** (`request_script`).
   - Đáng chú ý, khi chuyển sang bước `MicroContentService.requestScript`, hệ thống còn tự động lấy tối đa `8` tiêu đề `neighbor_topics` của các bài Micro-Content khác thuộc cùng `source_document_id` truyền vào scope sinh kịch bản để tránh các bài liền kề giảng trùng nội dung của nhau.

---

## 4. Bảng Tổng hợp Hằng số, Ngưỡng & Ràng buộc Kỹ thuật

| Tham số / Hằng số | Giá trị | Ý nghĩa nghiệp vụ & kỹ thuật | Vị trí mã nguồn |
| :--- | :--- | :--- | :--- |
| `MAX_OUTLINE_SECTIONS` | `20` bài | Giới hạn tối đa số Micro-Content tách từ một bộ slide (Pydantic + Validator). | `generate_micro_outline.py` |
| `_PAGE_SNIPPET_LIMIT` | `450` ký tự | Độ dài trích dẫn mỗi trang đưa vào prompt LLM để cân bằng chi phí và ngữ cảnh. | `generate_micro_outline.py` |
| Ngưỡng nhận diện trang bìa | `< 110` hoặc `< 280` + keyword | Tự động loại trang bìa đầu tài liệu khi `total_pages >= 4`. | `generate_micro_outline.py` |
| Ngưỡng nhận diện trang kết | `< 180` + keyword | Tự động loại trang cảm ơn/Q&A/tham khảo cuối tài liệu khi `total_pages >= 4`. | `generate_micro_outline.py` |
| `_LOW_TEXT_CHAR_THRESHOLD` | `200` ký tự | Gắn cờ `low_text = true` nếu cả dải trang quá ít chữ (nhiều hình ảnh/biểu đồ). | `generate_micro_outline.py` |
| `_MIN_SECTION_CHAR_THRESHOLD` | `550` ký tự (`250` nếu slide ngắn) | Ngưỡng kích hoạt thuật toán gộp đoạn thưa chữ `_merge_sparse_sections`. | `generate_micro_outline.py` |
| `_MAX_MERGED_SECTION_PAGES` | `15` trang | Trần số trang tối đa cho một bài sau khi gộp. | `generate_micro_outline.py` |
| `_MAX_MERGED_SECTION_CHARS` | `2.600` ký tự | Trần số chữ tối đa cho một bài sau khi gộp (giữ khung video 1,5–4 phút). | `generate_micro_outline.py` |
| Chu kỳ polling trên UI | `3.000 ms` (`3` giây) | Cập nhật tiến độ tách outline / sinh kịch bản / render video theo thời gian thực. | `manage-micro-content-client.tsx` |
| `neighbor_topics` | Tối đa `8` bài lân cận | Ngữ cảnh chống lặp nội dung khi giảng viên chuyển từ dàn ý sang sinh kịch bản. | `micro-content.service.ts` |

---

## 5. Đánh giá Điểm mạnh, Hạn chế & Hướng Phát triển

### Điểm mạnh của thiết kế hiện tại
- **Kết hợp sức mạnh ngữ nghĩa của LLM với kỷ luật của mã tất định**: LLM làm tốt việc nhận diện ranh giới chủ đề và ánh xạ LO; mã Python giải quyết triệt để các lỗi cố hữu của LLM (trùng trang, ngược trang, bịa UUID LO, bỏ sót việc gộp trang bìa hoặc chia quá vụn).
- **Xử lý tốt slide ít chữ / thuần hình ảnh**: Việc giữ chỉ số `1..N` liên tục cho mọi trang (kể cả trang rỗng text) và gắn cờ `low_text` bảo đảm hệ thống không bị mất định vị trang khi chuyển sang giai đoạn sinh kịch bản đa phương thức.
- **Kiến trúc Outbox + Single Writer an toàn**: Tách biệt hoàn toàn tính toán AI nặng ở `worker` khỏi tính toàn vẹn giao dịch ở `core-api`, có cơ chế `processing_generation`, chống trùng request và bảo vệ bài giảng đã biên soạn.

### Hạn chế hiện tại & Hướng cải tiến tiếp theo
1. **Phụ thuộc văn bản trích xuất từ PDF ở bước tách đề cương**: Với các bộ slide scan dạng ảnh 100% không có lớp text (hoặc biểu đồ hoàn toàn không có chú thích), `char_count` bằng `0` trên toàn bộ tài liệu sẽ khiến `GenerateMicroOutlineUseCase` dừng ở bước kiểm tra chưa có chunk có chữ; cần bổ sung bước OCR/VLM tóm tắt nội dung từng trang ảnh trong `document-worker` khi phát hiện PDF dạng scan.
2. **Trang mục lục ở giữa hoặc đầu bài (trang 2–3)**: Heuristic `_is_boilerplate_page` hiện kiểm tra cứng tại trang `1` và trang `total_pages`; các trang agenda ở trang 2–3 hiện dựa vào hướng dẫn trong prompt LLM, có thể bổ sung phân loại heuristic cho dải trang đầu (`1..3`).
3. **Giới hạn ngữ cảnh trích đoạn `450` ký tự/trang**: Đối với những trang slide chứa bảng biểu hoặc chữ dày đặc nằm ở nửa cuối trang, việc cắt tiền tố `450` ký tự có thể bỏ sót ý chuyển đoạn ở cuối trang; hướng nâng cấp là trích thêm câu cuối hoặc tóm tắt ý chính khi `char_count > 600`.

---

## 6. Bộ Câu hỏi Phản biện Hội đồng & Gợi ý Trả lời

### Câu 1: Tại sao không tự động tách Micro-Content ngay khi giảng viên vừa upload file mà lại tách thành 2 bước riêng?
**Gợi ý trả lời**:  
Tệp tải lên có thể phục vụ nhiều mục đích khác nhau trong hệ thống (tài liệu tham khảo cho Chatbot RAG, nguồn sinh Quiz theo chương, hoặc nguồn làm slide Micro-Content). Do đó bước upload & lập chỉ mục chỉ tập trung chuẩn hóa `chunks`, tọa độ trang và vector embeddings một lần duy nhất cho mọi tác vụ. Hơn nữa, việc tách đề cương phụ thuộc vào danh sách **LO lá** hiện hành của môn học và lựa chọn của giảng viên xem bộ slide nào thực sự dùng để tạo chuỗi video bài giảng (`role = lecture`). Tách 2 bước giúp tái sử dụng hạ tầng chỉ mục chung và tránh lãng phí chi phí gọi LLM cho các tài liệu không cần tạo video.

### Câu 2: Phương pháp này khác gì việc chia đều máy móc (ví dụ cứ 5 trang một bài) hoặc ném cả file PDF lên ChatGPT rồi nhờ chia bài?
**Gợi ý trả lời**:  
- **So với chia đều theo số trang cố định**: Slide thực tế có mật độ kiến thức rất khác nhau (có mục 2 trang đã rất nhiều chữ/công thức, có mục demo gồm 8 trang toàn hình minh họa). Nếu cắt cứng 5 trang một bài sẽ thường xuyên cắt đứt giữa chừng một định nghĩa hoặc một thuật toán. Hệ thống của nhóm phân đoạn theo **ngữ nghĩa kết hợp mật độ ký tự** (~`1.000–2.500` ký tự/bài, tối đa `15` trang khi gộp đoạn thưa chữ).
- **So với hỏi ChatGPT thủ công**: ChatGPT không biết cây Chuẩn đầu ra (LO) thật trong CSDL của môn học để gắn đúng UUID LO lá ưu tiên theo chương, không có bộ hậu xử lý chống chồng lấn trang/chống chia vụn (`_merge_sparse_sections`), không tự động nạp vào CSDL dưới dạng bản nháp (`micro_contents`) có bảo toàn dữ liệu cũ, và không liên kết trực tiếp được với bước sinh kịch bản video có đối chiếu chống trùng lặp (`neighbor_topics`).

### Câu 3: Làm thế nào đảm bảo LLM không bịa số trang, không chia chồng lấn hoặc bịa mã Chuẩn đầu ra (LO)?
**Gợi ý trả lời**:  
Hệ thống áp dụng **3 lớp rào chắn kỹ thuật** ngay trong `GenerateMicroOutlineUseCase`:
1. **Ép kiểu cấu trúc (*Structured Output + Repair*)**: Bắt buộc đầu ra phải khớp schema Pydantic `_OutlinePayload`, kiểm tra `page_from >= 1`, `page_to >= 1`, `title` không rỗng.
2. **Chuẩn hóa ranh giới trang (`validate_and_normalize_sections`)**: Mọi mục được sắp xếp lại theo thứ tự trang, ép trong `[1, total_pages]`, tự nắn nếu chỉ lệch biên 1 trang và ném lỗi từ chối nếu chồng lấn hoặc lộn ngược thứ tự.
3. **Kiểm định danh sách trắng (*LO Whitelist*)**: `suggested_lo_id` chỉ được giữ lại nếu tồn tại trong tập `valid_lo_ids` lấy từ CSDL (được kiểm tra lần 1 ở worker và lần 2 trong transaction của `core-api`), nếu sai hệ thống chủ động đưa về `null` thay vì lưu tham chiếu hỏng.

### Câu 4: Tại sao đã dặn LLM "không cắt vụn dưới 450 ký tự" trong prompt rồi nhưng vẫn phải viết thuật toán `_merge_sparse_sections` ở phía code?
**Gợi ý trả lời**:  
LLM hoạt động theo xác suất nên dù prompt đã hướng dẫn rất rõ, với các bộ slide có nhiều trang chuyển tiếp ngắn hoặc phần tóm tắt cuối bài, mô hình vẫn có xu hướng tạo ra một số phân đoạn ngắn dưới `450–550` ký tự. Thuật toán `_merge_sparse_sections` đóng vai trò **đảm bảo tất định (*deterministic guarantee*)**: lặp ưu tiên từ mục ít chữ nhất, gộp với hàng xóm liền kề cùng LO trước (nếu tổng sau gộp không vượt quá `15` trang và `2.600` ký tự), nhờ đó giữ cho mọi bài Micro-Content đầu ra đều đạt độ dày nội dung tối thiểu.

### Câu 5: Nếu bộ slide có nhiều trang chỉ chứa hình vẽ, sơ đồ, công thức mà không trích được nhiều chữ thì hệ thống xử lý ra sao?
**Gợi ý trả lời**:  
Hệ thống giải quyết qua **2 cơ chế phối hợp**:
1. Trong `_normalize_pages`, mọi trang từ `1` đến `max_page` đều được giữ nguyên chỉ số; trang không có văn bản được điền nhãn `[slide ít chữ / chỉ hình ảnh]` để LLM vẫn nhìn thấy sự liên tục và gộp chúng vào dải trang của chủ đề chứa hình minh họa đó.
2. Trong hậu xử lý, nếu tổng số ký tự của một dải trang dưới `_LOW_TEXT_CHAR_THRESHOLD = 200`, hệ thống tự động bật cờ `low_text = True` và lưu vào `ai_options.low_text` của bản ghi `micro_contents`. Cờ này vừa cảnh báo giảng viên trên giao diện quản lý, vừa báo hiệu cho bước sinh kịch bản biết cần khai thác ngữ cảnh hình ảnh/slide sâu hơn.

### Câu 6: Nếu giảng viên bấm "Tách lại đề cương" cho cùng một bộ slide, các bài Micro-Content đã sinh kịch bản hoặc đã render video có bị ghi đè hay mất không?
**Gợi ý trả lời**:  
**Không bị mất.** Trong `ContentGenerationResultHandler.applyMicroOutline`, trước khi ghi danh sách bài mới, hệ thống chỉ xóa mềm (`deleted_at = now`) những bản ghi cũ cùng `source_document_id` thỏa mãn **đồng thời 5 điều kiện an toàn**: còn ở trạng thái `DRAFT`, chưa có video (`video_status = 'NONE'`), chưa có kịch bản (`ai_script IS NULL`), chưa có câu hỏi củng cố và chưa có lượt học nào của sinh viên. Mọi bài đã được giảng viên đầu tư chỉnh sửa kịch bản, render video hoặc giao cho sinh viên học đều được bảo toàn nguyên vẹn.

### Câu 7: Vì sao `content-generation-worker` không ghi thẳng các bài vừa tách vào bảng `micro_contents` trong PostgreSQL cho nhanh mà phải gửi qua `core-api`?
**Gợi ý trả lời**:  
Đây là chủ đích kiến trúc (**Single Writer Pattern**) nhằm giải quyết 3 vấn đề hệ thống phân tán:
1. **Bảo vệ ranh giới nghiệp vụ**: Mọi quy tắc phân quyền, chính sách bảo toàn bản nháp cũ và kiểm tra LO còn hiệu lực (`is_current = true`) nằm tập trung tại `core-api`. Worker AI không cần biết chi tiết nghiệp vụ LMS.
2. **Đảm bảo tính lũy đẳng (*Idempotency*)**: `ContentGenerationResultHandler` khóa dòng request và chỉ áp dụng kết quả khi request đang ở `QUEUED`/`RUNNING`. Nếu message queue bị retry 2 lần, lần thứ hai tự động bị bỏ qua, không sinh bản sao trùng lặp trong `micro_contents`.
3. **Dễ kiểm thử & bảo trì**: Tách riêng phần suy luận AI (Python) khỏi phần giao dịch CSDL (NestJS/Prisma).

### Câu 8: Làm sao các bài Micro-Content tách từ cùng một bộ slide không bị giảng trùng lặp nội dung khi sang bước sinh kịch bản video?
**Gợi ý trả lời**:  
Sự phối hợp giữa bước tách đề cương và bước sinh kịch bản diễn ra qua 2 lớp:
1. **Cách ly phạm vi trang**: Mỗi bài giữ cặp `source_page_from..source_page_to` không chồng lấn nhau, nên worker sinh kịch bản chỉ lấy nội dung chi tiết đúng trong dải trang được cấp.
2. **Ngữ cảnh lân cận (`neighbor_topics`)**: Khi giảng viên bấm sinh kịch bản trong `MicroContentService.requestScript`, hệ thống tự động truy vấn tối đa `8` tiêu đề của các bài Micro-Content anh em cùng `source_document_id` (sắp theo `position`) và truyền vào `scope.neighbor_topics`, giúp LLM tránh lặp lại phần giới thiệu hoặc giải thích những khái niệm đã được tách sang bài khác.
