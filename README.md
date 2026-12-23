# emerald-ai-autoplay

ポケットモンスター エメラルド（日本語版）を、AI（Codex / Claude Code）が画面とメモリを読みながらボタン入力だけで進める実験用のコードです。Mac 上の Node.js で mGBA のコア（WebAssembly）を16倍速で動かし、Python から入力を送り、ブラウザの「観戦室」で映像と操作履歴を見られます。

*English summary:* Experimental harness that lets an AI agent (Codex / Claude Code) play the Japanese release of Pokémon Emerald through button inputs only. Node.js runs the mGBA core (WebAssembly) at 16x, `state.mjs` reads party, map, collision and battle data from RAM, `gamectl.py` sends inputs and serves a viewer page. No ROM, save file or emulator binary is included.

解説記事（日本語・英語）: https://hack.soraxiom.com/

## 含まれないもの

- **ROM とセーブ。** 自分で持っているカートリッジから吸い出した日本語版エメラルド（BPEJ、CRC32 `4881f3f8`）を用意してください。`rom/BPEJ.gba` に置くか、環境変数 `EMERALD_ROM` で場所を指定します。
- **エミュレーター。** [GB-Link Switch LDN](https://github.com/GB-Link/GB-Link-Switch-LDN)（AGPL-3.0）の `web/js/emu/emulator.js` と `web/emulator/`（`mgba-gba.js`・`mgba-gba.wasm`・`audio-worklet.js`）を使います。そのプロジェクトの手順で用意して、このフォルダの `external/GB-Link-Switch-LDN-latest/` に置いてください。

## 構成

| ファイル | 役割 |
|---|---|
| `state.mjs` | RAM から手持ち・マップと座標・通行判定・戦闘中のHPとPP・プレイ時間・バッジを読む |
| `player.mjs` | エミュレーターを動かし、ローカルの HTTP で状態と入力を受け付ける |
| `gamectl.py` | observe / press / plan / decision、auto walk / talk / fight / heal / save、観戦室のサーバー（`serve`） |
| `pilot.py` `drive.py` `routes.py` `race.py` `chart.py` | 自動操作の部品、一括入力、経路の記録、計測、区間の自動実行 |
| `quota.py` | Codex の利用率（5時間60%・週80%）で入力を止める |
| `index.html` | 観戦室（約70ミリ秒ごとに映像を更新、一時停止ボタンつき） |
| `clear/run.mjs` ほか | 状態を毎回復元して実行し、また保存するワンショット実行。`core.js` `nav.js` は段差・高さ・なみのり・ワープを考えた経路探索 |
| `session/bpej-screens.json` | メニュー画面の判定に使う画面領域の CRC（画像は含まない） |
| `AGENTS.md` | AI エージェント向けの操作ルール |
| `docs/details.md` | 仕組みと手順の詳しいメモ |

## 使い方（概要）

Node.js 24 と Python 3 を使います。

```sh
node player.mjs                 # ゲームを起動（rom/BPEJ.gba か EMERALD_ROM）
python3 gamectl.py serve        # 観戦室 http://127.0.0.1:18779/
python3 gamectl.py observe      # 状態を JSON で表示
```

ワンショット実行:

```sh
cd clear
node run.mjs --boot my-save.sav   # ゲーム内のセーブから開始
node run.mjs "12,5 talk"          # 座標まで移動して会話を送る
```

`観戦.command` は Mac で両方を起動します。Tailscale があれば、そのアドレスでもスマホから観戦できます（ボタン入力は Mac 内だけ）。

## 注意

- 実験中のコードで、ほかの環境での動作は確かめていません。
- 第三者の ROM・セーブを配布したり、ダウンロードしたりしないでください。

## ライセンス

AGPL-3.0（GB-Link Switch LDN のエミュレーター部分を使うため）。`LICENSE` を参照してください。
