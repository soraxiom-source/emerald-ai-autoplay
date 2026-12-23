# エメラルド自動プレイ（Codex / Claude 共通ルール）

CodexはこのAGENTS.md、Claude CodeはCLAUDE.md（このファイルを読み込むだけ）を読む。ルールはここだけで管理する。

## 対象
- ROMは日本語版エメラルド（BPEJ、CRC32 4881f3f8）専用。自分のカートリッジから吸い出したものを `rom/BPEJ.gba` に置くか、環境変数 `EMERALD_ROM` で指定する。読み取りはメモリから（state.mjs）、ゲームを進めるのはボタン入力のみ。
- 詳細な仕組みは README.md。

## 推奨: ワンショット実行（clear/run.mjs）
長時間プロセスもチャットの標準入力も不要。毎回エミュレーター全体の状態を復元→コマンド実行→保存する。
```sh
cd emerald/clear
node run.mjs --boot my-save.sav            # セーブから新規に開始（現在の状態を上書き）
node run.mjs "12,5 talk A:9:40:3"          # コマンドを実行。最後に状態JSONを1行出力
node run.mjs --cp before-gym "..."         # 実行前の状態を states/before-gym.gz に退避
node run.mjs --restore before-gym          # 退避した状態に戻す
node run.mjs save                          # ゲーム内SRAMを result.sav に書き出す
```
- 状態は `clear/states/current.gz`、画面は `clear/live.png`（観戦室と共通）と `clear/now.png`。
- コマンド（clear/core.js）: `X,Y` 同一マップ内を経路探索で移動（野生戦・会話を自動処理）／`talk` 会話をBで送る／`!` 戦闘を処理／`A:保持:待機:回数`・`B`・`Start`・`Select`・`w:フレーム` ボタン／`Up:フレーム:待機` 方向／`near` `map` `grid` 地図表示／`save`。
- 観戦: `python3 gamectl.py serve --clear` で http://127.0.0.1:18779/ 。`clear/pause` があると入力を止める（観戦室の一時停止ボタン）。勝手に消さない。

## 安全ルール
- オーナーの再開指示なしに `resume` や pause の解除をしない。
- 大きな区間（ジム、ボス戦、なみのり移動）の前は `--cp` で状態を退避する。
- 既存の .sav は上書きしない。書き出しは result.sav か新しい名前で。

## エージェント別
- `EMERALD_AGENT=codex`（既定）: quota.py が最新の `~/.codex/sessions/**/rollout-*.jsonl` から利用率を読み、60%/週80%で入力停止。特定ログに固定するなら `CODEX_ROLLOUT=パス`。
- `EMERALD_AGENT=claude`: Claude には利用率ログがないので quota は常に ok。1回の run.mjs で長くなりすぎないよう区間を分けて実行する。
- 観戦.command は Mac の node を優先し、無ければ ChatGPT.app 同梱の node を使う。
