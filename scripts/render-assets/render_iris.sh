#!/usr/bin/env bash
# Requires Blender 4.2+ and FFmpeg.
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
frames="$(mktemp -d)"
trap 'rm -rf -- "$frames"' EXIT
cd "$root"
mkdir -p assets/readme
blender -b --python-exit-code 1 -t "${ARGUS_RENDER_THREADS:-4}" -P scripts/render-assets/iris.py -- "$frames" "${@}"
ffmpeg -v error -y -i "$frames/iris-007.png" -c:v libwebp -quality 84 frontend/src/assets/argus-iris.webp
cp frontend/src/assets/argus-iris.webp assets/readme/hero-static.webp
if [ "${1:-}" != --static ]; then
    ffmpeg -v error -y -framerate 12 -i "$frames/iris-%03d.png" -filter_complex \
        '[0:v]scale=660:-1,split[a][b];[a]palettegen=max_colors=112[p];[b][p]paletteuse=dither=bayer:bayer_scale=3' \
        -loop 0 assets/readme/hero-3d.gif
fi
