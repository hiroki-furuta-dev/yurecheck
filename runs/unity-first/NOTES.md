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

---

# 2回目(判定まで完了)

- 日付: 2026-12-23
- 流した commit: 4200c30(軌跡の目録の `receiver.commit` と同じ)
- 結果: 約束 21 / 21 合格。仕事 22 本すべて完了。`failures.txt` は空
- 判定の表は `report.md`。`assets/`、`jobs/`、`results/` は `build/station/run` をそのまま写した

コマンドは毎回 `uv run --locked python -m yurecheck.engine.station`。1回目の後、4回流した。

| 流した回 | commit | 止まった段 | 掛かった時間 |
|---|---|---|---|
| 2-1 | 82ea612 | Unity の Player のビルド(終了コード 198、ライセンス) | 20 秒 |
| 2-2 | 82ea612 | Unity の Player のビルド(終了コード 1、コンパイル) | 70 秒 |
| 2-3 | 74c1e29 | 仕事を流す(素材の読み込み、22 本とも) | 47 秒 |
| 2-4 | 4200c30 | 無し(最後まで完了、終了コード 0) | 27 秒 |

DLL の試験ベクトルとの照合(ctest)は、4回とも 58 本すべて合格。
2-4 は、2-2 と 2-3 でできた `Library` などのキャッシュが残った状態の時間。何も無い状態からの時間ではない。

## 直した点と理由

1. `native/src/json.cpp` の2行と、`native/tests/` の5ファイルの各1行(82ea612)
   - 1回目の「参考」に書いた行のとおり。許可を得て直した
   - 理由: MSVC では `std::array` のイテレータがポインタではない
   - テストの期待値と合格の条件は変えていない
2. `Yurecheck.Runner.asmdef` に `UniGLTF.Utils` の参照を足した(74c1e29)
   - 理由: `ImmediateCaller` と `IAwaitCaller` は `UniGLTF.Utils` にあり、このアセンブリは自動では参照されない
   - Unity が作った `packages-lock.json` も同じ commit に入れた。UniVRM は v0.131.5 のまま
3. `Runtime/Glb.cs` を足し、`Runner.cs` の読み込みを `LoadPathAsync` から `LoadBytesAsync` に変えた。`Stubs/UniVrm.cs` も合わせた(4200c30)
   - 理由: 合成の素材は BIN チャンクの無い GLB。glTF の仕様では正しいが、UniGLTF は BIN チャンクを必須にしていて読めない
   - 素材の SHA-256 は元のバイト列で確かめ、UniVRM に渡す直前に、メモリの上で長さ 0 の BIN チャンクを足す。素材のファイルと JSON の中身は変えない

ライセンスは期限切れで、利用者が Unity Hub で更新した。コードの変更は無い。

## 失敗した段の出力

2-1:

```
[Licensing::Module] Error: Access token is unavailable; failed to update
No valid Unity Editor license found. Please activate your license.
```

2-2:

```
<path>\Runner.cs(63,34): error CS0246: The type or namespace name 'ImmediateCaller' could not be found (are you missing a using directive or an assembly reference?)
<path>\Runner.cs(59,38): error CS0012: The type 'IAwaitCaller' is defined in an assembly that is not referenced. You must add a reference to assembly 'UniGLTF.Utils, Version=0.0.0.0, Culture=neutral, PublicKeyToken=null'.
```

2-3(22 本とも同じ):

```
univrm-still: System.Exception: unknown chunk count: 1
  at UniGLTF.GlbLowLevelParser.ParseGlbChunks (System.ReadOnlyMemory`1[T] data)
```

## 直していないこと(範囲の外)

- station を流すと `dotnet/Yurecheck.Trace/obj/` ができる。`.gitignore` に無いので、残したまま次を流すと「commit していない変更がある」で止まる。毎回、流す前に消した
- `engines/unity/Yurecheck.Unity.csproj` は、Unity が `host/Library` を作った後にビルドすると、その中の C# も拾って失敗する
- preflight は、ライセンスのファイルがあれば期限切れでも「ある」と出す
- `uv run mad check` は Windows で起動できない(`os.sysconf` が無い)。このため `mad check` は流せていない

## 置き換え

このファイルに引いた出力のフォルダのパスを <path> に置き換えた。`results/` などの写したファイルは書き換えていない。
