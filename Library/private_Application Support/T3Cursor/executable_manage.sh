#!/bin/bash
set -euo pipefail

LABEL="local.willhard.t3cursor"
BUNDLE_ID="local.willhard.t3cursor"
SCRIPT_PATH="$(readlink -f "${BASH_SOURCE[0]}")"
SCRIPT_DIR="$(cd "$(dirname "$SCRIPT_PATH")" && pwd)"
SOURCE="$SCRIPT_DIR/T3Cursor.swift"

APP_DIR="$HOME/Applications/T3Cursor.app"
EXECUTABLE="$APP_DIR/Contents/MacOS/T3Cursor"
INFO_PLIST="$APP_DIR/Contents/Info.plist"

LAUNCH_AGENTS_DIR="$HOME/Library/LaunchAgents"
LAUNCH_AGENT_PLIST="$LAUNCH_AGENTS_DIR/$LABEL.plist"
LOG_DIR="$HOME/Library/Logs"
LOG_FILE="$LOG_DIR/T3Cursor.log"

DOMAIN="gui/$(id -u)"

usage() {
    cat <<EOF
Usage: $(basename "$0") <command>

Commands:
  build      Compile T3Cursor.swift and build a signed ~/Applications/T3Cursor.app
  check      Run T3Cursor --check without requesting permissions
  install    Write the LaunchAgent and bootstrap it (builds if missing)
  status     Show process, LaunchAgent state, and recent log lines
  restart    Kickstart the installed LaunchAgent
  uninstall  Remove the agent, app and log. Keep the sources and command managed by chezmoi.
EOF
}

find_signing_identity() {
    security find-identity -v -p codesigning 2>/dev/null \
        | awk -F'"' '/"Apple Development:/ { print $2; exit }' || true
}

cmd_build() {
    if [[ ! -f "$SOURCE" ]]; then
        echo "Source not found: $SOURCE" >&2
        exit 1
    fi

    echo "Building $APP_DIR"
    mkdir -p "$APP_DIR/Contents/MacOS"
    xcrun swiftc -O -parse-as-library "$SOURCE" -o "$EXECUTABLE"

    cat > "$INFO_PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleDevelopmentRegion</key>
    <string>en</string>
    <key>CFBundleExecutable</key>
    <string>T3Cursor</string>
    <key>CFBundleIdentifier</key>
    <string>$BUNDLE_ID</string>
    <key>CFBundleInfoDictionaryVersion</key>
    <string>6.0</string>
    <key>CFBundleName</key>
    <string>T3Cursor</string>
    <key>CFBundlePackageType</key>
    <string>APPL</string>
    <key>CFBundleShortVersionString</key>
    <string>1.0</string>
    <key>CFBundleVersion</key>
    <string>1</string>
    <key>LSUIElement</key>
    <true/>
</dict>
</plist>
EOF

    local identity
    identity="$(find_signing_identity)"
    if [[ -n "$identity" ]]; then
        echo "Signing with identity: $identity"
        codesign --force --sign "$identity" -i "$BUNDLE_ID" "$APP_DIR"
    else
        echo "No valid Apple Development identity found; signing ad-hoc"
        codesign --force --sign - -i "$BUNDLE_ID" "$APP_DIR"
    fi

    codesign --verify --strict "$APP_DIR"
    echo "codesign --verify --strict: OK ($APP_DIR)"
}

cmd_check() {
    if [[ ! -x "$EXECUTABLE" ]]; then
        echo "T3Cursor is not built: $EXECUTABLE (run build first)" >&2
        exit 1
    fi
    "$EXECUTABLE" --check
}

cmd_install() {
    if [[ ! -x "$EXECUTABLE" ]]; then
        cmd_build
    fi

    mkdir -p "$LAUNCH_AGENTS_DIR" "$LOG_DIR"
    cat > "$LAUNCH_AGENT_PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>$LABEL</string>
    <key>ProgramArguments</key>
    <array>
        <string>$EXECUTABLE</string>
    </array>
    <key>RunAtLoad</key>
    <true/>
    <key>LimitLoadToSessionType</key>
    <string>Aqua</string>
    <key>StandardOutPath</key>
    <string>$LOG_FILE</string>
    <key>StandardErrorPath</key>
    <string>$LOG_FILE</string>
</dict>
</plist>
EOF

    # Make install idempotent: bootout a previously loaded job, then bootstrap the new plist.
    launchctl bootout "$DOMAIN/$LABEL" >/dev/null 2>&1 || true
    launchctl bootstrap "$DOMAIN" "$LAUNCH_AGENT_PLIST"
    echo "LaunchAgent loaded: $LABEL"
    echo "Log: $LOG_FILE"
}

cmd_status() {
    echo "=== Process ==="
    pgrep -fl "$EXECUTABLE" || echo "not running"
    echo "=== LaunchAgent ==="
    if launchctl print "$DOMAIN/$LABEL" 2>/dev/null | grep -E 'state =|pid =|last exit code ='; then
        :
    else
        echo "not loaded ($DOMAIN/$LABEL)"
    fi
    echo "=== Log ($LOG_FILE) ==="
    if [[ -f "$LOG_FILE" ]]; then
        tail -n 10 "$LOG_FILE"
    else
        echo "no log file"
    fi
}

cmd_restart() {
    launchctl kickstart -k "$DOMAIN/$LABEL"
}

cmd_uninstall() {
    launchctl bootout "$DOMAIN/$LABEL" >/dev/null 2>&1 || true
    tccutil reset ListenEvent "$BUNDLE_ID" || true
    rm -f "$LAUNCH_AGENT_PLIST" "$LOG_FILE"
    rm -rf "$APP_DIR"
}

if [[ $# -ne 1 ]]; then
    usage >&2
    exit 2
fi

case "$1" in
    build)
        cmd_build
        ;;
    check)
        cmd_check
        ;;
    install)
        cmd_install
        ;;
    status)
        cmd_status
        ;;
    restart)
        cmd_restart
        ;;
    uninstall)
        cmd_uninstall
        ;;
    *)
        usage >&2
        exit 2
        ;;
esac
