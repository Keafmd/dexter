from dexter_client.mouse import DRAG_STEPS, drag_path
from vla_client.screen import ScreenPoint


def test_drag_path_ends_at_the_target_in_equal_steps():
    path = drag_path(ScreenPoint(0, 0), ScreenPoint(200, 100))
    assert len(path) == DRAG_STEPS
    assert path[0] == ScreenPoint(10, 5)
    assert path[-1] == ScreenPoint(200, 100)


def test_drag_path_to_the_same_point_stays_there():
    assert set(drag_path(ScreenPoint(5, 5), ScreenPoint(5, 5))) == {ScreenPoint(5, 5)}
