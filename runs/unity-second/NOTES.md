# Unity の試験の2回目(判定まで完了)

- 日付: 2026-12-25
- 元の commit: 308f1448e59d6ba867c5748bbbb2d6513f6f9944(main)
- 結果の commit: 456a421(軌跡の目録の `receiver.commit` と同じ)
- 結果: 34 / 34 合格。Player の5回(run 28 本、reversed 6 本、offscreen 6 本、window 6 本、soak 100 本)とも全部の仕事が完了し、`failures.txt` は空
- 判定の表は `report.md`。`build/station/results` を写した。`usage.tsv` の5つだけは、git が改行を CRLF から LF に揃えた(値は同じ。目録の hash の対象ではない)。ほかはバイト列のまま

## 流したコマンド

```
uv run --locked python -c "from yurecheck.engine import rounds; print(rounds.same_ids().detail)"
uv run --locked python -m yurecheck.engine.preflight
uv run --locked python -m yurecheck.engine.station
```

station は2回流した。

## 仕事の番号の照合の出力

```
28 本とも、別の機械で記録した番号と同じ
```

## 掛かった時間

| 回 | commit | 結果 | 全体 |
|---|---|---|---|
| 1 | 308f144 | 「仕事を流す(run)」で停止。素材の読み込みで 28 本とも失敗 | 60 秒 |
| 2 | 456a421 | 最後まで完了、終了コード 0 | 44 秒 |

2の段ごとの始まり(全体の始まりからの秒):

| 段 | 始まり |
|---|---|
| 仕事の番号の照合 | 1 |
| DLL のビルドの用意 | 1 |
| DLL のビルド | 1 |
| DLL の試験ベクトルとの照合(60 本すべて合格) | 3 |
| Yurecheck.Trace のビルド | 3 |
| Unity の Player のビルド | 5 |
| 仕事を流す(run) | 23 |
| 仕事を流す(reversed) | 27 |
| 仕事を流す(offscreen) | 30 |
| 仕事を流す(window) | 33 |
| 仕事を流す(soak) | 36 |

前回までの Unity の `Library` などのキャッシュが残った状態の時間。何も無い状態からの時間ではない。

## 直した点と理由

`Runner.cs` の素材の読み込みを `LoadPathAsync` から `LoadBytesAsync` に変え、`Stubs/UniVrm.cs` も合わせた(456a421)。

- 理由: 合成の素材は、末尾が長さ 0 の BIN チャンク。`LoadPathAsync` はファイルを NativeArray に読み、UniGLTF の `NativeArrayMemoryManager.Pin` は、位置が長さと等しいとき(末尾の空の範囲)も範囲外として例外を出す
- `byte[]` を渡す `LoadBytesAsync` はこの処理を通らない。SHA-256 を確かめたバイト列を、そのまま渡す
- UniVRM は v0.131.5 のまま。素材、テスト、判定、しきい値は変えていない

## 失敗した段の出力(1、28 本とも同じ)

```
System.ArgumentOutOfRangeException: Specified argument was out of the range of valid values.
Parameter name: Length
  at UniGLTF.NativeArrayMemoryManager`1[T].Pin (System.Int32 elementIndex)
  at System.ReadOnlyMemory`1[T].Pin ()
  at UniGLTF.NativeArrayManager.CreateNativeArray[T] (System.ReadOnlyMemory`1[T] data)
  at UniGLTF.GltfData..ctor
```

## 置き換え

利用者の名前、PC の名前、フォルダのパスは見つからず、置き換えた所は無い。
