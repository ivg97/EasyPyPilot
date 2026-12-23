#!/usr/bin/env bash
# Install EasyPyPilot as systemd user services.
# Safe to re-run: existing config files are not overwritten.
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
HOME_DIR="${EASYPYPILOT_HOME:-$HOME/easypypilot}"
CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/easypypilot"
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
UV_BIN="$(command -v uv)"

echo "Проект:  $PROJECT_DIR"
echo "Данные:  $HOME_DIR"
echo "Конфиг:  $CONFIG_DIR"
echo "Юниты:   $UNIT_DIR"

cd "$PROJECT_DIR"
"$UV_BIN" sync
make locales

mkdir -p "$HOME_DIR" "$CONFIG_DIR" "$UNIT_DIR"

if [ ! -f "$CONFIG_DIR/bootstrap.yaml" ]; then
    cp config/bootstrap.example.yaml "$CONFIG_DIR/bootstrap.yaml"
    echo "Создан $CONFIG_DIR/bootstrap.yaml"
fi

if [ ! -f "$CONFIG_DIR/env" ]; then
    cp .env.example "$CONFIG_DIR/env"
    chmod 600 "$CONFIG_DIR/env"
    echo "Создан $CONFIG_DIR/env (заполни токены, права 600)"
fi

"$UV_BIN" run --project "$PROJECT_DIR" easypypilot db init

render() {
    local template="$1" target="$2"
    sed \
        -e "s|@PROJECT_DIR@|$PROJECT_DIR|g" \
        -e "s|@HOME_DIR@|$HOME_DIR|g" \
        -e "s|@CONFIG_DIR@|$CONFIG_DIR|g" \
        -e "s|@USER@|$USER|g" \
        -e "s|@PATH@|$PATH|g" \
        -e "s|@UV@|$UV_BIN|g" \
        "$template" > "$target"
}

render scripts/easypypilot.service.in "$UNIT_DIR/easypypilot.service"
render scripts/easypypilot-http.service.in "$UNIT_DIR/easypypilot-http.service"
render scripts/easypypilot-backup.service.in "$UNIT_DIR/easypypilot-backup.service"
cp scripts/easypypilot-backup.timer "$UNIT_DIR/easypypilot-backup.timer"

systemctl --user daemon-reload
systemctl --user enable --now easypypilot-backup.timer
loginctl enable-linger "$USER" >/dev/null 2>&1 || true

cat <<EOF

Установка завершена.

Дальше:
1. Заполни токены: $CONFIG_DIR/env
2. Настрой YouGile:
   $UV_BIN run --project $PROJECT_DIR easypypilot config set yougile.board_id <ID>
   $UV_BIN run --project $PROJECT_DIR easypypilot config set yougile.columns.todo <ID>
3. Добавь проекты:
   $UV_BIN run --project $PROJECT_DIR easypypilot project add <name> <path> --forge gitlab --remote <url>
4. Запусти сервисы:
   systemctl --user enable --now easypypilot easypypilot-http

EOF
