#!/bin/bash
# From the repository root after creating .venv and installing nanobind.
set -euo pipefail
root="$PWD"
test -x .venv/bin/python
mkdir -p vault/v7
cd vault/v7
mkdir -p yaml fmt nb ram drampy
shasum -a 256 -c <<'LOCK'
13085ead38025b0045572d9dca05ea4168f1edfb175d2438f294691f82fc33b1  ../../vendor/ramulator2.tar.gz
7518b2ed44fa49001bd8747272102f1d7d72735fb22a284d3516c5e5e17807be  ../../vendor/DRAMBench.tar.gz
LOCK
tar xf ../../vendor/ramulator2.tar.gz -C ram --strip-components=1
tar xf ../../vendor/DRAMBench.tar.gz -C drampy --strip-components=1
export PATH="$root/.venv/bin:$PATH"
"$root/.venv/bin/python" - <<'PATCH'
from pathlib import Path
f=Path("ram/src/ramulator/base/param.h")
s=f.read_bytes()
assert s.count(b"config[name].as<T>()")==1
f.write_bytes(s.replace(b"config[name].as<T>()",b"config[name].template as<T>()"))
PATCH
curl -LfSs https://codeload.github.com/jbeder/yaml-cpp/tar.gz/refs/tags/yaml-cpp-0.9.0 -o yaml-cpp-0.9.0.tar.gz
curl -LfSs https://codeload.github.com/fmtlib/fmt/tar.gz/refs/tags/10.2.1 -o 10.2.1.tar.gz
shasum -a 256 -c <<'LOCK'
1250e4cc58bf06ee631567523f48848dc4596133e163f02615c97f78bab6c811  10.2.1.tar.gz
25cb043240f828a8c51beb830569634bc7ac603978e0f69d6b63558dadefd49a  yaml-cpp-0.9.0.tar.gz
LOCK
tar xf yaml-cpp-0.9.0.tar.gz -C yaml --strip-components=1
tar xf 10.2.1.tar.gz -C fmt --strip-components=1
printf 'include("%s/nanobind-config.cmake")\n' "$("$root/.venv/bin/python" -m nanobind --cmake_dir)" > nb/CMakeLists.txt
cmake -S ram -B build -DCMAKE_CXX_FLAGS="-DFMT_CONSTEVAL=" -DFETCHCONTENT_SOURCE_DIR_YAML-CPP="$PWD/yaml" -DFETCHCONTENT_SOURCE_DIR_FMT="$PWD/fmt" -DFETCHCONTENT_SOURCE_DIR_NANOBIND="$PWD/nb" -DCMAKE_CXX_FLAGS_RELEASE="-O1 -DNDEBUG" -DPython_EXECUTABLE="$root/.venv/bin/python" -DCMAKE_INTERPROCEDURAL_OPTIMIZATION=OFF
cmake --build build -j4
