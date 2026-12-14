"""
Local development settings.
Enables debug mode and DRF Browsable API for easy testing.
"""
from .base import *  # noqa: F403, F401

DEBUG = True

# Add BrowsableAPIRenderer in development so you can test endpoints in the browser
REST_FRAMEWORK["DEFAULT_RENDERER_CLASSES"] = [  # noqa: F405
    "rest_framework.renderers.JSONRenderer",
    "rest_framework.renderers.BrowsableAPIRenderer",
]
