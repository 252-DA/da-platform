#!/usr/bin/env bash
# Bootstrap & triển khai da-platform lên 1 máy ảo Ubuntu 24.04 (Azure / VPS).
#
# Cách dùng (từ thư mục gốc repo):
#   chmod +x deploy/cloud/bootstrap-vm.sh
#   ./deploy/cloud/bootstrap-vm.sh [--full] [--seed-demo] [--init-only]
#
# Tuỳ chọn:
#   --full       Bật thêm cụm Phase 1 đầy đủ (Neo4j, AI Tutor, Enrichment, Grading)
#                — khuyến nghị dùng trên VM >= 16 GB RAM (vd. Standard_B4ms).
#   --seed-demo  Tạo sẵn user/course mẫu trong PostgreSQL và phiên giảng viên
#                `cloud-demo` (30 ngày) trong Redis để mở giao diện ngay mà
#                không cần launch qua Canvas LTI.
#   --init-only  Chỉ cài Docker, swap, sinh khóa TLS/JWT và tạo .env.cloud rồi thoát.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/../.."

ENABLE_FULL=0
SEED_DEMO=0
INIT_ONLY=0

for arg in "$@"; do
  case "$arg" in
    --full) ENABLE_FULL=1 ;;
    --seed-demo) SEED_DEMO=1 ;;
    --init-only) INIT_ONLY=1 ;;
    -h|--help)
      sed -n '2,15p' "${BASH_SOURCE[0]}"
      exit 0
      ;;
    *)
      echo "Tham so khong hop le: $arg" >&2
      exit 1
      ;;
  esac
done

COMPOSE_FILE="deploy/cloud/docker-compose.cloud.yml"
ENV_FILE=".env.cloud"
KEYS_DIR="deploy/cloud/keys"

echo "==> [1/6] Kiem tra & tao Swap 4 GB (tranh OOM khi build/OCR/Manim)"
if [ "$(swapon --show | wc -l)" -eq 0 ] && [ ! -f /swapfile ]; then
  if [ "$(id -u)" -eq 0 ] || command -v sudo >/dev/null 2>&1; then
    SUDO="$(command -v sudo || true)"
    ${SUDO} fallocate -l 4G /swapfile || ${SUDO} dd if=/dev/zero of=/swapfile bs=1M count=4096 status=progress
    ${SUDO} chmod 600 /swapfile
    ${SUDO} mkswap /swapfile
    ${SUDO} swapon /swapfile
    if ! grep -q '/swapfile' /etc/fstab; then
      echo '/swapfile none swap sw 0 0' | ${SUDO} tee -a /etc/fstab >/dev/null
    fi
  else
    echo "Bo qua tao swap (khong co sudo/root)."
  fi
else
  echo "Swap da ton tai."
fi

echo "==> [2/6] Kiem tra Docker & Docker Compose"
if ! command -v docker >/dev/null 2>&1; then
  SUDO="$(command -v sudo || true)"
  ${SUDO} apt-get update
  ${SUDO} apt-get install -y ca-certificates curl gnupg openssl
  curl -fsSL https://get.docker.com | ${SUDO} sh
  if [ -n "${SUDO}" ] && id -nG "$USER" | grep -qv docker; then
    ${SUDO} usermod -aG docker "$USER" || true
  fi
fi

if ! docker info >/dev/null 2>&1; then
  echo "Can quyen truy cap Docker daemon (thu chay voi 'sudo' hoac dang nhap lai sau khi usermod -aG docker)." >&2
  exit 1
fi

echo "==> [3/6] Sinh cap khoa BFF (Ed25519) & LTI (RSA 2048)"
mkdir -p "$KEYS_DIR"
chmod 755 "$KEYS_DIR"

if [ ! -f "$KEYS_DIR/bff-to-core.pem" ] || [ ! -f "$KEYS_DIR/bff-to-core.pub.pem" ]; then
  openssl genpkey -algorithm Ed25519 -out "$KEYS_DIR/bff-to-core.pem"
  openssl pkey -in "$KEYS_DIR/bff-to-core.pem" -pubout -out "$KEYS_DIR/bff-to-core.pub.pem"
fi

if [ ! -f "$KEYS_DIR/lti.pem" ] || [ ! -f "$KEYS_DIR/lti.pub.pem" ]; then
  openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out "$KEYS_DIR/lti.pem"
  openssl pkey -in "$KEYS_DIR/lti.pem" -pubout -out "$KEYS_DIR/lti.pub.pem"
fi

# web container chay duoi uid 1001 (nextjs) nen can quyen doc file khoa mount :ro
chmod 644 "$KEYS_DIR"/*.pem

echo "==> [4/6] Chuan bi $ENV_FILE"
if [ ! -f "$ENV_FILE" ]; then
  cp deploy/cloud/.env.cloud.example "$ENV_FILE"
  sed -i \
    -e "s|CHANGE_ME_POSTGRES_PASSWORD|$(openssl rand -hex 16)|g" \
    -e "s|CHANGE_ME_REDIS_PASSWORD|$(openssl rand -hex 16)|g" \
    -e "s|CHANGE_ME_QDRANT_API_KEY|$(openssl rand -hex 16)|g" \
    -e "s|CHANGE_ME_NEO4J_PASSWORD|$(openssl rand -hex 16)|g" \
    -e "s|CHANGE_ME_MINIO_SECRET_16CHARS|$(openssl rand -hex 16)|g" \
    "$ENV_FILE"
  chmod 600 "$ENV_FILE"
  echo
  echo "Da tao moi $ENV_FILE va tu sinh mat khau noi bo ngau nhien."
  echo "Vui long mo $ENV_FILE, dien GEMINI_API_KEY (va SITE_ADDRESS neu da tro domain), roi chay lai:"
  echo "  ./deploy/cloud/bootstrap-vm.sh${ENABLE_FULL:+ --full}${SEED_DEMO:+ --seed-demo}"
  exit 0
fi

if grep -q 'CHANGE_ME_' "$ENV_FILE"; then
  echo "LOI: $ENV_FILE van con gia tri placeholder 'CHANGE_ME_...'. Hay cap nhat GEMINI_API_KEY va mat khau truoc khi chay tiep." >&2
  exit 1
fi

if [ "$INIT_ONLY" -eq 1 ]; then
  echo "Hoan tat --init-only."
  exit 0
fi

PROFILE_ARGS=()
if [ "$ENABLE_FULL" -eq 1 ]; then
  export NEO4J__ENABLED="true"
  PROFILE_ARGS+=(--profile full)
fi

DC=(docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE")

echo "==> [5/6] Build image, khoi dong kho du lieu & chay Prisma migrate"
"${DC[@]}" "${PROFILE_ARGS[@]}" build web core-api embedding-service mcp-service video-mcp document-worker
"${DC[@]}" --profile ops build migrate
if [ "$ENABLE_FULL" -eq 1 ]; then
  "${DC[@]}" "${PROFILE_ARGS[@]}" build ai-tutor
fi

DATA_SERVICES=(postgres redis qdrant minio)
if [ "$ENABLE_FULL" -eq 1 ]; then
  DATA_SERVICES+=(neo4j)
fi
"${DC[@]}" "${PROFILE_ARGS[@]}" up -d --wait --wait-timeout 240 "${DATA_SERVICES[@]}"
"${DC[@]}" --profile ops run --rm migrate

echo "==> [6/6] Khoi dong toan bo stack"
"${DC[@]}" "${PROFILE_ARGS[@]}" up -d --wait --wait-timeout 420

if [ "$SEED_DEMO" -eq 1 ]; then
  echo "==> Seed du lieu & phien demo (cloud-demo)"
  set -a
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  set +a

  DEMO_USER_ID="01a1f94a-71d0-743d-a8e5-74c456b01f70"
  DEMO_COURSE_ID="01a1f94a-71e6-7c70-97a8-eade510d71d2"

  "${DC[@]}" exec -T postgres psql -U "${POSTGRES_USER:-postgres}" -d "${POSTGRES_DB:-chunking}" <<SQL
INSERT INTO lms_user_mappings (internal_user_id, lms_type, lms_sub, display_name, role)
VALUES ('${DEMO_USER_ID}', 'canvas', 'cloud-demo-instructor', 'Giang vien Demo', 'instructor')
ON CONFLICT (internal_user_id) DO NOTHING;

INSERT INTO courses (course_id, lms_id, code, name, description)
VALUES ('${DEMO_COURSE_ID}', 'cloud:1', 'DEMO-MC-101', 'Micro-Content & AI Video Demo', 'Khoa hoc demo tren Cloud')
ON CONFLICT (course_id) DO NOTHING;

INSERT INTO course_memberships (user_id, course_id, role, source, status)
VALUES ('${DEMO_USER_ID}', '${DEMO_COURSE_ID}', 'instructor', 'launch', 'active')
ON CONFLICT (user_id, course_id, role) DO NOTHING;
SQL

  SESSION_JSON="{\"internalUserId\":\"${DEMO_USER_ID}\",\"courseId\":\"${DEMO_COURSE_ID}\",\"role\":\"instructor\",\"courseRole\":\"instructor\",\"roles\":[\"Instructor\"],\"lmsType\":\"canvas\",\"lmsSub\":\"cloud-demo-instructor\",\"displayName\":\"Giang vien Demo\",\"email\":\"instructor@demo.local\",\"lmsContextId\":\"cloud:1\",\"loIds\":[],\"chatbotEnabled\":true,\"ttlSeconds\":2592000}"
  "${DC[@]}" exec -T redis redis-cli -a "${REDIS_PASSWORD}" --no-auth-warning SET "session:lms:cloud-demo" "$SESSION_JSON" EX 2592000 >/dev/null

  SITE_VAL="${SITE_ADDRESS:-:80}"
  if [ "$SITE_VAL" = ":80" ] || [ "$SITE_VAL" = "http://:80" ]; then
    PUBLIC_IP="$(curl -fsS --max-time 3 https://api.ipify.org 2>/dev/null || hostname -I | awk '{print $1}')"
    BASE_URL="http://${PUBLIC_IP}"
  else
    BASE_URL="https://${SITE_VAL#https://}"
    BASE_URL="${BASE_URL#http://}"
    BASE_URL="https://${BASE_URL}"
  fi
  echo
  echo "Link Studio Micro-Content Demo:"
  echo "  ${BASE_URL}/manage/micro-content?sid=cloud-demo"
fi

echo
"${DC[@]}" "${PROFILE_ARGS[@]}" ps
echo "Hoan tat trien khai Cloud Stack!"
