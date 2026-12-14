from dexter_client.permissions import Permission


class FakePermissions:
    def __init__(
        self,
        off: set[Permission] | None = None,
        covers: dict[Permission, set[Permission]] | None = None,
        grants_on_request: bool = False,
        order: list[str] | None = None,
    ) -> None:
        self.off = set() if off is None else set(off)
        self.covers = {} if covers is None else covers
        self.grants_on_request = grants_on_request
        self.order = order
        self.requests: list[Permission] = []
        self.checks = 0

    def missing(self) -> list[Permission]:
        self.checks += 1
        return [permission for permission in Permission if permission in self.off]

    def request(self, permission: Permission) -> None:
        self.requests.append(permission)
        if self.order is not None:
            self.order.append(f"request {permission.name}")
        if self.grants_on_request:
            self.off -= {permission, *self.covers.get(permission, set())}

    def switch_on(self, permission: Permission) -> None:
        self.off.discard(permission)
