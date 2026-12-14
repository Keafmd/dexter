from dexter_client.permissions import Permission


class WindowsPermissions:
    def missing(self) -> list[Permission]:
        return []

    def request(self, permission: Permission) -> None:
        raise RuntimeError(f"Windows has no {permission.value} permission to request")
