#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.runtime/src"
mkdir -p llama
cd llama
revision=557d16642f31c0de2a1781b6b5a2d9ab403e83c3
if ! test -e CMakeLists.txt; then
  curl -fSL --retry 4 "https://codeload.github.com/ggml-org/llama.cpp/tar.gz/$revision" -o ../llama.tar.gz
  echo 'a1d8a108997930d4a81563bfd0588d3bef0dbaa6045a707b219cabb214bc8129  ../llama.tar.gz' | sha256sum -c -
  tar -xzf ../llama.tar.gz --strip-components=1
fi
cmake -B build -DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=121 -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF -DCMAKE_BUILD_TYPE=Release
cmake --build build --target llama-server -j12
