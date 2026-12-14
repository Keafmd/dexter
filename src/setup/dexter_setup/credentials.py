import keyring
from keyring.errors import PasswordDeleteError

KEYCHAIN_SERVICE = "Dexter"


class Credential:
    def __init__(self, account: str) -> None:
        self.account = account

    def get(self) -> str | None:
        return keyring.get_password(KEYCHAIN_SERVICE, self.account)

    def set(self, value: str) -> None:
        keyring.set_password(KEYCHAIN_SERVICE, self.account, value)

    def delete(self) -> None:
        if self.get() is None:
            return
        try:
            keyring.delete_password(KEYCHAIN_SERVICE, self.account)
        except PasswordDeleteError:
            if self.get() is not None:
                raise
