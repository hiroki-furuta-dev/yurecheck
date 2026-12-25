# Unity の試験の3回目(判定まで完了)

- 日付: 2026-12-25
- 流した commit: 41c61691be591975760e4dfb27e4e835d7fab179(main。軌跡の目録の `receiver.commit` と同じ)
- 結果: 36 / 36 合格。Player の5回(run 29 本、reversed 6 本、offscreen 6 本、window 6 本、soak 100 本)とも全部の仕事が完了し、`failures.txt` は空
- 判定の表は `report.md`。`build/station/results` を写した。`usage.tsv` の5つだけは、git が改行を CRLF から LF に揃える(値は同じ。目録の hash の対象ではない)。ほかはバイト列のまま

## 流したコマンド

```
uv run --locked python -c "from yurecheck.engine import rounds; print(rounds.same_ids().detail)"
uv run --locked python -m yurecheck.engine.preflight
uv run --locked python -m yurecheck.engine.station
```

station は1回だけ流した。

## 仕事の番号の照合の出力

```
29 本とも、別の機械で記録した番号と同じ
```

## P12 変形(Unity で初めて流した)

- mesh_body: 99 % 点 1.7e-07 m、最大 1.7e-07 m(線は 0.001 m)
- mesh_spring: 99 % 点 2.58e-07 m、最大 2.65e-07 m(線は 0.001 m)
- `Builder.cs` の `AssetDatabase.CreateAsset` は動き、`Assets/Resources/Standard.mat` が Player に入った
- BIN が空でない素材(1つ、6368 バイト)と、BIN が空の素材(4つ)の両方を読めた

## 掛かった時間

全体で 63 秒。段ごとの始まり(全体の始まりからの秒):

| 段 | 始まり |
|---|---|
| 仕事の番号の照合 | 1 |
| DLL のビルドの用意 | 1 |
| DLL のビルド | 2 |
| DLL の試験ベクトルとの照合(60 本すべて合格) | 3 |
| Yurecheck.Trace のビルド | 4 |
| Unity の Player のビルド | 6 |
| 仕事を流す(run) | 41 |
| 仕事を流す(reversed) | 47 |
| 仕事を流す(offscreen) | 50 |
| 仕事を流す(window) | 53 |
| 仕事を流す(soak) | 56 |

前回までの Unity の `Library` などのキャッシュが残った状態の時間。何も無い状態からの時間ではない。

## 直した点

無い。

## 置き換え

利用者の名前、PC の名前、フォルダのパス、メールアドレスは見つからず、置き換えた所は無い。
