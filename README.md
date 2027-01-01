# Yurecheck

3D アバターの揺れもの(髪、スカートなど)の設定を、エンジンが書いた軌跡から数値で調べる検査器です。体への食い込み、ばたつき、浮き、骨の伸びなどを測り、設定どうしを同じ条件で比べます。

## 手元で試す(5 分)

Python 3.12 以上と [uv](https://docs.astral.sh/uv/) が要ります。エンジンは要りません。

```
git clone https://github.com/hiroki-furuta-dev/yurecheck.git
cd yurecheck
uv run --no-dev python -m yurecheck demo > report.md
```

`report.md` に、動きを流す → 最悪のフレームを見る → 候補の副作用を比べる → 差分を適用する → 未知の条件 → 再現、の順で判定と比較表が出ます。引数なしのデモが使うのは、その場で計算する合成の軌跡です。候補は手で用意した設定で、探索の結果ではありません。

Unity で記録した軌跡で同じレポートを作るには、同梱の記録を展開して渡します。

```
mkdir -p build/recheck
tar -xJf runs/unity/results.tar.xz -C build/recheck
uv run --no-dev python -m yurecheck demo build/recheck/unity-third > report-unity.md
```

## コマンド

| コマンド | すること |
|---|---|
| `python -m yurecheck demo` | 軌跡から、判定と比較表を1枚のレポートにする |
| `python -m yurecheck diff` | 2つの軌跡フォルダを比べ、悪化があれば回帰あり(終了コード 2)にする |
| `python -m yurecheck inspect` | VRM 1.0 を1体検品し、作風の線と比べた合否と最悪の刻みを出す |
| `python -m yurecheck preview` | VRM 1.0 を動かし、貫通・浮きの値と動画を出す(ffmpeg が要る) |
| `python -m yurecheck tuning` | VRM 1.0 の揺れものの設定を探し、比較表と設定のパッチを出す |
| `python -m yurecheck patch` | パッチを当てた、新しい VRM 1.0 を書く |
| `python -m yurecheck prepare` | 盲検の評価に使う動画と対応表を作る(ffmpeg が要る) |
| `python -m yurecheck serve` | 動画の良否を答えるページを、この機械の中だけに出す |
| `python -m yurecheck preflight` | Unity の計測に要る物が、この機械にあるかを調べる |

引数は、それぞれ `--help` で出ます。終了コードは、終わったら 0、計測の不成立か入力の不足・食い違いは 3、起動できないときは 4 です。2 は品質の未達で、`inspect` の不合格と `diff` の回帰ありだけが返します。

1体を検品する例です。不合格の動きは、壊れた区間と骨だけを切り出した再現の JSON を書き出せます。

```
uv run --no-dev python -m yurecheck inspect avatar.vrm --style anime --repro repro
```

作風は `anime`(アニメ調)と `realistic`(写実)があり、線はどちらも仮(`provisional`)です。`--profile` で、自分の線を書いた JSON を渡せます。

```json
{
  "schema": "yurecheck.style/1.0.0",
  "name": "my-style",
  "state": "provisional",
  "basis": "線を決めた理由",
  "limits": {
    "penetration_m": 0.005,
    "penetration_share": 0.01,
    "lift_ratio": 0.05,
    "flutter_ratio": 0.03,
    "swing_ratio": 0.6
  }
}
```

`_ratio` は鎖の長さで割った値です。

設定を探して、新しい VRM に書き戻す例です。

```
uv run --no-dev python -m yurecheck tuning avatar.vrm --out tuned
uv run --no-dev python -m yurecheck patch avatar.vrm tuned/patch.json --out avatar-tuned.vrm
```

`tuning` に `--runner "<コマンド>"` を付けると、候補を Python の計算でなく、エンジンで流した軌跡で測ります。候補ごとに仕事のフォルダ(`jobs/`、`assets/`、`job.txt`)を書き、そのパスを最後の引数に付けてコマンドを呼び、`results/` の軌跡を読みます。エンジンと道具は `--engine` と `--tool` で選びます。

```
uv run --no-dev python -m yurecheck tuning avatar.vrm --out tuned --engine unity --tool univrm --runner "yurecheck.exe -batchmode -nographics -yurecheck"
```

`patch` は元のファイルを書き換えません。元の VRM の SHA-256 がパッチを作ったときと違えば、食い違う箇所を示して、何も書かずに止まります。変えるのは `VRMC_springBone` の JSON だけで、メッシュや、ほかの拡張はそのまま残します。

## 構成

| 部分 | 場所 | 役割 |
|---|---|---|
| Python の核 | `core/` | 軌跡の検証、幾何、指標、判定、探索、描画、人の評価の収集、レポート |
| C++ の参照の実装 | `native/` | 比較の基準にする揺れの計算。DLL にしてエンジンから呼ぶ |
| C# のライブラリ | `dotnet/` | 座標の変換、軌跡の書き出し、参照の DLL の呼び出し。Unity に依らない |
| Unity の受け口 | `engines/unity/` | Player の中で道具を動かし、値をライブラリに渡す。`com.yurecheck.runner`(UniVRM、参照の実装)、`com.yurecheck.cloth`(UnityEngine.Cloth)、任意の `com.yurecheck.magica`(MagicaCloth 2)に分かれる |
| UE の受け口 | `engines/ue/` | UE 5.8 の `-game` の中で道具(参照の実装、AnimDynamics、Chaos Cloth、任意の KawaiiPhysics)を動かし、値を `native/` のライブラリに渡す |

エンジンの受け口は、Unity と UE 5.8 があります。どちらも約束の試験を実機で流し、結果を記録しています(Unity は [docs/unity-results.md](docs/unity-results.md)、UE は [docs/ue-results.md](docs/ue-results.md)、追加の物理道具と布は [docs/additional-tools-results.md](docs/additional-tools-results.md))。

MagicaCloth 2(有償)と KawaiiPhysics(MIT)の本体は、このリポジトリに入っていません。自分で用意して台に置いたときだけ、つながります。

## 主な設計の判断

- **エンジンの実装を正とする。** 知りたいのは「このエンジンで壊れないか」なので、エンジンの中で道具を動かして記録した軌跡を判定の材料にします。Python の揺れの計算は、試験ベクトル、デモ、探索の候補の評価に使うもので、エンジンでの結果の代わりにはなりません。
- **軌跡の形式を境にする。** 受け口は、動かして記録するだけです。座標・単位・刻みの約束をスキーマと目録に書き、合否はすべて Python の核が決めます。
- **判定を 3 層に分ける。** 層① 壊れているか(非有限、伸び、外れ)、層② 外の公式の基準に収まるか、層③ 人の良否の判断と合うか。計測が成立しなかった実行は、破綻と分けて数えます。
- **人の評価は盲検で集める。** 動画は軌跡から同じ描画で作り、設定の名前を伏せます。対応表は別のファイルに分けます。
- **探索は制約付きの多目的にする。** 貫通・ばたつき・負荷を同時に小さくしつつ、揺れの下限、浮きと変更量の上限を制約に置き、固めて貫通を消す抜け道を塞ぎます。同じ予算の乱択と並べて比べます。
- **見ていない条件で測る。** 取り置く条件は先に凍結し、開けた回数を記録します。別の道具の軌跡へつまみを合わせる探索(CMA-ES)も、設定を凍結してから、未知の条件で「源・行き先の既定・合わせた後」を並べます。

## 層どうしの貫通と、出力の遅れの測り方

服と体、上着と服のような層の貫通は `core/yurecheck/metrics/layers.py` が測ります。今は Python から呼ぶ関数だけで、コマンドと比較表には出しません。

- **層間の交差(`interlayer`)**: 順が内側 < 外側の全部の組を比べます。髪どうしのような同じ順の層は、組を名前で指定したときだけ比べます。割合は、交差した外側の三角形の面積を、外側の層の面積で割った値です。接触と、同じ平面での重なりも交差に数えます。
- **侵入の深さ**: 内側の層が閉じた殻なら、殻の中の深さです。開いた面なら、面の裏へ抜けた距離で、最も近い点が面の縁にある点は数えません。同じ順の開いた面どうしには内外が無いので、深さを出しません。素材の初期の食い込みは引きません。
- **自己交差(`self_intersection`)**: 頂点を共有する三角形の組は数えません。毎刻み同じ位置にある頂点は、縫い目で分かれた同じ頂点とみなします。
- どちらも、つぶれた三角形(面積 0)は交差の相手にしません。

P13(出力の遅れ)は、根を瞬間移動した刻みの動きを、並進(m)と回転(rad)に分けて比べます。衝撃と数えるのは、動きが 1e-5(m か rad)を超え、ほかの刻みの動きがその半分に届かないときです。片方だけが衝撃なら、その方で測ります。両方が衝撃なら、反応の刻みが一致したときだけ使い、食い違えば未観測にします。

## 検査が保証する範囲

`uv run mad check` が、型・lint・試験・試験の強さ(コードをわざと変えると試験が落ちるか)を、Python・C++・C# について確かめます。

Unity での約束の試験(座標、単位、刻み、静止、重力、リセット、決定性、つまみの反映、変形など)は、2026-12-25 の記録で 36 / 36 合格です。環境、判定の表、判定し直し方は [Unity での約束の試験の結果](docs/unity-results.md)にあります。

UE 5.8 での約束の試験は、道具なしと参照の実装について、2026-12-31 の記録で 19 / 19 合格です。同じ仕事を流した Unity の記録との比較は、入力の一致(E0)が 15 / 15、同じ参照の DLL を使った出力の一致(E1)が 13 / 13 合格です。比較の表と、確かめていないことは [UE での約束の試験の結果](docs/ue-results.md)にあります。

追加の物理道具と布の約束の試験は、2027-01-02 の記録で次のとおりです。布の2つは合格していません。

| 道具 | エンジン | 合格 | 不合格の項目 |
|---|---|---|---|
| MagicaCloth 2(骨) | Unity | 11 / 11 | なし |
| AnimDynamics | UE 5.8 | 11 / 11 | なし |
| KawaiiPhysics | UE 5.8 | 11 / 11 | なし |
| UnityEngine.Cloth | Unity | 7 / 7 | なし(960 Hz の設定。既定の 120 Hz では伸び 12.9 % で不合格) |
| Chaos Cloth | UE 5.8 | 6 / 7 | 伸び 12 %(線は 2 %。反復は UE の既定のまま) |
| MagicaCloth 2(MeshCloth) | Unity | 5 / 7 | 伸び 58.7 %、粒子と表示の差(99 % 点 2.07 mm、最大 2.51 mm。線は 0.5 mm と 2 mm) |

布は 20 頂点の格子1枚だけで、実際の衣装では流していません。この表の軌跡はリポジトリに入れていません。条件、原因、確かめていないことは [追加の物理道具と布の約束の試験の結果](docs/additional-tools-results.md)にあります。

次のことは保証しません。

- Unity と UE の受け口のコードそのもの。外から約束の試験で確かめるだけです
- エンジンや道具の、記録した版のほかでの挙動
- 指標と人の判断の一致。人の評価の結果は、このリポジトリに入っていません
- しきい値の妥当性。[しきい値の台帳](ledgers/thresholds.json)の線は今はどれも仮(`provisional`)で、これから測って決め直します
- 探索で見つけた設定が、エンジンの中や、探索に使っていない体と動きで良いこと。`tuning` の表は、探したときと同じ動きで測った値です(既定は Python の計算。`--runner` を付けたときは、エンジンで流した軌跡)
- 負荷の実測。`tuning` の負荷は、当たり判定の数から数えた代理です

## ライセンス

[MIT](LICENSE)
