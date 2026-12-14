from vla_client.screen import ButtonName, ScreenPoint

DRAG_STEPS = 20

__all__ = ["DRAG_STEPS", "ButtonName", "drag_path"]


def drag_path(start: ScreenPoint, end: ScreenPoint) -> list[ScreenPoint]:
    return [
        ScreenPoint(
            round(start.x + (end.x - start.x) * step / DRAG_STEPS),
            round(start.y + (end.y - start.y) * step / DRAG_STEPS),
        )
        for step in range(1, DRAG_STEPS + 1)
    ]
