import math
import re
import struct
from dataclasses import dataclass

MAGIC = b"\x93NUMPY\x01\x00"
PREFIX = len(MAGIC) + 2
ALIGN = 64
ITEM_BYTES = {"<f8": 8, "<f4": 4, "|u1": 1, "<u4": 4, "<i4": 4}
HEADER = re.compile(r"\{'descr': '([^']*)', 'fortran_order': (True|False), 'shape': \(([0-9, ]*)\), \} *\n")
HOW_TO_WRITE = (
    "直し方: NPY の版 1.0 で、ヘッダーを {'descr': '<f8', 'fortran_order': False, 'shape': (2, 3), } の形で書き、"
    f"空白で {ALIGN} バイトの倍数にそろえて改行で終える。型は {', '.join(ITEM_BYTES)} のどれかにする"
)


class MalformedArray(ValueError):
    pass


@dataclass(frozen=True)
class Block:
    descr: str
    shape: tuple[int, ...]
    data: bytes


def shape_text(shape: tuple[int, ...]) -> str:
    return f"({shape[0]},)" if len(shape) == 1 else f"({', '.join(str(size) for size in shape)})"


def data_bytes(descr: str, shape: tuple[int, ...]) -> int:
    return math.prod(shape) * ITEM_BYTES[descr]


def header(descr: str, shape: tuple[int, ...]) -> bytes:
    text = f"{{'descr': '{descr}', 'fortran_order': False, 'shape': {shape_text(shape)}, }}"
    padding = -(PREFIX + len(text) + 1) % ALIGN
    body = (text + " " * padding + "\n").encode("ascii")
    return MAGIC + struct.pack("<H", len(body)) + body


def encode(block: Block) -> bytes:
    if block.descr not in ITEM_BYTES:
        raise MalformedArray(f"対応しない型: {block.descr}。{HOW_TO_WRITE}")
    if not block.shape or min(block.shape) < 0:
        raise MalformedArray(f"形が書けない: {block.shape}。直し方: 1次元以上で、各次元を 0 以上にする")
    if len(block.data) != data_bytes(block.descr, block.shape):
        raise MalformedArray(
            f"中身が {len(block.data)} バイトで、形 {block.shape} と型 {block.descr} から決まる "
            f"{data_bytes(block.descr, block.shape)} バイトと違う。直し方: 形と中身をそろえる"
        )
    return header(block.descr, block.shape) + block.data


def decode(raw: bytes) -> Block:
    if raw[: len(MAGIC)] != MAGIC or len(raw) < PREFIX:
        raise MalformedArray(f"NPY の版 1.0 の先頭の印が無い。{HOW_TO_WRITE}")
    (length,) = struct.unpack("<H", raw[len(MAGIC) : PREFIX])
    end = PREFIX + int(length)
    found = HEADER.fullmatch(raw[PREFIX:end].decode("latin-1"))
    if found is None or end % ALIGN != 0 or len(raw) < end:
        raise MalformedArray(f"ヘッダーの書き方が決まりと違う。{HOW_TO_WRITE}")
    descr, fortran, sizes = found.group(1), found.group(2), found.group(3)
    if descr not in ITEM_BYTES:
        raise MalformedArray(f"対応しない型: {descr}。{HOW_TO_WRITE}")
    if fortran == "True":
        raise MalformedArray(f"列優先(fortran_order)の配列は読まない。{HOW_TO_WRITE}")
    shape = tuple(int(size) for size in sizes.replace(",", " ").split())
    if not shape or shape_text(shape) != f"({sizes})":
        raise MalformedArray(f"形の書き方が決まりと違う: ({sizes})。{HOW_TO_WRITE}")
    data = raw[end:]
    if len(data) != data_bytes(descr, shape):
        raise MalformedArray(
            f"中身が {len(data)} バイトで、形 {shape} と型 {descr} から決まる {data_bytes(descr, shape)} バイトと違う。"
            "直し方: 書き出しが途中で切れていないかを確かめ、配列を書き直す"
        )
    return Block(descr, shape, data)
