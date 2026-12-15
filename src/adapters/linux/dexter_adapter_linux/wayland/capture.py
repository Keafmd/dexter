import math
import os
import select
import struct
import subprocess
import tempfile
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Protocol

import numpy as np

from dexter_adapter_linux.wayland import config
from vla_client.screen import PixelFrameSource, ScreenStream, StreamFrame
from vla_protocol import Rect

HEADER = struct.Struct("<4sIIQQIIIIddIQ")
KIND_FRAME = 1
KIND_CURSOR = 2
REQUESTS = {KIND_FRAME: b"frame\n", KIND_CURSOR: b"cursor\n"}

CURSOR_UNKNOWN = 0
CURSOR_ON_DISPLAY = 1
CURSOR_OFF_DISPLAY = 2

SPA_FORMATS = {
    7: (4, (2, 1, 0)),
    8: (4, (0, 1, 2)),
    11: (4, (2, 1, 0)),
    12: (4, (0, 1, 2)),
    15: (3, (2, 1, 0)),
    16: (3, (0, 1, 2)),
}
MAX_SIDE = 16384


class CaptureFailed(RuntimeError):
    pass


class RecordError(CaptureFailed):
    pass


@dataclass(frozen=True)
class Reply:
    kind: int
    sequence: int
    at_ns: int
    width: int
    height: int
    stride: int
    format: int
    cursor_x: float
    cursor_y: float
    cursor_state: int
    payload: bytes


@dataclass(frozen=True)
class Observation:
    state: int
    x: float | None
    y: float | None
    at: float


def parse_header(raw: bytes, expected_kind: int) -> tuple[Reply, int]:
    if len(raw) != HEADER.size:
        raise RecordError(f"a record header holds {HEADER.size} bytes, got {len(raw)}")
    magic, version, kind, sequence, at_ns, width, height, stride, fmt, x, y, state, length = HEADER.unpack(raw)
    if magic != config.PROTOCOL_MAGIC:
        raise RecordError(f"a record starts with {magic!r}, not {config.PROTOCOL_MAGIC!r}")
    if version != config.PROTOCOL_VERSION:
        raise RecordError(f"the capture child speaks protocol {version}, not {config.PROTOCOL_VERSION}")
    if kind != expected_kind:
        raise RecordError(f"expected a record of kind {expected_kind}, got {kind}")
    if state not in (CURSOR_UNKNOWN, CURSOR_ON_DISPLAY, CURSOR_OFF_DISPLAY):
        raise RecordError(f"unknown cursor state {state}")
    if not (math.isfinite(x) and math.isfinite(y)):
        raise RecordError("the cursor position is not a finite number")
    if width > MAX_SIDE or height > MAX_SIDE:
        raise RecordError(f"a stream of {width}x{height} pixels is not plausible")
    if kind == KIND_FRAME:
        check_frame_shape(width, height, stride, fmt, length)
    elif length != 0:
        raise RecordError("a cursor record carries no pixels")
    return Reply(kind, sequence, at_ns, width, height, stride, fmt, x, y, state, b""), length


def check_frame_shape(width: int, height: int, stride: int, fmt: int, length: int) -> None:
    if width == 0 or height == 0:
        raise RecordError("a frame has no pixels")
    if fmt not in SPA_FORMATS:
        raise RecordError(f"the stream uses unsupported SPA video format {fmt}")
    if stride < width * SPA_FORMATS[fmt][0]:
        raise RecordError(f"stride {stride} is shorter than a row of {width} pixels")
    if length != stride * height:
        raise RecordError(f"a frame of stride {stride} and height {height} holds {length} bytes")


def frame_pixels(reply: Reply) -> np.ndarray:
    channels, order = SPA_FORMATS[reply.format]
    rows = np.frombuffer(reply.payload, dtype=np.uint8, count=reply.stride * reply.height)
    rows = rows.reshape(reply.height, reply.stride)[:, : reply.width * channels]
    pixels = rows.reshape(reply.height, reply.width, channels)
    return np.ascontiguousarray(pixels[:, :, list(order)])


def observe(reply: Reply, display: Rect, received_at: float) -> Observation:
    if reply.cursor_state == CURSOR_UNKNOWN or reply.width == 0:
        if reply.cursor_state == CURSOR_ON_DISPLAY:
            raise RecordError("the cursor is on the display, but the stream size is unknown")
        return Observation(reply.cursor_state, None, None, received_at)
    x = display.x + reply.cursor_x * display.w / reply.width
    y = display.y + reply.cursor_y * display.h / reply.height
    return Observation(reply.cursor_state, x, y, received_at)


class CaptureChild:
    def __init__(self, command: Sequence[str], fd: int, node: int) -> None:
        self.command = [*command, str(fd), str(node)]
        self.fd = fd
        self.lock = threading.Lock()
        self.process: subprocess.Popen | None = None
        self.errors = tempfile.TemporaryFile()  # noqa: SIM115
        self.failure: CaptureFailed | None = None

    def start(self) -> None:
        try:
            self.process = subprocess.Popen(
                self.command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=self.errors,
                pass_fds=(self.fd,),
                bufsize=0,
            )
        except FileNotFoundError as error:
            raise CaptureFailed(f"the capture child {self.command[0]} is missing: {error}") from error

    def request(self, kind: int, wait_s: float) -> Reply:
        with self.lock:
            if self.failure is not None:
                raise self.failure
            if self.process is None:
                raise RuntimeError("the capture child is not started")
            try:
                return self.exchange(kind, time.monotonic() + wait_s)
            except CaptureFailed as error:
                self.fail(error)
                raise self.failure from error
            except OSError as error:
                self.fail(CaptureFailed(f"the capture child connection broke: {error}"))
                raise self.failure from error

    def exchange(self, kind: int, deadline: float) -> Reply:
        process = self.process
        process.stdin.write(REQUESTS[kind])
        reply, length = parse_header(self.read_exact(HEADER.size, deadline), kind)
        payload = self.read_exact(length, deadline) if length else b""
        return replace(reply, payload=payload)

    def read_exact(self, count: int, deadline: float) -> bytes:
        out = self.process.stdout.fileno()
        chunks: list[bytes] = []
        left = count
        while left:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise CaptureFailed("the capture child sent no reply in time")
            ready, _, _ = select.select([out], [], [], remaining)
            if not ready:
                raise CaptureFailed("the capture child sent no reply in time")
            chunk = os.read(out, min(left, 1 << 20))
            if not chunk:
                raise CaptureFailed(self.exit_message())
            chunks.append(chunk)
            left -= len(chunk)
        return b"".join(chunks)

    def exit_message(self) -> str:
        try:
            code = self.process.wait(config.CHILD_STOP_WAIT_S)
        except subprocess.TimeoutExpired:
            code = None
        self.errors.seek(0)
        text = self.errors.read().decode(errors="replace").strip()
        return f"the capture child exited with code {code}: {text}"

    def fail(self, error: CaptureFailed) -> None:
        if self.failure is None:
            self.failure = error
        self.kill()

    def kill(self) -> None:
        process = self.process
        if process is not None and process.poll() is None:
            process.kill()
            process.wait()

    def stop(self) -> None:
        process = self.process
        if process is not None:
            try:
                if process.stdin is not None:
                    process.stdin.close()
            except OSError:
                pass
            try:
                process.wait(config.CHILD_STOP_WAIT_S)
            except subprocess.TimeoutExpired:
                process.terminate()
                try:
                    process.wait(config.CHILD_STOP_WAIT_S)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            if process.stdout is not None:
                process.stdout.close()
        self.errors.close()


class FrameProvider(Protocol):
    display: Rect

    def frame(self, wait_s: float) -> Reply: ...

    def require_alive(self) -> None: ...


class WaylandStream(ScreenStream):
    def __init__(self, provider: FrameProvider) -> None:
        self.provider = provider
        self.started = False
        self.delivered = False

    def start(self, display: Rect) -> None:
        if display != self.provider.display:
            raise ValueError(f"only the shared display {self.provider.display} can be captured, not {display}")
        self.started = True
        self.latest()

    def latest(self) -> StreamFrame:
        if not self.started:
            raise RuntimeError("screen stream is not started")
        wait_s = config.REPLY_WAIT_S if self.delivered else config.FIRST_FRAME_WAIT_S
        reply = self.provider.frame(wait_s)
        self.delivered = True
        return StreamFrame(frame_pixels(reply), reply.at_ns / 1e9, reply.sequence, self.provider.display)

    def stop(self) -> None:
        self.started = False


class WaylandFrameSource(PixelFrameSource):
    def __init__(self, provider: FrameProvider) -> None:
        super().__init__(WaylandStream(provider))
        self.provider = provider

    def check(self) -> None:
        self.provider.require_alive()
