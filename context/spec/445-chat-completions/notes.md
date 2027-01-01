# Chat Completions synthesis (#445)

The synthesis factory selects a stdlib HTTP backend. Session ingest stays unchanged.
The base URL owns its path prefix. A model list checks reachability and auth.
Generation sends a single POST because a timeout can occur after billing.
Only final message content reaches the wiki. Reasoning counts are a subset of completion tokens.

Run `python -m pytest tests/synth/test_openai_compatible.py` for the loopback protocol checks.
