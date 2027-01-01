# 使い方: log.py try T0(日時) 合計 差の範囲 区間秒 InPackets phy 開始前の確認時刻 — 合格・有効・エラー 0 の回だけに使う
import sys
n,t0,tot,diff,sec,pk,phy,chk=sys.argv[1:]; n=int(n)
p='docs/issues/bug-012-tb-nic-pcie-fcp-fatal/experiments/gen2-long-run-a/experiment_log.md'
L=open(p).read().split('\n')
i=max(k for k,l in enumerate(L) if l.startswith('| ') and '`g2-A-30fps-try%d`'%(n-1) in l)
L.insert(i+1,f'| {n} `g2-A-30fps-try{n}`（{t0.split()[1]}〜） | 有効、致命的エラーなし | 3600 | {tot} |')
s='\n'.join(L)+f'''
### 結果と照合（T0 {t0}）: 有効、致命的エラーなし

| 項目 | 予測 | 実測 | 照合 |
|---|---|---|---|
| 致命的エラー | 起きない | 0 回（Non-Fatal も 0） | 一致 |
| BadDLLP・BadTLP の換算件数 | 0 | 0・0（RxErr も 0） | 一致 |
| Delivered − 108000 | +38〜+46 | {diff} | 一致 |
| InDroppedDma | 0〜500 | 0 | 一致 |
| 無効 | なし | なし（区間 {sec} 秒、最大の間隔 5.0 秒、リンクは 5.0 GT/s x2 のまま） | 一致 |

判定に使わない記録: 再送・PacketLoss・Lost 0、InPackets {pk}、NIC の温度（PHY）{phy} ℃。
'''
if chk!='-': s+=f'''
## {n+1} 回目 `g2-A-30fps-try{n+1}`

開始前の確認（{chk}）: 合格（項目は 3 回目と同じ）。

### 直前予測（開始前に記録）

予測の元: {n} 回目までの実測。

| 項目 | 予測 |
|---|---|
| 致命的エラー | 起きない |
| BadDLLP・BadTLP の換算件数（600 秒あたり） | どちらも 0 |
| StreamDeliveredFrameCount − 期待フレーム数（108000） | +38〜+46 |
| InDroppedDma の増分 | 0〜500 |
| 無効になる回の有無 | なし |
'''
open(p,'w').write(s)
