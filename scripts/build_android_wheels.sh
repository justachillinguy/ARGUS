#!/usr/bin/env bash
# Build the four native ARM64 wheels needed by ARGUS's Android standalone mode.
set -euo pipefail

: "${ANDROID_NDK_HOME:?Set ANDROID_NDK_HOME to the official Linux x86_64 Android NDK r27c.}"
host_python="${ARGUS_ANDROID_PYTHON:-python3.13}"
"$host_python" -c 'import sys; assert sys.version_info[:2] == (3, 13)'
for cmd in uv cargo rustc curl sha256sum make pkg-config unzip tar gcc; do command -v "$cmd" >/dev/null; done
target=aarch64-linux-android
test -d "$(rustc --target "$target" --print target-libdir)"
ndk="$(cd "$ANDROID_NDK_HOME" && pwd)"
tool="$ndk/toolchains/llvm/prebuilt/linux-x86_64"
test -x "$tool/bin/aarch64-linux-android24-clang"
out="${1:-android-wheelhouse}"
mkdir -p "$out"
out="$(cd "$out" && pwd)"
work="$(mktemp -d "$out/build.XXXXXX")"
printf 'Build workspace: %s\n' "$work"
cd "$work"
mkdir sources downloads wheels
jobs="${ARGUS_WHEEL_JOBS:-4}"
[[ "$jobs" =~ ^[1-9][0-9]?$ ]] || { echo "Invalid build job count" >&2; exit 2; }
export UV_CACHE_DIR="${UV_CACHE_DIR:-$work/uv-cache}"
uv venv --python "$host_python" .venv
uv pip install --python .venv/bin/python maturin==1.16.0 cffi==2.1.1 setuptools==84.2.1 wheel==0.48.0 pybind11==3.1.0 cmake==4.5.1
venv="$work/.venv"

download() {
  local url="$1" path="$2" sha="$3"
  curl -fsSL --retry 2 --max-time 180 "$url" -o "$path"
  printf '%s  %s\n' "$sha" "$path" | sha256sum -c -
}
pypi_source() {
  local package="$1" version="$2" filename="$3" sha="$4" url
  url="$("$venv/bin/python" - "$package" "$version" "$filename" <<'PY'
import json
import sys
import urllib.request
from urllib.parse import urlsplit
p, v, wanted = sys.argv[1:]
with urllib.request.urlopen(f"https://pypi.org/pypi/{p}/{v}/json", timeout=30) as reply:
    record = json.load(reply)
matches = [i["url"] for i in record["urls"] if i["filename"] == wanted and i["packagetype"] == "sdist"]
assert len(matches) == 1
u = urlsplit(matches[0])
assert u.scheme == "https" and u.hostname == "files.pythonhosted.org"
print(matches[0])
PY
)"
  download "$url" "downloads/$filename" "$sha"
  tar -xzf "downloads/$filename" -C sources
}

pypi_source pydantic-core 2.50.5 pydantic_core-2.50.5.tar.gz 1e740886083ff95530d694e6a3f09ed914bcf92a496d16acd307c6c3484fc36d
pypi_source cryptography 50.0.2 cryptography-50.0.2.tar.gz 7b46165bb56eb4704e2eaaf86f3c940d19154535d9b0ca7d6d590b04060e00d5
pypi_source cffi 2.1.1 cffi-2.1.1.tar.gz dd31f52ea1086513bb9df30f8fcee9b8918323ae067a3d5b78bc826a000712be
pypi_source Pillow 13.0.0 pillow-13.0.0.tar.gz cdcd1ba258178f7356d74170c9a81ba4eab6a5d55748bc402a5a2a6fe6be3510
download https://repo.maven.apache.org/maven2/com/chaquo/python/target/3.13.16-0/target-3.13.16-0-arm64-v8a.zip downloads/python.zip fae8cfd4d3910b6f978b22279fe820c0c6ba49d0ea20f7b106aa6130f1c8f355
download https://github.com/libffi/libffi/releases/download/v3.5.2/libffi-3.5.2.tar.gz downloads/ffi.tar.gz f3a3082a23b37c293a4fcd1053147b371f2ff91fa7ea1b2a52e335676bac82dc
download https://github.com/libjpeg-turbo/libjpeg-turbo/releases/download/3.1.4/libjpeg-turbo-3.1.4.tar.gz downloads/jpeg.tar.gz e23d3ebb2c6ee4d0e2a5823dbb55b614845df5ea3435c956fed5cf04041a87ad
unzip -q downloads/python.zip -d python-target
tar -xzf downloads/ffi.tar.gz -C sources
tar -xzf downloads/jpeg.tar.gz -C sources
includes="$work/python-target/include/python3.13"
libs="$work/python-target/jniLibs/arm64-v8a"
export PATH="$venv/bin:$tool/bin:$PATH"
export CC="$tool/bin/aarch64-linux-android24-clang" CXX="$tool/bin/aarch64-linux-android24-clang++"
export AR="$tool/bin/llvm-ar" RANLIB="$tool/bin/llvm-ranlib" STRIP="$tool/bin/llvm-strip"
export CARGO_TARGET_AARCH64_LINUX_ANDROID_LINKER="$CC" CC_aarch64_linux_android="$CC" AR_aarch64_linux_android="$AR"
export CFLAGS_aarch64_linux_android="-I$includes" CARGO_BUILD_JOBS="$jobs" CARGO_PROFILE_RELEASE_LTO=false
export ANDROID_API_LEVEL=24 PYO3_CROSS=1 PYO3_CROSS_PYTHON_VERSION=3.13
export PYO3_CONFIG_FILE="$work/pyo3.cfg"
cat > "$PYO3_CONFIG_FILE" <<EOF
implementation=CPython
version=3.13
shared=true
abi3=false
lib_name=python3.13
lib_dir=$libs
pointer_width=64
build_flags=
suppress_build_script_link_lines=false
EOF

maturin_android() {
  (cd "$work/sources/$1" && "$venv/bin/maturin" build --release --locked --target "$target" -i "$venv/bin/python" -o "$work/wheels")
}
maturin_android pydantic_core-2.50.5
# The Android SOABI produced by this maturin release uses android-android.
# CPython's portable .so suffix is valid; repack with a recomputed RECORD.
pydantic_wheel="$work/wheels/pydantic_core-2.50.5-cp313-cp313-android_24_arm64_v8a.whl"
"$venv/bin/wheel" unpack "$pydantic_wheel" -d "$work/pydantic-unpacked"
pydantic_dir="$work/pydantic-unpacked/pydantic_core-2.50.5"
extensions=("$pydantic_dir"/pydantic_core/_pydantic_core*.so)
(( ${#extensions[@]} == 1 )) && [[ -f "${extensions[0]}" ]]
if [[ "${extensions[0]}" != "$pydantic_dir/pydantic_core/_pydantic_core.so" ]]; then
  mv -- "${extensions[0]}" "$pydantic_dir/pydantic_core/_pydantic_core.so"
fi
"$venv/bin/wheel" pack "$pydantic_dir" -d "$work/wheels"
mkdir openssl-link
ln -s "$libs/libssl_python.so" openssl-link/libssl.so
ln -s "$libs/libcrypto_python.so" openssl-link/libcrypto.so
OPENSSL_INCLUDE_DIR="$work/python-target/include" OPENSSL_LIB_DIR="$work/openssl-link" OPENSSL_STATIC=0 maturin_android cryptography-50.0.2

ffi="$work/ffi-prefix"
jpeg="$work/image-prefix"
(cd sources/libffi-3.5.2 && ./configure --host="$target" --prefix="$ffi" --libdir="$ffi/lib" --disable-shared --enable-static --with-pic && make -j "$jobs" && make install)
cmake -S sources/libjpeg-turbo-3.1.4 -B jpeg-build -DCMAKE_TOOLCHAIN_FILE="$ndk/build/cmake/android.toolchain.cmake" -DANDROID_ABI=arm64-v8a -DANDROID_PLATFORM=android-24 -DCMAKE_INSTALL_PREFIX="$jpeg" -DENABLE_SHARED=OFF -DENABLE_STATIC=ON -DWITH_SIMD=OFF -DCMAKE_POSITION_INDEPENDENT_CODE=ON
cmake --build jpeg-build --target install --parallel "$jobs"
cat > cross-link.sh <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
base="$(cd -- "$(dirname -- "$0")" && pwd)"
args=()
for arg in "$@"; do
  case "$arg" in
    -L/usr/lib/*|-L/usr/local/lib|-L"$base/.venv/lib") ;;
    -lffi) args+=("$base/ffi-prefix/lib/libffi.a");;
    -ljpeg) args+=("$base/image-prefix/lib/libjpeg.a");;
    *) args+=("$arg");;
  esac
done
exec "$CXX" -shared -static-libstdc++ "${args[@]}"
EOF
chmod +x cross-link.sh
export LDSHARED="$work/cross-link.sh" LDCXXSHARED="$work/cross-link.sh"
export SETUPTOOLS_EXT_SUFFIX=.so
platform=android_24_arm64_v8a
(cd sources/cffi-2.1.1 && export CFLAGS="-I$includes -I$ffi/include -fPIC" LDFLAGS="-L$ffi/lib -L$libs -Wl,--no-as-needed -lpython3.13" PKG_CONFIG_LIBDIR="$ffi/lib/pkgconfig" && "$venv/bin/python" -c 'from setuptools.build_meta import build_wheel; import sys; print(build_wheel(sys.argv[1], {"--build-option":["--plat-name",sys.argv[2]]}))' "$work/wheels" "$platform")
mkdir zlib-prefix
ln -s "$tool/sysroot/usr/include" zlib-prefix/include
ln -s "$tool/sysroot/usr/lib/aarch64-linux-android/24" zlib-prefix/lib
(cd sources/pillow-13.0.0 && export CFLAGS="-I$includes -I$jpeg/include -fPIC" LDFLAGS="-L$jpeg/lib -L$libs -Wl,--no-as-needed -lpython3.13" PKG_CONFIG_LIBDIR="$jpeg/lib/pkgconfig" JPEG_ROOT="$jpeg" ZLIB_ROOT="$work/zlib-prefix" && "$venv/bin/python" setup.py build_clib build_ext --disable-platform-guessing --disable-tiff --disable-webp --disable-freetype --disable-lcms --disable-jpeg2000 --disable-imagequant --disable-raqm --disable-avif --disable-xcb bdist_wheel --plat-name "$platform" --dist-dir "$work/wheels")
shopt -s nullglob
wheels=("$work"/wheels/*-android_24_arm64_v8a.whl)
(( ${#wheels[@]} == 4 )) || { echo 'Expected four ARM64 Android wheels' >&2; exit 1; }
cp -- "${wheels[@]}" "$out/"
(cd "$out" && sha256sum -- "$(basename "${wheels[0]}")" "$(basename "${wheels[1]}")" "$(basename "${wheels[2]}")" "$(basename "${wheels[3]}")" > SHA256SUMS.txt)
printf 'Wheelhouse: %s\n' "$out"
