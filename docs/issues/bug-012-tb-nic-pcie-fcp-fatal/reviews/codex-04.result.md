# codex-04: 段 (1) criteria（reduced-load）の初回レビュー

- 日付: 2026-12-18
- 対象: `docs/issues/bug-012-tb-nic-pcie-fcp-fatal/experiments/reduced-load/criteria.md`（関連: `investigation.md`、`README.md`、inv-003 の `criteria.md`・`experiment_log.md`、`tools/inv003_rx_ring_capture.py`、`tests/test_inv003_rx_ring_capture.py`）
- ストリーム: `rev-sc-bug-012`（ペイン w1:pB。codex-02・03 と同じ会話の続き）
- フェーズ: 反復（初回）
- 指摘数: 高 0 / 中 3 / 低 0
- トークン（累積 `total_token_usage`）: input 1,510,675（cached 1,389,660）、output 5,340（reasoning 1,420）、total 1,516,015
- rollout: `~/.codex/sessions/2026/12/18/rollout-2026-12-18T17-02-58-01a2882c-fb16-7603-88bc-5c0a721fc680.jsonl`

## 依頼文

docs/REVIEW_CRITERIA.md の基準と CLAUDE.md「実験・検証の進め方（予測→実行→照合）」に従い、以下の実験 criteria 文書をレビューせよ: docs/issues/bug-012-tb-nic-pcie-fcp-fatal/experiments/reduced-load/criteria.md 。関連ドキュメント: docs/issues/bug-012-tb-nic-pcie-fcp-fatal/investigation.md（切り分けの計画の段 (1)）、docs/issues/bug-012-tb-nic-pcie-fcp-fatal/README.md、流用元の docs/issues/inv-003-nic-rx-ring-size/experiments/rx-ring-size/criteria.md と同 experiment_log.md、変更対象の tools/inv003_rx_ring_capture.py と tests/test_inv003_rx_ring_capture.py。観点: 答える問い・判定閾値・合格ラインが数値で事前定義されているか、判定の統計的な根拠と限界の書き方が正しいか、inv-003 criteria からの読み替えに抜け・矛盾が無いか、スクリプトの変更仕様（5 章）が実装できるだけ具体的か。なお 30 fps・7 時間・基準を測り直さないことはユーザーが確認済みの方針である。

## 回答

[AGENTS.md適用]

重要度：高 0 件／中 3 件。

1. 中：実験条件が崩れた回の FCP まで、結論に採用されます。
   criteria.md:91 は無効条件を問わず FCP を数えます。一方、6章は「本実験の条件で取り込んでいる間」に限定しています。例えば取り込み直後のパケットサイズが 9000 でなかった回でも、前者では「30 fps で回避できない」と判定されます。
   修正提案： FCP に伴うフレーム停止・SIGINT・設定復元失敗は除外理由にしない一方、FCP より前から存在した固定条件の違反は「条件外での発生」として別記し、Q1 の判定に採用する条件を統一してください。

2. 中：比較基準には RX 値の違いも混在しています。
   criteria.md:44 の基準は RX 2048・4096・8184 を合算していますが、本実験は 4096 固定です。investigation.md でも RX の関与は未確定とされています。したがって、0回だった場合の差を fps の変更だけに帰属できません。
   修正提案： 基準の測り直しは不要ですが、RX の混在も比較の限界として明記し、「H1 を支持」はこの交絡を含む暫定的な判断であると限定してください。

3. 中：初回の補助記録の保存先が作成されません。
   criteria.md:78 は最初に aux_monitor.sh を起動しますが、現在 results/ は存在せず、このシェルもディレクトリを作成しません。取り込みスクリプトによる作成は結果保存時なので、初回の補助記録が失われます。
   修正提案： 補助記録の開始前に、対象の results/ を mkdir -p で作成する手順を追加してください。

約4.42 Gb/s、0回の確率約3.5%・約66%の計算は整合しています。5章の fps 引数・期待フレーム数・JSON・テストの変更仕様にも、実装を妨げる不足は見つかりませんでした。

## 対応

- 指摘 1: 4.3 を書き直した。FCP の結果として生じた無効の理由（f・c・a・h・区間の終わりの g）は除外の理由にせず「FCP が起きた回」とする。FCP より前からの固定条件の違反（区間の始まりの GevSCPSPacketSize など）がある回の FCP は「条件外での発生」として別に記録し、判定に使わず、復旧して続ける。1 章の用語、4.1、6 章の「起きた」、8 章の 7 をこれに合わせた
- 指摘 2: 1 章に「RX の混在」の限界（基準は RX 2048 約 2.0 時間・0 回、4096 約 1.15 時間・1 回、8184 約 1.03 時間・1 回）を足し、「起きない」のときの H1 の支持を「暫定的に」とした。6 章の記録と 8 章の 9 に足した
- 指摘 3: 4.2 の最初に `mkdir -p .../reduced-load/results` の手順（0）を足した
