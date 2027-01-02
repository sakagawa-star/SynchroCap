# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Fixed
- [bug-013](issues/bug-013-clock-slew-frame-interval/) PC の時計が急に直されると、カメラの撮影の間隔がずれる（コード変更なし。開発機の chrony の設定とドキュメントの修正）
  - 原因: chrony が NTP とのずれを事実上の上限なしの速さで直し、phc2sys を通じてカメラの時計も動いていた
  - 開発機: `maxslewrate 5` を追加し、`makestep` を `1 3` から `0.001 3` に変更。時計を故意にずらす試験（8 台、30 fps）で、ずれの最大は 537.1 µs から 24.7 µs になった（目標 0.1 ms 以内）。PC の再起動の後の確認にも合格
  - 時計がずれる大元の原因は未特定。1 ms のずれを直すのに約 3 分 20 秒かかる
  - `docs/requirements.md` 2.1 に撮影の間隔の要求を、`README.md`・`docs/TECH_STACK.md` に chrony の設定を追加
- [bug-018](issues/bug-018-unsynchronized-recording-start/) 録画の開始がカメラ間でそろわない（毎回 1.8〜5.4 ミリ秒、まれに約 750 ミリ秒）
  - 原因: PC とカメラの時計の差の測定に、命令を送る順番と返事の遅れが混ざり、その値をカメラごとの開始時刻に足していた
  - `recording_controller.py`: 録画の前に 1 台ずつ時計を確かめ、PC との差が 1.0 ミリ秒以内と言えなければ、カメラの番号を示して録画を始めない。全カメラに同じ開始時刻を設定する
  - `tests/test_recording_start_sync.py` を追加（13 件）。カメラ 8 台の確認と、ユーザーの画面での録画（差 0.0003 ミリ秒以内）に合格
  - 保証するのは各カメラと PC の差 1.0 ミリ秒以内で、カメラどうしは最大 2.0 ミリ秒。録画中の時計のずれは監視しない。返事が約 750 ミリ秒遅れる原因は未特定
  - `docs/requirements.md`、`docs/feature_design.md`、`docs/architecture.md` の時刻の計算を新しい方式に変更
- [bug-017](issues/bug-017-recording-blocked-after-failed-start/) 録画の開始に一度失敗すると、原因が解消しても「Recording is already in progress」となり、アプリを再起動するまで録画を始められない
  - 原因: 失敗した後に状態が `ERROR` のままで、`IDLE` に戻していなかった（設計書 9.1 に反する）
  - `recording_controller.py`: 録画の準備の失敗 5 か所で、後始末の後に `IDLE` に戻す（`_abort_prepare()`）。録画中の二重の開始は今までどおり断る
  - `tests/test_recording_controller.py` を追加（7 件）。実機で、失敗の後に再起動せず 8 台を録画できることを確認
  - `docs/feature_design.md`: 3.3 に `ERROR` を、9.1 に失敗した後の扱いを追加
- [bug-016](issues/bug-016-ic4-errors-on-exit/) カメラの映像が出たままウィンドウを閉じると、`Library.init was not called` が大量に出て異常終了（コアダンプ）する
  - 原因: 終了時に Tab2・Tab3 の映像を止めず、カメラの部品も残したまま IC4 のライブラリを閉じていた。Tab2 の映像は起動時に始まるため、タブを切り替えずに閉じても起きた
  - `mainwindow.py`: 閉じるときに Tab2・Tab3 の映像も止める。Device メニュー用の表示部品を `MainWindow` の子にする
  - `main.py`: ライブラリを閉じる前に、ウィンドウとカメラの部品を解放する
  - `tests/test_app_exit.py` を追加（4 件）。実機確認は 5 つの状態すべて合格
  - `docs/requirements.md` 5.6、`docs/feature_design.md` 11.4 に終了の要求と手順を追加。録画中に閉じた場合は対象外（feat-025）
- [bug-014](issues/bug-014-camera-stays-unreachable/) カメラ 05520125 が「届かない（unreachable）」のまま開けなくなる（コード変更なし。開発機の起動スクリプトの修正）
  - 原因: 起動スクリプトが RX を変えて NIC のリンクが 5〜10 秒切れる間に、アプリがカメラを開こうとして失敗し、常駐プログラム `ic4-gentl-gev.service` が「届かない」と覚えたまま戻さない。実験（`experiments/trigger/`）で、リンク断の間に開くと 2 回中 2 回残り、リンク断だけでは 2 回中 0 回だった
  - 開発機: `~/bin/start_camera_aurora2.sh` が、リンクが戻ってカメラがそろって応答するのを待ってから起動する（上限 30 秒）。「届かない」が残っていれば常駐プログラムを再起動する。実機確認 T1〜T3 合格
- [bug-012](issues/bug-012-tb-nic-pcie-fcp-fatal/) カメラ 8 台の受信中に Thunderbolt 接続の NIC が PCIe の致命的エラーで止まる （コード変更なし。開発機の設定で、PCIe リンクを Gen2 に自動で下げる）
  - 致命的エラーは Gen3 で計 6 回（約 25.3 時間）、Gen2 では取り込み 16 時間と録画 約 72 分で 0 回。Gen3 で止まる原因は分からないまま調査を切り上げた（調べたことの一覧は案件の `README.md`「結論」）
  - 開発機: `fix/apply_fix.sh` で udev ルール `90-synchrocap-nic-gen2.rules` を置き、アダプタがつながるたびに PCIe リンクを Gen2（5.0 GT/s）に下げる。起動スクリプト `~/bin/start_camera_aurora2.sh` に、リンクの速さの表示と警告を追加
  - 実機確認 T1〜T3 合格（適用時の試験、PC の再起動、8 台の映像）。実際のケーブルの抜き差しでは確かめていない
  - `docs/TECH_STACK.md`: 技術上の必須条件に Gen2 を追加
- [bug-011](issues/bug-011-phc2sys-stuck-after-link-down/) GM のリンク断の後、phc2sys が同期（s2）に戻らず s0 のまま止まる（コード変更なし。設定とドキュメントの修正）
  - 原因: リンク断の間に phc2sys の clockcheck が既定の `max_frequency`（900000000 ppb）の補正を記憶し、リンク復帰後もすべての標本を不合格にする
  - 対策（案 D）: phc2sys の設定ファイル `/etc/phc2sys-gm.conf` で `max_frequency 1000000` を指定し、`-f` で読み込む。実験（`experiments/max-frequency-2/`）で、既定の設定ではリンク断 3 回すべて止まったまま、案 D では 3 回すべて復帰することを確かめた
  - 開発機: `fix/apply_fix.sh` でユニットファイル `phc2sys-gm.service` の `ExecStart` に `-f /etc/phc2sys-gm.conf` を入れ、実験用のドロップインを削除。実機確認 T1〜T3 合格（リンク断の後、T_up + 8.4 秒で s2 に復帰）
  - `README.md`・`dev/tutorials/08_multi_cam_parallel/Readme.md`・`docs/TECH_STACK.md`: phc2sys の手順・ユニット例に設定ファイルと `-f` を追加し、`max_frequency` の理由と「PC が GM の構成でだけ確認」を注記
- [bug-009](issues/bug-009-collinear-corners-crash/) 共線コーナーのキャプチャでキャリブレーション計算がクラッシュする
  - `BoardDetector._detect_charuco()` に共線判定 `_is_collinear()` を追加（float64化・中心化した2Dボード座標のSVD特異値比 < 1e-6 で判定）
  - ボード端の1列だけが映った検出（6点・完全共線）が `cv2.calibrateCamera()` 内部の `initIntrinsicParams2D` をクラッシュさせる問題を検出層で防止
  - オフラインツール（共線画像を理由付きスキップ）と Tab5（共線フレームの自動キャプチャ抑止・ヒートマップ非加算）の両経路を保護
- [bug-008](issues/bug-008-heatmap-overwrite/) ヒートマップの高密度領域が低密度領域に上書きされる
  - 相対正規化（max_val除算）から固定スケール正規化（SAT_CAPTURES=3で飽和）に変更
  - キャプチャ追加後も既存の高密度領域の赤色が維持される
- [bug-007](issues/bug-007-calibration-spinbox-wheel-scroll/) Calibration Board Settings 誤操作防止
  - SpinBox/ComboBoxを読み取り専用QPushButton + ダイアログ方式に変更
  - Camera Settings（Tab2）と同じ設計思想に統一

### Changed
- [inv-003](issues/inv-003-nic-rx-ring-size/) NIC の受信バッファ（rx ring）は既定の 2048 のままでよいと確認し、起動スクリプトで変えるのをやめた（アプリのコード変更なし）
  - 8 台の同期撮影（PCIe Gen2、1920 × 1200、30 fps、1 回 5 分）で 2048・4096・8184 を各 3 回測り、フレームの欠けはすべて 0、NIC が捨てるパケットの量の差は 0.3 % 以内だった。録画の保存・エンコードの負荷は含まない
  - 開発機: `~/bin/start_camera_aurora2.sh` から `ethtool -G enp7s0 rx 4096` を削除（実行のたびにリンクが約 6 秒切れていた）。PC の再起動後、8 台の映像を確認
  - `tools/inv003_rx_ring_capture.py` に、8 台を Action Scheduler で同期させて測る `--sync` を追加
- [update-007](issues/update-007-ptp4l-doc-examples/) ptp4l の起動コマンドと設定例を実構成に合わせて修正（ドキュメントのみ、コード変更なし）
  - `README.md`・`dev/tutorials/08_multi_cam_parallel/Readme.md`: ptp4l の起動コマンドから `-2`（L2 強制）と `-s`（Slave 専用モード）を削除。設定ファイル例を ptp4l 4.0 で解析できる「キー 値」書式にし、値を開発機で動作確認済みの構成（`priority1 1`、`serverOnly 1`、`logSyncInterval 0`、`tx_timestamp_timeout 200` など）に変更
  - チュートリアル: systemd ユニット例を `ptp4l-gm.service` / `phc2sys-gm.service`（root 実行、設定ファイル `/etc/ptp4l-gm.conf`）に変更し、ソケットとぶつかる `RuntimeDirectory=ptp4l` を削除。pmc の例に `sudo` を付け（`s06_rec4cams` 節を含む）、`ptp_sync_check.py` 節の「No `sudo` required」を実際の動作に合わせて修正。Permissions 節を root なしで動かす場合の任意手順とした。外部 GM の Slave 構成では `serverOnly 0`・`clientOnly 1` に切り替えることを Goal & Prereqs に注記
- [update-006](issues/update-006-phc2sys-direction/) PTP 手順の phc2sys の向きを実構成に修正（ドキュメントのみ、コード変更なし）
  - `README.md`・`dev/tutorials/08_multi_cam_parallel/Readme.md`: phc2sys を `-s <NIC> -c CLOCK_REALTIME`（PHC → システムクロック）から `-s CLOCK_REALTIME -c <NIC>`（システムクロック → PHC）に変更。PC が NTP で時刻同期した GM になる前提と、逆向きを使わない理由を追記。チュートリアルには外部 GM の Slave 構成では向きが逆になり NTP を止めることを注記
  - `docs/TECH_STACK.md`: phc2sys の用途に同期の向きと NTP 前提を明記
- [update-005](issues/update-005-adopt-herdr-review/) DEV_TEMPLATE 改訂の取り込み — Herdr レビュー方式ほか（ドキュメントのみ、コード変更なし）
  - `CLAUDE.md`: Codex レビューを `codex exec` バックグラウンド方式から Herdr 対話方式に全面刷新（レビューストリーム `rev-sc-{案件ID}`、`/new` による全文ゲート、full.log 廃止・トークン実測の記録）。「行き詰まり検出（全作業共通・必須）」「実験・検証の進め方（予測→実行→照合）」セクションを新設。各フローのレビュー参照名・allowlist 例・Sonnet 委任の文言・案件ディレクトリ構成注記・ステータス列挙を追従更新
  - `AGENTS.md` を新設（Codex が起動時に読むレビュー定型指示。「[AGENTS.md適用]」マーカーによる読み込み検証）
  - `docs/HERDR_SETUP.md` を新設（Herdr 連携セットアップ手順。テンプレート 19e4977 の無改変コピー）
  - `docs/BACKLOG.md`: ステータス凡例を追加（Open / In Progress / Review / On Hold / Closed / Cancelled。2表運用との対応を明記）
  - `.gitignore`: full.log 専用ルールを削除（既存の `*.log` ルールがカバーするため冗長）
- [update-004](issues/update-004-readme-refresh/) README.md の最新化（ドキュメントのみ、コード変更なし）
  - README 最終更新（2026-03-21）以降の feat-016〜024・bug-009 の変更を追従: レンズモデル選択制（Normal 5係数デフォルト / Wide-Angle 8係数、OpenCV 格納順表記）、エクスポート係数の 5/8 可変化、Tab4 の Exposure / PTP チェック、録画中ライブビュー継続、CLI オプション（`--lens`・`--use-spec-guess` 系・`--qp`）、ディレクトリ構成の欠落分
  - セットアップ手順を実体に整合: `python -m venv` → `bash setup_env.sh`（micromamba）、起動を `micromamba run -n SynchroCap python main.py` に変更、手順2の生 pip install を削除
  - 本 CHANGELOG の feat-022 記載の係数順序誤記（k1〜k6,p1,p2 → k1,k2,p1,p2,k3,k4,k5,k6）を訂正
- [update-003](issues/update-003-doc-update-flow/) ドキュメント更新フロー（update-XXX 案件）の明文化（ドキュメントのみ、コード変更なし）
  - `CLAUDE.md`: 「ドキュメント更新フロー（update-XXX 案件）」セクションを新設（適用範囲・7ステップ・運用メモ）。update-001/002 で実運用したフローを恒久ルール化
  - 整合修正4箇所: ドキュメント作成ルールを案件種別ごとの必須ドキュメント定義（feat/bug/update）に変更、配置ルールのファイル名列挙を種別定義参照に変更、案件管理の BACKLOG 説明に update / inv を追加、案件ディレクトリ構成図に update 案件の構成注記を追加
- [update-002](issues/update-002-single-source-backlog/) 案件進捗管理の BACKLOG 一本化（ドキュメントのみ、コード変更なし）
  - `CLAUDE.md`: 「現在進行中の案件」「完了済み案件」「カメラキャリブレーション全体計画」を削除し、BACKLOG（ステータスの正）・CHANGELOG（詳細の正）との二重管理を解消。「設計ルール（全案件共通）」を独立セクションに昇格、「案件の進捗管理」セクションを新設
  - `docs/BACKLOG.md`: Open 表を進行中案件のみに再編し「備考」列を追加（On Hold 理由等を CLAUDE.md から移記）。Closed 12件を Resolved 日付付きで Closed 表へ移動
- [update-001](issues/update-001-adopt-dev-template/) DEV_TEMPLATE 最新版の運用ルール取り込み（ドキュメントのみ、コード変更なし）
  - `CLAUDE.md`: 実装の Sonnet サブエージェント委任・git 操作の Opus サブエージェント委任の新設、Codex レビューのバックグラウンド実行ルール、完了ステップ8への README.md 更新義務、bug フローの README 記録先明確化、案件ディレクトリ構成図への `reviews/` 追加
  - `docs/REVIEW_CRITERIA.md`: テンプレート版へ更新（「1.10 重要度分類（ドキュメント）」新設。「不具合修正時は investigation.md も対象」の一文は保持）
  - `docs/BUGFIX_STANDARD.md`: テンプレート版へ更新（1.1 現象に「エラーメッセージ: 完全なトレースバック」追加。テストコマンドは CLAUDE.md「テスト」を正とする）
  - `docs/DESIGN_STANDARD.md`: テンプレート版へ更新（例示の汎用化のみ）
  - `.gitignore`: `.claude/settings.local.json`・`.claude/handovers/`・`docs/issues/*/reviews/*.full.log` を追加
- [feat-018](issues/feat-018-encode-quality-improvement/) Raw→MP4 Encode Quality Improvement
  - `tools/raw_tool.py` のエンコードオプションを高品質化: CBR 2200kbps → Constant QP (qp=20)、preset p4 → p7、yuv420p → yuv444p (profile rext)
  - `--qp` CLIオプション追加（0〜51、デフォルト20）
- [feat-017](issues/feat-017-live-view-during-recording/) Live View During Recording
  - 録画中もマルチビュー（Tab3）のライブビューが継続表示されるようになった
  - `stream_setup()` に display 引数を追加し、IC4 SDK が sink と display に独立してフレームを配信
- [feat-016](issues/feat-016-toml-8-coeff-distortions/) TOML Export — 8-Coefficient Distortions
  - TOML の `distortions` を4パラメータ（k1, k2, p1, p2）から8パラメータ（k1, k2, p1, p2, k3, k4, k5, k6）に拡張
  - Pose2Sim は配列長を検証せず OpenCV にそのまま渡すため、8係数が有効に活用される

### Added
- [feat-028](issues/feat-028-frame-matching/) MP4 に書く前に、全カメラの同じ瞬間の画像を突き合わせる
  - 何日録画しても、全カメラの MP4 の N 枚目が同じ瞬間の画像になる。枚数は Duration × fps ちょうど（今までは 30 秒で 905〜907 枚）
  - 届かない画像は 1 秒待ち、直前の画像で埋める。MP4 の CSV に `filled` の列を追加し、`frame_number` は何番目の瞬間かに変更。埋めた枚数は録画の後の画面に出す
  - `frame_matcher.py` を追加。`recording_controller.py` に突き合わせのスレッドを追加。Raw は変更なし
  - 自動露光、カメラの間で違う fps、200 fps 超では、MP4 の録画を始めない
  - 打ち切ったときは、最後の 1 コマほど（届かないカメラがあれば約 1 秒分まで）を保存しない
  - 1 日分の計算、カメラ 8 台の確認 12 回、ユーザーの画面での録画に合格。本物の 1 日の録画では未確認
- [feat-027](issues/feat-027-recording-result-check/) 録画に問題があれば、録画の後にカメラの番号と理由をダイアログで知らせる。CSV の N 行目が必ず映像の N 枚目になるようにする
  - 調べること: 撮影の開始、ffmpeg の異常終了、映像と CSV の書き込み、フレームの欠けと不足（0.1 秒分を超えるとき）、MP4 の枚数。以前は失敗しても `Recording complete` と出ていた
  - `recording_controller.py`: 映像を書き出せた後に CSV に記録する。CSV が途中で失敗したら CSV だけをやめ、映像は続ける。CSV を作れなければ録画を始めない（feat-001 の要求を変更）
  - `tests/test_recording_result.py` を追加（35 件）。カメラの確認 12 回（1 台分の ffmpeg をわざと止めた 1 回を含む）と、ユーザーの画面での確認に合格
  - 知らせるのは録画が終わった後だけ。ffmpeg が固まって終わらない場合は対象外
- [feat-026](issues/feat-026-recording-time-display/) 録画が始まるまでの秒数（`Starts in 5 sec`）と、録画中の秒数（`Recording 3 / 10 sec`）を Tab3 の Status 欄に表示する
  - `recording_controller.py` に `get_elapsed_s()` を追加し、`ui_multi_view.py` で表示を更新する
  - `tests/test_recording_time_display.py` を追加（17 件）。カメラ 8 台の確認 6 回と、ユーザーの画面での確認に合格
- [feat-025](issues/feat-025-abort-recording-on-close/) 録画中にウィンドウを閉じたら、確認のうえ録画を打ち切って保存してから終わる
  - 録画中（開始待ちを含む）に閉じると確認を出す。Yes ならそこまでの映像を保存してから自動で閉じ、No なら録画を続ける
  - `recording_controller.py`: 録画を途中で止める `request_stop()` を追加。録画の後始末では、ffmpeg が書き終わるまで待つ（以前は最大 10 秒で待つのをやめていた）
  - `main.py`: 終了時に画面の部品を先にまとめて片付ける。閉じる前にメモリ整理（gc）が動くと `DisplayWidget` の AttributeError が出る不具合（bug-016 の修正の漏れ）を直した
  - `tests/test_recording_abort.py` を追加（16 件）、`tests/test_app_exit.py` に 1 件追加。カメラ 8 台で、mp4・raw の打ち切りと各タブからの終了を確認
- [feat-024](issues/feat-024-viewer-ptp-check/) Camera Settings Viewer - PTP Consistency Check
  - Tab4（Camera Settings Viewer）の右端に「PTP」列（On/Off/N/A）と「PTP Status」列（Slave/Master/生ステータス/N/A）を追加。録画開始の前提条件「全カメラがPTP Slave」を録画前に一覧確認できる
  - 判定は絶対値判定: 全カメラ PTP=On で OK、全カメラ Status=Slave で OK（全カメラ揃って Off/Master でも NG）。カメラ1台でも適用（既存列の「1台以下は無条件OK」の対象外）
  - プロパティ探索順は録画側 `_get_ptp_status()` と同一（`PtpStatus` → `GevIEEE1588Status`、enable側も同様）。読み取り専用でPTP有効化は行わない
  - 割り当て済みカメラの取得失敗（未発見・device_open失敗）が1台以上あればサマリーを "NG (N camera(s) unreachable)" に強制（部分取得での false OK 防止。全滅時は "No assigned cameras reachable." を表示）
- [feat-023](issues/feat-023-viewer-exposure-check/) Camera Settings Viewer - Exposure Consistency Check
  - Tab4（Camera Settings Viewer）のAE列の隣に「Exposure (µs)」列を追加。全カメラの露光時間（`ExposureTime`）が一致しているかをチェックする
  - 判定（2台以上）: 全カメラ AE=Off かつ Exposure値一致で OK。AE≠Off のカメラは `Auto` 表示で NG（全カメラで AE=Continuous に揃っていても NG。AE有効時は露光が独立変動しシャッタータイミングが揃わないため）。カメラ1台以下は既存どおり無条件 OK
  - 背景: Exposure不揃いはシャッタータイミングのずれを招きフレーム同期を阻害する。既存AE列は「設定値の一致」しか見ないため「全カメラAuto」がOKになる穴があり、本列で解消
- [feat-022](issues/feat-022-gui-lens-model-selection/) GUI Calibration - Lens Model Selection (Normal / Wide)
  - Tab5（Calibration）の Board Settings に「Lens」行を追加し、レンズモデルを Normal（標準5係数 k1,k2,p1,p2,k3）/ Wide-Angle（Rational 8係数 k1,k2,p1,p2,k3,k4,k5,k6）から選択可能にした（従来は wide 固定）
  - 選択値は `board_settings.json` に `lens_model` キーで永続化（再起動後も保持）。GUI 初期値・欠落/不正値フォールバックは `"normal"`
  - `CalibrationWidget._display_calibration_result()` を歪み係数長（5/8）追従に変更（normal 選択時の `IndexError` を防止）
  - `CalibrationEngine.calibrate()` は feat-019 で `lens_model` 対応済みのため GUI から渡すのみ。エクスポート（TOML/JSON）の歪み配列長も選択に自動追従
- [feat-020](issues/feat-020-spec-intrinsic-guess/) Offline Calibration - Spec-based Intrinsic Guess
  - `tools/offline_calibration.py` に `--use-spec-guess` / `--focal-mm` / `--pixel-pitch-mm` を追加。メーカー工業値（焦点距離・画素ピッチ）から初期カメラ行列 K を組み立て、`cv2.CALIB_USE_INTRINSIC_GUESS` で最適化の初期推定値として渡す（K は固定しない）
  - `--fix-aspect-ratio` を追加。アスペクト比 `fx/fy`（正方画素なら 1.0）を固定する（`cv2.CALIB_FIX_ASPECT_RATIO`）。`fx/fy = py/px` で `fmm` が約分で消え、信頼できる画素ピッチのみで決まるため固定が安全。スケール・主点は固定しない
  - `CalibrationEngine.calibrate()` に `initial_camera_matrix` / `fix_aspect_ratio` 引数を追加（デフォルトで後方互換、GUI 無変更）
  - 良条件データでは初期推定値は実質ノーオペ（同一の大域最適解に収束）、悪条件（少数枚）では収束安定化に寄与することを実データで確認
- `tools/offline_calibration.py` — 保存済みChArUco画像からオフラインキャリブレーションを実行するCLIツール
  - 既存モジュール（BoardDetector, CalibrationEngine, CalibrationExporter）を再利用
  - カメラ未接続環境でもキャリブレーション・エクスポートの検証が可能
- [feat-013](issues/feat-013-session-save-resume/) Camera Calibration - Session Save/Resume (Board Settings)
  - Board Settings（board_type, cols, rows, square_mm, marker_mm）のJSON永続化
  - ダイアログOK押下時に自動保存（`~/.local/share/synchroCap/board_settings.json`）
  - アプリ起動時に自動復元（バリデーション付き、不正値はデフォルトにフォールバック）
- [feat-011](issues/feat-011-calibration-calculation/) Camera Calibration - Calibration Calculation + Result Display
  - `cv2.calibrateCamera()` によるカメラ内部パラメータ算出
  - カメラ行列（fx, fy, cx, cy）、歪み係数（k1, k2, p1, p2, k3）、RMS再投影誤差の表示
  - キャプチャごとの再投影誤差表示
  - OpenCVの他キャリブレーションコードと結果がほぼ一致することを確認済み
- [feat-012](issues/feat-012-export-pose2sim/) Camera Calibration - Export (Pose2Sim TOML + JSON)
  - Pose2Sim互換TOML形式エクスポート（カメラ行列、歪み係数4パラメータ、メタデータ）
  - 汎用JSON形式エクスポート（OpenCV完全互換、歪み係数5パラメータ）
  - Exportボタン（Calibration QGroupBox内、キャリブレーション結果存在時のみ有効）
  - Save/Exportの保存先ディレクトリ共有（`captures/{timestamp}/intrinsics/cam{serial}/`）
- [feat-010](issues/feat-010-coverage-heatmap/) Camera Calibration - Coverage Heatmap
  - ガウシアンカーネル（σ=画像幅×5%）によるカバレッジヒートマップ生成
  - ライブビューへの自動オーバーレイ表示（キャプチャ1件以上で自動、alpha 0.3）
  - COLORMAP_TURBOによる可視化（未カバー領域=黒、高密度=赤）
  - キャプチャ追加・削除時のキャッシュ自動更新
- [feat-009](issues/feat-009-manual-capture-calibration/) Camera Calibration - Auto Capture (Stability Trigger)
  - 安定検出トリガーによる自動キャプチャ（2.0秒連続成功で発火）
  - クールダウン制御（3.0秒）
  - キャプチャリスト管理（表示・削除・全クリア）
  - キャプチャ時フィードバック（ステータス表示、枠線フラッシュ）
  - 静止画一括保存（Save ボタンで全キャプチャの生フレームをPNG保存）
- [feat-008](issues/feat-008-camera-calibration/) Camera Calibration - Live View with Board Detection (Tab5)
  - カメラ選択・ライブビュー表示
  - ChArUco / チェッカーボードのリアルタイム検出オーバーレイ
  - ボード設定パネル（タイプ、列数、行数、サイズ）
  - デフォルト設定: 5x7 DICT_6X6_250（OpenCVチュートリアル準拠）
- [inv-002](issues/inv-002-device-timestamp-meaning/) device_timestamp_ns タイムスタンプ切り分け実験ツール
  - ソフトウェアトリガー + TIMESTAMP_LATCH 方式で device_timestamp_ns の意味を判定
  - `tools/timestamp_test.py` として独立スクリプトで提供
- [feat-007](issues/feat-007-camera-settings-viewer/) Camera Settings Viewer (Tab4)
  - 全カメラの設定値（Resolution, PixelFormat, FPS, Trigger, AWB, AE, AG）を一覧表示
  - 全カメラ間の設定一致チェック（OK/NG）とサマリー表示
  - 不一致セルの赤系背景色による視覚的強調
  - 録画中はタブ無効化
- [feat-003](issues/feat-003-raw-file-toolkit/) Rawファイル検証CLIツール (Step 1)
  - `dump`: Rawファイルのヘッダ情報ダンプ表示
  - `validate`: セッション内Raw/CSVの整合性チェック (V1〜V8)
  - `sync-check`: カメラ間タイムスタンプ同期精度の確認
- [feat-003](issues/feat-003-raw-file-toolkit/) Rawフレームビューワー (Step 2)
  - `view`: BayerGR8フレームをデベイヤーしてカラー画像表示・PNG保存
- [feat-003](issues/feat-003-raw-file-toolkit/) Raw→MP4エンコード (Step 3)
  - `encode`: タイムスタンプベースのフレーム選択でRawからMP4を生成（hevc_nvenc）
- [feat-003](issues/feat-003-raw-file-toolkit/) encode統計表示改善 (Step 4)
  - `encode`: Raw実効fps表示と duplicated/skipped 状況判定ノート追加
- [feat-004](issues/feat-004-raw-recording-in-app/) 本番アプリへのRaw形式録画機能追加
  - Output Format切り替えUI（MP4 / Raw）
  - SRAWフォーマットによるRaw録画パス
  - Frames per file設定（Raw選択時）
  - ディスク使用量の事前見積もり表示
- [feat-002](issues/feat-002-raw-file-recording/) ヘッダ付きRawファイル形式での録画対応
  - SRAWフォーマット（FileHeader + FrameHeader + Payload）によるRaw録画
  - フレーム数ベースのファイル分割
  - セッション単位のディレクトリ構造

## [v1.0.0] - 2026-02-05

### Added
- **PTP同期マルチカメラ録画機能**
  - Action Scheduler (Action0) によるフレーム同期トリガー
  - ffmpeg (hevc_nvenc) によるリアルタイムMP4エンコード
  - 1カメラ = 1スレッドの録画アーキテクチャ
  - DEFER_ACQUISITION_STARTによる同時開始

- **チャンネル管理機能**
  - カメラとチャンネルID (01-99) の紐付け
  - JSON永続化
  - 重複登録防止

- **マルチビュープレビュー**
  - 4カメラ同時プレビュー
  - PTPステータス表示
  - チャンネル選択UI

- **カメラ設定機能**
  - 個別カメラの設定変更
  - プロパティダイアログ

### Fixed
- [bug-001](issues/bug-001-cannot-restart-recording-after-duration/) Duration経過後に録画再開できない
  - 原因: 非QtスレッドからのQTimer.singleShot()呼び出し
  - 修正: Qt Signalによるスレッド間通信に変更

### Known Issues
- [bug-002](issues/bug-002-start-delay-included-in-recording-duration/) Start after遅延が録画時間に含まれる (Frozen)
- [bug-003](issues/bug-003-trigger-properties-not-found/) Triggerプロパティが見つからない

### Added
- [feat-001](issues/feat-001-csv-frame-timestamp-logging/) フレームタイムスタンプのCSV記録
  - 録画中の各フレームのframe_number, device_timestamp_nsをCSVに記録
  - 動画と同じディレクトリに `cam{serial}.csv` を出力
