import os

# Fallback for untagged local development, tests, and OpenAPI schema export.
# Release images bake APP_VERSION from the git tag (X.Y.Z) or master commit (sha-<short>).
DEFAULT_VERSION = "0.0.0.dev0"


def get_version() -> str:
    """Return the runtime app version from APP_VERSION, falling back to DEFAULT_VERSION."""
    value = os.environ.get("APP_VERSION", "").strip()
    return value or DEFAULT_VERSION


__version__ = get_version()
