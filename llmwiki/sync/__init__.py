"""Sync subpackage — lookback, import freshness, and ``sync --status`` reporting.

Import from the owning module (``llmwiki.sync.status``, ``llmwiki.sync.freshness``,
``llmwiki.sync.lookback``). The package itself re-exports nothing, so
``llmwiki.convert`` can import ``llmwiki.sync.lookback`` while the status report
imports ``llmwiki.convert``.
"""
