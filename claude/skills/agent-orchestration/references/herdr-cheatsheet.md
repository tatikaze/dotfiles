# herdr コマンド（orchestrator 用）

手元の **herdr 0.7.1** で実際に実行して確認した内容。
記事（LayerX ブログ）に出てくる `herdr agent prompt` / `herdr api schema` は 0.7.1 には存在しないので、以下に読み替える。

| 記事の記述 | 0.7.1 での実際 |
|-----------|---------------|
| `herdr agent prompt <target> "..."` | `herdr pane run <pane_id> "..."`（テキスト + Enter） |
| `agent prompt --wait --timeout` | 送信と待機は別コマンド。`pane run` の後に `herdr agent wait <target> --status idle --timeout MS` |
| `agent wait` の既定は idle/done/blocked | `--status` は**必須**（省略すると `missing required --status`） |
| コマンド経由では `truncated` が見えない | `herdr agent read` は JSON を返し、`result.read.truncated` を含む |

`herdr --version` で確認してから使うこと。バージョンが上がっていればコマンド体系が変わっている可能性がある。

## 宛先を引く

```bash
# 役割 → tab_id
herdr tab list --workspace $HERDR_WORKSPACE_ID
# tab_id → pane_id / agent_status / cwd
herdr agent list
```

`agent list` の各要素は `{agent, agent_status, cwd, foreground_cwd, pane_id, tab_id, terminal_id, workspace_id}`。
`agent_status` は `idle` / `working` / `blocked` / `done` / `unknown`。

役割 → pane_id の解決例:

```bash
ROLE=worker
TAB=$(herdr tab list --workspace $HERDR_WORKSPACE_ID | python3 -c "
import sys,json
d=json.load(sys.stdin)['result']['tabs']
print(next(t['tab_id'] for t in d if t['label']=='$ROLE'))")
PANE=$(herdr agent list | python3 -c "
import sys,json
a=json.load(sys.stdin)['result']['agents']
print(next(x['pane_id'] for x in a if x['tab_id']=='$TAB'))")
```

送る前に必ず確認する:

```bash
herdr pane get "$PANE"   # cwd / workspace_id を目視確認
```

## 送る

```bash
# テキスト + Enter（プロンプト送信はこちら）
herdr pane run <pane_id> "<指示>"

# リテラルテキストのみ（Enter は送られない）
herdr agent send <target> "<text>"
```

長い依頼はファイル経由にする:

```bash
herdr pane run <pane_id> "<指示>。結果は <path> に Markdown で書き出し、返答はそのパスだけにしてください。"
```

## 待つ

```bash
herdr agent wait <target> --status idle --timeout 300000
```

`--timeout` は必ず指定する（ミリ秒）。付けないと無期限に待つ。
`herdr wait output <pane_id> --match <text> [--regex] [--timeout MS]` で特定文字列の出現を待つこともできる。

## 読む

```bash
herdr agent read <target> --source recent-unwrapped --lines 200
```

- `--source`: `visible`（今画面に見えている範囲）/ `recent` / `recent-unwrapped`（直近の描画行）。
- `--lines` を省くと `recent` 系は末尾 80 行までしか返らない。
- `agent read` は JSON を返す。`result.read.truncated` が `true` なら取りこぼしている。**必ず確認する。**
- `pane read` は生テキストを返す（`truncated` は見えない）。orchestrator は `agent read` を使う。
- 新規シェルのペインでは `recent` 系が空を返し `visible` だけ取れることがある。空が返ったら `--source visible` を試す。

行数を増やしても端末を読んでいる限り取りこぼしはなくならない。長い出力はファイル経由にすること。

## 役割用のワークスペース／タブを用意する

```bash
herdr workspace create --label <project> --no-focus
herdr tab create --workspace <workspace_id> --label planner --cwd <path> --no-focus
herdr tab rename <tab_id> worker
herdr workspace close <workspace_id>
```

`agent rename <target> <name>` で名前を付けることもできるが、**ライブエージェント間で一意**である必要があるため、複数ワークスペースを並行させるならタブ表示名で役割を表す方式にする。
