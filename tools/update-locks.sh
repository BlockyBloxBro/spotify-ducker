#!/bin/sh
# Rebuilds the hash-pinned lock files in locks/ from the requirements*.txt files.
# Run after changing a version in requirements*.txt (needs uv: https://docs.astral.sh/uv/).
# Review the diff before committing: every new hash is a package that will go into a signed release.
set -eu
cd "$(dirname "$0")/.."
WIN=x86_64-pc-windows-msvc
LINUX=x86_64-manylinux_2_28
MAC=aarch64-apple-darwin   # Apple Silicon; the Mac release is built on an arm64 runner
c() { uv pip compile -q --generate-hashes --python-version 3.12 "$@"; }

c requirements-pip.txt -o locks/pip.txt
c requirements-build.txt --python-platform $WIN -o locks/build-windows.txt
c requirements-build.txt --python-platform $LINUX -o locks/build-linux.txt
c requirements-build.txt --python-platform $MAC -o locks/build-macos.txt
c requirements-linux-sdist-build.txt --python-platform $LINUX -o locks/linux-sdist-build.txt
c requirements-linux-pycairo.txt --python-platform $LINUX -o locks/linux-pycairo.txt
# Test environments: the build list plus the test tools, at exactly the build list's versions.
c requirements-dev.txt requirements-build.txt -c locks/build-windows.txt --python-platform $WIN -o locks/test-windows.txt
c requirements-dev.txt requirements-build.txt -c locks/build-linux.txt --python-platform $LINUX -o locks/test-linux.txt
c requirements-dev.txt requirements-build.txt -c locks/build-macos.txt --python-platform $MAC -o locks/test-macos.txt
c requirements-dev.txt --python-platform $LINUX -o locks/dev-linux.txt
echo "Locks updated. Check 'git diff locks/' before committing."
