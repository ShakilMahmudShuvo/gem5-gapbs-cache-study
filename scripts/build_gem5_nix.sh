# Build gem5.opt inside a nix shell (the server has no python3-dev/zlib headers and no sudo).
# gcc 13 stdenv, Python 3.12 + SCons 4.5.2 (the versions of the original Ubuntu 24.04 build).
# -Wno-error: nix glibc 2.44 and Python 3.12 headers define _POSIX_C_SOURCE differently,
# which is only a warning but gem5 builds with -Werror. No gem5 source is changed.
export PATH=/nix/var/nix/profiles/default/bin:$PATH
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
nix-shell --expr "with import <nixpkgs> {}; (mkShell.override { stdenv = gcc13Stdenv; }) { buildInputs = [ python312 zlib m4 pkg-config ]; }" --run "
  set -e; export CCFLAGS_EXTRA=-Wno-error GEM5PY_CCFLAGS_EXTRA=-Wno-error
  [ -x $ROOT/.buildvenv/bin/scons ] || { python3.12 -m venv $ROOT/.buildvenv && $ROOT/.buildvenv/bin/pip install -q scons==4.5.2; }
  g++ --version | head -1; python3 --version
  cd $ROOT/gem5 && $ROOT/.buildvenv/bin/python $ROOT/.buildvenv/bin/scons build/X86/gem5.opt -j64 --ignore-style CCFLAGS_EXTRA=-Wno-error
"
echo EXIT=$?
