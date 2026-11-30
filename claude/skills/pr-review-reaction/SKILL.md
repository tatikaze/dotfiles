---
name: pr-review-handler
description: PRについたレビューコメントを精査し、未解決のコメントを整理・要約した上で、必要に応じてコードを調査し修正を提案・適用するスキル。「PRのレビュー見て」「レビュー対応して」「レビューコメント確認して」「PR直して」「レビュー指摘を修正」「changes requestedに対応」など、PRレビューへの対応に関するリクエストで必ずこのスキルを使うこと。現在のブランチに紐づくPRが対象。ghコマンドがインストールされている環境で動作する。
---

# PR Review Handler

現在ブランチのPRから未解決レビューコメントを取得し、コード調査→修正→コミットまで行う。

前提: `gh` CLI が認証済み、Gitリポジトリ内で実行。

## Step 1: 未解決コメントの取得

```bash
gh pr view --json number,title,url,state,reviewDecision
```

上記でPR番号を取得したら、GraphQL APIで未解決スレッドのみ取得する。OWNER/REPOはリモートURLから、PR_NUMBERは上記から取得して置き換える。

```bash
gh api graphql -f query='
query($owner: String!, $repo: String!, $pr: Int!) {
  repository(owner: $owner, name: $repo) {
    pullRequest(number: $pr) {
      reviewThreads(first: 100) {
        nodes {
          isResolved
          comments(first: 50) {
            nodes {
              body
              author { login }
              path
              line
              startLine
              diffHunk
              createdAt
            }
          }
        }
      }
    }
  }
}' -f owner=OWNER -f repo=REPO -F pr=PR_NUMBER
```

`isResolved: false` のスレッドだけを対象とする。0件なら「未解決のレビューコメントはありません」と報告して終了。

## Step 2: 整理・分類

各コメントをファイルパス・行番号・レビュワー名・指摘要約とともに、以下に分類する:
- **修正可能**: バグ、スタイル、パフォーマンス等、コード変更で解決できるもの
- **要確認**: 意図が曖昧、または複数の修正方法があるもの
- **議論が必要**: 設計判断や質問など、コード修正だけでは解決しないもの

ユーザーに整理結果を提示して方針確認する。ただし「全部直して」「お任せで」等の一任指示がある場合は確認をスキップ。

## Step 3: コード調査と修正

指摘箇所の周辺コード（前後30行）、関連する型定義、呼び出し元/先を確認する。レビュワーの誤解や対処済みの指摘があればそれも報告する。

`修正可能` なコメントについてコードを修正する。修正のガイドライン:
- レビュワーがコードスニペットを示している場合はそれに従う
- 修正範囲は指摘に直接関係する部分に留める
- 選択肢が複数ある場合はユーザーに判断を委ねる

## Step 4: コミットと報告

修正完了後、変更をコミットする。

```bash
git add -A
git commit -m "address review comments

- <対応した指摘の要約を箇条書き>"
```

コミットメッセージには対応した指摘内容を簡潔に含める。

最後に以下を報告する:
- 修正済みコメントの一覧と対応内容
- `要確認` / `議論が必要` のコメント一覧（返信案があれば添える）
