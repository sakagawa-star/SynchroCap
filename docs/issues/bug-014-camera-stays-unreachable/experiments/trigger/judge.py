# criteria.md 3 章の判定と 4 章の測定を表にする。
# 使い方: judge.py {結果のフォルダ}    1 回だけの有効・無効を見るとき（run.sh が使う）: judge.py --one {ファイル}（無効なら終了コード 1）
import json, pathlib, sys
T = "05520125"

def load(f):
    """(モード, 無効の理由の一覧, 1 回の判定, 測定) を返す"""
    L = [json.loads(l) for l in f.read_text().splitlines() if l.startswith("{")]
    g = lambda ev: [e for e in L if e["ev"] == ev]
    m = f.name[2]; st = g("status"); D, U, O = g("link_down"), g("link_up"), g("open"); why = []
    if not any(e["ok"] for e in g("end")): why.append("途中で終わった")
    if len(D) != 1 or len(U) != 1 or not 0 < U[0]["t"] - D[0]["t"] <= 30:
        return m, why + ["リンク断と戻りが 1 回ずつでない、または 30 秒超"], None, []
    d, u = D[0]["t"], U[0]["t"]
    w = [e["status"].get(T, "なし") for e in st if e["begin"] - u >= 20 and e["end"] - u <= 30]
    if len(w) < 8: why.append(f"読み取り {len(w)} 回")
    if m == "B" and not (len(O) == 1 and 0.70 <= O[0]["begin"] - d <= 1.00 and not O[0]["carrier"] and O[0]["begin"] < u):
        why.append("開き始めが条件の外")
    v = "残る" if w and set(w) == {"Unreachable"} else "残らない" if w and set(w) == {"Reachable"} else "どちらでもない"
    ok = next((round(e["end"] - u, 2) for e in st if e["begin"] >= u and len(e["status"]) == 8 and set(e["status"].values()) == {"Reachable"}), None)
    R = [f"断 {u - d:.2f} 秒 | 戻りから 8 台 Reachable まで {ok} 秒 | 読み取り {len(w)} 回"]
    R += [f"開く: 断の {o['begin'] - d:.2f} 秒後、{o['end'] - o['begin']:.2f} 秒で {o['result']}" for o in O]
    p = None
    for e in st:
        if e["status"] != p: p = e["status"]; R.append(f"戻り{e['begin'] - u:+.2f} 秒 {p}")
    return m, why, v, R

if sys.argv[1] == "--one":
    m, why, v, R = load(pathlib.Path(sys.argv[2]))
    print("   無効:" if why else "   有効", *why); sys.exit(1 if why else 0)
res = []; bad = []
for f in sorted(pathlib.Path(sys.argv[1]).glob("[1-4]-[AB]-rx*.jsonl")):
    m, why, v, R = load(f); res.append((m, v)); bad += [f"{f.name}: {x}" for x in why]
    print(f.name, v, *R, sep="\n    ")
A = [v for m, v in res if m == "A"]; B = [v for m, v in res if m == "B"]
if not (pathlib.Path(sys.argv[1]) / "complete").exists(): bad.append("実験が最後まで終わっていない（complete がない）")
if bad or len(A) != 2 or len(B) != 2: print("判定なし:", bad)
elif set(B) == {"残る"} and set(A) == {"残らない"}: print("判定: きっかけと確かめた")
elif set(A + B) == {"残る"}: print("判定: リンク断だけで残る")
elif set(B) == {"残らない"}: print("判定: きっかけを再現できない")
else: print("判定: 決められない")
