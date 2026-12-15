import logging
from typing import Protocol

import pytest

from dexter_setup.credentials import KEYCHAIN_SERVICE, Credential
from dexter_setup.tokens import TOKEN_ACCOUNT, KeyringTokenStore


class RestoreTokenStore(Protocol):
    def load(self) -> str | None: ...

    def replace(self, token: str) -> None: ...

    def clear(self) -> None: ...


def test_the_store_satisfies_the_restore_token_contract():
    store: RestoreTokenStore = KeyringTokenStore()
    assert store.load() is None


def test_no_token_loads_as_none():
    assert KeyringTokenStore().load() is None


def test_a_token_round_trips_in_the_user_keychain(memory_keyring):
    KeyringTokenStore().replace("tok-1")
    assert KeyringTokenStore().load() == "tok-1"
    assert memory_keyring.items == {(KEYCHAIN_SERVICE, TOKEN_ACCOUNT): "tok-1"}


def test_replace_overwrites_the_old_token():
    store = KeyringTokenStore()
    store.replace("old")
    store.replace("new")
    assert store.load() == "new"


def test_clear_removes_the_token_and_accepts_none():
    store = KeyringTokenStore()
    store.clear()
    store.replace("tok")
    store.clear()
    assert store.load() is None


def test_an_empty_token_is_refused_and_keeps_the_old_one():
    store = KeyringTokenStore()
    store.replace("tok")
    with pytest.raises(ValueError, match="empty"):
        store.replace("")
    assert store.load() == "tok"


def test_the_token_never_touches_the_api_key():
    Credential("api-key").set("key")
    store = KeyringTokenStore()
    store.replace("tok")
    store.clear()
    assert Credential("api-key").get() == "key"


def test_the_token_is_never_logged(caplog):
    caplog.set_level(logging.DEBUG)
    store = KeyringTokenStore()
    store.replace("secret-token")
    store.load()
    store.clear()
    assert "secret-token" not in caplog.text
