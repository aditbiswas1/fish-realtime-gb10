#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.runtime"
if [[ ! -e /usr/include/python3.12/Python.h && ! -e headers/usr/include/python3.12/Python.h ]]; then
    mkdir -p headers
    cd headers
    apt-get download libpython3.12-dev
    dpkg-deb -x libpython3.12-dev_*_arm64.deb .
fi
