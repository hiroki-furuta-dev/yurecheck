# 追加の物理道具と布の約束の試験の結果

- 日付: 2027-01-02
- 結果(骨): Unity の `magicacloth2_bone`、UE の `anim_dynamics` と `kawaii` は、どれも 11 / 11 合格
- 結果(布): `unity_cloth` は 7 / 7 合格。**`chaos_cloth` は 6 / 7、`magicacloth2_mesh` は 5 / 7 で、合格していない**
- 環境: Windows 11、Ryzen 9 9950X3D、RTX 4080 SUPER
  - Unity 6000.3.18f1(Mono の Player)、UniVRM 0.131.5、MagicaCloth 2.18.1(リポジトリの外の一時の台に置いた)
  - Unreal Engine 5.8.0、MSVC 14.44、KawaiiPhysics v1.22.2(任意で置く)
- 軌跡と記録: このリポジトリには入れていない。下の数値は実機で流したときの記録の写しで、リポジトリの中の物だけでは判定し直せない

参照の実装と UniVRM の結果は [Unity での約束の試験の結果](unity-results.md)、UE の参照の実装の結果は [UE での約束の試験の結果](ue-results.md)にある。

## 流した commit

| 道具 | エンジン | 流した commit | 合格 |
|---|---|---|---|
| `magicacloth2_bone` | Unity | `48b96d7` | 11 / 11 |
| `anim_dynamics` | UE | `48b96d7` | 11 / 11 |
| `kawaii` | UE | `48b96d7` | 11 / 11 |
| `unity_cloth` | Unity | `f475c8a` | 7 / 7 |
| `chaos_cloth` | UE | `48b96d7` | 6 / 7 |
| `magicacloth2_mesh` | Unity | `7ba199d` | 5 / 7 |

`f475c8a` と `7ba199d` は取り込む前のブランチの commit で、main の履歴には無い。main には、それぞれ #79 と #81 で入った。

## 骨の道具の判定の表

1つの道具に 13 本の仕事を流し、11 項目を判定する。P03 は 60・30・90・120 fps の4項目、P10 は適用値と反映の時点の2項目。

| 約束 | 線 | `magicacloth2_bone` | `anim_dynamics` | `kawaii` |
|---|---|---|---|---|
| P03 刻み(道具に渡した値) | 1e-09 秒 | 合格 4 / 4 | 合格 4 / 4 | 合格 4 / 4 |
| P04 静止 | 1e-05 m | 合格(最大 7.45e-09 m) | 合格(最大 0) | 合格(最大 0) |
| P05 重力(真下からの角度) | 1 度 | 合格(0.329 度) | 合格(0.0316 度) | 合格(0.0104 度) |
| P06 リセット | ビット一致 | 合格 | 合格 | 合格 |
| P07 決定性 | ビット一致 | 合格 | 合格 | 合格 |
| P13 遅れ(揺れの鎖) | 目録の遅れと一致 | 合格(0 刻み) | 合格(0 刻み) | 合格(0 刻み) |
| P10 つまみの適用値 | ビット一致 | 合格 | 合格 | 合格 |
| P10 つまみの反映の時点 | 変えた刻みから | 合格 | 合格 | 合格 |
| 合計 | | 11 / 11 | 11 / 11 | 11 / 11 |

- 別のプロセスで 13 本を流し直し、軌跡の配列(`.npy`)は、どの道具も 78 個とも1回目とビット一致した
- P05 は、鎖が垂れ切るまでの刻みの数を道具ごとに変えている。`magicacloth2_bone` は 300、`anim_dynamics` は 1,200、`kawaii` は 180 刻みで、参照の実装と UniVRM の 60 刻みより長い。判定するのは最後の刻みの向きだけで、垂れる速さが道具どうしで同じことは示さない
- KawaiiPhysics を置かない台でも、UE の Editor と Game のビルドは通り、参照の実装の約束の試験は 19 / 19 のまま。その台に `kawaii` の仕事を渡すと、直し方を付けて拒む

## 布の道具の判定の表

布は 4×5 頂点の格子(`yrcf`)で、上端の両端の2点だけを留める。`rigid` は道具を切って根を振り、布が骨に剛体で付いていくことを見る。`hanging` は根を止め、道具を入れて重力で垂らす。**道具の物理を通るのは `hanging` の3項目だけ**で、`rigid` の4項目は受け口と変形の確かめ。

| 場面と項目 | 線 | `unity_cloth` | `chaos_cloth` | `magicacloth2_mesh` |
|---|---|---|---|---|
| rigid: 剛体追従、非有限、伸び、布の頂点の追従 | — | 合格 4 / 4 | 合格 4 / 4 | 合格 4 / 4 |
| hanging: 非有限 | 0 個 | 合格 | 合格 | 合格 |
| hanging: 辺の伸び | 2 % | 合格(0.83 %) | **不合格(12 %)** | **不合格(58.7 %)** |
| hanging: J09 粒子と表示の差 | 99 % 点 0.5 mm、最大 2 mm | 合格(0 mm) | 合格(99 % 点 1.68e-05 mm、最大 2.98e-05 mm) | **不合格(99 % 点 2.07 mm、最大 2.51 mm)** |
| 表示の遅れ(参考) | — | 0 刻み | 0 刻み | 0 刻み |
| 合計 | | 7 / 7 | 6 / 7 | 5 / 7 |

### `unity_cloth`(UnityEngine.Cloth)

- 1刻みを1フレームで進め、フレームの終わりに読む
- `clothSolverFrequency` を 960 Hz にした値。**Unity の既定の 120 Hz では、伸びが 12.9 % で不合格になる**。合格は、反復を増やしたこの設定での結果
- 表示の頂点は、焼く間だけ `bindposes` を差し替えて読む。そのまま `BakeMesh` で読むと、布の結果に骨の変形がもう一度掛かる
- 同じプロセスの3回、別のプロセス、ウィンドウ描画の計5回が、全部ビット一致した
- この受け口を足した後も、Unity の既存の一式(station)は 36 / 36 合格のまま

### `chaos_cloth`(Chaos Cloth): 伸びが不合格

- 伸びの 12 % は、反復の数を UE の既定のままにした値。反復を増やせば線に収まるかは、確かめていない
- `-RenderOffscreen` で流した。`-nullrhi` では表示の頂点が書かれず、判定できないので、描画ありの実行が要る
- 布の素材をその場で作るので、Editor の `-game` でだけ動く。パッケージした Game では、直し方を付けて拒む

### `magicacloth2_mesh`(MagicaCloth 2 の MeshCloth): 伸びと J09 が不合格

- 伸びは 58.7 %。Unity が自分で進めるふつうのループで流しても 65.0 % なので、受け口の刻みの進め方だけが原因ではない
- J09 の差は、MagicaCloth 2 が描画の頂点を、近くの最大4個の粒子の重みで補間して置くことから出る。表示の遅れは 0 刻みで、読む時点のずれではない。J09 の線は、粒子と表示の頂点が1対1の布を想定して置いた仮の値
- 10 本を流し、全部ビット一致した。不合格の値は、毎回同じに出る
- 線も道具の設定も、合格に寄せていない

## 布どうしの比較(参考)

`hanging` の表示の頂点を、刻みごとに双方向 Chamfer 距離で比べた。この距離に線は無く、合否は決めない。

| 組 | L1 の平均 | L1 の最大 | L2 の平均 |
|---|---|---|---|
| `unity_cloth` と `chaos_cloth` | 48.6 mm | 96.9 mm | 写していない |
| `unity_cloth` と `magicacloth2_mesh` | 81.6 mm | 写していない | 64.8 mm |

布の長さは 200 mm なので、L1 の平均はその約 24 % と約 41 %。道具の設定を互いに合わせていない比較で、どれが正しいかは示さない。

## 1刻みの処理時間

`timing.json` の値。線は無く、合否には使っていない。

| 道具 | 場面 | p50(ms) | p95(ms) |
|---|---|---|---|
| `magicacloth2_bone` | sway-0 | 0.0187〜0.0197 | — |
| `magicacloth2_bone` | hang | 0.0174〜0.0176 | — |
| `anim_dynamics` | sway-0 | 0.0058 | — |
| `anim_dynamics` | hang | 0.0070 | — |
| `kawaii` | sway-0 | 0.0039 | — |
| `kawaii` | hang | 0.0061 | — |
| `unity_cloth` | hanging(描画なし) | 0.025 | 0.115 |
| `chaos_cloth` | hanging | 0.0502 | 0.0617 |
| `magicacloth2_mesh` | hanging | 0.060 | 0.094 |

**道具どうしの速さの比較には使えない。** 測る範囲が違う。MagicaCloth 2 は骨を置く前の備えを、`unity_cloth` はフレームの終わりを待つ時間を含む。UE は道具を1刻み進める所だけを測る。布は 20 頂点で、実際の衣装の負荷も示さない。

## 本体を同梱しない道具

MagicaCloth 2(有償)と KawaiiPhysics(MIT)の本体は、このリポジトリに入れていない。入っているのは接着のコードだけで、本体は使う人が自分で用意する。

| 道具 | 接着の場所 | つながる条件 |
|---|---|---|
| MagicaCloth 2 | `engines/unity/com.yurecheck.magica` | asmdef の `defineConstraints` が `MAGICACLOTH2` を求める。同梱の台の `manifest.json` には入れていないので、使う台に自分で足す |
| KawaiiPhysics | `engines/ue/host/Plugins/Yurecheck` の `KawaiiTool` | `Yurecheck.Build.cs` が `engines/ue/host/Plugins/KawaiiPhysics` を見つけたときだけ `WITH_KAWAII_PHYSICS=1` にする |

UnityEngine.Cloth、AnimDynamics、Chaos Cloth はエンジンに付いてくる。

## 仕事の書き出しと判定

仕事を書き出し、エンジンの受け口で流してから判定する。骨の道具は Unity なら `suite`、UE なら `ue_suite`、布は `cloth_suite` を使う。

```
uv run python -m yurecheck.engine.suite write build/magica-bone magicacloth2_bone
uv run python -m yurecheck.engine.suite judge build/magica-bone magicacloth2_bone
uv run python -m yurecheck.engine.ue_suite write build/kawaii kawaii
uv run python -m yurecheck.engine.ue_suite judge build/kawaii kawaii
uv run python -m yurecheck.engine.cloth_suite write unity unity_cloth build/unity-cloth
uv run python -m yurecheck.engine.cloth_suite judge build/unity-cloth/results
```

## 確かめていないこと

- `magicacloth2_bone` の値は `48b96d7` のもの。その後の #81 で、1刻みずつ進める部分を `MagicaTool` から `MagicaDrive` へ移した。移した後のコードで骨の一式を流した記録は、ここに無い
- MagicaCloth 2 の版は、軌跡からは分からない。本体の asmdef のアセンブリに版が付かず、目録の `tool.version` が `0.0.0.0` になる。2.18.1 は台に置いた物の版で、目録で見分けられるのは `tool.source_sha256` だけ
- 布は、20 頂点の格子1枚だけ。複数の部位や衝突のある実際の衣装では流していない
- 布の `hanging` は根を止めた場面だけ。根を動かした布を、道具の物理で流した結果は無い
- 骨の道具のつまみは、それぞれの道具の設定に割り当てた値。同じ値で同じ揺れになることは確かめていない
- Chiffon、VRM4U、PhysBone は、実機につないでいない
- しきい値はどれも仮(`provisional`)で、合格はその線に収まったことだけを示す。見た目の良さや、線の妥当性は示さない
- 記録した版のほかのエンジンと道具、ほかの機械では流していない
