#!/bin/sh
set -eu
quiet() { "$@" > /tmp/log 2>&1 || { tail -40 /tmp/log; exit 1; }; }
quiet dnf install -y rpm-build rpmdevtools pyproject-rpm-macros python3-devel \
  python3-setuptools desktop-file-utils rpmlint 'dnf-command(builddep)'
rpmdev-setuptree
cp /src/dist/pingboard-*.tar.gz ~/rpmbuild/SOURCES/
cp /src/dist/recipes/rpm/pingboard.spec ~/rpmbuild/SPECS/
# The first run only finds out what is needed to build; exit code 11 means that.
rpmbuild -br ~/rpmbuild/SPECS/pingboard.spec > /tmp/log 2>&1 || true
ls ~/rpmbuild/SRPMS/*.buildreqs.nosrc.rpm > /dev/null 2>&1 &&
  quiet dnf builddep -y ~/rpmbuild/SRPMS/*.buildreqs.nosrc.rpm
rm -f ~/rpmbuild/SRPMS/*
quiet rpmbuild -ba ~/rpmbuild/SPECS/pingboard.spec
cp ~/rpmbuild/RPMS/noarch/*.rpm ~/rpmbuild/SRPMS/*.rpm /out/
rpmlint ~/rpmbuild/SPECS/pingboard.spec ~/rpmbuild/RPMS/noarch/*.rpm || true
quiet dnf install -y ~/rpmbuild/RPMS/noarch/*.rpm
rpm -q --requires --recommends pingboard | grep -v rpmlib
quiet dnf install -y python3-pytest xorg-x11-server-Xvfb xorg-x11-xauth
sh /src/packaging/linux/test-installed.sh
