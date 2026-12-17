#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Build nds32le-elf binutils (not packaged on Ubuntu) into a prefix, for firmware/build_fw.py.
#   tools/nds32-binutils.sh [PREFIX]      (default .toolchain/nds32; then NDS32_CROSS=PREFIX/bin/nds32le-elf-)
# 2.41 is used because it is known to work here; the tarball's sha256 is checked.
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
prefix=$(realpath -m "${1:-$here/.toolchain/nds32}")
v=2.41 sum=ae9a5789e23459e59606e6714723f2d3ffc31c03174191ef0d015bdf06007450
work=$here/.toolchain/binutils-$v
mkdir -p "$work" && cd "$work"
[ -f binutils-$v.tar.xz ] || curl -sSfLO https://ftp.gnu.org/gnu/binutils/binutils-$v.tar.xz
echo "$sum  binutils-$v.tar.xz" | sha256sum -c --quiet
[ -d binutils-$v ] || tar xf binutils-$v.tar.xz
mkdir -p build && cd build
../binutils-$v/configure --target=nds32le-elf --prefix="$prefix" --disable-nls --disable-werror \
	--disable-gdb --disable-sim --disable-gprofng > configure.log
make -j"$(nproc)" MAKEINFO=true > make.log	# no makeinfo needed
make install MAKEINFO=true > install.log
echo "NDS32_CROSS=$prefix/bin/nds32le-elf-"
