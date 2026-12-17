#!/bin/bash
# Trusted upstream build tooling only. Never run candidate patches here.
set -euo pipefail
cd "$(dirname "$0")/../.."
echo '13085ead38025b0045572d9dca05ea4168f1edfb175d2438f294691f82fc33b1  vendor/ramulator2.tar.gz' | sha256sum -c -
mkdir -p vault/v5
cd vault/v5
mkdir ram
tar xf ../../vendor/ramulator2.tar.gz --strip-components=1 -C ram
python3 -m pip install -t rpy cmake==3.31.6 nanobind==2.4.0 pyyaml==6.0.5 pytest==9.2.0
curl -LfSs https://codeload.github.com/jbeder/yaml-cpp/tar.gz/refs/tags/yaml-cpp-0.9.0 -o yaml-cpp-0.9.0.tar.gz
curl -LfSs https://codeload.github.com/fmtlib/fmt/tar.gz/refs/tags/10.2.1 -o 10.2.1.tar.gz
sha256sum -c <<'LOCK'
1250e4cc58bf06ee631567523f48848dc4596133e163f02615c97f78bab6c811  10.2.1.tar.gz
25cb043240f828a8c51beb830569634bc7ac603978e0f69d6b63558dadefd49a  yaml-cpp-0.9.0.tar.gz
LOCK
set -eu
export PYTHONPATH="$PWD/rpy" PATH="$PWD/rpy/bin:$PATH"
mkdir -p yaml fmt nb
tar xf yaml-cpp-0.9.0.tar.gz -C yaml --strip-components=1
tar xf 10.2.1.tar.gz -C fmt --strip-components=1
echo 'include("${CMAKE_CURRENT_LIST_DIR}/../rpy/nanobind/cmake/nanobind-config.cmake")' > nb/CMakeLists.txt
cmake -S ram -B build -DFETCHCONTENT_SOURCE_DIR_YAML-CPP="$PWD/yaml" -DFETCHCONTENT_SOURCE_DIR_FMT="$PWD/fmt" -DFETCHCONTENT_SOURCE_DIR_NANOBIND="$PWD/nb" -DCMAKE_CXX_FLAGS_RELEASE="-O1 -DNDEBUG" -DPython_EXECUTABLE="$(command -v python3)" -DCMAKE_INTERPROCEDURAL_OPTIMIZATION=OFF
cmake --build build -j4
