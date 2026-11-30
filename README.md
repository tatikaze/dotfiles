# dotfiles

macOS環境のdotfiles管理リポジトリ（chezmoi使用）

## 📦 管理対象

- **Fish Shell**: モダンなシェル環境とプラグイン
- **Neovim**: Lazy.nvimベースのエディタ設定
- **Wezterm**: GPU加速ターミナルエミュレータ（レンダリング層。ワークスペース/タブ/ペインはherdrが担当）
- **herdr**: ターミナルマルチプレクサ（ワークスペース/タブ/ペイン/セッション管理・キーバインド）
- **tmux**: ターミナルマルチプレクサ（レガシー）
- **Claude Code のスキル**: `claude/skills/`（`~/.claude/skills` からリンクで参照）
- その他: `.editorconfig`など

## 🚀 セットアップ

### 初回インストール（新しいマシン）

```bash
# 1. chezmoiのインストール
brew install chezmoi

# 2. このリポジトリからdotfilesを適用
chezmoi init --apply https://github.com/YOUR_USERNAME/dotfiles.git

# 3. 初回セットアップ時に名前とメールを設定
# ~/.config/chezmoi/chezmoi.toml に以下を追加：
[data]
    email = "your-email@example.com"
    name = "Your Name"

# 4. 設定を再適用
chezmoi apply
```

### 既存リポジトリから移行

```bash
# 1. chezmoiのインストール
brew install chezmoi

# 2. リポジトリをクローン
git clone https://github.com/YOUR_USERNAME/dotfiles.git ~/.local/share/chezmoi

# 3. 設定を適用
chezmoi apply
```

## 🔧 日常的な使い方

### 設定ファイルの編集

```bash
# 設定ファイルを編集（エディタで開く）
chezmoi edit ~/.config/fish/config.fish

# または直接編集して追加
chezmoi add ~/.config/nvim/init.lua

# 変更を確認
chezmoi diff

# 変更を適用
chezmoi apply
```

### リポジトリへの反映

```bash
# 変更をコミット
chezmoi cd
git add .
git commit -m "Update config"
git push

# chezmoiディレクトリから戻る
exit
```

### 他のマシンで同期

```bash
# 最新の設定を取得して適用
chezmoi update
```

## Claude Code のスキル

スキルの実体は `claude/skills/` にあり、`~/.claude/skills` はそこへのシンボリックリンクになる（`dot_claude/symlink_skills.tmpl`）。
スキルは Claude Code が `~/.claude/skills/` を直接書き換えるので、コピーではなくリンクにしている。編集はそのままこのリポジトリの差分になり、`chezmoi re-add` は要らない。

```bash
# 新しいマシンで（~/.claude/skills が既にある場合は先に退避する）
chezmoi apply ~/.claude/skills

# スキルを直したあと
cd "$(chezmoi source-path)" && git status claude/
```

このリポジトリは公開なので、`.gitignore` で `claude/skills/*` を無視し、公開してよいと確認したスキルだけを個別に追跡している。
新しく作ったスキルは `git status` に出ない。共有するときは、中身に業務の固有名や接続先がないことを確かめてから `.gitignore` に `!claude/skills/<name>/` を足す。

## 📁 ディレクトリ構造

```
~/.local/share/chezmoi/ (= このリポジトリ)
├── .chezmoi.toml.tmpl         # chezmoi設定（テンプレート）
├── .chezmoiignore             # 除外ファイル設定
├── .chezmoidata.toml          # テンプレート変数のデフォルト値
├── .chezmoiscripts/           # 自動実行スクリプト
│   ├── run_once_before_install-packages.sh.tmpl
│   ├── run_once_after_setup-fish.sh
│   └── run_onchange_after_setup-nvim.sh.tmpl
├── dot_config/                # ~/.config/配下の設定
│   ├── fish/
│   │   ├── config.fish.tmpl   # OS別設定
│   │   ├── functions/
│   │   └── completions/
│   ├── nvim/
│   │   ├── init.lua
│   │   └── lua/
│   └── wezterm/
├── dot_tmux.conf              # ~/.tmux.conf
├── dot_gitconfig.tmpl         # ~/.gitconfig (OS別)
├── dot_editorconfig           # ~/.editorconfig
├── README.md                  # このファイル
├── docs/                      # ドキュメント
│   ├── MIGRATION.md           # 移行ガイド
│   ├── CROSS_PLATFORM_GUIDE.md # クロスプラットフォーム対応ガイド
│   └── EXAMPLES.md            # 使用例
└── legacy/                    # レガシー設定（非推奨、参考用）
    ├── mac/                   # 旧シンボリックリンク方式
    ├── src/                   # 旧zsh/Prezto設定
    └── init.sh                # 旧セットアップスクリプト
```

## 🔄 自動実行スクリプト

chezmoiは以下のスクリプトを自動実行します：

- **run_once_before_install-packages.sh**: Homebrewと必須パッケージのインストール（初回のみ）
- **run_once_after_setup-fish.sh**: Fishプラグインのセットアップ（初回のみ）
- **run_onchange_after_setup-nvim.sh.tmpl**: `lazy-lock.json`変更時にNeovimプラグインを同期

## 🎯 主要な機能

### テンプレート機能
マシン固有の設定を`~/.config/chezmoi/chezmoi.toml`で管理できます。

```toml
[data]
    email = "your-email@example.com"
    name = "Your Name"
```

### 暗号化サポート
機密情報は`chezmoi encrypt`で暗号化して管理できます。

```bash
# 暗号化してファイルを追加
chezmoi add --encrypt ~/.ssh/config
```

## 🛠️ インストールされるツール

- **fish**: モダンシェル
- **herdr**: ターミナルマルチプレクサ（ワークスペース/タブ/ペイン管理）
- **tmux**: ターミナルマルチプレクサ（レガシー）
- **neovim**: モダンなVimエディタ
- **eza**: 高機能なlsの代替
- **bat**: catの代替（シンタックスハイライト付き）
- **tig**: Gitインターフェース
- **ghq**: リポジトリ管理ツール

## 📝 手動セットアップが必要なもの

1. **Cicaフォント**: https://github.com/miiton/Cica からダウンロードしてインストール
2. **デフォルトシェルの変更**:
   ```bash
   echo "$(which fish)" | sudo tee -a /etc/shells
   chsh -s $(which fish)
   ```

## 📚 詳細ドキュメント

- [移行ガイド](docs/MIGRATION.md) - 既存環境からchezmoiへの移行手順
- [クロスプラットフォーム対応](docs/CROSS_PLATFORM_GUIDE.md) - macOS/Linux/Windows対応の仕組み
- [使用例](docs/EXAMPLES.md) - 実践的な使い方とTips

## 🔗 関連リンク

- [chezmoi公式ドキュメント](https://www.chezmoi.io/)
- [Fish Shell](https://fishshell.com/)
- [Neovim](https://neovim.io/)
- [Wezterm](https://wezfurlong.org/wezterm/)
- [herdr](https://herdr.dev/)

## ⚠️ 移行について

このリポジトリは従来のシンボリックリンク方式からchezmoiに移行しました。

### レガシーファイル

`legacy/`ディレクトリ配下のファイルは**非推奨**です。参考用に保持していますが、使用しないでください。

- `legacy/mac/` - 旧シンボリックリンク方式の設定
- `legacy/src/` - 旧zsh/Prezto設定
- `legacy/init.sh` - 旧セットアップスクリプト

詳細は[legacy/README.md](legacy/README.md)を参照してください。

### 移行対応表

| 旧方式 | 新方式（chezmoi） |
|--------|------------------|
| `mac/install.sh` | `.chezmoiscripts/run_once_before_install-packages.sh.tmpl` |
| `mac/confinit.sh` | chezmoiが自動管理 |
| `mac/.config/fish/config.fish` | `dot_config/fish/config.fish.tmpl` |
| 手動シンボリックリンク | `chezmoi apply`で自動展開 |
