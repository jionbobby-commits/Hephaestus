"""Application version metadata for Hephaestus.

Keep this in sync with the VERSION file, desktop/__init__.py, build/version_info.txt
and installer/Hephaestus.iss. The public download manifest in app/release.py is
intentionally separate: it points at the latest *published* GitHub release and
must not advertise a release candidate that has no downloadable assets yet.
"""

APP_VERSION = "2.0.2-rc.1"
__version__ = APP_VERSION
