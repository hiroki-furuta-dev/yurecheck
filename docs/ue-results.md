# UE での約束の試験の結果

- 日付: 2026-12-31
- 流した commit: cfab7f19599f96cc2a5bf6f7999b5e747d074f07(main。軌跡の目録の `receiver.commit` と同じ)
- 結果: 約束の試験 19 / 19 合格。Unity の3回目の記録との比較は、E0(入力の一致)15 / 15、E1(参照の一致)13 / 13 合格。`-game` の4回(run 16 本、reversed 3 本、offscreen 3 本、window 3 本)とも全部の仕事が完了し、`failures.txt` は空
- 環境: Windows 11、Unreal Engine 5.8.0、MSVC 14.44
- 軌跡と記録の全部: `runs/ue/results.tar.xz`

## 判定の表

| 約束 | 判定 | 詳しく |
|---|---|---|
| P01 向き | 合格 | 骨と素材のファイルの位置の差は最大 4.92e-08 m(線は 0.0001 m) |
| P02 単位 | 合格 | 長さ 1 m の骨のずれは最大 2.24e-08 m(線は 0.0001 m) |
| P11 剛体追従 | 合格 | 骨と一次姿勢の差は最大 0(線は 1e-05) |
| reference: P03 刻み(道具に渡した値) | 合格 | 全部の行で、0.016666666666666666 秒を1回だけ渡した |
| reference: P03 刻み(道具に渡した値) | 合格 | 全部の行で、0.03333333333333333 秒を1回だけ渡した |
| reference: P03 刻み(道具に渡した値) | 合格 | 全部の行で、0.011111111111111112 秒を1回だけ渡した |
| reference: P03 刻み(道具に渡した値) | 合格 | 全部の行で、0.008333333333333333 秒を1回だけ渡した |
| reference: P04 静止 | 合格 | 静止の揺れは最大 0(線は 1e-05) |
| reference: P05 重力 | 合格 | 剛性 0 の鎖は真下から 4.27e-06 度(線は 1 度) |
| reference: P06 リセット | 合格 | リセットの後の 30 刻みが、新しい実行とビット一致した |
| reference: P07 決定性 | 合格 | 同じ入力の 3 本で、出力の配列がビット一致した |
| reference: P13 遅れ(揺れの鎖) | 合格 | 鎖の反応は 0 刻み後に出て、目録の出力の遅れと一致した |
| reference: P10 つまみの適用値 | 合格 | つまみで値を入れた実行が、その値の素材を読んだ実行とビット一致した |
| reference: P10 つまみの反映の時点 | 合格 | 刻み 30 で変えたつまみが、その刻みの計算から出た |
| P12 変形(mesh_body) | 合格 | 6 刻みの頂点と LBS の差は、99 % 点 0.000179 m、最大 0.000179 m(線は 0.001 m) |
| P12 変形(mesh_spring) | 合格 | 6 刻みの頂点と LBS の差は、99 % 点 9.18e-05 m、最大 0.000105 m(線は 0.001 m) |
| P08 束の順 | 合格 | 3 本とも、通常の束の結果とビット一致した |
| P09 描画(画面なしの描画) | 合格 | 3 本とも、通常の束の結果とビット一致した |
| P09 描画(ウィンドウ) | 合格 | 3 本とも、通常の束の結果とビット一致した |

合格 19 / 19

## Unity との比較の表

相手は [Unity での約束の試験の結果](unity-results.md)の記録(3回目)。線は E0・E1 とも、位置 0.1 mm、向き 0.05 度。

| 組 | E0 入力 | 位置の差(mm) | 向きの差(度) | E1 参照 | 位置の差(mm) | 向きの差(度) |
|---|---|---|---|---|---|---|
| loaded | 合格 | 4.77e-05 | 0 | 適用外 | — | — |
| off-sway | 合格 | 5.44e-05 | 1.15e-06 | 適用外 | — | — |
| reference-still | 合格 | 4.77e-05 | 0 | 合格 | 1.12e-05 | 0 |
| reference-hang | 合格 | 4.77e-05 | 0 | 合格 | 0.000119 | 1.93e-05 |
| reference-sway-0 | 合格 | 5.44e-05 | 1.15e-06 | 合格 | 0.000119 | 5.09e-05 |
| reference-sway-1 | 合格 | 5.44e-05 | 1.15e-06 | 合格 | 0.000119 | 5.09e-05 |
| reference-sway-2 | 合格 | 5.44e-05 | 1.15e-06 | 合格 | 0.000119 | 5.09e-05 |
| reference-rate-30 | 合格 | 5.44e-05 | 8.4e-07 | 合格 | 0.000119 | 2.25e-05 |
| reference-rate-90 | 合格 | 5.44e-05 | 8.4e-07 | 合格 | 0.000119 | 3.24e-05 |
| reference-rate-120 | 合格 | 5.44e-05 | 8.4e-07 | 合格 | 0.000119 | 3.49e-05 |
| reference-reset | 合格 | 5.44e-05 | 1.15e-06 | 合格 | 0.000119 | 5.09e-05 |
| reference-struck | 合格 | 4.77e-05 | 0 | 合格 | 5.96e-05 | 1.37e-05 |
| reference-stiff | 合格 | 5.44e-05 | 1.15e-06 | 合格 | 0.000119 | 5.4e-05 |
| reference-knob-first | 合格 | 5.44e-05 | 1.15e-06 | 合格 | 0.000119 | 5.4e-05 |
| reference-knob-later | 合格 | 5.44e-05 | 1.15e-06 | 合格 | 0.000119 | 5.09e-05 |
| 全体の最大 | 合格 15 / 15 | 5.44e-05 | 1.15e-06 | 合格 13 / 13 | 0.000119 | 5.4e-05 |

- loaded: E1 参照の一致: 適用外。両側とも道具を切った実行
- off-sway: E1 参照の一致: 適用外。両側とも道具を切った実行

両エンジンの比較: 合格

## 流したコマンド

```
mkdir -p build/unity-third
tar -xJf runs/unity/results.tar.xz -C build/unity-third
uv run python -m yurecheck.engine.ue_station --unity-results build/unity-third/unity-third --solver <Unity の3回目に使った yurecheck_refsolver.dll>
```

記録に使ったのは、この1回の結果。このほかに、下の「`--solver` を使った理由」の対照を1回流した。対照の結果は記録に混ぜていない。

## `--solver` を使った理由

E1 は、両側の参照の DLL の SHA-256 が同じときだけ判定する。Unity の3回目の DLL は MSVC 14.51 で、UE の station が作る DLL は MSVC 14.44 で作るので、ハッシュが違う。そこで、Unity の3回目に使った DLL そのものを `--solver` で渡した。

| DLL | SHA-256 |
|---|---|
| Unity の3回目の DLL(MSVC 14.51)。この記録で使った物 | 30660c10e3462929aa28b2a02584527ab6dd96cb67c2ec22ad4af67ee646df70 |
| この回に station が作った DLL(MSVC 14.44)。対照で使った物 | df36a9640ae53efbd68b09543484da9575de101ab56a7d23019a5208962c4d31 |

対照として、同じ commit を `--solver` なしで流した。約束の試験は 19 / 19、E0 は 15 / 15 合格で、E1 は 13 本ともハッシュの違いで未観測になった。軌跡の配列(`.npy`)は 162 個とも、この記録とビット一致した。この仕事の範囲では、DLL を作ったコンパイラの差は出力に出ていない。

## P12 変形

- mesh_body: 99 % 点 0.000179 m、最大 0.000179 m(線は 0.001 m)
- mesh_spring: 99 % 点 9.18e-05 m、最大 0.000105 m(線は 0.001 m)
- 線の中だが、Unity の値(最大 1.7e-07 m と 2.65e-07 m)より約 400〜1000 倍大きい。原因は調べていない

## 掛かった時間

全体で 212 秒。段ごとの始まり(全体の始まりからの秒):

| 段 | 始まり |
|---|---|
| DLL のビルドの用意 | 6 |
| DLL のビルド | 9 |
| DLL の試験ベクトルなどとの照合(96 本すべて合格) | 59 |
| UE のビルド(YurecheckHostEditor) | 64 |
| UE のビルド(YurecheckHost) | 106 |
| 仕事を流す(run) | 143 |
| 仕事を流す(reversed) | 169 |
| 仕事を流す(offscreen) | 186 |
| 仕事を流す(window) | 198 |

新しい作業ツリーで流したので、DLL と UE の台のビルドの成果物は無い状態から。UE 本体が共有するキャッシュは消していない。

## 直した点

無い。

## 置き換え

利用者の名前、PC の名前、フォルダのパス、メールアドレスは見つからず、置き換えた所は無い。

## 確かめていないこと

- 頂点の読み戻し(P12)は、描画なしの回(run)だけで動かした。描画ありの回(offscreen、window)では流していない
- 動かしたのは、道具なしと参照の実装だけ。VRM4U、Kawaii Physics、Chaos Cloth など、UE の揺れものの道具は動かしていない
- 連続の実行(soak)は UE の一式に無い。1実行の時間とメモリの増え方は判定していない
- P09 が見るのは、描画の装置とウィンドウの有無だけ。計算の間に描画が挟まる場合は見ていない

## 置き方と判定し直し方

`results.tar.xz` は、`build/ue-station/results` を `ue-first` の名前で1つに固めたもの(308 ファイル、展開すると約 8 MB)。中身はバイト列のまま。流したのと同じ PC で展開して判定し直し、中の `report.md` と `compare.md`(上の2つの表)と全文一致した。

- 流した commit: cfab7f19599f96cc2a5bf6f7999b5e747d074f07
- `results.tar.xz` の SHA-256: 24576c50deb20eaa59a463cf89f4f767c138a7b3c7fc39cddff8268b1e63d8ed

```
mkdir -p build/recheck
tar -xJf runs/ue/results.tar.xz -C build/recheck
tar -xJf runs/unity/results.tar.xz -C build/recheck
uv run --locked python -m yurecheck.engine.ue_suite judge build/recheck/ue-first > build/recheck/report.md
cmp build/recheck/report.md build/recheck/ue-first/report.md
uv run --locked python -m yurecheck.engine.ue_suite compare build/recheck/unity-third build/recheck/ue-first > build/recheck/compare.md
cmp build/recheck/compare.md build/recheck/ue-first/compare.md
```

仕事か素材を変えると仕事の番号が変わり、この結果は判定し直せなくなる。そのときは UE で流し直して、全部を入れ替える。
