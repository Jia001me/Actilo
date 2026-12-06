<div align="center">
  <h1>Actilo 1.3.920</h1>
  <p>Windows アプリの状態を読み取り、MCP で操作し、結果を確認します。</p>
</div>

[English](README.md) · **日本語** · メンテナー [Jia001me](https://github.com/Jia001me)

[![Tests](https://github.com/Jia001me/Actilo/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/Jia001me/Actilo/actions/workflows/test.yml)
[![Windows EXE setup](https://github.com/Jia001me/Actilo/actions/workflows/setup.yml/badge.svg?branch=main)](https://github.com/Jia001me/Actilo/actions/workflows/setup.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE.md)

**Windows x64** · [インストーラー][setup] · [ポータブル ZIP][portable] · [SHA-256 チェックサム][sha256] · [最新リリース][release]

[管理画面](#管理画面) · [インストール](#インストール) · [Claude Code プラグイン](#claude-code-プラグイン) · [主な機能](#主な機能) · [ツール一覧](#ツール一覧) · [変更履歴](CHANGELOG.ja.md) · [詳細リファレンス](skills/actilo/references/advanced.ja.md)

## 管理画面

![クライアント一覧と 3 つの概要カードを表示する日本語の Actilo 管理画面](assets/manager.ja.png)

Fluent デザインの管理画面に、対応クライアントと連携の状態が表示されます。概要カードから、インストール状態、Skill と MCP の修復、接続の検証を開けます。下部では選択中のクライアントと実行できる操作を確認できます。ウィンドウの幅が狭い場合は、クライアント一覧を概要の上に配置します。

インストールウィザードでは英語と日本語を選べます。管理画面は Windows の表示言語が日本語の場合に日本語を使い、それ以外では英語を使います。管理画面を起動する前に `ACTILO_UI_LANGUAGE` を `en` または `ja` に設定すると表示言語を指定できます。外観設定ではライト、ダーク、システム連動、ログの背景色、アニメーションの軽減を選べます。

## インストール

![Actilo セットアップの言語選択画面](assets/setup-language.png)

| 配布形式 | 起動方法 | ローカルデータ |
|---|---|---|
| インストーラー | [Actilo_1.3.920_setup.exe][setup] を開き、インストール先を選択 | 新規インストールでは `%LOCALAPPDATA%\Actilo` にサービスデータ、`~/.actilo` に管理画面の設定を保存します。既存のインストールでは元のデータフォルダーを引き継ぎます。 |
| ポータブル版 | [ZIP][portable] をすべて展開し、`Actilo.exe` を実行 | 隣の `data` フォルダーに設定、ログ、バックアップ、連携記録、ランタイム、承認を保存します。 |

`Get-FileHash -LiteralPath <ファイル> -Algorithm SHA256` で計算した値を [チェックサム][sha256] と照合できます。

`Actilo.exe`、`Actilo.bundle.json`、`_runtime-…` フォルダーは同じ場所に置いてください。既定のインストール先は使用可能な場合に `D:\Actilo`、それ以外は `%LOCALAPPDATA%\Programs\Actilo` です。対応する既存インストールは元の場所を使います。ユーザー単位でインストールでき、パスに空白や Unicode 文字を含められます。Windows の設定から管理画面をアンインストールしても、連携と個人データは残ります。連携も削除するには先に管理画面で解除してください。

ポータブル版は `Actilo.portable.json` を使って隣のデータフォルダーを特定します。フォルダーを移動する前に、管理中のクライアント連携を解除してください。暗号化された承認データは、保存した Windows ユーザーで読み取れます。

### クライアントへの接続

1. 管理画面を開き、検出済みのクライアントを選択します。複数選択できます。
2. **Skill + MCP をインストール**を選び、パスと変更内容を確認します。管理画面は実際の stdio 接続、サービスのバージョン、32 個のツール、`Session` の準備状態を検証します。
3. クライアントを再起動するか新しいセッションを開き、Actilo のツールを確認します。最初は対象のウィンドウを指定して状態を読み取ります。
4. クライアントを独自の場所にインストールしている場合は、**設定 → 詳細設定**で場所を設定し、検出結果を確認してから保存します。

| クライアント | 既定の Skill フォルダー | MCP 設定 |
|---|---|---|
| Claude Code | `~/.claude/skills/actilo` | `~/.claude.json` |
| Codex デスクトップ | `~/.agents/skills/actilo` | `~/.codex/config.toml` |
| DeepSeek Harness | `~/.dsh/skills/actilo` | `~/.dsh/cordis.patch.yml` |
| Gemini CLI | `~/.gemini/skills/actilo` | `~/.gemini/settings.json` |
| Zcode | `~/.zcode/skills/actilo` | `~/.zcode/cli/config.json` の `mcp.servers` |
| Trae | `~/.trae-cn/skills/actilo` または `~/.trae/skills/actilo` | 既存の地域別・国際版・SOLO 設定、または `%APPDATA%\Trae CN\User\mcp.json` |

`~` は現在の Windows ユーザーのホームです。DeepSeek のデスクトップ版と CLI は同じ Harness Home を使用します。Codex はデスクトップアプリに対応します。以前に管理していた OpenCode の連携は修復または解除できます。クライアント別の設定は [詳細リファレンス](skills/actilo/references/advanced.ja.md)にあります。

### 更新、修復、削除

- 既存の 1.2.919 を更新したり 1.3.920 を修復したりするには、上記の最新インストーラーを実行します。現在のインストール先を引き継ぎます。管理画面の更新機能はこのリポジトリのリリースを参照し、SHA-256 を検証します。バージョン番号の比較では `1.3.920` は過去の `1.9.14` より低くなります。
- インストール時または次回の管理画面起動時に、管理済みの連携を同期します。接続中のクライアントは再起動してください。手動編集や外部 MCP エントリーは保持され、**スマート修復**で確認できます。管理操作が失敗した場合はスナップショットから復元します。
- **接続を検証**でバージョン、ツール、プロファイル、準備状態を確認できます。オプションの OCR は別の結果として表示されます。
- バックアップの復元やインストールの取り消しは変更内容を確認してから実行できます。管理画面で対象クライアントを選ぶと個別に連携を解除できます。

## Claude Code プラグイン

Windows x64 向けの Directory 版は `plugins/claude-directory` にあります。CPython、ネイティブライブラリ、
承認画面を同梱しています。Claude Desktop の通常のチャットでは、ローカルでビルドした Windows 用 MCPB を
インストールしてください。両方が同じ ui-core を使用し、承認は製品ごとに保存します。
以下はリポジトリ直下の従来の単体版連携を利用する場合の手順です。

このプラグインは Windows 上の Actilo を使用します。指定した実行ファイルから `ui-core` プロファイルを stdio で起動し、Actilo の Skill を追加します。受信用のネットワークポートは開きません。通常の Windows ユーザーとして Claude Code を起動してください。

1. Actilo をインストールするか、ポータブル版をすべて展開します。Claude Code で使う Actilo の連携は 1 つにします。管理画面で Claude Code に接続済みの場合は、プラグインを使う前にその連携を解除します。
2. `userConfig` と MCP プラグイン検証に対応する Claude Code を使用して、リポジトリを検証し、プラグインを読み込みます。

```powershell
git clone https://github.com/Jia001me/Actilo.git
cd Actilo
claude plugin validate --strict .
claude --plugin-dir .
```

3. 設定画面で `Actilo.exe` を選択します。Claude Code の `/mcp` で接続を確認します。状態を変更する前に、対象ウィンドウの情報を読み取ります。

プラグインは指定した実行ファイルを `ui-core` プロファイルで起動します。設定形式は [Claude Code のマニフェストリファレンス](https://code.claude.com/docs/en/plugins/manifest-reference)にあります。

## 主な機能

### 観察、操作、確認

- `Observe` または `Find` で現在の操作対象を確認できます。`Snapshot` は特定のウィンドウのツリー、スクロール領域、必要に応じて画像を取得します。Watch は UI のイベントを受けて関連する項目を読み直します。
- `Execute` はセマンティックモードで UI Automation パターンを優先します。`mode="physical"` で実際のマウスやキーボードを使用します。`actilo serve --interaction-mode pointer` は対応する自動クリックでマウスを優先します。クリック前に対象とヒット位置を確認します。座標指定時は元の座標を使用し、必要に応じて付近の候補を返します。
- `expected` または `Verify` で操作後の条件を確認します。`VERIFIED` は指定した条件を観測したことを表し、`DISPATCHED_UNVERIFIED` は入力が送信された状態です。ユーザーがマウスやキーボードを操作すると、実行中のジェスチャーを中止できます。結果を確認してから再開してください。
- 速度は `careful`、`balanced`（既定）、`fast`、`turbo` から選択します。優先順は `--speed`、`ACTILO_SPEED`、`[interaction] speed` です。

```text
Observe(window="対象ウィンドウの固有タイトル")
Execute(target="Observe が返した ID", action="set_value", value="入力する値")
Verify(expected={"kind":"element_state","target":"Observe が返した ID","state":{"value":"入力する値"}})
```

これは MCP の呼び出し例です。引数は接続先のツールスキーマで確認してください。取り消しの難しい操作を送信した場合は、再実行する前に対象の状態を確認します。

### プロファイルと画像取得

| プロファイル | ツール数 | 用途 |
|---|---:|---|
| `full` | 32 | デスクトップツールと互換 API |
| `fast` | 13 | Snapshot、Find、Act、Click、Type、Move、Scroll、Shortcut、Wait、App、Clipboard、Session、RequestApproval |
| `ui-core` | 12 | Observe、Execute、Verify、Watch、Session、RequestApproval、Visual、DisplayInventory、App、Wait、WaitFor、Find |
| `browser` | 5 | Browser、Observe、Session、RequestApproval、Wait |

`--profile` でツールを選び、`--tools` と `--exclude-tools` で対象を絞れます。操作権限は Windows のアクセストークンとローカルの承認に従います。

- **テキスト** · `detail="text"` または `detail="selection"` を指定します。対応コントロールでは、選択、置換、削除、追記ができます。同じ文字列が複数ある場合の出現番号は 1 から始まります。
- **画像** · HWND の Windows.Graphics.Capture または PrintWindow で取得します。画像に基づく操作はクリック前にウィンドウと位置を再確認します。`region` は取得画像上の元のピクセル座標です。変更のない画像は省略できます。ウィンドウの移動、サイズ変更、遮蔽、参照期限切れの後は画像を取得し直してください。
- **ブラウザー** · 独立した Playwright プロファイルでページ、フレーム、フォーム、ダイアログを操作します。ネットワーク規則は遷移、リダイレクト、サブリソースに適用されます。個人用プロファイルの Cookie や任意の JavaScript および CDP 接続は公開しません。

x64 版には WGC と Windows OCR のバインディングが含まれます。OCR には対応するパッケージ ID と言語パックも必要です。Tesseract はローカル実行ファイルと言語データを使用します。`connectors --probe` は WinGet の初期化とツール一覧を確認します。File Explorer と Windows 設定の接続可否は実際のネイティブホストに依存します。

### ローカルの承認と権限

Actilo は現在の Windows ユーザーの権限で動きます。昇格済み、または検証できないトークンでは操作を拒否します。**設定 → 操作の承認**でローカルの利用者が**常時自動 · フルアクセス**を選択すると、そのインストールと接続する全クライアントに適用されます。通常アカウントの権限内でファイル、ネットワーク、端末、レジストリ操作を許可し、手動で解除するまで有効です。過去の schema 2/3 の承認は更新時も従来の範囲を維持します。

フルアクセスが無効な場合、承認対象の操作には、呼び出しに一致する既存の承認または 1 回限りのローカル承認が必要です。ファイルは `workspace_roots` に従います。HTTP(S) の承認は該当するスキーム、ホスト、ポートに適用されます。URL に含まれる資格情報は拒否されます。MCP から承認画面を操作することはできません。インストール版とポータブル版の承認は個別に保存し、状態は `Session.full_access` と `trust_scope` で確認できます。`actilo trust --revoke` で解除できます。

端末操作は所有する Windows Job で実行し、各プロセスの非昇格トークンを検証します。`Terminal` は標準出力・標準エラーを各最大 256 KiB で取得し、終了コード、文字コード、キャンセル状態を返します。`wt.exe` は GUI として App、Observe、Execute で操作できます。テレメトリーは既定で無効です。[利用方針](installer/resources/legal/ja/usage.html) · [プライバシー](installer/resources/legal/ja/privacy.html)

## ソースから実行

Windows、Python 3.12 以降、Git、[uv](https://docs.astral.sh/uv/) が必要です。

```powershell
git clone https://github.com/Jia001me/Actilo.git
cd Actilo
uv sync --frozen --extra browser --extra capture --extra ocr
uv run --frozen --extra browser --extra capture --extra ocr actilo doctor
uv run --frozen --extra browser --extra capture --extra ocr actilo serve
```

stdio を設定する場合は、`.venv\Scripts\actilo.exe` の絶対パスと `["serve"]` を指定します。`["serve","--profile","ui-core"]` や `["serve","--profile","fast"]` でツールを絞れます。Skill は `skills/actilo` にあります。

複数の Codex セッションで 1 つのプロセスを共有する場合は、非公開の TOML 設定の `[server]` にランダムな `auth_key` を保存します。`actilo install --port 18765 --config <設定の絶対パス>` でユーザー単位のタスクを登録し、次の接続設定に同じキーを指定します。既存タスクは `--force` で更新できます。

```toml
[mcp_servers.actilo]
url = "http://localhost:18765/mcp"
http_headers = { Authorization = "Bearer REPLACE_WITH_A_RANDOM_SECRET" }
```

### 診断

```powershell
actilo doctor --output doctor.json
actilo connectors --probe --output connectors.json
actilo manifest --profile ui-core --output ui-core.manifest.json
actilo serve --profile ui-core --static-manifest ui-core.manifest.json
```

同じサブコマンドは配布版の `Actilo.exe` でも使えます。静的マニフェストは SDK とプロファイルを揃えて生成します。HTTP 接続、環境変数、ネットワークの承認は [詳細リファレンス](skills/actilo/references/advanced.ja.md)を参照してください。

| 症状 | 確認方法 |
|---|---|
| クライアントにツールが表示されない | クライアントを再起動し、実際に使用している設定と MCP の接続を確認 |
| 移動後にランタイムを読み込めない | インストーラーを使用するか、ランタイムを含む ZIP を全展開 |
| 引き続き承認が求められる | `Session`、稼働バージョン、現在のインストールの承認状態を確認 |
| `TARGET_STALE` や `FOCUS_MISMATCH` | 対象ウィンドウを観察し直し、前面ウィンドウと対象を確認 |
| `ACTION_IN_PROGRESS` | `Session.pending_action` で完了を待ち、確認後に元のセッションから acknowledge |
| ブラウザーで移動できない | 関連する origin と承認、リダイレクトの制限を確認 |
| OCR やコントロールが取得できない | `doctor` でバックエンド、パッケージ ID、言語を確認。必要に応じてウィンドウ画像を取得 |

## ツール一覧

32 個のツールには、読み取り専用の 11 個と状態を変更できる 21 個が含まれます。実行にはローカルの承認ポリシーが適用されます。

| ツール | 用途 | 種別 |
|---|---|---|
| `Screenshot` | デスクトップの画像、カーソル、ウィンドウの概要を取得 | 読み取り |
| `Snapshot` | `#N` 付きのツリー、オプションの画像や DOM を取得 | 読み取り |
| `Find` | 名前、種類、AutomationId でコントロールを検索 | 読み取り |
| `Act` | コントロールのパターンを使い、状態を再取得 | 操作 |
| `Click` | 座標や現在のラベルにネイティブクリックを送信 | 操作 |
| `Type` | Unicode テキストを入力し、対象を確認 | 操作 |
| `Scroll` | 縦または横にスクロールし、位置を確認 | 操作 |
| `Move` | ポインターの移動、ホバー、ドラッグ | 操作 |
| `Shortcut` | 対象ウィンドウにキー操作を送信 | 操作 |
| `Wait` | 1～60 秒のキャンセル可能な待機 | 読み取り |
| `WaitFor` | ウィンドウやコントロールの状態、フォーカスを待機 | 読み取り |
| `App` | アプリの起動とウィンドウの管理 | 操作 |
| `MultiSelect` | Ctrl で複数の項目を選択 | 操作 |
| `MultiEdit` | 複数の入力欄を編集 | 操作 |
| `Clipboard` | クリップボード内のテキストを読み取り、設定 | 操作 |
| `PowerShell` | 通常権限で PowerShell コマンドを実行 | 操作 |
| `Terminal` | 範囲が定められた端末操作と対話セッション | 操作 |
| `FileSystem` | 許可されたパスの読み取り、書き込み、一覧、コピー、移動 | 操作 |
| `Registry` | ポリシーの範囲でレジストリを参照、変更 | 操作 |
| `Process` | 対応する Windows プロセスを列挙、終了 | 操作 |
| `Notification` | Windows 通知を表示 | 操作 |
| `DisplayInventory` | ディスプレイ、作業領域、DPI を確認 | 読み取り |
| `Scrape` | ページまたはアクセス可能な DOM の内容を取得 | 読み取り |
| `Observe` | ウィンドウ、コントロール、テキストと選択状態を観察 | 読み取り |
| `Execute` | 対応するセマンティック操作または物理入力を実行 | 操作 |
| `Verify` | 操作後の条件を個別に検証 | 読み取り |
| `Watch` | 待機の上限とイベント欠落を報告しながら状態の変化を読み取る | 読み取り |
| `Browser` | 管理された Playwright のページやフレームを操作 | 操作 |
| `NativeAPI` | 承認されたファイル操作を実行して検証 | 操作 |
| `Session` | セッションの確認、キャンセル、明示的な再開 | 操作 |
| `RequestApproval` | ローカルで判断するための承認を要求 | 操作 |
| `Visual` | ウィンドウまたは範囲の画像を取得し、必要に応じて OCR を実行 | 読み取り |

## リポジトリの構成

| パス | 内容 |
|---|---|
| `.claude-plugin/` | Claude Code のマニフェストとローカル MCP 設定 |
| `.github/` | Windows パッケージの作成とテストのワークフロー |
| `assets/` | 製品画像と操作画面のプレビュー |
| `installer/` | Windows のセットアップ、管理画面、連携の移行 |
| `scripts/` | ビルド、ファイルの検証、スモークテスト |
| `skills/actilo/` | デスクトップ操作の手順とツールリファレンス |
| `src/actilo/` | Windows 自動化サービス、MCP ツール、承認 |
| `tests/` | ランタイム試験、クライアントのテストデータ、デスクトップ回帰試験 |

## 検証とライセンス

Windows のワークフローには、デスクトップの回帰試験、インストール、ランタイム、旧版からの移行、起動計測、隔離された環境での UI 確認が含まれます。主な検証環境は Windows 11 です。DPI、IME、外部アプリの構成によって動作が異なる場合があります。問題を報告する際は、バージョン、ツール、エラーコード、再現手順を記載し、ログから機密情報を取り除いてください。[問題を報告](https://github.com/Jia001me/Actilo/issues)

[CursorTouch/Windows-MCP](https://github.com/CursorTouch/Windows-MCP) をもとに開発しています。MIT ライセンスと原著作権表示をソースおよび配布物に同梱しています。[MIT ライセンス](LICENSE.md) · [依存関係のライセンス](installer/resources/third-party-licenses.txt)

[release]: https://github.com/Jia001me/Actilo/releases/latest
[setup]: https://github.com/Jia001me/Actilo/releases/latest/download/Actilo_1.3.920_setup.exe
[portable]: https://github.com/Jia001me/Actilo/releases/latest/download/Actilo-PortableBundle-v1.3.920-x64.zip
[sha256]: https://github.com/Jia001me/Actilo/releases/latest/download/SHA256SUMS.txt
