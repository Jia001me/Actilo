from unittest.mock import MagicMock
import pytest
from actilo.desktop.views import Size
from actilo.tree.budget import TreeElementBudget
from actilo.tree.service import Tree, _is_comtypes_variant_ord_typeerror
from actilo.tree.views import BoundingBox, SemanticNode
from actilo.uia import Rect


@pytest.fixture
def tree_instance():
    mock_desktop = MagicMock()
    mock_desktop.get_screen_size.return_value = Size(width=1920, height=1080)
    mock_desktop.get_screen_box.return_value = make_box(0, 0, 1920, 1080)
    return Tree(mock_desktop)


def make_box(left: int, top: int, right: int, bottom: int):
    return BoundingBox(
        left=left,
        top=top,
        right=right,
        bottom=bottom,
        width=right - left,
        height=bottom - top,
    )


@pytest.mark.parametrize("flag", [True, None])
def test_sensitive_or_unknown_field_omits_value_and_words(tree_instance, flag):
    from actilo.uia import EditControl

    node = MagicMock(spec=EditControl)
    node.CachedHelpText = ""
    node.CachedIsPassword = flag
    tree_instance.include_words = True
    metadata, words = tree_instance._read_interactive_metadata(node, False, "", False)
    assert "value" not in metadata and words == []
    node.GetCachedPropertyValue.assert_not_called()
    node.GetAllWordBoundingBoxes.assert_not_called()
    assert tree_instance.partial_metadata_nodes == (flag is None)


def test_one_missing_range_field_keeps_other_values_and_counts_one_element(tree_instance):
    from actilo.uia import PropertyId, SliderControl

    def read(prop):
        if prop == PropertyId.RangeValueValueProperty:
            raise OSError("provider unavailable")
        return 0.0 if prop == PropertyId.RangeValueMinimumProperty else 100.0

    node = MagicMock(spec=SliderControl)
    node.CachedHelpText = ""
    node.GetCachedPropertyValue.side_effect = read
    metadata, _ = tree_instance._read_interactive_metadata(node, True, "", False)
    assert metadata == {"has_focused": True, "min": 0, "max": 100}
    assert tree_instance.metadata_misses == tree_instance.partial_metadata_nodes == 1
    node.GetCachedPropertyValue.side_effect = TypeError("application bug")
    with pytest.raises(TypeError, match="application bug"):
        tree_instance._read_interactive_metadata(node, False, "", False)


class TestAppNameCorrection:
    def test_progman(self, tree_instance):
        assert tree_instance.app_name_correction("Progman") == "Desktop"

    def test_shell_traywnd(self, tree_instance):
        assert tree_instance.app_name_correction("Shell_TrayWnd") == "Taskbar"

    def test_shell_secondary_traywnd(self, tree_instance):
        assert tree_instance.app_name_correction("Shell_SecondaryTrayWnd") == "Taskbar"

    def test_popup_window_site_bridge(self, tree_instance):
        assert (
            tree_instance.app_name_correction("Microsoft.UI.Content.PopupWindowSiteBridge")
            == "Context Menu"
        )

    def test_passthrough(self, tree_instance):
        assert tree_instance.app_name_correction("Notepad") == "Notepad"
        assert tree_instance.app_name_correction("Calculator") == "Calculator"


class TestIouBoundingBox:
    def test_full_overlap(self, tree_instance):
        window = Rect(0, 0, 500, 500)
        element = Rect(100, 100, 200, 200)
        result = tree_instance.iou_bounding_box(window, element)
        assert result.left == 100
        assert result.top == 100
        assert result.right == 200
        assert result.bottom == 200
        assert result.width == 100
        assert result.height == 100

    def test_partial_overlap(self, tree_instance):
        window = Rect(0, 0, 150, 150)
        element = Rect(100, 100, 200, 200)
        result = tree_instance.iou_bounding_box(window, element)
        assert result.left == 100
        assert result.top == 100
        assert result.right == 150
        assert result.bottom == 150
        assert result.width == 50
        assert result.height == 50

    def test_no_overlap(self, tree_instance):
        window = Rect(0, 0, 50, 50)
        element = Rect(100, 100, 200, 200)
        result = tree_instance.iou_bounding_box(window, element)
        assert result.width == 0
        assert result.height == 0

    def test_screen_clamping(self, tree_instance):
        # Element extends beyond screen (1920x1080)
        window = Rect(0, 0, 2000, 2000)
        element = Rect(1900, 1060, 2000, 1200)
        result = tree_instance.iou_bounding_box(window, element)
        assert result.left == 1900
        assert result.top == 1060
        assert result.right == 1920
        assert result.bottom == 1080
        assert result.width == 20
        assert result.height == 20

    def test_screen_box_keeps_virtual_screen_origin(self):
        mock_desktop = MagicMock()
        mock_desktop.get_screen_size.return_value = Size(width=3840, height=1080)
        mock_desktop.get_screen_box.return_value = make_box(-1920, 0, 1920, 1080)

        tree = Tree(mock_desktop)
        result = tree.iou_bounding_box(
            Rect(-1920, 0, 0, 1080),
            Rect(-100, 100, 100, 200),
        )

        assert result.left == -100
        assert result.top == 100
        assert result.right == 0
        assert result.bottom == 200


def _type_error_from(filename: str) -> TypeError:
    namespace = {}
    code = compile("def trigger():\n    ord('hello')\n", filename, "exec")
    exec(code, namespace)

    with pytest.raises(TypeError) as exc_info:
        namespace["trigger"]()

    return exc_info.value


class TestComtypesVariantOrdTypeError:
    def test_matches_comtypes_automation_traceback(self):
        error = _type_error_from(
            "C:/Python313/Lib/site-packages/comtypes/automation.py",
        )

        assert _is_comtypes_variant_ord_typeerror(error) is True

    def test_rejects_same_message_from_non_comtypes_traceback(self):
        error = _type_error_from(
            "C:/QA_Automation/Windows-MCP-PR/tests/helpers/fake_source.py",
        )

        assert _is_comtypes_variant_ord_typeerror(error) is False


class TestTreeTraversal:
    def test_unnamed_interactive_control_does_not_add_semantic_child(
        self, tree_instance, monkeypatch
    ):
        child = MagicMock()
        child.CachedIsOffscreen = False
        child.CachedControlTypeName = "ButtonControl"
        child.CachedIsControlElement = True
        child.CachedBoundingRectangle = Rect(10, 10, 110, 60)
        child.CachedIsEnabled = True
        child.CachedHasKeyboardFocus = False
        child.CachedName = "   "
        child.CachedLocalizedControlType = "button"
        child.CachedAcceleratorKey = ""
        child.GetCachedPropertyValue.return_value = 43

        semantic_root = SemanticNode(
            control_type="Window",
            element_type="window",
            name="Window",
            window_name="Window",
        )

        monkeypatch.setattr(
            "actilo.tree.service.CachedControlHelper.get_cached_children",
            lambda node, cache_request: [],
        )
        monkeypatch.setattr("actilo.tree.service.AccessibleRoleNames", {43: "PushButton"})

        interactive_nodes = []
        tree_instance.tree_traversal(
            child,
            Rect(0, 0, 200, 200),
            "Window",
            False,
            interactive_nodes,
            [],
            [],
            [],
            current_semantic_node=semantic_root,
        )

        assert interactive_nodes == []
        assert semantic_root.children == []


def _make_button_child(name: str, left: int) -> MagicMock:
    child = MagicMock()
    child.CachedIsOffscreen = False
    child.CachedControlTypeName = "ButtonControl"
    child.CachedIsControlElement = True
    child.CachedBoundingRectangle = Rect(left, 10, left + 40, 60)
    child.CachedIsEnabled = True
    child.CachedHasKeyboardFocus = False
    child.CachedName = name
    child.CachedLocalizedControlType = "button"
    child.CachedAcceleratorKey = ""
    child.CachedHelpText = ""
    child.GetCachedPropertyValue.return_value = 43
    return child


def _make_text_child(text: str, left: int) -> MagicMock:
    child = MagicMock()
    child.CachedIsOffscreen = False
    child.CachedControlTypeName = "TextControl"
    child.CachedIsControlElement = True
    child.CachedBoundingRectangle = Rect(left, 10, left + 40, 60)
    child.CachedIsEnabled = True
    child.CachedIsKeyboardFocusable = False
    child.CachedName = text
    return child


def _make_pane_parent() -> MagicMock:
    parent = MagicMock()
    parent.CachedIsOffscreen = False
    parent.CachedControlTypeName = "PaneControl"
    parent.CachedIsControlElement = True
    parent.CachedBoundingRectangle = Rect(0, 0, 500, 500)
    parent.CachedIsEnabled = True
    parent.CachedIsKeyboardFocusable = False
    parent.CachedName = ""
    # This parent has no scroll provider.
    parent.GetCachedPattern.return_value = None
    return parent


class TestElementBudgetStopsTraversal:
    """A huge flat list/grid (e.g. thousands of UIA rows) must not be walked in full —
    see budget.py. These tests exercise the wiring in tree_traversal / get_window_wise_nodes.
    """

    def test_stops_appending_and_recursing_once_budget_exhausted(
        self, tree_instance, monkeypatch
    ):
        parent = _make_pane_parent()
        children = [_make_button_child(f"btn{i}", 10 * i) for i in range(5)]

        def fake_get_children(node, cache_request):
            return children if node is parent else []

        monkeypatch.setattr(
            "actilo.tree.service.CachedControlHelper.get_cached_children",
            fake_get_children,
        )
        monkeypatch.setattr("actilo.tree.service.AccessibleRoleNames", {43: "PushButton"})

        tree_instance.element_budget = TreeElementBudget(limit=3)

        interactive_nodes = []
        tree_instance.tree_traversal(
            parent,
            Rect(0, 0, 500, 500),
            "Window",
            False,
            interactive_nodes,
            [],
            [],
            [],
        )

        assert len(interactive_nodes) == 3
        assert tree_instance.element_budget.truncated is True
        assert tree_instance.element_budget.count == 3

    def test_scrollable_interactive_document_has_one_deterministic_entry_at_limit_one(self, tree_instance, monkeypatch):
        doc = _make_button_child("Document", 20)
        doc.CachedControlTypeName, doc.CachedLocalizedControlType = "DocumentControl", "document"
        doc.GetCachedPattern.return_value.VerticallyScrollable = True
        doc.GetCachedPattern.return_value.VerticalScrollPercent = 0.0
        doc.GetCachedPattern.return_value.HorizontallyScrollable = False
        monkeypatch.setattr(tree_instance, "_is_interactive_control", lambda *a: True)
        monkeypatch.setattr(tree_instance, "_read_interactive_metadata", lambda *a: ({}, []))
        monkeypatch.setattr("actilo.tree.service.CachedControlHelper.get_cached_children", lambda *a: [])
        tree_instance.element_budget = TreeElementBudget(limit=1)
        interactive, scrollable = [], []
        tree_instance.tree_traversal(doc, Rect(0, 0, 100, 100), "Fixture", False, interactive, scrollable)
        assert not interactive and len(scrollable) == 1
        assert (scrollable[0].center.x, scrollable[0].center.y) == (40, 35)

    def test_all_elements_captured_when_under_budget(self, tree_instance, monkeypatch):
        parent = _make_pane_parent()
        children = [_make_button_child(f"btn{i}", 10 * i) for i in range(5)]

        def fake_get_children(node, cache_request):
            return children if node is parent else []

        monkeypatch.setattr(
            "actilo.tree.service.CachedControlHelper.get_cached_children",
            fake_get_children,
        )
        monkeypatch.setattr("actilo.tree.service.AccessibleRoleNames", {43: "PushButton"})

        tree_instance.element_budget = TreeElementBudget(limit=10)

        interactive_nodes = []
        tree_instance.tree_traversal(
            parent,
            Rect(0, 0, 500, 500),
            "Window",
            False,
            interactive_nodes,
            [],
            [],
            [],
        )

        assert len(interactive_nodes) == 5
        assert tree_instance.element_budget.truncated is False

    def test_dom_informative_text_nodes_consume_budget(self, tree_instance, monkeypatch):
        # Text-heavy DOM pages must not bypass the budget just because the nodes
        # are informative rather than interactive — see PR review finding on
        # unbudgeted `dom_informative_nodes.append(TextElementNode(...))`.
        parent = _make_pane_parent()
        children = [_make_text_child(f"paragraph {i}", 10 * i) for i in range(5)]

        def fake_get_children(node, cache_request):
            return children if node is parent else []

        monkeypatch.setattr(
            "actilo.tree.service.CachedControlHelper.get_cached_children",
            fake_get_children,
        )

        tree_instance.element_budget = TreeElementBudget(limit=3)

        dom_informative_nodes = []
        tree_instance.tree_traversal(
            parent,
            Rect(0, 0, 500, 500),
            "Window",
            True,
            [],
            [],
            [],
            dom_informative_nodes,
            is_dom=True,
        )

        assert len(dom_informative_nodes) == 3
        assert tree_instance.element_budget.truncated is True
        assert tree_instance.element_budget.count == 3

    def test_get_window_wise_nodes_skips_remaining_windows_once_exhausted(
        self, tree_instance, monkeypatch
    ):
        tree_instance.element_budget = TreeElementBudget(limit=1)
        tree_instance.element_budget.try_consume(1)
        assert tree_instance.element_budget.exhausted is True

        # `tree_instance.desktop` is a weakref.proxy to a mock that only lives for the
        # duration of the fixture — swap in a plain, still-alive mock before touching it.
        live_desktop = MagicMock()
        live_desktop.is_window_browser.return_value = False
        tree_instance.desktop = live_desktop

        calls = []
        monkeypatch.setattr(
            "actilo.tree.service.ControlFromHandle",
            lambda handle: MagicMock(ClassName="SomeWindow", Name="Some Window"),
        )

        def fake_get_nodes(self, handle, is_browser=False, wait_time=0, use_dom=False):
            calls.append(handle)
            return ([], [], [], None)

        monkeypatch.setattr(Tree, "get_nodes", fake_get_nodes)

        tree_instance.get_window_wise_nodes(
            windows_handles=[111, 222, 333], active_window_flag=False
        )

        assert calls == []
