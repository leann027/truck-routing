import os

import django
import django.test.utils
import pytest

os.environ.setdefault("DJANGO_SECRET_KEY", "test-only")
os.environ["DJANGO_DEBUG"] = "0"  # like Django's own runner; .env never overrides a variable already set
os.environ["DJANGO_ALLOWED_HOSTS"] = "example.com"  # like production: the local .env lists 127.0.0.1
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()
django.test.utils.setup_test_environment()  # what Django's own runner does: allows the "testserver" host

from routing.providers import here, weather  # noqa: E402


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Tests never reach the real APIs: a provider a test forgot to fake fails loudly instead."""

    def refuse(*args, **kwargs):
        raise AssertionError("network call in a test: fake this provider")

    monkeypatch.setattr(here, "urlopen", refuse)
    monkeypatch.setattr(weather, "urlopen", refuse)
