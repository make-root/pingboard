#!/bin/sh
set -eu
quiet() { "$@" > /tmp/log 2>&1 || { tail -40 /tmp/log; exit 1; }; }
# pacman's sandbox does not work under emulation on ARM computers.
sed -i 's/^#*DisableSandbox.*/DisableSandbox/; /^\[options\]/a DisableSandbox\nDisableDownloadTimeout' /etc/pacman.conf
quiet pacman -Syu --noconfirm --needed base-devel namcap
useradd -m builder
echo 'builder ALL=(ALL) NOPASSWD: ALL' > /etc/sudoers.d/builder
mkdir /tmp/build
cp /src/dist/recipes/aur/PKGBUILD /src/dist/pingboard-*.tar.gz /tmp/build/
chown -R builder /tmp/build
cd /tmp/build
quiet su builder -c 'makepkg --syncdeps --noconfirm'
su builder -c 'makepkg --printsrcinfo' > /tmp/SRCINFO
mkdir -p /out/aur
cp PKGBUILD /out/aur/ && cp /tmp/SRCINFO /out/aur/.SRCINFO
cp pingboard-*.pkg.tar.zst /out/
namcap PKGBUILD pingboard-*.pkg.tar.zst || true
quiet pacman -U --noconfirm pingboard-*.pkg.tar.zst
pacman -Qi pingboard | grep -E '^(Version|Depends On|Optional)'
quiet pacman -S --noconfirm --needed python-pytest xorg-server-xvfb desktop-file-utils ttf-dejavu
sh /src/packaging/linux/test-installed.sh
