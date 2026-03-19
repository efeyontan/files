"""UI package for Redline Index."""

from .dashboard import PlainDashboard, RichDashboard, RICH

try:
    from .webui import WebUI
except ImportError:
    WebUI = None

__all__ = ["PlainDashboard", "RichDashboard", "RICH", "WebUI"]
