import sys
import threading

import pytest

from tests.adapters.linux.wayland_fakes import FakeBus, MemoryStore, child_command, header, wl
from vla_client.screen import ScreenPoint
from vla_protocol import Rect

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the Wayland backend needs a POSIX system")

DISPLAY = Rect(0, 0, 1280, 800)


def seen(x, y, at, state=1):
    return wl("capture").Observation(state, x, y, at)


@pytest.fixture
def judged():
    watch = wl("watch")
    sent = watch.SentLog()
    return sent, watch.CursorJudge(sent), watch.Verdict


def test_the_first_record_sets_the_baseline(judged):
    _, judge, verdict = judged
    assert judge.judge(seen(100, 100, 0.0)) is verdict.STILL


def test_a_cursor_that_does_not_move_is_still(judged):
    _, judge, verdict = judged
    judge.judge(seen(100, 100, 0.0))
    assert judge.judge(seen(100.5, 100.5, 0.02)) is verdict.STILL


def test_movement_that_matches_a_sent_position_is_dexter(judged):
    sent, judge, verdict = judged
    judge.judge(seen(100, 100, 0.0))
    sent.record(ScreenPoint(300, 200), 0.1)
    assert judge.judge(seen(300, 200, 0.12)) is verdict.DEXTER


def test_a_lagged_record_that_shows_an_older_sent_position_is_dexter(judged):
    sent, judge, verdict = judged
    judge.judge(seen(100, 100, 0.0))
    sent.record(ScreenPoint(300, 200), 0.10)
    sent.record(ScreenPoint(400, 250), 0.15)
    sent.record(ScreenPoint(500, 300), 0.20)
    assert judge.judge(seen(300, 200, 0.22)) is verdict.DEXTER
    assert judge.judge(seen(400, 250, 0.26)) is verdict.DEXTER


def test_movement_that_no_sent_position_explains_is_the_user(judged):
    sent, judge, verdict = judged
    judge.judge(seen(100, 100, 0.0))
    sent.record(ScreenPoint(300, 200), 0.1)
    assert judge.judge(seen(310, 200, 0.12)) is verdict.USER


def test_a_position_that_was_sent_long_ago_does_not_explain_movement(judged):
    sent, judge, verdict = judged
    judge.judge(seen(100, 100, 0.0))
    sent.record(ScreenPoint(300, 200), 0.1)
    sent.record(ScreenPoint(600, 400), 0.2)
    judge.judge(seen(600, 400, 0.25))
    sent.record(ScreenPoint(700, 400), 5.0)
    assert judge.judge(seen(300, 200, 6.0)) is verdict.USER


def test_between_steps_any_movement_from_the_last_sent_position_is_the_user(judged):
    sent, judge, verdict = judged
    judge.judge(seen(100, 100, 0.0))
    sent.record(ScreenPoint(300, 200), 0.1)
    judge.judge(seen(300, 200, 0.12))
    assert judge.judge(seen(330, 200, 3.0)) is verdict.USER


def test_a_slow_drift_adds_up_to_user_movement(judged):
    _, judge, verdict = judged
    judge.judge(seen(100, 100, 0.0))
    results = [judge.judge(seen(100 + step * 1.0, 100, step * 0.02)) for step in range(1, 6)]
    assert verdict.USER in results


def test_a_cursor_that_leaves_the_display_with_no_dexter_move_is_one_user_report(judged):
    _, judge, verdict = judged
    judge.judge(seen(100, 100, 0.0))
    results = [judge.judge(seen(None, None, 0.1 + step * 0.02, state=2)) for step in range(200)]
    assert results[0] is verdict.LEFT_DISPLAY
    assert set(results[1:]) == {verdict.STILL}


def test_a_cursor_that_leaves_long_after_a_dexter_move_is_one_user_report(judged):
    sent, judge, verdict = judged
    judge.judge(seen(100, 100, 0.0))
    sent.record(ScreenPoint(100, 100), 0.05)
    assert judge.judge(seen(None, None, 5.0, state=2)) is verdict.LEFT_DISPLAY
    assert judge.judge(seen(None, None, 5.02, state=2)) is verdict.STILL


def test_a_cursor_that_is_off_the_display_from_the_start_is_never_reported(judged):
    _, judge, verdict = judged
    results = [judge.judge(seen(None, None, step * 0.02, state=2)) for step in range(200)]
    assert set(results) == {verdict.STILL}


def test_a_dexter_move_that_an_off_cursor_does_not_follow_is_reported_once_after_the_lag_window(judged):
    sent, judge, verdict = judged
    judge.judge(seen(None, None, 0.0, state=2))
    sent.record(ScreenPoint(300, 200), 1.0)
    results = [judge.judge(seen(None, None, 1.0 + step * 0.02, state=2)) for step in range(1, 100)]
    assert results.count(verdict.LEFT_DISPLAY) == 1
    assert results.index(verdict.LEFT_DISPLAY) * 0.02 > 0.5 - 0.02


def test_a_dexter_move_in_the_lag_window_defers_the_report_of_a_departure(judged):
    sent, judge, verdict = judged
    judge.judge(seen(100, 100, 0.0))
    sent.record(ScreenPoint(300, 200), 1.0)
    assert judge.judge(seen(None, None, 1.05, state=2)) is verdict.STILL
    assert judge.judge(seen(None, None, 1.0 + 0.5 + 0.1, state=2)) is verdict.LEFT_DISPLAY
    assert judge.judge(seen(None, None, 3.0, state=2)) is verdict.STILL


def test_each_dexter_move_that_the_cursor_does_not_follow_is_new_evidence(judged):
    sent, judge, verdict = judged
    judge.judge(seen(None, None, 0.0, state=2))
    sent.record(ScreenPoint(300, 200), 1.0)
    assert judge.judge(seen(None, None, 2.0, state=2)) is verdict.LEFT_DISPLAY
    sent.record(ScreenPoint(310, 200), 3.0)
    assert judge.judge(seen(None, None, 4.0, state=2)) is verdict.LEFT_DISPLAY
    assert judge.judge(seen(None, None, 4.02, state=2)) is verdict.STILL


def test_a_cursor_that_comes_back_after_a_dexter_move_within_the_lag_window_is_quiet(judged):
    sent, judge, verdict = judged
    judge.judge(seen(None, None, 0.0, state=2))
    sent.record(ScreenPoint(300, 200), 1.0)
    assert judge.judge(seen(None, None, 1.1, state=2)) is verdict.STILL
    assert judge.judge(seen(300, 200, 1.25)) is verdict.DEXTER
    assert judge.judge(seen(300, 200, 3.0)) is verdict.STILL


def test_a_hidden_cursor_that_reappears_where_it_was_is_still(judged):
    _, judge, verdict = judged
    judge.judge(seen(100, 100, 0.0))
    judge.judge(seen(None, None, 0.1, state=2))
    assert judge.judge(seen(100, 100, 3.0)) is verdict.STILL


def test_a_cursor_coming_back_from_off_the_display_is_the_user(judged):
    _, judge, verdict = judged
    judge.judge(seen(100, 100, 0.0))
    judge.judge(seen(None, None, 0.1, state=2))
    assert judge.judge(seen(400, 300, 0.2)) is verdict.USER


def test_a_cursor_that_comes_back_to_a_sent_position_is_dexter(judged):
    sent, judge, verdict = judged
    judge.judge(seen(100, 100, 0.0))
    judge.judge(seen(None, None, 0.1, state=2))
    sent.record(ScreenPoint(400, 300), 0.15)
    assert judge.judge(seen(400, 300, 0.2)) is verdict.DEXTER


def test_an_unknown_cursor_is_unknown(judged):
    _, judge, verdict = judged
    assert judge.judge(seen(None, None, 0.0, state=0)) is verdict.UNKNOWN


def test_fractional_scale_gives_no_false_takeover_when_dexter_moves_the_cursor():
    capture, watch = wl("capture"), wl("watch")
    sent = watch.SentLog()
    judge = watch.CursorJudge(sent)

    def record(x_px, y_px, at):
        reply, _ = capture.parse_header(header(2, width=1920, height=1200, x=x_px, y=y_px, state=1)[:72], 2)
        return capture.observe(reply, DISPLAY, at)

    judge.judge(record(10.0, 10.0, 0.0))
    for index, (x, y) in enumerate([(333, 217), (641, 399), (1001, 777)], start=1):
        sent.record(ScreenPoint(x, y), index * 0.1)
        verdict = judge.judge(record(round(x * 1.5), round(y * 1.5), index * 0.1 + 0.03))
        assert verdict is watch.Verdict.DEXTER


def test_the_sent_log_forgets_history_beyond_its_limit():
    watch = wl("watch")
    sent = watch.SentLog()
    for index in range(100):
        sent.record(ScreenPoint(index, 0), float(index))
    assert len(sent.entries) < 20


def collect(mode, reports, failures=None):
    failures = [] if failures is None else failures
    bus = FakeBus()
    portal = wl("portal").open_portal(bus, MemoryStore())
    link = wl("link").Link(portal, bus, MemoryStore(), child_command((mode,)))
    return link, wl("watch").WaylandWatch(link, reports.append, failures.append)


def test_the_watch_refuses_to_start_when_the_cursor_stays_unknown(monkeypatch):
    monkeypatch.setattr(wl("config"), "CURSOR_START_WAIT_S", 0.2)
    link, watch = collect("unknown", [])
    try:
        with pytest.raises(wl("watch").WatchUnavailable, match="cursor"):
            watch.start()
    finally:
        link.close()


def test_a_cursor_that_stays_off_the_display_never_reaches_the_callback(monkeypatch):
    monkeypatch.setattr(wl("config"), "CURSOR_POLL_S", 0.01)
    reports: list[float] = []
    link, watch = collect("off", reports)
    try:
        watch.start()
        threading.Event().wait(0.3)
        watch.stop()
    finally:
        link.close()
    assert reports == []


def test_a_still_cursor_never_reaches_the_callback(monkeypatch):
    monkeypatch.setattr(wl("config"), "CURSOR_POLL_S", 0.01)
    reports: list[float] = []
    link, watch = collect("ok", reports)
    try:
        watch.start()
        threading.Event().wait(0.2)
        watch.stop()
    finally:
        link.close()
    assert reports == []


def test_a_cursor_unknown_for_too_long_stops_the_session(monkeypatch):
    monkeypatch.setattr(wl("config"), "CURSOR_UNKNOWN_LIMIT_S", 0.0)
    link, watch = collect("ok", [])
    try:
        watch.step(seen(None, None, 1.0, state=0))
        with pytest.raises(wl("watch").TrackingLost):
            watch.step(seen(None, None, 2.0, state=0))
    finally:
        link.close()


def test_a_child_that_dies_stops_input_and_capture_and_reports_one_failure():
    failures = []
    link, watch = collect("ok", [], failures)
    try:
        watch.start()
        link.child.kill()
        watch.thread.join(5.0)
        with pytest.raises(RuntimeError, match="capture stopped"):
            link.require_alive()
        watch.stop()
    finally:
        link.close()
    assert len(failures) == 1
    assert isinstance(failures[0], wl("watch").TrackingLost)


def test_a_normal_stop_reports_no_failure(monkeypatch):
    monkeypatch.setattr(wl("config"), "CURSOR_POLL_S", 0.01)
    failures = []
    link, watch = collect("ok", [], failures)
    try:
        watch.start()
        watch.stop()
    finally:
        link.close()
    assert failures == []


def test_a_failure_after_stop_reports_nothing():
    failures = []
    link, watch = collect("ok", [], failures)
    try:
        watch.stop()
        watch.report(RuntimeError("late"))
    finally:
        link.close()
    assert failures == []
