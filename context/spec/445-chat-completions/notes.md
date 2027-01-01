# Chat Completions synthesis (#445)

The synthesis factory selects a stdlib HTTP backend. Session ingest stays unchanged.
The base URL owns its path prefix. Discovery checks reachability only. A missing
model list (404 or 405) does not block synthesis and a public list cannot verify a key.

Direct completions share the Ollama budget reserves. Size-based timeouts apply
to large documents unless the caller supplies a deadline. Only a short explicit
Retry-After on a 429 allows a second attempt within the original time budget.
Quota errors stop the run. Never replay an ambiguous failure.

Only final message content reaches the wiki. Leading think blocks are discarded.
Reasoning counts are a subset of completion tokens.

Run `python -m pytest tests/synth/test_openai_compatible.py` for the loopback protocol checks.
