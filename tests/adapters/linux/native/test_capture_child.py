import socket
import struct
import subprocess

import pytest

from tests.adapters.linux.native.native_support import requires_pipewire

pytestmark = requires_pipewire

RECORD = struct.Struct("<4sIIQQIIIIddIQ")
TIMEOUT_S = 20


def run(child, *args, pass_fds=(), stdin=subprocess.DEVNULL):
    return subprocess.run(
        [str(child), *args], stdin=stdin, capture_output=True, text=True, timeout=TIMEOUT_S, pass_fds=pass_fds
    )


def test_record_header_is_72_bytes():
    assert RECORD.size == 72


def test_no_arguments_prints_usage_and_exits_2(child):
    result = run(child)
    assert result.returncode == 2
    assert "usage" in result.stderr


def test_one_argument_prints_usage_and_exits_2(child):
    assert run(child, "5").returncode == 2


def test_too_many_arguments_prints_usage_and_exits_2(child):
    assert run(child, "5", "1", "extra").returncode == 2


@pytest.mark.parametrize("descriptor", ["abc", "", "5x", "-1", "0", "1", "2", "99999999999999999999"])
def test_bad_descriptor_text_is_rejected(child, descriptor):
    result = run(child, descriptor, "1")
    assert result.returncode == 1
    assert "descriptor" in result.stderr


@pytest.mark.parametrize("node", ["abc", "", "-3", "4294967295", "1.5"])
def test_bad_node_text_is_rejected(child, node):
    result = run(child, "5", node)
    assert result.returncode == 1
    assert "node id" in result.stderr


def test_closed_descriptor_is_rejected(child):
    result = run(child, "77", "1")
    assert result.returncode == 1
    assert "descriptor 77 is not open" in result.stderr


def test_descriptor_that_is_not_a_pipewire_socket_fails_with_message(child):
    ours, theirs = socket.socketpair()
    theirs.close()
    try:
        result = run(child, str(ours.fileno()), "1", pass_fds=(ours.fileno(),))
    finally:
        ours.close()
    assert result.returncode != 0
    assert result.stderr.strip()


def test_regular_file_descriptor_fails_with_message(child, tmp_path):
    with open(tmp_path / "plain", "wb+") as plain:
        result = run(child, str(plain.fileno()), "1", pass_fds=(plain.fileno(),))
    assert result.returncode != 0
    assert result.stderr.strip()


def test_stdout_stays_empty_when_the_child_fails(child):
    result = run(child, "nope", "1")
    assert result.stdout == ""
