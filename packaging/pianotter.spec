# Built by tools/build_rpm.sh, which passes the version.
%global debug_package %{nil}
%global _build_id_links none
# compiled below, vendor/ is not in Python's search path
%global __brp_python_bytecompile %{nil}

Name:           pianotter
Version:        %{pianotter_version}
Release:        %{pianotter_release}
Summary:        Terminal user interface for the Pandora client pianobar
# vendor/ is MIT, BSD (pygments) and PSF (typing_extensions), pianobar is MIT
# and contains parts of FFmpeg (LGPL)
License:        GPL-3.0-only AND MIT AND BSD-2-Clause AND PSF-2.0 AND LGPL-2.1-or-later
Source0:        %{name}-%{version}.tar.gz
# contains a compiled pianobar
ExclusiveArch:  x86_64
BuildRequires:  python3
Requires:       python3 >= 3.10
# decodes album art, a generated cover is shown without it
Recommends:     (python3-pillow or python3-Pillow or ImageMagick or ffmpeg-free)

%description
Pianotter is a terminal user interface for pianobar, the console client for
Pandora. It shows album art, stations, the upcoming songs and a history, and
includes a pianobar that supports seeking.

%prep
%autosetup

%build

%install
dest=%{buildroot}%{_libdir}/%{name}
install -d "$dest" %{buildroot}%{_bindir}
cp -pr pianotter vendor pianotter.py "$dest"
python3 -m compileall -q -s %{buildroot} "$dest"
cat > %{buildroot}%{_bindir}/%{name} <<'EOF'
#!/bin/sh
exec /usr/bin/python3 %{_libdir}/%{name}/pianotter.py "$@"
EOF
chmod 755 %{buildroot}%{_bindir}/%{name}

%check
%{buildroot}%{_libdir}/%{name}/pianotter.py --version

%files
# do not inherit directory permissions from the build machine
%defattr(-,root,root,0755)
%license LICENSE pianotter/bin/COPYING.*
%doc README.md
%{_bindir}/%{name}
%{_libdir}/%{name}
