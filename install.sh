#!/bin/sh
# Source checkout installer. Release archives use python3 install.py --add-path.
set -eu
project_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$project_dir"
export CLANG_MODULE_CACHE_PATH="$project_dir/.build/clang-cache"
swift build --configuration release --disable-sandbox --cache-path "$project_dir/.build/cache"
build_dir=$(swift build --configuration release --show-bin-path --disable-sandbox --cache-path "$project_dir/.build/cache")
exec python3 packaging/install.py --resources "$project_dir" --binary "$build_dir/meeting-recorder" "$@"
