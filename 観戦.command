#!/bin/zsh
cd "${0:A:h}" || exit 1
# Prefer the Mac's own node (Claude Code / Homebrew); fall back to the one bundled with ChatGPT/Codex.
if ! command -v node >/dev/null 2>&1; then
    export PATH="/Applications/ChatGPT.app/Contents/Resources:$PATH"
fi
url=http://127.0.0.1:18779
if curl -fsS "$url/status" >/dev/null 2>&1; then
    open "$url/"
    exit
fi
mode=()
server_args=()
if [[ "$1" == "--trial-vpn" ]]; then
    mode=(--trial)
    if [[ -s session/latest-trial ]]; then
        mode+=("--from=$(<session/latest-trial)")
    fi
    ip=$(TAILSCALE_BE_CLI=1 /Applications/Tailscale.app/Contents/MacOS/Tailscale ip -4) || exit 1
    server_args=(--vpn "$ip")
    echo "スマホ観戦 http://$ip:18779/"
fi
node player.mjs "${mode[@]}" &
player=$!
python3 gamectl.py serve "${server_args[@]}" &
dashboard=$!
trap 'kill "$dashboard" "$player" 2>/dev/null' EXIT
trap 'exit' INT TERM HUP
for attempt in {1..50}; do
    if curl -fsS "$url/status" 2>/dev/null | grep -q '"connected": true'; then
        open "$url/"
        wait "$player"
        exit
    fi
    sleep 0.2
done
echo 'ゲームに接続できませんでした'
exit 1
