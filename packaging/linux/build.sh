#!/bin/sh
# Builds a package inside a container, installs it there and tests the result.
#   packaging/linux/build.sh debian:trixie | ubuntu:24.04 | fedora:latest | archlinux:latest
# Needs docker and "python packaging/build.py source" done before.
set -eu
image=$1
root=$(cd "$(dirname "$0")/../.." && pwd)
case $image in
  debian*|ubuntu*) kind=deb ;;
  fedora*) kind=rpm ;;
  archlinux*) kind=arch ;;
  *) echo "unknown image: $image" >&2; exit 2 ;;
esac
platform=
[ $kind = arch ] && platform="--platform linux/amd64"  # the only official Arch image
out="$root/dist/$(echo "$image" | tr ':/' '--')"
mkdir -p "$out"
exec docker run --rm $platform -v "$root:/src:ro" -v "$out:/out" "$image" \
  sh "/src/packaging/linux/in-$kind.sh"
