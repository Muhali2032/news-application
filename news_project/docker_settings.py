"""Configure the application for Docker using environment-based MySQL settings."""

from .settings import *

# Allow local browser access to the Docker application.
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]
