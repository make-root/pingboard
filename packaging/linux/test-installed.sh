#!/bin/sh
# Tests the installed package, not the source tree.
set -eu
cd /tmp
desktop-file-validate /usr/share/applications/pingboard.desktop
pingboard --version
printf '127.0.0.1 ping\n::ffff:127.0.0.1 dns\nlocalhost dns\nexample.com https\n' > ok.conf
pingboard --lang en --once --config ok.conf || [ $? -eq 1 ]
rm -rf t && mkdir t && cp -r /src/tests /src/pyproject.toml t/
python3 -c 'import pingboard; print(pingboard.__file__)'
cd t && LC_ALL=C.UTF-8 xvfb-run -a python3 -B -m pytest -q -o pythonpath= -p no:cacheprovider tests
