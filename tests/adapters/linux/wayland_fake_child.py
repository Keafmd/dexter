import os
import struct
import sys
import time

HEADER = struct.Struct("<4sIIQQIIIIddIQ")
script = list(sys.argv[1:-2])
mode = script[0] if script else "ok"
width, height = 4, 2


def reply(kind, sequence, x, y, state, payload=b""):
    stride = width * 4
    return (
        HEADER.pack(
            b"DXWC", 1, kind, sequence, time.monotonic_ns(), width, height, stride, 8, x, y, state, len(payload)
        )
        + payload
    )


if mode == "usage":
    sys.stderr.write("usage: dexter-wayland-capture <fd> <node>\n")
    sys.exit(2)
if mode == "silent":
    time.sleep(60)
sequence = 1
pixels = bytes(range(width * height * 4))
stdin = sys.stdin.buffer
stdout = os.fdopen(1, "wb", buffering=0)
cursor = (1.0, 1.0)
while True:
    line = stdin.readline()
    if not line:
        sys.exit(0)
    request = line.strip()
    if mode == "die_on_request":
        sys.stderr.write("the stream ended\n")
        sys.exit(1)
    if request == b"frame":
        stdout.write(reply(1, sequence, *cursor, 1, pixels))
    elif request == b"cursor":
        if mode == "garbage":
            stdout.write(b"NOPE" + bytes(68))
        elif mode == "unknown":
            stdout.write(reply(2, sequence, 0.0, 0.0, 0))
        elif mode == "off":
            stdout.write(reply(2, sequence, -5.0, 3.0, 2))
        else:
            stdout.write(reply(2, sequence, *cursor, 1))
