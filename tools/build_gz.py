"""Pre-compress Web UI HTML files into deterministic .html.gz assets for ESP32."""

import gzip
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HTML_FILES = ("web_config.html", "macro_editor.html")


def build_gz():
    for name in HTML_FILES:
        src = os.path.join(ROOT, name)
        dst = src + ".gz"
        with open(src, "rb") as f:
            raw = f.read()
        gz = gzip.compress(raw, compresslevel=9, mtime=0)
        with open(dst, "wb") as f:
            f.write(gz)
        ratio = (len(gz) * 100.0 / len(raw)) if raw else 0.0
        print("%s: %d B -> %s: %d B (%.1f%%)" % (name, len(raw), name + ".gz", len(gz), ratio))


if __name__ == "__main__":
    build_gz()
