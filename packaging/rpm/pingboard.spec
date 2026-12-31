Name:           pingboard
Version:        @VERSION@
Release:        1%{?dist}
Summary:        Host monitor with console and graphical interfaces
License:        GPL-3.0-or-later
URL:            @URL@
Source0:        %{url}/releases/download/v%{version}/%{name}-%{version}.tar.gz
BuildArch:      noarch
BuildRequires:  python3-devel >= 3.12
BuildRequires:  desktop-file-utils
Requires:       iputils
Requires:       hicolor-icon-theme
Recommends:     python3-tkinter
Recommends:     (python3-pystray if gtk3)
Recommends:     (libayatana-appindicator-gtk3 if gtk3)
Recommends:     libnotify
Suggests:       tmux
Recommends:     (pipewire-utils or pulseaudio-utils or alsa-utils)

%description
Watches network hosts with ping, HTTP/HTTPS, TCP port and DNS checks and shows
them as a list that is configured in a plain text file. The graphical interface
needs python3-tkinter.

%prep
%autosetup

%generate_buildrequires
%pyproject_buildrequires

%build
%pyproject_wheel

%install
%pyproject_install
%pyproject_save_files pingboard
desktop-file-install --dir=%{buildroot}%{_datadir}/applications packaging/linux/pingboard.desktop
install -Dpm644 packaging/linux/pingboard.svg \
    %{buildroot}%{_datadir}/icons/hicolor/scalable/apps/pingboard.svg

%check
%py3_check_import pingboard.cli pingboard.tui

%files -f %{pyproject_files}
%license LICENSE
%doc README.md
%{_bindir}/pingboard
%{_bindir}/pingboard-gui
%{_datadir}/applications/pingboard.desktop
%{_datadir}/icons/hicolor/scalable/apps/pingboard.svg

%changelog
* @RPMDATE@ mk_root - @VERSION@-1
- Release @VERSION@
