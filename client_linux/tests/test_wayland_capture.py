import os
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parent))

from wayland_fakes import FakeBus, MemoryStore, child_command, header, wl

from vla_protocol import Rect

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the Wayland backend needs a POSIX system")

DISPLAY = Rect(0, 0, 1280, 800)


def parse(raw, kind):
    return wl("capture").parse_header(raw, kind)


def test_a_frame_header_parses_and_reports_the_payload_length():
    payload = bytes(4 * 4 * 2)
    reply, length = parse(header(1, width=4, height=2, payload=payload)[:72], 1)
    assert (reply.width, reply.height, reply.stride, reply.sequence, length) == (4, 2, 16, 1, 32)


@pytest.mark.parametrize(
    "raw, message",
    [
        (b"NOPE" + header(1, payload=bytes(32))[4:72], "NOPE"),
        (header(1, payload=bytes(32))[:71], "72"),
        (header(2, payload=bytes(32))[:72], "kind"),
        (header(1, state=7, payload=bytes(32))[:72], "state"),
        (header(1, fmt=999, payload=bytes(32))[:72], "format"),
        (header(1, stride=8, payload=bytes(16))[:72], "stride"),
        (header(1, width=0, payload=b"")[:72], "no pixels"),
        (header(1, x=float("nan"), payload=bytes(32))[:72], "finite"),
    ],
)
def test_a_malformed_frame_header_is_rejected(raw, message):
    with pytest.raises(wl("capture").RecordError, match=message):
        parse(raw, 1)


def test_a_wrong_protocol_version_is_rejected():
    raw = bytearray(header(1, payload=bytes(32))[:72])
    raw[4] = 2
    with pytest.raises(wl("capture").RecordError, match="protocol"):
        parse(bytes(raw), 1)


def test_a_cursor_record_with_pixels_is_rejected():
    with pytest.raises(wl("capture").RecordError, match="no pixels"):
        parse(header(2, payload=bytes(8))[:72], 2)


def test_stride_padding_is_removed_and_bgrx_stays_in_order():
    capture = wl("capture")
    rows = bytes(range(24)) + bytes(range(24, 48))
    reply, _ = parse(header(1, width=4, height=2, stride=24, payload=rows)[:72], 1)
    pixels = capture.frame_pixels(capture.replace(reply, payload=rows))
    assert pixels.shape == (2, 4, 3)
    assert pixels.dtype == np.uint8
    assert pixels[0, 0].tolist() == [0, 1, 2]
    assert pixels[1, 3].tolist() == [24 + 12, 24 + 13, 24 + 14]


def test_rgba_is_reordered_to_blue_green_red():
    capture = wl("capture")
    payload = bytes([10, 20, 30, 255] * 8)
    reply, _ = parse(header(1, fmt=11, width=4, height=2, payload=payload)[:72], 1)
    pixels = capture.frame_pixels(capture.replace(reply, payload=payload))
    assert pixels[0, 0].tolist() == [30, 20, 10]


def test_a_cursor_maps_from_stream_pixels_to_logical_coordinates_at_fractional_scale():
    capture = wl("capture")
    reply, _ = parse(header(2, width=1920, height=1200, x=960.0, y=600.0, state=1)[:72], 2)
    observation = capture.observe(reply, DISPLAY, 5.0)
    assert (observation.x, observation.y, observation.at) == (640.0, 400.0, 5.0)


def test_a_cursor_on_a_display_with_an_offset_origin_maps_into_global_coordinates():
    capture = wl("capture")
    reply, _ = parse(header(2, width=1920, height=1080, x=1920.0, y=0.0, state=1)[:72], 2)
    observation = capture.observe(reply, Rect(1536, 100, 1536, 864), 1.0)
    assert (observation.x, observation.y) == (1536 + 1536.0, 100.0)


def test_an_unknown_cursor_has_no_position():
    capture = wl("capture")
    reply, _ = parse(header(2, state=0)[:72], 2)
    observation = capture.observe(reply, DISPLAY, 1.0)
    assert (observation.state, observation.x, observation.y) == (0, None, None)


def test_a_cursor_on_the_display_with_no_stream_size_is_malformed():
    capture = wl("capture")
    reply, _ = parse(header(2, width=0, height=0, state=1)[:72], 2)
    with pytest.raises(capture.RecordError):
        capture.observe(reply, DISPLAY, 1.0)


@pytest.fixture
def child():
    capture = wl("capture")
    made = []

    def make(*mode):
        fd = os.open(os.devnull, os.O_RDONLY)
        process = capture.CaptureChild(child_command(mode), fd, 7)
        process.start()
        made.append((process, fd))
        return process

    yield make
    for process, fd in made:
        process.stop()
        os.close(fd)


def test_the_child_answers_frame_and_cursor_requests(child):
    capture = wl("capture")
    process = child("ok")
    frame = process.request(capture.KIND_FRAME, 5.0)
    assert (frame.width, frame.height, len(frame.payload)) == (4, 2, 32)
    cursor = process.request(capture.KIND_CURSOR, 5.0)
    assert (cursor.cursor_x, cursor.cursor_y, cursor.payload) == (1.0, 1.0, b"")


def test_a_child_that_exits_fails_the_request_with_its_error_text(child):
    capture = wl("capture")
    process = child("die_on_request")
    with pytest.raises(capture.CaptureFailed, match="the stream ended"):
        process.request(capture.KIND_CURSOR, 5.0)
    with pytest.raises(capture.CaptureFailed, match="the stream ended"):
        process.request(capture.KIND_CURSOR, 5.0)


def test_a_silent_child_misses_the_reply_deadline_and_is_killed(child):
    capture = wl("capture")
    process = child("silent")
    with pytest.raises(capture.CaptureFailed, match="no reply in time"):
        process.request(capture.KIND_FRAME, 0.2)
    assert process.process.poll() is not None


def test_garbage_from_the_child_is_a_record_error(child):
    capture = wl("capture")
    process = child("garbage")
    with pytest.raises(capture.RecordError):
        process.request(capture.KIND_CURSOR, 5.0)


def test_a_missing_executable_is_named():
    capture = wl("capture")
    process = capture.CaptureChild(["/nonexistent/dexter-wayland-capture"], 0, 1)
    with pytest.raises(capture.CaptureFailed, match="dexter-wayland-capture"):
        process.start()


def test_stopping_the_child_ends_the_process(child):
    process = child("ok")
    process.stop()
    assert process.process.poll() == 0


def make_link(mode="ok"):
    bus = FakeBus(streams=[(7, {"position": (0, 0), "size": (1280, 800)})])
    portal = wl("portal").open_portal(bus, MemoryStore())
    return wl("link").Link(portal, bus, MemoryStore(), child_command((mode,))), bus


def test_the_frame_source_returns_a_jpeg_of_a_logical_rectangle():
    link, _ = make_link()
    try:
        source = wl("capture").WaylandFrameSource(link)
        source.start(DISPLAY)
        assert source.newest(Rect(0, 0, 640, 400))[:2] == b"\xff\xd8"
        source.check()
    finally:
        link.close()


def test_the_frame_source_refuses_another_display():
    link, _ = make_link()
    try:
        source = wl("capture").WaylandFrameSource(link)
        with pytest.raises(ValueError, match="shared display"):
            source.start(Rect(0, 0, 100, 100))
    finally:
        link.close()


def test_the_frame_source_reports_a_dead_child_through_check():
    link, _ = make_link("die_on_request")
    try:
        source = wl("capture").WaylandFrameSource(link)
        with pytest.raises(wl("capture").CaptureFailed):
            source.start(DISPLAY)
        with pytest.raises(RuntimeError, match="capture stopped"):
            source.check()
    finally:
        link.close()


def test_closing_the_link_closes_the_portal_session_and_the_bus():
    link, bus = make_link()
    link.frame(5.0)
    child = link.child
    link.close()
    link.close()
    assert bus.names().count("Close") == 1
    assert bus.bus_closed
    assert child.process.poll() == 0
