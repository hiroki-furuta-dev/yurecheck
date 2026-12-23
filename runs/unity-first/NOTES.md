# Unity の試験の1回目(途中で停止)

- 日付: 2026-12-23
- 元の commit: 7f7139fa2711a24f92f1d9e4440dd2cc2bf18f1f(main)
- 結果: 「DLL のビルド」で停止。照合(ctest)、Unity の Player のビルド、仕事 22 本、判定には進んでいない
- `build/station/run` は作られる前に止まったため、写す中身は無い。report.md も無い

## 流したコマンド

| コマンド | 結果 | 掛かった時間 |
|---|---|---|
| `uv run --locked python -m yurecheck.engine.preflight` | 足りない物は無い | 計っていない |
| `uv run --locked python -m yurecheck.engine.station` | 終了コード 1 | 22 秒 |

station は1回だけ流した。

## 環境

Windows 10.0.26300、MSVC 14.51.36231(Visual Studio 18.7)、.NET SDK 10.0.301、Unity 6000.3.18f1、CPython 3.12.13

## 進んだ段

| 段 | 結果 |
|---|---|
| DLL のビルドの用意 | 通った |
| DLL のビルド | 終了コード 1 |
| 以降の段 | 流していない |

`yurecheck_refsolver.dll` 自体はビルドできた。止めたのは、同じ段でビルドする照合用の実行ファイルと `json.cpp`。

## 失敗した段の出力

<path> はフォルダのパスを置き換えたもの。

```
<path>/native/src/json.cpp(31): error C2665
<path>/native/src/json.cpp(32): error C2665
<path>/native/tests/bone_test.cpp(129,29): error C3535: 'const auto *const ' の型を 'std::_Array_const_iterator<_Ty,8>' から推測できません
<path>/native/tests/bone_test.cpp(129,29): error C2440: '初期化中': 'std::_Array_const_iterator<_Ty,8>' から 'const <error type> *' に変換できません。
<path>/native/tests/bone_test.cpp(130,12): error C2679
<path>/native/tests/coordinates_test.cpp(103): error C3535, C2440
<path>/native/tests/coordinates_test.cpp(104): error C2679
<path>/native/tests/reference_test.cpp(376): error C3535, C2440
<path>/native/tests/reference_test.cpp(377): error C2679
<path>/native/tests/ribbon_test.cpp(122): error C3535, C2440
<path>/native/tests/ribbon_test.cpp(123): error C2679
「DLL のビルド」が終了コード 1 で失敗した。
```

エラーの文は一部を省き、番号だけにした行がある。

## 原因

`std::array` のイテレータをポインタとして扱っている。MSVC の標準ライブラリではイテレータがクラスなので、コンパイルできない。計算の違いではない。

## 直した点

無い。直す所は `native/src/json.cpp` と `native/tests/` で、どちらもこの作業で変えてよい範囲の外。

## 参考: 直した写しでの照合(正式な結果ではない)

git の対象外の `build/` に `native/` と `vectors/` を写し、写しの中だけを次のように変えてビルドした。

- `src/json.cpp` 31〜32 行: `buffer.begin(), buffer.end()` を `buffer.data(), buffer.data() + buffer.size()` に、`buffer.begin()` を `buffer.data()` に
- `tests/` の `bone_test.cpp`、`coordinates_test.cpp`、`reference_test.cpp`、`ribbon_test.cpp`、`writer_test.cpp`: `const auto *const found` を `const auto found` に(各1行)

`writer_test.cpp` は、station の出力では `json.cpp` の失敗に隠れていて、エラーが出ていない。

結果: ビルドは通り、ctest は 58 本すべて合格。試験ベクトルとの照合も含む。Unity から先はこの写しでも流していない。

## 置き換え

このファイルに引いた出力のフォルダのパスを <path> に置き換えた。
