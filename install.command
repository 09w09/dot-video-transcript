#!/bin/sh
# macOS Finder convenience; portable install is install.py.
cd "$(dirname "$0")" || exit 1
exec python3 install.py "$@"
