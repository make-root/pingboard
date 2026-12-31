cask "pingboard" do
  arch arm: "arm64", intel: "x86_64"

  version "@VERSION@"
  sha256 arm:   "@SHA256_ARM@",
         intel: "@SHA256_INTEL@"

  url "@URL@/releases/download/v#{version}/pingboard-#{version}-macos-#{arch}.zip"
  name "pingboard"
  desc "Host monitor with console and graphical interfaces"
  homepage "@URL@"

  app "pingboard.app"
  binary "#{appdir}/pingboard.app/Contents/MacOS/pingboard"

  # The entry for starting with the system removes itself at the next login.
  uninstall quit: "local.pingboard"

  zap trash: [
    "~/.config/pingboard",
    "~/Library/LaunchAgents/local.pingboard.plist",
  ]

  caveats <<~EOS
    pingboard is not signed. After the first start macOS blocks it: allow it in
      System Settings > Privacy & Security > Open Anyway
  EOS
end
