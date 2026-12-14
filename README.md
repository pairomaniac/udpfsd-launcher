# udpfsd-launcher

A small GUI for [udpfsd](https://github.com/pcm720/udpfsd), the UDPFS server that lets a PS2
browse and load files from a folder on your PC over the network (`udpfs:/`).

Pick a folder, press **Start server**, open `udpfs:/` on the PS2. The status line shows this
PC's address and which PS2 has connected. Everything else is under **Advanced**, and the
**Help** tab explains each option.

Runs on Linux and Windows (Qt 6 / PySide6; native look on KDE Plasma, Wayland-ready).

## Windows

Download `udpfsd-launcher-windows-x64.zip` from
[Releases](../../releases), extract it anywhere and run `udpfsd-launcher.exe`.
`udpfsd.exe` is included. Allow it on *Private networks* when Windows asks.

## Linux

Needs Python 3 and PySide6 (Fedora: `sudo dnf install python3-pyside6`), plus `udpfsd`
from its [releases](https://github.com/pcm720/udpfsd/releases).

```bash
install -Dm755 udpfsd ~/.local/bin/udpfsd
install -Dm755 udpfsd-launcher.py ~/.local/bin/udpfsd-launcher
install -Dm644 packaging/udpfsd-launcher.desktop ~/.local/share/applications/udpfsd-launcher.desktop
update-desktop-database ~/.local/share/applications
```

The launcher finds `udpfsd` on `PATH`, next to itself, or in `~/.local/bin`.

## Building

CI (`.github/workflows/build.yml`) smoke-tests the launcher on Linux and builds the Windows
package with PyInstaller on every push. Pushing a `v*` tag publishes a release.
The bundled udpfsd version is set by `UDPFSD_VERSION` in the workflow.

## License

MIT, see `LICENSE`. The Windows package bundles udpfsd, which is © Ivan V (pcm720) under the
BSD 2-Clause license (`LICENSE-udpfsd.txt`).
