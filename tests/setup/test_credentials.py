from dexter_setup.credentials import KEYCHAIN_SERVICE, Credential


def test_a_missing_credential_reads_as_none():
    assert Credential("api-key").get() is None


def test_a_credential_round_trips_through_the_user_keychain(memory_keyring):
    credential = Credential("api-key")
    credential.set("secret")
    assert credential.get() == "secret"
    assert memory_keyring.items == {(KEYCHAIN_SERVICE, "api-key"): "secret"}


def test_set_replaces_the_old_value():
    credential = Credential("api-key")
    credential.set("old")
    credential.set("new")
    assert credential.get() == "new"


def test_delete_removes_the_value_and_accepts_a_missing_one():
    credential = Credential("api-key")
    credential.delete()
    credential.set("secret")
    credential.delete()
    assert credential.get() is None


def test_accounts_do_not_share_values():
    Credential("api-key").set("one")
    Credential("other").set("two")
    Credential("other").delete()
    assert Credential("api-key").get() == "one"
