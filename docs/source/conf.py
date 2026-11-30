"""Configure Sphinx for the News Application documentation."""

import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "news_project.settings")

import django

django.setup()

project = "News Application"
copyright = "2026, News Application Team"
author = "News Application Team"
release = "1.0"

extensions = [
    "sphinx.ext.autodoc",
    "sphinx.ext.viewcode",
    "sphinx.ext.napoleon",
]

templates_path = ["_templates"]
exclude_patterns = []
language = "en"

html_theme = "alabaster"

autodoc_default_options = {
    "members": True,
    "show-inheritance": True,
}
