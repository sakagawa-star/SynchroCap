# feat-024: Camera Settings Viewer - PTP Consistency Check

## Status

Closed (2026-07-09)

## 概要

Tab4 (Camera Settings Viewer) のチェック項目に **PTP（有効/無効）** と **PTP Status（Master/Slave）** を追加する。

## 背景・目的

SynchroCapの録画はPTP同期を前提とし、録画開始の前提条件は「全カメラがPTP Slaveであること」（`recording_controller.py` `_wait_all_slaves()`）。録画前にTab4で以下を一括確認できるようにする。

- 各カメラでPTPが有効になっているか（`PtpEnable`）
- 全カメラのPTPステータスが "Slave" か（`PtpStatus`。ホストPCの ptp4l がGrandmasterである正常構成では全カメラSlaveになる）

## 仕様の要点（壁打ちで確定済み）

- 新列 **PTP**（On/Off/N/A）と **PTP Status**（Slave/Master/生ステータス文字列/N/A）をテーブル右端に追加
- プロパティ名は録画側 `_get_ptp_status()` と同一の探索順（`PtpStatus` → `GevIEEE1588Status`、enable側も同様）。読み取り専用（設定変更禁止ルール遵守。有効化はしない）
- 割り当て済みカメラの取得失敗（未発見・open失敗）が1台でもあればサマリーを強制NG＋失敗台数表示（false OK防止、FR-008）
- 判定は既存列の「全カメラ同一値」方式ではなく**絶対値判定**: PTP列 = 全カメラ "On" でOK、PTP Status列 = 全カメラ "Slave" でOK。それ以外（Off/Master/中間ステータス/N/A混在）はNG（赤ハイライト）
- 絶対値判定はカメラ1台のときも適用する（既存の「1台以下は無条件OK」ショートカットの対象外）
- ホスト側（ptp4l/pmc）の状態確認はスコープ外（スタンドアロンツール `ptp_sync_check.py` の役割）
- Refreshはワンショット取得のため、PTP収束途中は中間ステータスがNG表示になる。再Refreshで確認する運用

## ドキュメント

- [requirements.md](requirements.md) — 要求仕様書
- [design.md](design.md) — 機能設計書
