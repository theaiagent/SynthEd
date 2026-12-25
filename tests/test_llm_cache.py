"""Tests for LLM cache TTL expiry and LRU eviction."""

from __future__ import annotations

import hashlib
import json
import logging
import time
from unittest.mock import MagicMock, patch

import pytest

from synthed.utils.llm import (
    LLMClient,
    _cache_endpoint_identity,
    _DEFAULT_CACHE_MAX_ENTRIES,
    _DEFAULT_CACHE_TTL_SECONDS,
)


@pytest.fixture
def mock_openai():
    """Mock OpenAI client with a successful response."""
    with patch("openai.OpenAI") as mock_cls:
        mock_client = MagicMock()
        mock_client.base_url = "https://api.openai.com/v1/"
        mock_cls.return_value = mock_client

        mock_choice = MagicMock()
        mock_choice.message.content = '{"result": "test"}'
        mock_usage = MagicMock()
        mock_usage.prompt_tokens = 100
        mock_usage.completion_tokens = 50
        mock_response = MagicMock()
        mock_response.choices = [mock_choice]
        mock_response.usage = mock_usage
        mock_client.chat.completions.create.return_value = mock_response

        yield mock_client


class TestCacheDefaults:
    def test_default_constants(self):
        """Verify default constant values match 7 days and 10000 entries."""
        assert _DEFAULT_CACHE_TTL_SECONDS == 604800  # 7 * 24 * 3600
        assert _DEFAULT_CACHE_MAX_ENTRIES == 10_000


class TestCacheTTL:
    def test_new_entry_has_timestamp(self, mock_openai, tmp_path):
        """Write a cache entry, verify created_at exists and is close to now."""
        cache_dir = tmp_path / "cache"
        client = LLMClient(api_key="test-key", cache_dir=str(cache_dir))
        before = time.time()
        client._set_cached("test_key", "test_content")
        after = time.time()

        cache_file = cache_dir / "test_key.json"
        data = json.loads(cache_file.read_text())
        assert "created_at" in data
        assert isinstance(data["created_at"], float)
        assert before <= data["created_at"] <= after

    def test_old_format_treated_as_stale(self, mock_openai, tmp_path):
        """Old-format entries (no created_at) return None and get deleted."""
        cache_dir = tmp_path / "cache"
        client = LLMClient(api_key="test-key", cache_dir=str(cache_dir))

        cache_file = cache_dir / "old_key.json"
        cache_file.write_text(json.dumps({"content": "old"}))

        result = client._get_cached("old_key")
        assert result is None
        assert not cache_file.exists()

    def test_entry_within_ttl_returned(self, mock_openai, tmp_path):
        """Entry with current timestamp is returned from cache."""
        cache_dir = tmp_path / "cache"
        client = LLMClient(api_key="test-key", cache_dir=str(cache_dir))

        cache_file = cache_dir / "fresh_key.json"
        cache_file.write_text(json.dumps({
            "content": "fresh_content",
            "created_at": time.time(),
        }))

        result = client._get_cached("fresh_key")
        assert result == "fresh_content"

    def test_entry_beyond_ttl_evicted(self, mock_openai, tmp_path):
        """Entry with old timestamp returns None and file is deleted."""
        cache_dir = tmp_path / "cache"
        client = LLMClient(api_key="test-key", cache_dir=str(cache_dir))

        cache_file = cache_dir / "stale_key.json"
        cache_file.write_text(json.dumps({
            "content": "stale_content",
            "created_at": time.time() - 999_999,
        }))

        result = client._get_cached("stale_key")
        assert result is None
        assert not cache_file.exists()

    def test_corrupt_entry_handled(self, mock_openai, tmp_path):
        """Invalid JSON in cache file returns None."""
        cache_dir = tmp_path / "cache"
        client = LLMClient(api_key="test-key", cache_dir=str(cache_dir))

        cache_file = cache_dir / "corrupt_key.json"
        cache_file.write_text("{{not valid json")

        result = client._get_cached("corrupt_key")
        assert result is None


class TestCacheLRUEviction:
    def test_lru_eviction_on_write(self, mock_openai, tmp_path):
        """With max_entries=3, a 4th write evicts the oldest entry."""
        cache_dir = tmp_path / "cache"
        client = LLMClient(
            api_key="test-key",
            cache_dir=str(cache_dir),
            cache_max_entries=3,
        )

        # Write 3 entries with distinct mtimes
        for i in range(3):
            client._set_cached(f"key_{i}", f"content_{i}")
            time.sleep(0.02)

        # Write a 4th — should evict the oldest (key_0)
        client._set_cached("key_3", "content_3")

        remaining = list(cache_dir.glob("*.json"))
        remaining_names = {p.stem for p in remaining}
        assert len(remaining) == 3
        assert "key_0" not in remaining_names
        assert "key_3" in remaining_names

    def test_lru_preserves_recently_accessed(self, mock_openai, tmp_path):
        """Touching the oldest entry protects it from eviction."""
        cache_dir = tmp_path / "cache"
        client = LLMClient(
            api_key="test-key",
            cache_dir=str(cache_dir),
            cache_max_entries=3,
        )

        # Write 3 entries with distinct mtimes
        for i in range(3):
            client._set_cached(f"key_{i}", f"content_{i}")
            time.sleep(0.02)

        # Access key_0 (touch it so it's no longer the oldest by mtime)
        client._get_cached("key_0")
        time.sleep(0.02)

        # Write a 4th — key_1 should be evicted (oldest mtime), not key_0
        client._set_cached("key_3", "content_3")

        remaining = list(cache_dir.glob("*.json"))
        remaining_names = {p.stem for p in remaining}
        assert len(remaining) == 3
        assert "key_1" not in remaining_names
        assert "key_0" in remaining_names
        assert "key_3" in remaining_names

    def test_eviction_count_correct(self, mock_openai, tmp_path):
        """With max_entries=2, after 5 writes exactly 2 files remain."""
        cache_dir = tmp_path / "cache"
        client = LLMClient(
            api_key="test-key",
            cache_dir=str(cache_dir),
            cache_max_entries=2,
        )

        for i in range(5):
            client._set_cached(f"key_{i}", f"content_{i}")
            time.sleep(0.02)

        remaining = list(cache_dir.glob("*.json"))
        assert len(remaining) == 2


def _provider(base_url: str, content: str) -> MagicMock:
    """Build a stand-in SDK client bound to ``base_url`` that answers ``content``."""
    provider = MagicMock()
    provider.base_url = base_url
    choice = MagicMock()
    choice.message.content = content
    usage = MagicMock()
    usage.prompt_tokens = 10
    usage.completion_tokens = 5
    response = MagicMock()
    response.choices = [choice]
    response.usage = usage
    provider.chat.completions.create.return_value = response
    return provider


def _client_for(provider: MagicMock, cache_dir, **kwargs) -> LLMClient:
    """Create an LLMClient whose SDK client is ``provider``."""
    kwargs.setdefault("api_key", "test-key")
    with patch("openai.OpenAI", return_value=provider):
        return LLMClient(cache_dir=str(cache_dir), **kwargs)


_MESSAGES = [{"role": "user", "content": "shared prompt"}]


class TestCacheEndpointSeparation:
    def test_second_provider_does_not_get_first_providers_response(self, tmp_path):
        """Two providers sharing a cache dir, model and prompt each answer once."""
        provider_a = _provider("https://a.invalid/v1/", "answer from A")
        provider_b = _provider("https://b.invalid/v1/", "answer from B")
        client_a = _client_for(provider_a, tmp_path)
        client_b = _client_for(provider_b, tmp_path)

        assert client_a.chat(_MESSAGES) == "answer from A"
        assert client_b.chat(_MESSAGES) == "answer from B"
        assert provider_a.chat.completions.create.call_count == 1
        assert provider_b.chat.completions.create.call_count == 1

        # The same endpoint and prompt is still served from the cache.
        assert client_b.chat(_MESSAGES) == "answer from B"
        assert provider_b.chat.completions.create.call_count == 1
        assert client_a.chat(_MESSAGES) == "answer from A"
        assert provider_a.chat.completions.create.call_count == 1

    @pytest.mark.parametrize(
        "spelling",
        [
            "https://a.invalid/v1",
            "HTTPS://A.Invalid/v1/",
            "https://a.invalid:443/v1/",
        ],
    )
    def test_equivalent_spellings_of_one_endpoint_share_entries(self, tmp_path, spelling):
        """Scheme/host case, default port and trailing slash do not split the cache."""
        first = _provider("https://a.invalid/v1/", "stored answer")
        second = _provider(spelling, "fresh answer")

        assert _client_for(first, tmp_path).chat(_MESSAGES) == "stored answer"
        assert _client_for(second, tmp_path).chat(_MESSAGES) == "stored answer"
        second.chat.completions.create.assert_not_called()

    @pytest.mark.parametrize(
        "other_url",
        [
            "https://a.invalid/V1/",
            "https://a.invalid/v1/?api-version=2",
            "https://a.invalid:8443/v1/",
            "http://a.invalid/v1/",
            "https://a.invalid/v1/tenant/",
        ],
    )
    def test_distinct_endpoints_on_one_host_stay_apart(self, tmp_path, other_url):
        """Path case, query, port, scheme and path differences are kept."""
        first = _provider("https://a.invalid/v1/?api-version=1", "first answer")
        second = _provider(other_url, "second answer")

        assert _client_for(first, tmp_path).chat(_MESSAGES) == "first answer"
        assert _client_for(second, tmp_path).chat(_MESSAGES) == "second answer"
        assert second.chat.completions.create.call_count == 1

    def test_environment_endpoint_override_is_honoured(self, tmp_path, monkeypatch):
        """The endpoint the SDK resolves from the environment separates entries.

        Both clients are built with ``base_url=None`` through the real SDK
        constructor; only the transport-facing ``chat`` resource is replaced,
        so nothing is sent over the network.
        """
        def build(answer: str) -> tuple[LLMClient, MagicMock]:
            client = LLMClient(api_key="test-key", cache_dir=str(tmp_path))
            fake = _provider("unused", answer)
            client.client.chat = fake.chat
            return client, fake.chat.completions.create

        monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
        default_client, default_create = build("default endpoint answer")
        monkeypatch.setenv("OPENAI_BASE_URL", "https://gateway.invalid/proxy/v1")
        override_client, override_create = build("gateway answer")

        assert default_client.base_url is None
        assert override_client.base_url is None
        assert default_client.chat(_MESSAGES) == "default endpoint answer"
        assert override_client.chat(_MESSAGES) == "gateway answer"
        assert default_create.call_count == 1
        assert override_create.call_count == 1

        # A later client under the same override reuses the gateway entry.
        again_client, again_create = build("not used")
        assert again_client.chat(_MESSAGES) == "gateway answer"
        again_create.assert_not_called()

    def test_userinfo_in_effective_endpoint_is_rejected(self, tmp_path):
        """A credential-bearing endpoint URL fails without echoing the secret."""
        provider = _provider("https://user:hunter2@a.invalid/v1/", "never used")
        with pytest.raises(ValueError) as excinfo:
            _client_for(provider, tmp_path)
        assert "hunter2" not in str(excinfo.value)

    def test_fragment_in_effective_endpoint_is_rejected(self, tmp_path):
        provider = _provider("https://a.invalid/v1/#section", "never used")
        with pytest.raises(ValueError):
            _client_for(provider, tmp_path)


    @pytest.mark.parametrize("url", [
        "https:///user:PASSWD1@host.invalid/v1",
        "https:user:PASSWD2@host.invalid/v1",
        "https://user:PASSWD3/x@host.invalid/v1",
        "https://user:PASSWD4@host.invalid\uff0fv1",  # the URL parser itself refuses it
        "https://user:PASSWD5@[host.invalid/v1",
    ])
    def test_malformed_url_with_a_credential_is_rejected_before_the_sdk_sees_it(
        self, tmp_path, monkeypatch, url,
    ):
        """Neither the argument nor the environment variable is echoed or handed on."""
        for kwargs, env in (({"base_url": url}, None), ({}, url)):
            monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
            if env is not None:
                monkeypatch.setenv("OPENAI_BASE_URL", env)
            with patch("openai.OpenAI") as sdk:
                with pytest.raises(ValueError) as excinfo:
                    LLMClient(cache_dir=str(tmp_path), api_key="test-key", **kwargs)
            assert "PASSWD" not in str(excinfo.value)
            assert "host.invalid" not in str(excinfo.value)
            sdk.assert_not_called()

    def test_endpoint_changed_on_the_client_gets_its_own_entries(self, tmp_path):
        provider = _provider("https://a.invalid/v1/", "answer from A")
        client = _client_for(provider, tmp_path)
        assert client.chat(_MESSAGES) == "answer from A"
        provider.base_url = "https://b.invalid/v1/"
        provider.chat.completions.create.return_value.choices[0].message.content = "answer from B"
        assert client.chat(_MESSAGES) == "answer from B"
        assert provider.chat.completions.create.call_count == 2


class TestCacheNamespace:
    def test_namespaces_separate_callers_on_one_endpoint(self, tmp_path):
        url = "https://a.invalid/v1/"
        tenant_one = _provider(url, "answer for one")
        tenant_two = _provider(url, "answer for two")
        unnamed = _provider(url, "answer for unnamed")

        assert _client_for(tenant_one, tmp_path, cache_namespace="one").chat(_MESSAGES) == "answer for one"
        assert _client_for(tenant_two, tmp_path, cache_namespace="two").chat(_MESSAGES) == "answer for two"
        assert _client_for(unnamed, tmp_path).chat(_MESSAGES) == "answer for unnamed"

    def test_same_namespace_shares_entries(self, tmp_path):
        url = "https://a.invalid/v1/"
        first = _provider(url, "stored answer")
        second = _provider(url, "fresh answer")

        assert _client_for(first, tmp_path, cache_namespace="one").chat(_MESSAGES) == "stored answer"
        assert _client_for(second, tmp_path, cache_namespace="one").chat(_MESSAGES) == "stored answer"
        second.chat.completions.create.assert_not_called()

    def test_namespace_is_keyword_only(self, mock_openai):
        with pytest.raises(TypeError):
            LLMClient("gpt-4o-mini", "test-key", None, None, 0.8, 3, 1.0, None, 60, 10, "one")

    def test_namespace_must_be_a_string(self, mock_openai):
        with pytest.raises(TypeError):
            LLMClient(api_key="test-key", cache_namespace=7)


class TestCacheCredentialIndependence:
    def test_api_key_does_not_change_or_enter_the_cache(self, tmp_path, caplog):
        """Entries are shared across API keys and never contain or log a key."""
        url = "https://a.invalid/v1/"
        first = _provider(url, "stored answer")
        second = _provider(url, "fresh answer")

        with caplog.at_level(logging.DEBUG, logger="synthed.utils.llm"):
            client_one = _client_for(first, tmp_path, api_key="sk-first-secret")
            client_two = _client_for(second, tmp_path, api_key="sk-second-secret")
            assert client_one.chat(_MESSAGES) == "stored answer"
            assert client_two.chat(_MESSAGES) == "stored answer"

        second.chat.completions.create.assert_not_called()
        stored = "".join(p.name + p.read_text() for p in tmp_path.iterdir())
        for secret in ("sk-first-secret", "sk-second-secret"):
            assert secret not in stored
            assert secret not in caplog.text


class TestCacheLegacyKeys:
    def test_entry_stored_under_previous_key_layout_is_not_served(self, tmp_path):
        """A fresh entry filed under the pre-endpoint key is a miss."""
        provider = _provider("https://api.openai.com/v1/", "new answer")
        client = _client_for(provider, tmp_path)

        legacy_payload = {
            "messages": _MESSAGES,
            "model": client.model,
            "temperature": client.temperature,
        }
        legacy_key = hashlib.sha256(
            json.dumps(legacy_payload, sort_keys=True).encode()
        ).hexdigest()
        legacy_file = tmp_path / f"{legacy_key}.json"
        legacy_file.write_text(
            json.dumps({"content": "legacy answer", "created_at": time.time()})
        )

        assert client.chat(_MESSAGES) == "new answer"
        assert provider.chat.completions.create.call_count == 1
        # The old entry is left in place; it is simply never consulted.
        assert legacy_file.exists()


class TestCacheEndpointIdentity:
    @pytest.mark.parametrize(
        ("url", "expected"),
        [
            ("https://api.example.com/v1/", "https://api.example.com/v1"),
            ("https://api.example.com/v1", "https://api.example.com/v1"),
            ("HTTPS://API.Example.COM/v1/", "https://api.example.com/v1"),
            ("https://api.example.com:443/v1/", "https://api.example.com/v1"),
            ("http://api.example.com:80/v1/", "http://api.example.com/v1"),
            ("https://api.example.com:80/v1/", "https://api.example.com:80/v1"),
            ("http://localhost:11434/v1/", "http://localhost:11434/v1"),
            ("https://api.example.com/", "https://api.example.com"),
            ("https://api.example.com", "https://api.example.com"),
            ("https://api.example.com/Deploy/V1/", "https://api.example.com/Deploy/V1"),
            (
                "https://api.example.com/v1/?api-version=2024-02-01&Tenant=A",
                "https://api.example.com/v1?api-version=2024-02-01&Tenant=A",
            ),
            ("http://[::1]:8080/v1/", "http://[::1]:8080/v1"),
            ("https://[2001:DB8::1]/v1/", "https://[2001:db8::1]/v1"),
        ],
    )
    def test_normalization(self, url, expected):
        assert _cache_endpoint_identity(url) == expected

    def test_only_one_trailing_slash_is_dropped(self):
        assert _cache_endpoint_identity("https://h.invalid/v1//") == "https://h.invalid/v1/"

    @pytest.mark.parametrize(
        "url",
        [
            "https://user@api.example.com/v1/",
            "https://user:hunter2@api.example.com/v1/",
            "https://api.example.com/v1/#frag",
            "https://api.example.com/v1/#",
            "ftp://api.example.com/v1/",
            "api.example.com/v1/",
            "https:///v1/",
            "https://api.example.com:notaport/v1/",
            "",
        ],
    )
    def test_rejected_urls(self, url):
        with pytest.raises(ValueError) as excinfo:
            _cache_endpoint_identity(url)
        assert "hunter2" not in str(excinfo.value)
