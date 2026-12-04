"""pytest loads this file automatically: fixtures here apply to every test."""

import os

import pytest

from ycad import values


@pytest.fixture(autouse=True)
def plain_git_config(monkeypatch):
    """Ignore the computer's own git settings (like a global ycad.decimals),
    and put DECIMALS back after each test, so every test starts the same."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setattr(values, "DECIMALS", 2)
