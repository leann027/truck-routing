import os

import django
import pytest

os.environ.setdefault("DJANGO_SECRET_KEY", "test-only")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from routing.providers import here, weather  # noqa: E402


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Tests never reach the real APIs: a provider a test forgot to fake fails loudly instead."""

    def refuse(*args, **kwargs):
        raise AssertionError("network call in a test: fake this provider")

    monkeypatch.setattr(here, "urlopen", refuse)
    monkeypatch.setattr(weather, "urlopen", refuse)
