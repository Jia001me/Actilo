from actilo.uia.core import _AutomationClient
import comtypes
import logging
import weakref
import win32con
import win32gui
import win32process
import winerror
from actilo.uia.events import EventId
from actilo.uia.enums import UIAError

# Get UIA Interface for COM definitions
uia_client = _AutomationClient.instance()
UIA = uia_client.UIAutomationCore

logger = logging.getLogger(__name__)


def _sender_handle(sender):
    try:
        return int(sender.CachedNativeWindowHandle or 0)
    except (AttributeError, comtypes.COMError):
        return int(sender.CurrentNativeWindowHandle or 0)


def _publish(parent, event: str, sender, property_id: int | None = None) -> None:
    if not parent or not getattr(parent, "subscriptions", None) or not sender:
        return
    # Read primitive identity within the callback's COM apartment; never put sender/newValue in a queue.
    try:
        handle = _sender_handle(sender)
        if not handle:
            current = sender
            for _ in range(20):
                try:
                    current = parent.uia.ControlViewWalker.GetParentElement(current)
                except comtypes.COMError as exc:
                    if exc.hresult != winerror.E_POINTER:
                        raise
                    logger.debug("UIA %s sender has no resolvable parent", event)
                    return
                if not current:
                    break
                handle = int(current.CurrentNativeWindowHandle or 0)
                if handle:
                    break
        window = win32gui.GetAncestor(handle, 2) if handle else None
        try:
            runtime_id = tuple(sender.GetRuntimeId())
        except comtypes.COMError as exc:
            if exc.hresult != UIAError.UIA_E_ELEMENTNOTAVAILABLE:
                raise
            runtime_id = None
        parent.subscriptions.publish(event, window, runtime_id=runtime_id, property_id=property_id)
    except comtypes.COMError as exc:
        if exc.hresult != UIAError.UIA_E_ELEMENTNOTAVAILABLE:
            raise
        logger.debug("UIA %s sender expired before its window could be resolved", event)
    except (AttributeError, OSError, win32gui.error) as exc:
        logger.debug("UIA %s sender identity unavailable: %s", event, type(exc).__name__)


def _record_failure(parent, counter_attr: str) -> None:
    """Bump parent's consecutive-failure counter and request a client rebuild
    once it crosses FAIL_THRESHOLD. Never touches AddXxx/RemoveXxx here -
    mutating UIA subscriptions from inside a COM callback still on the call
    stack risks reentrancy; the owning _run loop does the actual rebuild."""
    from .service import FAIL_THRESHOLD

    count = getattr(parent, counter_attr, 0) + 1
    setattr(parent, counter_attr, count)
    if count >= FAIL_THRESHOLD:
        parent.request_rebuild()


class WindowOpenedEventHandler(comtypes.COMObject):
    _com_interfaces_ = [UIA.IUIAutomationEventHandler]

    def __init__(self, parent):
        self._parent = weakref.ref(parent)
        super().__init__()

    def HandleAutomationEvent(self, sender, eventId):
        parent = self._parent()
        if parent is None or eventId != EventId.UIA_Window_WindowOpenedEventId:
            return 0
        try:
            hwnd = _sender_handle(sender)
            if not hwnd:
                return 0
            root = win32gui.GetAncestor(hwnd, win32con.GA_ROOT)
            owner = win32gui.GetWindow(root, win32con.GW_OWNER)
            if owner and win32process.GetWindowThreadProcessId(owner)[1] == win32process.GetWindowThreadProcessId(root)[1]:
                root = win32gui.GetAncestor(owner, win32con.GA_ROOT)
            if root:
                # A modeless or modal child can change its owner's visible state.
                # A structure hint forces Watch to read that window again.
                parent.subscriptions.publish("structure", root, source="window_opened")
            parent._opened_fail_count = 0
        except comtypes.COMError as exc:
            if exc.hresult != UIAError.UIA_E_ELEMENTNOTAVAILABLE:
                _record_failure(parent, "_opened_fail_count")
            logger.debug("WindowOpened provider unavailable: %s", exc)
        except (OSError, win32gui.error) as exc:
            logger.debug("WindowOpened window unavailable: %s", exc)
        return 0


class FocusChangedEventHandler(comtypes.COMObject):
    _com_interfaces_ = [UIA.IUIAutomationFocusChangedEventHandler]

    def __init__(self, parent):
        self._parent = weakref.ref(parent)
        super(FocusChangedEventHandler, self).__init__()

    def HandleFocusChangedEvent(self, sender):
        parent = self._parent()
        try:
            _publish(parent, "focus", sender)
            if parent and parent._focus_callback:
                parent._focus_callback(sender)
            if parent:
                parent._focus_fail_count = 0
        except comtypes.COMError as e:
            if parent:
                _record_failure(parent, "_focus_fail_count")
            logger.debug("Focus callback COM error: %s", e)
        except Exception as e:
            logger.debug("Focus callback error: %s", e)
        return 0  # S_OK


class StructureChangedEventHandler(comtypes.COMObject):
    _com_interfaces_ = [UIA.IUIAutomationStructureChangedEventHandler]

    def __init__(self, parent):
        self._parent = weakref.ref(parent)
        super(StructureChangedEventHandler, self).__init__()

    def HandleStructureChangedEvent(self, sender, changeType, runtimeId):
        parent = self._parent()
        try:
            _publish(parent, "structure", sender)
            if parent and parent._structure_callback:
                parent._structure_callback(sender, changeType, runtimeId)
            if parent:
                parent._structure_fail_count = 0
        except comtypes.COMError as e:
            if parent:
                _record_failure(parent, "_structure_fail_count")
            logger.debug("Structure callback COM error: %s", e)
        except Exception as e:
            logger.debug("Structure callback error: %s", e)
        return 0  # S_OK


class PropertyChangedEventHandler(comtypes.COMObject):
    _com_interfaces_ = [UIA.IUIAutomationPropertyChangedEventHandler]

    def __init__(self, parent):
        self._parent = weakref.ref(parent)
        super(PropertyChangedEventHandler, self).__init__()

    def HandlePropertyChangedEvent(self, sender, propertyId, newValue):
        parent = self._parent()
        try:
            _publish(parent, "property", sender, int(propertyId))
            if parent and parent._property_callback:
                parent._property_callback(sender, propertyId, newValue)
            if parent:
                parent._property_fail_count = 0
        except comtypes.COMError as e:
            if parent:
                _record_failure(parent, "_property_fail_count")
            logger.debug("Property callback COM error: %s", e)
        except Exception as e:
            logger.debug("Property callback error: %s", e)
        return 0  # S_OK
