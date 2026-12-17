"""Core ONNX card/set-model runtime, geometry, and bundle management for Deck Lab Scanner.

Keep this package initializer free of eager submodule imports so callers such as
``scripts/build_scanner_pwa_assets.py`` never pull in offline OCR evaluation code.
"""
