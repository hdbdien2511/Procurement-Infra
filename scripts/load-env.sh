# Nạp .env ở thư mục hiện tại thành biến môi trường. Dùng bằng: source.
# Không source thẳng .env: giá trị có dấu cách (MIGRATE_CMD) sẽ bị shell chạy như một lệnh.
while IFS= read -r _line || [ -n "$_line" ]; do
  _line="${_line%$'\r'}"
  [[ "$_line" =~ ^[A-Za-z_][A-Za-z0-9_]*= ]] || continue
  _value="${_line#*=}"
  if [[ "$_value" == \"*\" || "$_value" == \'*\' ]]; then _value="${_value:1:${#_value}-2}"; fi
  export "${_line%%=*}=$_value"
done < .env
unset _line _value
