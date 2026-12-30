"""Release metadata consistency tests (V3.0.0 RC1)."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.version import APP_VERSION
from desktop import __version__ as desktop_version

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def test_application_version_is_consistent() -> None:
    from app.main import app

    assert APP_VERSION == "3.0.0-rc.1"
    assert (PROJECT_ROOT / "VERSION").read_text(encoding="utf-8").strip() == APP_VERSION
    assert desktop_version == APP_VERSION
    assert app.version == APP_VERSION


def test_pyinstaller_and_installer_metadata_match() -> None:
    version_info = (PROJECT_ROOT / "build" / "version_info.txt").read_text(encoding="utf-8")
    assert "filevers=(3, 0, 0, 1)" in version_info
    assert "prodvers=(3, 0, 0, 1)" in version_info
    assert 'StringStruct("FileVersion", "3.0.0-rc.1")' in version_info
    assert 'StringStruct("ProductVersion", "3.0.0-rc.1")' in version_info

    installer = (PROJECT_ROOT / "installer" / "Hephaestus.iss").read_text(encoding="utf-8")
    assert '#define AppVersion "3.0.0-rc.1"' in installer
    assert "VersionInfoVersion=3.0.0.1" in installer
    assert "VersionInfoProductVersion=3.0.0.1" in installer
    assert 'AppVerName={#AppName} {#AppVersion}' in installer
    assert "OutputBaseFilename=Hephaestus-Setup-{#AppVersion}" in installer


def test_public_release_manifest_stays_on_published_version() -> None:
    from app.release import LATEST_PUBLISHED_VERSION, TAG, VERSION

    # A release candidate must not make the web download entry point at assets
    # that do not exist yet. Update this assertion only together with a real
    # GitHub Release.
    assert VERSION == LATEST_PUBLISHED_VERSION == "2.0.0"
    assert TAG == "v2.0.0"
