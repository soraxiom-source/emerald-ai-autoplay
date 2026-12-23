#!/bin/zsh
# Claude/Codex のワンショット実行（clear/run.mjs）を観戦する。ダブルクリックで起動。
cd "${0:A:h}" || exit 1
if ! command -v node >/dev/null 2>&1; then export PATH="/Applications/ChatGPT.app/Contents/Resources:$PATH"; fi
url=http://127.0.0.1:18779
lsof -ti tcp:18779 | xargs kill 2>/dev/null
sleep 0.5
args=(--clear)
ts=/Applications/Tailscale.app/Contents/MacOS/Tailscale
if [[ -x $ts ]] && ip=$(TAILSCALE_BE_CLI=1 $ts ip -4 2>/dev/null) && [[ -n $ip ]]; then
    args+=(--vpn "$ip")
    echo "iPhone（Tailscale接続中）: http://$ip:18779/"
fi
python3 gamectl.py serve "${args[@]}" &
server=$!
trap 'kill "$server" 2>/dev/null' EXIT
sleep 1
open "$url/"
echo "観戦室: $url/  （このウィンドウを閉じると止まります）"
wait "$server"
