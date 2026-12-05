import pytest
from PIL import Image
from actilo.vision.native_worker import _render_frame


def test_printwindow_prefers_drawn_client_and_falls_back_for_composited_content():
    client = (0, 2, 5, 5)
    standard = Image.new("RGB", (5, 5), "white")
    standard.putpixel((1, 1), (3, 2, 1))  # Only the title bar was drawn.
    composed = Image.new("RGB", standard.size, "green")
    calls = []

    def render(flag):
        calls.append(flag)
        return {0: standard, 2: composed}[flag]

    assert _render_frame(render, client) is composed and calls == [0, 2]
    calls.clear()
    standard.putpixel((2, 2), (3, 2, 1))
    assert _render_frame(render, client) is standard and calls == [0]


def test_printwindow_preserves_a_uniform_window_and_reports_native_failure():
    uniform = Image.new("RGB", (5, 5), "black")
    assert _render_frame({0: uniform, 2: None}.get, (0, 0, 5, 5)) is uniform
    with pytest.raises(RuntimeError, match="did not render"):
        _render_frame(lambda flag: None, (0, 0, 5, 5))
