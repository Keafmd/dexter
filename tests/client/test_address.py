import pytest

from dexter_client.address import ServerAddress
from vla_client.session import Address, FixedEndpoint, HostedApi, HostedApiEndpoint


def test_own_server_needs_no_key():
    address = ServerAddress("ws://127.0.0.1:8765/ws", None)
    assert not address.hosted
    endpoint = address.endpoint(None)
    assert isinstance(endpoint, FixedEndpoint)
    assert endpoint.endpoint() == Address("ws://127.0.0.1:8765/ws", None)


def test_hosted_address_uses_the_api_endpoint():
    address = ServerAddress("https://api.example.org", "secret")
    api = HostedApi("https://api.example.org", "secret")
    endpoint = address.endpoint(api)
    assert address.hosted
    assert isinstance(endpoint, HostedApiEndpoint)
    assert endpoint.api is api


def test_hosted_address_without_a_client_is_refused():
    with pytest.raises(ValueError, match="API client"):
        ServerAddress("https://api.example.org", "secret").endpoint(None)


@pytest.mark.parametrize("url", ["http://x.org", "ftp://x.org", "x.org", "ws://"])
def test_bad_url_is_refused(url):
    with pytest.raises(ValueError, match="URL"):
        ServerAddress(url, None)


@pytest.mark.parametrize("key", [None, ""])
def test_hosted_address_needs_a_key(key):
    with pytest.raises(ValueError, match="needs a key"):
        ServerAddress("https://api.example.org", key)
