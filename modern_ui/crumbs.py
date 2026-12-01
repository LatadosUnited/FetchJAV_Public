"""Crash-log breadcrumbs shared by gui_modern and the modern_ui mixins."""

# issue #24: startup breadcrumbs — no-op if crashlog unavailable
try:
    from crashlog import breadcrumb as _crumb
except Exception:
    def _crumb(msg):
        pass
