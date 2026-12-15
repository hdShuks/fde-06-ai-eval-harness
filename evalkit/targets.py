"""Targets are the AI systems under test: anything with run(input) -> output."""
from __future__ import annotations

import importlib
from typing import Any, Protocol

import httpx


class Target(Protocol):
    name: str

    def run(self, input: Any) -> Any: ...


class PythonTarget:
    """Wraps a function given as 'package.module:function'."""

    def __init__(self, ref: str):
        mod, fn = ref.split(":")
        self.name, self.fn = ref, getattr(importlib.import_module(mod), fn)

    def run(self, input: Any) -> Any:
        return self.fn(input)


class HttpTarget:
    """Calls a deployed service, e.g. the trade-document extractor or the compliance assistant.

    body_template uses {input}; response_path picks a key from the JSON response.
    """

    def __init__(self, url: str, input_key: str = "input", response_path: str | None = None, headers: dict | None = None,
                 client: httpx.Client | None = None):
        self.name, self.url, self.input_key, self.response_path = url, url, input_key, response_path
        self.headers = headers or {}
        self.client = client or httpx.Client(timeout=30)

    def run(self, input: Any) -> Any:
        r = self.client.post(self.url, json={self.input_key: input}, headers=self.headers)
        r.raise_for_status()
        data = r.json()
        return data.get(self.response_path) if self.response_path else data


def load(ref: str) -> Target:
    if ref.startswith(("http://", "https://")):
        return HttpTarget(ref)
    return PythonTarget(ref)
