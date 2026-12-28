# Ghi số đo cho node-exporter (textfile collector). Dùng bằng: source.
METRICS_DIR="${METRICS_DIR:-monitoring/textfile}"

# write_metrics <ten>  (nội dung đọc từ stdin, ghi nguyên tử)
write_metrics() {
  mkdir -p "$METRICS_DIR"
  local tmp="$METRICS_DIR/.$1.tmp"
  cat > "$tmp"
  chmod 644 "$tmp"
  mv "$tmp" "$METRICS_DIR/$1.prom"
}

# backup_metrics <db|files> <0|1>  (giữ lại mốc thành công cũ khi lần này lỗi)
backup_metrics() {
  local target="$1" ok="$2" last=""
  if [ "$ok" = 1 ]; then
    last="$(date +%s)"
  elif [ -f "$METRICS_DIR/backup_$target.prom" ]; then
    last="$(awk '/^procurement_backup_last_success/ {print $2}' "$METRICS_DIR/backup_$target.prom")"
  fi
  {
    echo "procurement_backup_last_run_success{target=\"$target\"} $ok"
    if [ -n "$last" ]; then echo "procurement_backup_last_success_timestamp_seconds{target=\"$target\"} $last"; fi
  } | write_metrics "backup_$target"
}
