# da-platform — Memory kiến trúc (đọc từ CODE, snapshot 2026-11-15)

File này là bản đồ code-level của toàn hệ thống, được tổng hợp bằng cách đọc
trực tiếp source (docs/ có thể trễ hơn code). Khi sửa kiến trúc, cập nhật lại
file này. Sơ đồ chi tiết: `.archify/index.html` (đối chiếu code 19/10/2026);
wiki theo bounded context: `codewiki-docs/`.

## 1. Bức tranh tổng

LMS tự động tạo micro-content & quiz bằng GenAI, nhúng vào LMS ngoài (Canvas
là chính, cũng hỗ trợ Open edX/Moodle) qua **LTI 1.3**. Meta-repo gồm nhiều
git submodule (xem `.gitmodules`; quy tắc submodule sống còn ở README.md).

Luồng chính:
```
Canvas (LMS) --LTI 1.3 launch--> web (Next.js BFF, port 3001->3000)
  web: verify id_token, tạo session Redis, ký JWT (bff-jwt, key web/keys/)
  --HTTP + JWT--> core-api:4000 (CORE_API_INTERNAL_URL)
core-api (NestJS, port 4000): Prisma -> Postgres 18 (uuidv7!), BullMQ -> Redis
  --enqueue--> worker (Python, BullMQ) --kết quả--> queue worker_results --> core-api ghi DB
  --outbox_events (PG LISTEN/NOTIFY)--> queue outbox_relay --> outbox-worker
      --project--> Qdrant (vector 1024-dim) + Neo4j (graph heading/concept)
embedding-service: process DUY NHẤT giữ model BGE-M3, gRPC 50061->50051
mcp-service (FastMCP :8001/mcp): learning-context tools cho ai-tutor + content-gen worker
ai-tutor (FastAPI :8010): chatbot 3 chế độ vector/tools/graph, không DB
```

Infra (docker-compose.yml dev): postgres:18-alpine (DB `chunking`), redis:7,
qdrant v1.12.1 (collection `documents`), minio (pgsty image, API 9100/console
9101), neo4j:5-community. Secret qua Infisical: luôn chạy `scripts/dc ...`
thay `docker compose`. Dev reload: `scripts/dev_reload.py` mount source nóng.

## 2. Từng repo / service

### core-api/ (NestJS 11 + Fastify, Prisma 7, BullMQ) — nhánh master (refactor tại `refactor/core-api-structure`)
- Trung tâm nghiệp vụ, nơi DUY NHẤT ghi các bảng domain ("worker tính,
  core-api ghi"). 54 model trong `prisma/schema.prisma` (cần PG18 vì uuidv7).
- HTTP REST API (`/api/*`, Fastify + `ValidationPipe`), mọi route nội bộ đều qua
  `BffJwtGuard` (verify JWT từ web) rồi dispatch sang domain service.
- **Cấu trúc `src/` & luật phụ thuộc** (khóa bằng ESLint `no-restricted-imports`
  và `no-restricted-properties` trong `core-api/eslint.config.mjs`, chi tiết ở
  `docs/ke-hoach-tai-cau-truc-core-api.md` §3):
  - `src/main.ts`, `src/app.module.ts`, `src/http-controllers.spec.ts`: gốc ứng dụng.
  - `src/common/`: thuần (`utils/`: `uuid`, `type-guards`, `file-name`, `url`,
    `errors`, `text-length`, `best-effort`, `query-params`; `constants/`:
    `course-roles`, `ags-status`). Cấm import mọi thư mục nội bộ khác; chỉ
    dùng `import type` từ `@prisma/client`.
  - `src/config/`: nơi DUY NHẤT đọc `process.env` (`env.ts`, `app`, `database`,
    `redis`, `logging`, `storage`, `canvas-api`, `ags`, `canvas-sync`, `essay`);
    chỉ được import `common/`.
  - `src/infra/`: Nest hạ tầng dùng chung (`prisma/`, `logging/`, `storage/`);
    chỉ được import `common/`, `config/`.
  - `src/integrations/`: client ngoài (`canvas/` gồm `canvas-api.client`,
    `canvas-course.service`, `canvas-errors`, `canvas-placement`; `lti-platform/`
    gồm `LtiPlatformModule` cung cấp `AGS_CONFIG` + `AgsTokenService` dùng chung
    cho AGS, NRPS và Asset Processor); chỉ được import `common/`, `config/`, `infra/`.
  - `src/auth/`: `BffJwtGuard`, `BffJwtService`, `AuthzService`, claims/decorator;
    chỉ được import `common/`, `config/`, `infra/`.
  - `src/messaging/`: `queues.ts` (nguồn duy nhất các tên queue),
    `event-types.ts` (nguồn duy nhất `event_type`), `QueueModule` (`@Global()`
    đăng ký toàn bộ BullMQ queue), `outbox/` và `worker-results/`; chỉ được
    import `common/`, `config/`, `infra/`.
  - `src/modules/*`: 19 module nghiệp vụ (`ags`, `canvas-sync`, `chat`,
    `content-generation`, `course`, `curriculum`, `document`, `essay-processor`,
    `learning-agent`, `lesson`, `lti`, `micro-content`, `model-settings`,
    `question`, `question-bank`, `quiz`, `review`, `roster`, `video-asset`).
    Module lớn chia `controllers/`, `services/`, `handlers/`, `domain/`, `dto/`,
    kèm `<m>.types.ts` / `<m>.mapper.ts` ở gốc module; module `<= 8` file để
    phẳng. Cạnh `module -> module` chỉ được phép theo §3.2:
    `canvas-sync -> document, roster`; `content-generation -> question`;
    `curriculum -> course`; `learning-agent -> question, quiz, roster`;
    `lti -> canvas-sync, roster`; `micro-content -> question`;
    `question-bank -> question`;
    `quiz -> ags, question, question-bank, roster`;
    `review -> question, question-bank`; `question` và các module còn lại không
    phụ thuộc module nghiệp vụ nào.
  - `src/testing/repo-paths.ts`: xuất `CONTRACTS_DIR` cho spec.
- Modules nghiệp vụ chính: `auth` (authz theo `course_memberships` + role
  `administrator` trong `lms_user_mappings`), `lti` (LaunchSync, assignment
  settings), `course`, `curriculum` (`handlers/`, `services/`, `domain/`),
  `document` (`handlers/`, `document.mapper.ts`, upload session & kết quả),
  `canvas-sync` (`services/`, `jobs/` đồng bộ file/module/nhịp tự động),
  `lesson`, `review` (duyệt card/quiz draft theo quyền ngân hàng), `question`
  (`question-types.ts`, `answer-grading.ts` — lõi dùng chung), `question-bank`
  (`bank-access.service.ts`, CRUD ngân hàng/câu viết tay, chia sẻ, lịch sử
  phiên bản, ngừng dùng câu; `canvas/`: gói QTI 2.1 + job xuất sang ngân
  hàng Classic của Canvas qua content migration), `quiz` (`controllers/`, `services/`, `handlers/`,
  `handlers/`, `domain/`, `quiz.types.ts`), `ags` (đẩy điểm về Canvas, recovery
  POSTING), `roster` (`CourseRosterRepository` + NRPS sync), `essay-processor`
  (`handlers/` + LTI Asset Processor chấm bài luận file), `micro-content`
  (`services/`, `handlers/`, `dto/`, `micro-content.types.ts` — CRUD, video,
  attempts, grading), `video-asset` (DAM + `video-asset.mapper.ts`), `chat`
  (hội thoại/rating/mode chatbot), `learning-agent` (`domain/`: `bkt.ts`,
  `planner.ts`, `review-schedule.ts`, `review-queue.ts`...), `model-settings`,
  `content-generation` (`handlers/`, `domain/`).
- Queue BullMQ (khai báo tại `src/messaging/queues.ts`, đăng ký tại
  `QueueModule`): producer ở `core-api` gồm `document_processing`,
  `document_enrichment`, `content_generation`, `answer_grading`,
  `essay_grading`, `canvas_sync`, `micro_content_video`, `outbox_relay`;
  consumer: `worker_results`. `canvas_sync` và `question_bank_sync` (xuất
  ngân hàng câu hỏi sang Canvas) do chính core-api vừa đẩy vừa xử lý.
- Outbox (`src/messaging/outbox/`): trigger PG bắn kênh `outbox_channel`; LISTEN + fallback poll 15s,
  debounce 50ms, claim batch 10, lock PROCESSING quá 10 phút coi như chết,
  retry backoff 2^n giây, lỗi lần thứ 10 -> DEAD_LETTER.
- worker_results (`src/messaging/worker-results/`): concurrency 1, handler phải idempotent (chỉ áp dụng khi
  dòng còn trạng thái chờ); `onFinalFailure` chạy TRONG process() để gỡ
  dòng chờ; có `salvageEnvelope` cứu envelope lỗi format.
- Canvas REST client: `src/integrations/canvas/canvas-api.client.ts`; rewrite public URL ->
  internal khi CANVAS_API_URL nội bộ; compose map `canvas.docker:host-gateway`
  (Canvas chặn host.docker.internal bằng Blocked hosts).
- Logger (`src/infra/logging/`): dùng `nestjs-pino` (`LoggerModule.forRoot`,
  `createBootstrapLogger` ngay từ `NestFactory.create` — không dùng
  `bufferLogs`, nên log khởi động và lỗi DI/constructor xuất JSON ngay từ
  dòng đầu) cấu hình qua `APP__LOG_LEVEL` (mức kiểu Python, mặc định
  `INFO`) và `APP__JSON_LOGS` (`true` -> JSON một dòng, ngược lại `pino-pretty`);
  các khóa JSON khớp structlog (`event`, `timestamp`, `level`, `logger`,
  `service: "core-api"`, `request_id`, kèm `user_id`/`course_id` gắn tại
  `BffJwtGuard`), access log mang `logger: "HttpAccess"`;
  `BullMqErrorLogger` gắn listener `error` cho các `Queue`/`Worker` sau
  `onApplicationBootstrap`; `HttpExceptionLoggingFilter` bắt toàn cục
  (`@Catch()`), đổi lỗi DB mã `22P02`, `22021` (`src/infra/prisma/invalid-input-error.ts`)
  thành 400 `"Tham số không hợp lệ."` kèm `db_code`/`model`, và ghi
  `warning` cho 4xx (trừ `GET /metrics`). Quy ước: không bao giờ ghi
  `authorization`, `cookie`, `roles`, body request/response hay giá trị đầu
  vào sai vào log.
- Test: `pnpm test` (jest). Env dev: PORT=4000.

### web/ (Next.js 16, React 19, pnpm) — nhánh main
- **CẢNH BÁO (web/AGENTS.md): Next.js này có breaking change so với kiến
  thức sẵn có — đọc `node_modules/next/dist/docs/` trước khi viết code.**
- BFF thuần: không DB riêng; session LTI trong Redis (`lib/session.ts`,
  sliding TTL + trần SESSION_MAX_AGE, cookie httpOnly + fallback `sid`).
- `lib/core-api.ts`: HTTP client (`fetch`, `no-store`) tới `CORE_API_INTERNAL_URL`,
  mỗi call ký JWT (`lib/bff-jwt.ts`, key `web/keys/bff-to-core.pem`, kid `bff-2026-05`).
- `lib/tutor.ts`: HTTP/SSE tới ai-tutor `/v1/tutor/messages`, timeout 120s.
- Routes: `/lti/login` + `/lti/launch` (OIDC+launch), `/lti/deep-link`
  (composer chọn bài), `/lti/asset-processor` + `/lti/essay-report`,
  `/.well-known/jwks.json`; UI instructor `/manage/{dashboard,curriculum,
  documents,lessons,review,quizzes,micro-content,media,models,chat}`; UI
  learner `/learn/{dashboard,courses,lessons,quizzes,micro-content}`;
  `/api/*` là BFF proxy. `lib/lti-roles.ts` map role LTI ->
  instructor/learner/ta/administrator.
- Learning agent FE (15/11): `/learn/courses/[id]/mastery` (người học tự xem
  qua GetLearnerSummary), `/manage/mastery` (GV: kho luyện theo LO + ma trận
  SV × LO qua GetCourseMastery, chi tiết 1 SV qua ?userId). Types dùng chung:
  `lib/mastery.ts`; nav item "mastery" trong instructor-nav. planner.ts và
  review-schedule.ts đã nối vào GetLearnerSummary (15/11 chiều): summary trả
  thêm `plan` (Decision của planner) và `review` (lịch ôn Leitner dẫn xuất,
  quan sát sau mốc đạt coi như lần ôn); FE learner hiển thị thẻ gợi ý + hạn
  ôn. Vẫn stateless từ quiz_attempts — chưa có sự kiện xem nguồn
  (sourceViews=0) và tạm dừng đợt (paused=false) nên R2 chỉ kích theo số quan
  sát, R3 coi mọi chuỗi sai là "từ lần xem nguồn gần nhất".

### worker/ (Python 3.10+, uv, BullMQ python) — nhánh master
- **Cấu trúc gói `worker/worker/` & luật phụ thuộc** (khóa bằng
  `tests/unit/test_package_layout.py`; mỗi gói có docstring `__init__.py`):
  `runners → container → use_cases → reporters, services → adapters`.
  - `runners/`: 6 runner — document, enrichment, content_generation,
    answer_grading, micro_content_video, outbox (đường dẫn
    `worker.runners.<x>_worker` được compose/Dockerfile/pyproject dùng, giữ
    nguyên). `bullmq_jobs.py` (`is_final_attempt`, `job_attempt`),
    `content_generation_jobs.py` (parse lệnh → request 6 loại nội dung). Chỉ
    runners import runners. Entry `dev_reload` trong dev.
  - `container/`: mỗi runner một module (`document`, `enrichment`,
    `content_generation`, `answer_grading`, `outbox`, `micro_content_video`)
    + `base.py` (builder hạ tầng) + `llm.py` (registry model theo task,
    `TaskRoles`).
  - `reporters/`: NƠI DUY NHẤT dựng `kind`/`result_id`/payload gửi
    `worker_results`, mỗi loại kết quả một module (`document_processing`,
    `enrichment_content`, `curriculum_import`, `content_generation`,
    `grading`, `micro_content_video`). Use case/runner gọi reporter, không tự
    gọi `publisher.publish*`/`make_result_id`.
  - `adapters/`: I/O riêng của worker (`result_publisher.py` — transport
    BullMQ, id theo trạng thái RUNNING/SUCCEEDED/FAILED, retry gửi lại cùng
    id, BullMQ bỏ trùng; `model_binding_store`, `course_document_index`,
    `ai_runtime_llm_client`); không import phần khác của `worker`.
  - `services/`: `outbox_projector`, `essay_text`, `processing_generation`;
    `services/video/`: đường ống video (slide, Manim, edge-tts, phụ đề, ffmpeg).
  - `use_cases/`: run_pipeline (parse->chunk->embed->store), run_enrichment,
    generate_curriculum_quiz, generate_lesson_cards, generate_micro_outline/
    quiz, generate_video_script, render_micro_content_video (storyboard `visual`
    chọn slide PDF, `bullet_reveal` hoặc sơ đồ Manim `flow`/`array`/`stack` từ
    JSON đã kiểm tra, dựng bởi `services/video/diagram_generator.py`;
    `visual_mode` `MANIM_*` chạy mẫu thuật toán hoặc code Manim do LLM/giảng
    viên viết qua `services/manim_generator.py` và thắng `visual`, clip hỏng thì
    lùi về slide + gửi `fallback_*`; ảnh 1080p, zoom nhẹ;
    edge-tts retry cùng giọng; ffmpeg chuẩn hóa âm lượng -16 LUFS). Manim nằm ở
    extra `video`, image Docker cài Cairo/Pango, không cần LaTeX cho `Text`.
    Các use case khác: grade_short_answers, grade_essay_submission,
    grade_micro_content_answers, extract_relations (knowledge graph PG),
    curriculum_import. Use case không import nhau: phần chung ở
    `use_cases/shared/` (`llm_role`, `quiz_schema`, `rubric_grading`,
    `verification` — vòng chấm/sửa, từ vòng 1 chỉ chấm lại câu vừa sửa —
    `lo_context`, `generated_content`, `chunk_text`, `grading_verdicts`,
    `question_batch` — kiểm schema từng câu —, `quiz_pipeline` — sinh → bỏ
    trùng → kiểm → sinh bù một lần —, `quiz_rules` — luật cách viết bằng
    code —, `evidence_quote` — câu trích nguyên văn phải có trong nguồn —,
    `quiz_judge` — giám khảo hai lượt: tự giải không xem đáp án với hai thứ
    tự phương án, rồi chấm có đáp án; Bloom/LO/phương án sai chỉ cảnh báo —,
    `quiz_items`).
  - Luồng quiz theo LO (`generate_curriculum_quiz`): ngữ cảnh luôn qua MCP
    (kèm `source_document_ids`, 5–10 đoạn theo số câu), luật + câu trích
    chạy trước giám khảo, ba vai model theo task: `quiz_generation` (viết),
    `quiz_verification` (chấm), `quiz_regeneration` (sửa). Quiz micro dùng
    chung schema/luật/sinh bù nhưng giữ giám khảo một lượt theo dải trang.
    Hồ sơ (`verification_evidence`, criterion `two_pass_judge`) mang cảnh báo
    cho trang `/manage/review`.
  - `prompts/` tách riêng từng loại; `bloom_guide.py` là bảng hướng dẫn 6
    mức Bloom (bản nháp, cần giảng viên duyệt), `quiz_judge.py` là prompt
    giám khảo hai lượt.
- Lỗi format payload -> `UnrecoverableError` (không retry).

### packages-ai/ = document-chunk (Python lib, clean architecture) — nhánh dev
- `domain/ports` (parser, chunker, embedder, vector_store, graph_store,
  metadata_store, job_queue, llm_client...) + `adapters/` (parsers: PyMuPDF
  fast-path, Docling OCR optional extra `ocr`, docx/pptx/markdown; chunkers:
  heading/structural/llamaindex; embedders: bge local / grpc remote; graph:
  neo4j/noop; metadata: postgres_*; storage: minio) + `application/use_cases`
  (process_document, search_chunks, course_tools...) + `delivery/`
  (grpc/http/mcp — LEGACY, chỉ còn chạy dưới profile `legacy`, sẽ xóa theo
  docs/embedding-service-migration.md §9).

### ai-sdk/ = ai-runtime-sdk — nhánh master
- Model runtime provider-neutral. `src/ai_runtime/catalog.py` là NƠI DUY
  NHẤT khai báo model: profile name -> provider (gemini/deepseek/
  openai-compatible), key chỉ giữ TÊN biến env. Tasks: quiz_generation,
  quiz_verification, quiz_regeneration, enrichment, tutor. Admin đổi binding
  qua `/manage/models` (bảng `llm_model_bindings`), thắng env. MCP client:
  `ai_runtime/mcp/learning_context.py`.

### ai-tutor/ (FastAPI :8010) — nhánh master
- Chatbot bám tài liệu khóa học, 3 mode: `vector` (1 search + 1 LLM call),
  `tools` (model tự gọi tool, tối đa 5), `graph` (tools + get_relations, tối
  đa 6). Giao thức tool TỰ ĐỊNH NGHĨA bằng JSON thuần (`agent.py`), không
  dùng function-calling provider -> 2 provider chạy giống nhau; nhắc lại tối
  đa 2 lần nếu sai format. Không DB: mọi dữ liệu qua tools của mcp-service.

### mcp-service/ (FastMCP :8001/mcp)
- Tools: retrieve_quiz_context (nhận `source_document_ids` để chỉ lấy đoạn
  của LO trong tài liệu giảng viên chọn), search_course_chunks, get_document_page,
  list_course_documents, get_course_outline, get_neighbor_chunks,
  get_concept_relations. Embedding qua GrpcEmbedder (không load BGE local),
  không dùng Neo4j.

### embedding-service/ (gRPC :50061->50051)
- Process duy nhất giữ BGE-M3 (~3GB RAM, fp16, dim 1024); backend thay thế:
  OpenAI-compatible embeddings API (`MODEL__BACKEND=openai`). Health check
  gRPC health probe. Proto: `da_platform.embedding.v1` (service-sdk/proto,
  generated vào service-sdk).

### service-sdk/ = da_service_sdk
- gRPC client SDK cho embedding-service (generated pb2 + client + models),
  dùng bởi worker/mcp-service.

### video-mcp/ (Go)
- MCP server YouTube: search_youtube_videos, get_youtube_transcript,
  create_youtube_segment (<=5 phút). Có REST /api/* tương đương + preview
  HTML + token auth. Compose riêng: docker-compose.video.yml.

### document-inspector/ (FastAPI :8002, profile `tools`)
- Dev-only: soi parse/chunk document, không DB/embedding.

### contracts/ (root, không phải submodule)
- `proto/llm_model_catalog.json`: danh mục profile model AI (mount vào `/app/proto` của `core-api`).
- `integration-events/v1/*.json`: JSON schema mọi event qua queue
  (envelope, document-processing-*, content-generation-*,
  *-grading-requested/result, micro-content-*, curriculum-import-result...).
- `artifacts/v1/`, `fixtures/v1/valid/`. Kiểm: `scripts/check_content_schema.py`,
  `scripts/check_model_catalog.py`.

### worker kết quả & event flow (tóm tắt)
core-api enqueue (BullMQ) -> worker xử lý -> publish `worker_results`
(envelope JSON theo contracts) -> core-api WorkerResultsProcessor áp vào DB
-> ghi outbox_events -> OutboxService relay -> outbox_relay queue ->
outbox-worker project Qdrant/Neo4j.

## 3. Tích hợp Canvas

- Fork ở `../canvas-lms` (KHÔNG nằm trong meta-repo), branch `do-an-canvas`,
  origin = github.com/canxphung/canvas-lms. Chỉnh sửa local gồm 2 commit:
  1. `e73bc58` S3 path-style addressing cho MinIO (config/amazon_s3.yml,
     file_store.yml, `lib/canvas/aws.rb`, s3_backend.rb + spec).
  2. `dac5031` RCE nginx config + docker-compose.rce.yml + đổi MinIO sang
     image pgsty.
  Còn lại là merge upstream Instructure. Canvas dev chạy port 3000 trên
  host; core-api gọi CANVAS_API_URL=http://canvas.docker:3000.
- core-api đồng bộ từ Canvas REST: syllabus (curriculum import), modules ->
  document placement, files (canvas-document-sync, auto-sync interval
  900s, cooldown sau launch 120s), NRPS roster, AGS writeback điểm +
  submission URL cho SpeedGrader, Asset Processor nhận bài luận qua
  `/lti/asset-processor` + notices.
- Setup: docs/canvas_lti_setup.md; scripts tiện ích: scripts/canvas-doctor,
  scripts/canvas_service_user.rb; env mẫu `.env.canvas.example`.
- `../da-lti-handoff/`: ghi chú handoff (binh.md, thien.md). Cũng có
  `../da-platform-qb` (question bank?).

## 4. Deploy & vận hành

- `deploy/docker-compose.prod.yml`: image GHCR theo IMAGE_TAG, KHÔNG publish
  port nào (chỉ cloudflared ra ngoài), object storage = Cloudflare R2 (vẫn
  biến MINIO__*), mỗi service một PG role riêng (deploy/postgres/roles.sql),
  mọi secret bắt buộc (`:?`). `deploy.sh <tag>` triển khai.
- CI/CD (viết lại 19/11/2026), tập trung ở meta-repo:
  - `.github/workflows/ci.yaml`: PR + push `dev`/`master` → matrix 12 thành
    phần (contracts, core-api, web, worker, packages-ai, ai-sdk, ai-tutor,
    mcp-service, embedding-service, service-sdk, document-inspector,
    video-mcp), mỗi cái gọi `component.yaml`; push mà test xanh → gọi
    `images.yaml` build + đẩy 7 image lên `ghcr.io/252-da/da-*` với tag
    `:<sha meta-repo>` và `:<nhánh>`. Deploy vẫn chạy tay `deploy.sh <sha>`.
  - Lệnh kiểm tra của mọi thành phần nằm ở MỘT chỗ:
    `scripts/ci/test-component.sh <thành-phần>` (chạy local được, `--list`).
    Submodule kéo bằng `scripts/ci/init-submodules.sh` (luôn bỏ `report`).
  - Repo con (worker, packages-ai, ai-tutor, core-api, web) chỉ có workflow
    mỏng gọi `252-DA/da-platform/.github/workflows/component.yaml@dev`: lấy
    da-platform `dev` làm nền rồi đặt commit của repo con vào. Không còn SHA
    repo anh em ghim cứng (cơ chế `materialize@<sha>` cũ đã bỏ). ai-sdk giữ CI
    riêng vì tự đứng được.
  - ESLint core-api trong CI chặn luật phân tầng, prettier (đã format toàn
    bộ 19/11; lỗi định dạng thì `pnpm format`, kiểm bằng `pnpm format:check`)
    + mọi luật khác, trừ danh sách luật nợ cũ (`no-unsafe-*`...) liệt kê
    trong script.
- Observability: deploy/docker-compose.observability.yml (Prometheus +
  Grafana + Loki + Alloy); metrics port 909x per service; tracing OTLP off
  mặc định.
- Backup: deploy/backup.sh. Tunnel: deploy/cloudflared.da-platform.yml.
- Compose dev tắt IPv6 trong mọi container (tránh treo DNS AAAA).

## 5. Quy ước khi sửa code

- Code comment/log chủ yếu tiếng Việt — giữ nguyên phong cách đó.
- API giữa `web` và `core-api`: tạo HTTP endpoint + DTO (`class-validator`)
  trong controller `core-api` (bảo vệ qua `BffJwtGuard`), rồi thêm method vào
  `web/src/lib/core-api.ts`.
- Event mới qua queue: thêm JSON schema vào contracts/integration-events/v1
  + fixture valid, handler đăng ký `@WorkerResultHandler` trong module domain.
- Model mới: chỉ thêm profile vào ai-sdk catalog.py + llm_model_catalog.json,
  KHÔNG hardcode provider/model ở nơi khác.
- Test: chạy y như CI bằng `scripts/ci/test-component.sh <thành-phần>`
  (đặt `UV_PROJECT_ENVIRONMENT` nếu không muốn đụng .venv của mình). Lẻ:
  core-api `pnpm test`; web `pnpm test:lti`; python repos `uv run
  pytest` (mỗi repo có .venv riêng); video-mcp `go test ./...`. Kiểm web đầy
  đủ (tsc + test client coreApi so route hai chiều với controller core-api +
  test LTI, chạy trong container): `scripts/test-web-core-api.sh`.
- Env mẫu: `.env.team.example`, `.env.canvas.example`, `.env.tailscale.example`.
  Secret thật qua Infisical (`.infisical.json`), không commit .env.
- report/: LaTeX báo cáo LVTN (bản chính `lvtn_en/`), không liên quan runtime.

## 6. Những điểm dễ sai / đã biết

- Submodule mặc định detached HEAD — phải `git switch <branch>` trước khi
  code; commit repo con TRƯỚC rồi mới bump pointer ở root.
- Không hạ Postgres xuống 17 (schema cần uuidv7).
- Judge chấm/kiểm câu hỏi phải KHÁC model sinh câu hỏi
  (docs/quiz-generation-redesign.md §7.8).
- Chế độ graph của chatbot đọc `knowledge_relations` trong POSTGRES, khác
  graph Neo4j (projection heading/concept từ outbox-worker).
- grpc-server/http-api/mcp-server trong packages-ai là LEGACY (profile
  `legacy`), bề mặt đã chuyển về core-api/mcp-service.
- Theo archify review (19/10): queue micro-content script/render chưa có
  consumer đủ, payload chấm micro-content chưa khớp parser worker — kiểm
  lại code mới nhất trước khi tin.
