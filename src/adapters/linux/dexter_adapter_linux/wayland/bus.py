import queue
import threading
import uuid
from collections.abc import Callable

from jeepney import DBusAddress, MatchRule, new_method_call
from jeepney.bus_messages import message_bus
from jeepney.fds import FileDescriptor
from jeepney.io.threading import DBusRouter, open_dbus_connection
from jeepney.wrappers import DBusErrorResponse, Properties, unwrap_msg

from dexter_adapter_linux.wayland import config
from dexter_adapter_linux.wayland.portal import PORTAL_PATH, SESSION_INTERFACE, Leading, Options, PortalDenied

PORTAL_NAME = "org.freedesktop.portal.Desktop"
REQUEST_INTERFACE = "org.freedesktop.portal.Request"
VARIANT_FIELDS = 2
SESSION_GONE = ("org.freedesktop.DBus.Error.UnknownMethod", "org.freedesktop.DBus.Error.UnknownObject")
REQUEST_PREFIX = f"{PORTAL_PATH}/request"


def unwrap(value):
    if isinstance(value, FileDescriptor):
        return value.to_raw_fd()
    if isinstance(value, tuple) and len(value) == VARIANT_FIELDS and isinstance(value[0], str):
        return unwrap(value[1])
    if isinstance(value, dict):
        return {key: unwrap(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return type(value)(unwrap(item) for item in value)
    return value


def address(path: str, interface: str) -> DBusAddress:
    return DBusAddress(path, bus_name=PORTAL_NAME, interface=interface)


class JeepneyBus:
    def __init__(self) -> None:
        self.connection = open_dbus_connection(bus="SESSION", enable_fds=True)
        self.router = DBusRouter(self.connection)
        self.sender = self.connection.unique_name[1:].replace(".", "_")
        self.watchers: list[threading.Thread] = []
        self.subscriptions: list = []
        self.halt = threading.Event()

    def send(self, message, wait_s: float = config.CALL_WAIT_S):
        return unwrap_msg(self.router.send_and_get_reply(message, timeout=wait_s))

    def match(self, rule: MatchRule) -> None:
        self.send(message_bus.AddMatch(rule))

    def unmatch(self, rule: MatchRule) -> None:
        self.send(message_bus.RemoveMatch(rule))

    def property(self, interface: str, name: str) -> object:
        message = Properties(address(PORTAL_PATH, interface)).get(name)
        (variant,) = self.send(message)
        return unwrap(variant)

    def request(self, interface: str, member: str, leading: Leading, options: Options) -> tuple[int, dict]:
        token = f"dexter_{uuid.uuid4().hex}"
        path = f"{REQUEST_PREFIX}/{self.sender}/{token}"
        signature = "".join(sig for sig, _ in leading) + "a{sv}"
        body = (*(value for _, value in leading), {**options, "handle_token": ("s", token)})
        rule = MatchRule(type="signal", interface=REQUEST_INTERFACE, member="Response", path=path)
        self.match(rule)
        try:
            with self.router.filter(rule, bufsize=1) as responses:
                (handle,) = self.send(new_method_call(address(PORTAL_PATH, interface), member, signature, body))
                try:
                    message = responses.get(timeout=config.CONSENT_WAIT_S)
                except queue.Empty:
                    self.send(new_method_call(address(handle, REQUEST_INTERFACE), "Close"))
                    raise PortalDenied(f"no answer to {member} within {config.CONSENT_WAIT_S:g} s") from None
        finally:
            self.unmatch(rule)
        code, results = message.body
        return code, unwrap(results)

    def call(self, path: str, interface: str, member: str, signature: str, body: tuple) -> tuple:
        try:
            reply = self.send(new_method_call(address(path, interface), member, signature, body))
        except DBusErrorResponse as error:
            if interface == SESSION_INTERFACE and member == "Close" and error.name in SESSION_GONE:
                return ()
            raise
        return tuple(unwrap(value) for value in reply)

    def on_session_closed(self, handle: str, callback: Callable[[], None]) -> None:
        rule = MatchRule(type="signal", interface=SESSION_INTERFACE, member="Closed", path=handle)
        self.match(rule)
        signals: queue.Queue = queue.Queue()
        subscription = self.router.filter(rule, queue=signals)

        def wait() -> None:
            while not self.halt.is_set():
                try:
                    signals.get(timeout=config.CURSOR_POLL_S * 5)
                except queue.Empty:
                    continue
                callback()
                return

        thread = threading.Thread(target=wait, name="portal-session-closed", daemon=True)
        thread.start()
        self.watchers.append(thread)
        self.subscriptions.append(subscription)

    def close(self) -> None:
        self.halt.set()
        for thread in self.watchers:
            thread.join(config.CHILD_STOP_WAIT_S)
        for subscription in self.subscriptions:
            subscription.close()
        self.router.close()
        self.connection.close()


def open_session_bus() -> JeepneyBus:
    return JeepneyBus()
