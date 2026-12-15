from tests.client.fake_desktop import FakeDesktop
from vla_client.screen import WindowInfo
from vla_protocol import Rect

DISPLAY = Rect(0, 0, 1512, 982)
NOTES = WindowInfo(7, "Notes", "", Rect(10, 20, 600, 400))


class PluginDesktop(FakeDesktop):
    def __init__(self, **kwargs) -> None:
        super().__init__(windows=(NOTES,), **kwargs)
        self.display = DISPLAY

    def display_rects(self) -> tuple[Rect, ...]:
        return (self.display,)


def text_of(blocks) -> str:
    return "\n".join(block.text for block in blocks if block.type == "text")


def images_of(blocks) -> list:
    return [block for block in blocks if block.type == "image"]
