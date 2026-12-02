#!/bin/bash
# Build the Upande apps training guide.
#   ./build.sh                 -> build/Upande_Apps_Training_Guide.pdf
#   ./build.sh --publish       -> also copy to the Mutara site's public files
# Screenshots: SITE_PASS=<Administrator password> node shoot_interactive.js ./steps5.json (masks people's names).
set -euo pipefail
cd "$(dirname "$0")"
python3 - <<'EOF'
from PIL import Image
import glob, os
for f in glob.glob('shots/*.png'):
    j = f[:-4] + '.jpg'
    if not os.path.exists(j) or os.path.getmtime(j) < os.path.getmtime(f):
        Image.open(f).convert('RGB').save(j, quality=82, optimize=True)
EOF
node build.js build/Upande_Apps_Training_Guide.pdf
if [ "${1:-}" = "--publish" ]; then
  cp build/Upande_Apps_Training_Guide.pdf /mnt/data/code/frappe16-mutara/sites/mutara.local/public/files/Upande_Apps_Training_Guide_2026-12-02.pdf
  echo published
fi
