"""Public download manifest for the latest *published* Windows release.

This module is intentionally separate from app.version.APP_VERSION. The web
download entry reads /api/release at runtime; pointing it at an unpublished
release candidate would produce a 404 for users. Only update VERSION,
INSTALLER_SIZE_BYTES and the installer name after the GitHub Release and its
assets actually exist.
"""

REPOSITORY = "jionbobby-commits/Hephaestus"
# Latest release with downloadable assets, not the current application version.
LATEST_PUBLISHED_VERSION = "2.0.0"
VERSION = LATEST_PUBLISHED_VERSION
TAG = f"v{VERSION}"
INSTALLER_NAME = f"Hephaestus-Setup-{VERSION}.exe"
# Approximate download size shown in the web entry (display hint only; final
# artifact bytes can differ by a small amount without changing the MB label).
INSTALLER_SIZE_BYTES = 22_646_293
DOWNLOAD_URL = (
    f"https://github.com/{REPOSITORY}/releases/download/{TAG}/{INSTALLER_NAME}"
)
RELEASE_PAGE_URL = f"https://github.com/{REPOSITORY}/releases/tag/{TAG}"


def release_info() -> dict:
    """Return the public metadata consumed by the web download entry."""
    return {
        "version": VERSION,
        "installer": INSTALLER_NAME,
        "size_bytes": INSTALLER_SIZE_BYTES,
        "download_url": DOWNLOAD_URL,
        "release_url": RELEASE_PAGE_URL,
        "platform": "Windows 10/11 x64",
    }
