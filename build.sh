#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
export PATH="$HOME/.blood/bin:$PATH"
export BLOOD_CC="$HOME/.local/wgpu-native/bin/wgpu-clang"
blood check
blood test
blood build hemocore_blood.main -o ./hemocore-blood
echo "Built $(pwd)/hemocore-blood"
