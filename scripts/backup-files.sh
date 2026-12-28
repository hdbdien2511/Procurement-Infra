#!/usr/bin/env bash
# Sao lưu volume RustFS. Chép khi đang chạy: tệp ghi dở có thể không nhất quán.
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; . ./.env; set +a
. scripts/lib-metrics.sh
mkdir -p backups
name="files-$(date +%Y%m%d-%H%M%S).tar.gz"
volume="${COMPOSE_PROJECT_NAME:-procurement-dev}_rustfsdata"
done_ok=0
trap 'if [ "$done_ok" != 1 ]; then rm -f "backups/$name"; backup_metrics files 0; fi' EXIT
# docker run tự tạo volume rỗng nếu sai tên, nên kiểm tra trước
docker volume inspect "$volume" > /dev/null
(umask 077; docker run --rm --network none -v "$volume:/data:ro" redis:7-alpine tar -czf - -C /data . > "backups/$name")
done_ok=1
backup_metrics files 1
echo "Backup: backups/$name"
