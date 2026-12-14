# udpfsd-launcher

A GUI for [udpfsd](https://github.com/pcm720/udpfsd), the server that lets a PS2 load games
from a folder on your PC over the network (`udpfs:/`). udpfsd is not included: get it from
its [releases](https://github.com/pcm720/udpfsd/releases).

Pick a folder, press **Start server**, open `udpfs:/` on the PS2. The other options are
under **Advanced** and explained in the **Help** tab. Linux and Windows.

<p align="center">
  <img src="assets/readme/launcher-window.png" alt="The launcher window" width="480" />
</p>

## Windows

Download `udpfsd-launcher-*-win.zip` from [Releases](../../releases), unzip it and put
`udpfsd.exe` next to `udpfsd-launcher.exe`. Allow `udpfsd.exe` on *Private networks* when
Windows asks.

## Linux

Needs Python 3 and PySide6 (Fedora: `sudo dnf install python3-pyside6`). Download
`udpfsd-launcher-*-python.zip` from [Releases](../../releases) and unzip it next to `udpfsd`.

```bash
install -Dm755 udpfsd ~/.local/bin/udpfsd
install -Dm755 udpfsd-launcher-*.py ~/.local/bin/udpfsd-launcher
install -Dm644 udpfsd-launcher.desktop ~/.local/share/applications/udpfsd-launcher.desktop
update-desktop-database ~/.local/share/applications
```

The launcher looks for `udpfsd` on `PATH`, next to itself, then in `~/.local/bin`.

## Building

CI bundles the script with Python and PySide6 in `_internal/`, next to a small exe from
`launcher/` that starts it. No PyInstaller. A `v*` tag signs the exe and publishes
`-win.zip` and `-python.zip` as a release.

## License

MIT
