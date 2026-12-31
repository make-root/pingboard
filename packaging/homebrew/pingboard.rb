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
  end

  test do
    (testpath/"test.conf").write "127.0.0.1 dns\noops\n"
    assert_match "oops", shell_output("#{bin}/pingboard --once --config test.conf", 2)
    assert_match version.to_s, shell_output("#{bin}/pingboard --version")
  end
end
