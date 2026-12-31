#!/bin/sh
set -eu
export DEBIAN_FRONTEND=noninteractive
quiet() { "$@" > /tmp/log 2>&1 || { tail -40 /tmp/log; exit 1; }; }
quiet apt-get update
quiet apt-get install -y --no-install-recommends build-essential debhelper dh-python \
  pybuild-plugin-pyproject python3-all python3-setuptools lintian
mkdir /tmp/build && cd /tmp/build
tar xf /src/dist/pingboard-*.tar.gz
cd pingboard-*
cp -r /src/dist/recipes/debian debian
chmod +x debian/rules
quiet dpkg-buildpackage -us -uc -b
cp ../*.deb /out/
lintian ../*.deb || true
quiet apt-get install -y ../*.deb
dpkg -s pingboard | grep -E '^(Version|Depends|Recommends)'
quiet apt-get install -y --no-install-recommends python3-pytest xvfb xauth desktop-file-utils
sh /src/packaging/linux/test-installed.sh
