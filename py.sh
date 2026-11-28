#!/bin/bash
# Analysis python: .venv (numpy, matplotlib, python-docx). On our server the venv is built on
# nix Python 3.12, whose numpy needs the nix gcc libstdc++; elsewhere this line does nothing.
NIXLIB=/nix/store/z9mgi2snnwk0vn1mgqhbri7m8xxyaq5p-gcc-13.5.0-lib/lib
[ -d "$NIXLIB" ] && export LD_LIBRARY_PATH="$NIXLIB"
exec "$(dirname "$0")/.venv/bin/python" "$@"
