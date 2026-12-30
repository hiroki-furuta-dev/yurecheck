import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

DONE = 0
FAILED = 2
UNMEASURED = 3
BROKEN = 4
HELP = ("-h", "--help")

Run = Callable[[Sequence[str]], int]


@dataclass(frozen=True)
class Command:
    told: str
    run: Run
    codes: Mapping[int, int] = field(default_factory=lambda: {0: DONE, 1: UNMEASURED})


def demo(arguments: Sequence[str]) -> int:
    from yurecheck.report import demo

    return demo.main(arguments)


def preview(arguments: Sequence[str]) -> int:
    from yurecheck.engine import preview

    if any(text in HELP for text in arguments):
        sys.stdout.write(preview.USAGE)
        return DONE
    return preview.main(arguments)


def inspect(arguments: Sequence[str]) -> int:
    from yurecheck.engine import inspect

    return inspect.main(arguments)


def diff(arguments: Sequence[str]) -> int:
    from yurecheck.report import diff

    return diff.main(arguments)


def prepare(arguments: Sequence[str]) -> int:
    from yurecheck.engine import prepare

    return prepare.main(arguments)


def tuning(arguments: Sequence[str]) -> int:
    from yurecheck.engine import tuning

    return tuning.main(arguments)


def serve(arguments: Sequence[str]) -> int:
    from yurecheck.rating import serve

    return serve.main(arguments)


def patch(arguments: Sequence[str]) -> int:
    from yurecheck.assets import patch

    return patch.main(arguments)


def preflight(arguments: Sequence[str]) -> int:
    from yurecheck.engine import preflight

    if any(text in HELP for text in arguments):
        sys.stdout.write("使い方: python -m yurecheck preflight\nこの機械に、Unity の計測に要る物があるかを表で出す\n")
        return DONE
    if arguments:
        sys.stderr.write("preflight は引数を取らない。直し方: python -m yurecheck preflight とだけ書く\n")
        return BROKEN
    return preflight.main()


COMMANDS: Mapping[str, Command] = {
    "demo": Command("軌跡から、判定と比較表を1枚のレポートにして出す(引数なしで、同梱の合成の軌跡を使う)", demo),
    "inspect": Command(
        "VRM 1.0 を1体検品し、作風の線と比べた合否と最悪の刻みを出す",
        inspect,
        {DONE: DONE, FAILED: FAILED, UNMEASURED: UNMEASURED},
    ),
    "diff": Command(
        "同じ動きを流した2つの軌跡を比べ、後の版で悪くなったか(回帰)を出す",
        diff,
        {DONE: DONE, FAILED: FAILED, UNMEASURED: UNMEASURED},
    ),
    "preview": Command("VRM 1.0 を動きと変種で動かし、貫通・浮きの値と動画を出す", preview),
    "prepare": Command("VRM・動き・変種の組から、盲検の評価に使う動画と対応表を作る", prepare),
    "tuning": Command("VRM 1.0 の揺れものの設定を探し、比較表と設定のパッチを出す", tuning),
    "serve": Command("動画の良否を答えるページを、この機械の中だけに出す", serve),
    "patch": Command("tuning のパッチを当てた、新しい VRM 1.0 を書く", patch),
    "preflight": Command("Unity の計測に要る物が、この機械にあるかを調べる", preflight, {0: DONE, 1: BROKEN}),
}


def usage() -> str:
    width = max(len(name) for name in COMMANDS)
    return "\n".join(
        (
            "使い方: python -m yurecheck <サブコマンド> [引数...]",
            "",
            "3D アバターの揺れものの設定を、記録した軌跡から数値で調べる",
            "",
            "サブコマンド:",
            *(f"  {name:<{width}}  {command.told}" for name, command in COMMANDS.items()),
            "",
            "引数の説明: python -m yurecheck <サブコマンド> --help",
            "",
            "終了コード:",
            "  0  終わった。inspect では合格、diff では回帰なし(ほかのサブコマンドは表と値を出すだけで、品質の合否は終了コードにしない)",
            "  2  品質の未達。inspect の不合格と、diff の回帰ありだけが返す",
            "  3  計測の不成立か、判定できない比較か、入力の不足や食い違い(パッチの衝突を含む)",
            "  4  起動できない(引数の誤り、依存や環境の不足)",
            "",
        )
    )


def main(arguments: Sequence[str]) -> int:
    if arguments and arguments[0] in HELP:
        sys.stdout.write(usage())
        return DONE
    command = COMMANDS.get(arguments[0]) if arguments else None
    if command is None:
        what = f"サブコマンド {arguments[0]} が無い" if arguments else "サブコマンドが書かれていない"
        sys.stderr.write(f"{what}。直し方: 次のどれかを書く: {', '.join(COMMANDS)}\n")
        return BROKEN
    try:
        code = command.run(arguments[1:])
    except SystemExit as ended:
        return DONE if ended.code in (None, 0) else BROKEN
    except (ImportError, OSError) as error:
        sys.stderr.write(f"起動か環境の障害: {error}。直し方: uv sync で依存をそろえ、上の文の示す物を直す\n")
        return BROKEN
    return command.codes.get(code, BROKEN)
