# Actilo 詳細リファレンス

[English](advanced.md) · **日本語**

## 観察、操作、確認

観察の範囲をウィンドウまたは現在のサブツリーに絞ります。Find は実行可能な参照とコントロールの状態を返します。ID は同じセッションとアプリで使います。`Observe(mode="refresh")` は同じウィンドウの既知の対象だけを読み直します。未知の項目は検出できない場合があります。`Watch` はイベント後に関連対象を読み直し、最大 1.5 秒のフォールバックとイベント欠落を報告します。テキストや選択を読むには対象と `detail="text"` または `detail="selection"` を指定します。

```text
Find(name="保存", window="対象アプリ", control_type="Button")
Observe(window="対象アプリ")
Observe(target="<テキスト対象の ID>", detail="text")
Execute(target="<現在の対象>", action="select_text", value="検索する文", occurrence=1)
Execute(target="<現在の対象>", action="replace_text", value="置換後の文")
Verify(expected={"kind":"element_state","target":"<現在の対象>","state":{"value":"置換後の文"}})
```

実際の引数はクライアントでツールスキーマを確認してください。`capabilities` はプロバイダーのパターン、`actions` は実行可能な操作です。対応するテキスト範囲では、選択、置換、削除、追記を利用できます。複数の一致箇所から対象を明示してから変更してください。リッチテキストには対応する範囲の操作が必要です。`ACTION_IN_PROGRESS` が返った場合、プロバイダーは処理を続けていることがあります。`Session.pending_action` を確認し、結果を検証した後、元のセッションで acknowledge します。

ラベル指定のクリック、移動、ドラッグ、入力、スクロールは実行前に対象を確認します。`Type(clear=True)` は Ctrl+A の前に入力フォーカスを検証します。キーボード入力は対象が前面にある場合に行います。`TARGET_STALE` や `FOCUS_MISMATCH` の後は再観察します。スクロール位置は取得可能な場合に返されます。ショートカットは `ctrl+c` や `ctrl+k ctrl+s` のように入力し、Shift が要る場合は `shift+` を指定します。画像が縮小されている場合は、座標を物理ピクセルに直します。

`Execute(mode="semantic")` は対応する UI Automation パターンを使用します。`mode="physical"` でネイティブ入力を指定し、`mode="auto"` は `Session.interaction_mode` に従います。`actilo serve --interaction-mode pointer` は対応するクリック、ダブルクリック、右クリック、ホバーでネイティブ入力を優先します。旧 API `Act(via="auto")` は入力を優先します。`natural` と `legacy` のポインター方式も選べます。natural は制限された時間と位置の範囲で同じ対象を追います。利用者の入力を検知したら動作を中断します。`Session.pointer_interruption` を確認し、利用者の指示後に `Session(operation="resume")` で再開します。

## 画像、ブラウザー、ファイル

`Visual` は対象ウィンドウに関連付けられます。自動設定は Windows.Graphics.Capture、PrintWindow、対応する前面領域の順で試します。OCR には Windows のパッケージ ID と言語パック、または Tesseract と言語データが必要な場合があります。`doctor` と実際のバックエンドの情報を確認してください。クリックには対象の位置、参照、前面状態、ヒットテスト、付近の画素確認を使います。`TARGET_STALE` の後は取得し直します。`region=[x,y,width,height]` は縮小前の画像上のピクセルです。`previous_target` と `only_if_changed` を使うと同じ画像の再送を減らせます。画素の一致だけでは、対象の識別や処理結果までは確認できません。

同じ Windows セッションの Actilo プロセス間で、デスクトップ操作を調整します。`DESKTOP_BUSY` の場合、その呼び出しはまだ開始していません。元のタスクと `Session.desktop_coordination` を確認してください。処理中の UIA プロバイダーはロックを保持する場合があります。画像取得に使う補助プロセスには時間の上限があります。遮蔽ウィンドウを取得できる場合も、入力には有効な前面の対象が必要です。

Browser は独立した Playwright プロファイルを使います。そのセッションのページ、フォーム、iframe に対して操作します。ブラウザーの座標とデスクトップの座標は別です。ページ遷移やリダイレクトは origin の規則で確認し、対応外のサブリソースやフォームのリダイレクトを拒否します。個人のブラウザー資格情報、任意の JavaScript、CDP は公開しません。NativeAPI で現在の規則が許可したローカルテキストを読み書きできます。書き込み後は読み直して変更を確認してください。

## 承認と通常権限

`Session.trust_scope` と `Session.full_access` に、適用中の承認が表示されます。管理画面の**常時自動 · フルアクセス**を有効にできるのはローカル利用者です。解除するまで現在のインストールと全接続に適用され、Windows ユーザーの権限内で対象操作や HTTP(S) 接続を許可します。旧版の承認には従来の範囲が適用されます。フルアクセスを無効にした状態では、`RequestApproval` に正確なツールと引数を指定します。承認済みならその呼び出しを使い、保留中ならローカル利用者の判断を待ちます。対象、セッション、引数が変わった場合は、再度スコープを確認します。承認画面と署名済み記録は保護されています。

`NON_ELEVATED_RUNTIME_REQUIRED` の場合は、通常の Windows ユーザーとしてクライアントと Actilo を再起動します。実行環境は実際の Windows トークンを検証します。端末は個別の Windows Job で PowerShell、pwsh、CMD を実行します。`execute`、`start`、`read`、`write`、`cancel`、`close` を使用できます。標準出力と標準エラーには別々に文字コードと 256 KiB の上限があります。混在する文字コードには `include_raw=true` で上限内のバイトを取得できます。Windows Terminal は App で開き、Observe と Execute で操作できます。

## 接続と診断

```powershell
actilo serve
actilo serve --transport streamable-http --host 127.0.0.1 --port 8000
actilo install --transport streamable-http --port 8000
actilo uninstall
actilo auth --transport streamable-http --with-tls
actilo doctor --output doctor.json
actilo connectors --probe --output connectors.json
actilo manifest --profile ui-core --output ui-core.manifest.json
actilo serve --profile ui-core --static-manifest ui-core.manifest.json
```

既定は stdio です。ユーザー単位のタスク `actilo-server` は `~/.actilo/start-server.cmd` を使います。同じフォルダーにサービスログがあります。ループバック以外の HTTP には認証、TLS、明示的な許可 IP が必要です。キーを使用する場合は `Authorization: Bearer <key>` を指定します。OAuth では設定済みのクライアント ID、PKCE、ローカルのリダイレクトを使用します。Host は検証されます。必要な場合だけ CORS の origin を指定します。`--stateless-http` は streamable HTTP の設定です。コマンドラインを優先し、`--config` で設定ファイルを変更できます。

```toml
[server]
transport = "streamable-http"
host = "127.0.0.1"
port = 8000
auth_key = "REPLACE_WITH_A_RANDOM_SECRET"

[policy]
workspace_roots = ['D:\your-task']
allow_r3 = false
allowed_network_origins = ['https://github.com']

[tools]
profile = "ui-core"
```

利用者はファイル範囲と正確な HTTP(S) origin を指定できます。ワイルドカード、クエリ文字列、URL 内の資格情報は拒否されます。配布物の実行ファイルとランタイムは同じ場所で使用します。管理画面で実際の stdio の状態を確認できます。Microsoft のプローブは WinGet の初期化とツール一覧を確認します。Explorer と設定アプリのホストは環境に依存します。静的マニフェストの生成だけではそのホストは登録されません。

## 環境変数

| 変数 | 用途 |
|---|---|
| `ACTILO_SCREENSHOT_SCALE` | 画像の倍率。既定は 1.0 |
| `ACTILO_SCREENSHOT_BACKEND` | auto、dxcam、mss、pillow のいずれか |
| `ACTILO_MAX_TREE_ELEMENTS` | Snapshot で取得する項目の上限 |
| `ACTILO_PROFILE_SNAPSHOT` | 画像取得やツリー探索の時間を計測 |
| `ACTILO_DISABLE_FLASH` | 1 で取得後の枠表示を無効化 |
| `ACTILO_SPEED` | careful、balanced、fast、turbo。CLI の `--speed` を優先 |
| `ACTILO_SETTLE_MS` | 操作後の確認時間を 0～2000 ms で指定 |
| `ACTILO_WATCHDOG` | off で UIA フォーカス監視を停止 |
| `ACTILO_DEBUG` | 1 でデバッグログを有効化 |
| `ACTILO_DESKTOP_LEASE_WAIT_MS` | 別の Actilo プロセスがデスクトップを解放するまでの待ち時間。既定 3000、0–30000 ms |
| `ACTILO_PROCESS_GUARDS` | off でサーバーの終了ガード（親プロセス監視、停止時の終了、終了期限）を無効化 |
| `ACTILO_PARENT_WATCHDOG` | off でクライアント終了後も stdio サーバーを動かし続ける |
| `ACTILO_DESKTOP_STALL_EXIT` | off でデスクトップスレッドが 120 秒止まってもサーバーを終了しない |
| `ACTILO_SHUTDOWN_TIMEOUT` | 終了処理の上限秒数。超えると強制終了。既定 12 |
| `ACTILO_UIA_CONNECTION_TIMEOUT_MS` | UI Automation の接続タイムアウト。既定 2000、250–60000 ms |
| `ACTILO_UIA_TRANSACTION_TIMEOUT_MS` | UI Automation の要求タイムアウト。既定 5000、250–60000 ms |
| `ANONYMIZED_TELEMETRY` | 任意の統計と例外テレメトリー。既定は無効 |
| `POSTHOG_API_KEY`、`POSTHOG_HOST` | 任意テレメトリーのキーと接続先 |
| `ACTILO_AUTH_KEY`、`ACTILO_IP_ALLOWLIST`、`ACTILO_CORS_ORIGINS` | HTTP の認証、許可 IP、許可 origin |
| `ACTILO_TOOLS`、`ACTILO_EXCLUDE_TOOLS` | 公開するツールを絞る |
| `ACTILO_INTERACTION_MODE` | Execute の対応操作を semantic または pointer に設定 |
| `ACTILO_POINTER_MOTION` | natural のフィードバックまたは legacy の固定タイミング |
| `ACTILO_SSL_CERTFILE`、`ACTILO_SSL_KEYFILE` | TLS 証明書と秘密鍵のファイル |
| `ACTILO_OAUTH_CLIENT_ID`、`ACTILO_OAUTH_CLIENT_SECRET` | 事前設定済みの OAuth クライアント |
| `ACTILO_STATELESS_HTTP` | ステートレスな streamable HTTP |
| `ACTILO_UI_LANGUAGE` | 管理画面の表示言語。en または ja |
| `ACTILO_DESKTOP_TESTS` | 隔離された Windows ランナーでのデスクトップ試験時のみ 1 |

## 環境による制限

Actilo は現在の Windows アカウントで実際のデスクトップを操作します。昇格したウィンドウ、UAC のセキュアデスクトップ、ロック画面には入力できません。仮想デスクトップ、独自描画、ディスプレイ構成、IME の挙動はアプリによって異なります。貼り付け後に復元できるクリップボードはプレーンテキストのみです。ショートカットは使用中の配列に従い、Type は Unicode 文字を送ります。実行中の UI Automation プロバイダーは強制中止できない場合があります。監査やログの詳細は管理画面でご確認ください。セキュリティの問い合わせは、機密情報を除いてメンテナーまで個別にお知らせください。
