"""Configure Docker settings for environment-based MySQL connections."""

from .settings import *  # noqa: F401, F403

# Allow local browser access to the Docker application.
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]
