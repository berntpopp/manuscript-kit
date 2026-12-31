# AGENTS.md — Contributor & Agent Rules for `manuscript-kit`

- **Code Quality:** Python `>=3.11`, strict type annotations (`mypy --strict`), `ruff check` + `ruff format`, zero `eval()`/`exec()`.
- **Testing:** Every CLI subcommand, preset, BioBlueprint verifier, OOXML extractor, prose rule, and Lua filter must have automated `pytest` coverage (`make check`).
- **Asset Parity:** Any change to Quarto Lua filters or templates must update both `_extensions/berntpopp/manuscript-kit/` and `src/manuscript_kit/assets/quarto/` (verified by `tests/test_lua_filters.py`).
- **No Secrets / No Copyrighted PDFs:** Never commit `.env` files, Zotero API keys, presigned S3 URLs, or full-text PDFs.
