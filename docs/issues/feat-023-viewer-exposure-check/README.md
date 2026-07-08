# feat-023: Camera Settings Viewer - Exposure Consistency Check

## Status

Closed (2026-07-08)

## 概要

Tab4 (Camera Settings Viewer) のチェック項目に **Exposure（露光時間）** を追加する。

## 背景・目的

SynchroCapの目的は複数カメラのフレーム同期録画である。Exposureの値がカメラ間で不揃いだと、シャッターが落ちるタイミングがずれ、フレーム同期が成立しなくなることが多い。そのため、録画前にExposureが全カメラで一致していることを確認できる必要がある。

また、Auto Exposure（AE）が有効なカメラは露光時間が刻々と変動するため、たとえ全カメラでAE設定が揃っていてもシャッタータイミングは揃わない。既存のAE列は「全カメラでAE設定値が同じか」しか見ないため、「全カメラAE=Continuous」がOK判定になる穴がある。Exposure列はこの穴もカバーする。

## 仕様の要点（壁打ちで確定済み）

- 新列 **Exposure (µs)** をAE列の隣（右）に追加。`ExposureTime` (µs) を `.1f` で文字列化して表示
- AE≠Off のカメラは値の代わりに `Auto` と表示
- 判定（カメラ2台以上）: 全カメラが AE=Off かつ Exposure文字列が一致 → OK。それ以外は NG（赤ハイライト）
- カメラ1台以下のときは既存項目と同様に無条件OK（`_check_consistency()` の既存動作に合わせる）
- スコープはExposureのみ（Gain実値・White Balance実値は対象外。White BalanceはContinuousでなければ問題ないため）

## ドキュメント

- [requirements.md](requirements.md) — 要求仕様書
- [design.md](design.md) — 機能設計書
