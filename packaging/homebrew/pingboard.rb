class Pingboard < Formula
  include Language::Python::Virtualenv

  desc "Host monitor (ping, HTTP/HTTPS, port, DNS) with console and graphical interfaces"
  homepage "@URL@"
  url "@URL@/releases/download/v@VERSION@/pingboard-@VERSION@.tar.gz"
  sha256 "@SHA256@"
  license "GPL-3.0-or-later"

  depends_on "python-tk@3.14"
  depends_on "python@3.14"

  on_linux do
    depends_on "iputils"
  end

  resource "truststore" do
    url "https://files.pythonhosted.org/packages/ee/9f/c5201d42a484c061e528825fc8e2d565f5abd50a4ced6fb7d29c4ec99b2b/truststore-0.10.5.tar.gz"
    sha256 "30d36967ccaded5cbb38d602c433f53600036c79d502f4533a49b60a03bbefcd"
  end

  def install
    virtualenv_install_with_resources
    return unless OS.mac?

    # The app is a small program that runs Python inside its own bundle. With a script
    # instead, macOS would show the name and the icon of Python.
    (buildpath/"launcher.c").write <<~C
      #include <Python.h>

      int main(int argc, char **argv) {
          PyConfig config;
          PyConfig_InitPythonConfig(&config);
          config.parse_argv = 0;
          PyStatus status = PyConfig_SetBytesString(&config, &config.executable, PYTHON);
          if (!PyStatus_Exception(status)) status = PyConfig_SetBytesArgv(&config, argc, argv);
          if (!PyStatus_Exception(status)) status = Py_InitializeFromConfig(&config);
          PyConfig_Clear(&config);
          if (PyStatus_Exception(status)) Py_ExitStatusException(status);
          return PyRun_SimpleString("import sys; from pingboard.cli import main_gui; sys.exit(main_gui())") != 0;
      }
    C
    (buildpath/"Info.plist").write <<~XML
      <?xml version="1.0" encoding="UTF-8"?>
      <!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
      <plist version="1.0">
      <dict>
        <key>CFBundleName</key><string>pingboard</string>
        <key>CFBundleExecutable</key><string>pingboard</string>
        <key>CFBundleIdentifier</key><string>local.pingboard</string>
        <key>CFBundleIconFile</key><string>pingboard</string>
        <key>CFBundlePackageType</key><string>APPL</string>
        <key>CFBundleShortVersionString</key><string>#{version}</string>
        <key>NSHighResolutionCapable</key><true/>
      </dict>
      </plist>
    XML
    app = prefix/"pingboard.app"
    (app/"Contents").install "Info.plist"
    (app/"Contents/Resources").install "packaging/app/pingboard.icns"
    (app/"Contents/MacOS").mkpath
    config = formula_opt_bin("python@3.14")/"python3.14-config"
    flags = Utils.safe_popen_read(config, "--embed", "--cflags", "--ldflags").split
    # The opt paths stay the same after an upgrade, so a copy of the app goes on working.
    system ENV.cc, "launcher.c", "-DPYTHON=\"#{opt_libexec}/bin/python\"", *flags, "-g0",
           "-o", app/"Contents/MacOS/pingboard"
    system "codesign", "--force", "--sign", "-", app
  end

  def caveats
    on_macos do
      <<~EOS
        To have pingboard among the applications, copy it there once:
          cp -R #{opt_prefix}/pingboard.app /Applications/
      EOS
    end
  end

  test do
    (testpath/"test.conf").write "127.0.0.1 dns\noops\n"
    assert_match "oops", shell_output("#{bin}/pingboard --once --config test.conf", 2)
    assert_match version.to_s, shell_output("#{bin}/pingboard --version")
  end
end
