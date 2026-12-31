#!/bin/sh
# Tests the Homebrew formula in a container, with the archive from dist/:
#   docker run --rm -v "$PWD:/src:ro" homebrew/brew sh /src/packaging/linux/test-homebrew.sh
set -eu
export HOMEBREW_NO_ENV_HINTS=1 HOMEBREW_NO_ANALYTICS=1
brew update --quiet  # the image is older than the packages it downloads
brew tap-new --no-git local/pingboard > /dev/null
formula=$(brew --repository local/pingboard)/Formula/pingboard.rb
cp /src/dist/recipes/homebrew/pingboard.rb "$formula"
brew style "$formula"
cp /src/dist/pingboard-*.tar.gz /tmp/
# The release page does not exist yet, so the archive is taken from the disk.
sed -i -E 's|^  url "https://github.com.*/([^/]*)"|  url "file:///tmp/\1"|' "$formula"
brew install --quiet local/pingboard/pingboard
brew test local/pingboard/pingboard
pingboard --version
printf 'localhost dns\nexample.com https\n' > /tmp/ok.conf
pingboard --lang en --once --config /tmp/ok.conf
"$(brew --prefix pingboard)/libexec/bin/python" -c 'import tkinter; print("tkinter", tkinter.TkVersion)'
