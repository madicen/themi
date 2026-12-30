#!/usr/bin/env bash
# The Android app's version for a release: tools/app_version.sh 1.5.0
#
# The app's version is that of the release that last changed it (android/), so a frame isn't
# told of an update when only Themi changed. Prints the oldest release tag, counting back
# from this one, since which android/ is as it is now, or this release's own version.
# Used by the release workflow, which has every tag.
set -euo pipefail

version="${1:-}"
[[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || {
    echo "usage: tools/app_version.sh 1.5.0" >&2
    exit 2
}

while read -r tag; do
    [ "$tag" = "v$version" ] && continue
    git diff --quiet "$tag" HEAD -- android || break
    version="${tag#v}"
done < <(git tag --list 'v*' --merged HEAD | grep -E '^v[0-9]+\.[0-9]+\.[0-9]+$' | sort -rV || true)
echo "$version"
