#!/usr/bin/env python3
"""
udpfsd-launcher - simple Qt6 GUI to start/stop pcm720's udpfsd (Go) server,
so a PS2 can browse/play games from a folder on this PC over the network.

Native on Wayland, picks up Breeze under KDE Plasma.
Uses the Go udpfsd command-line flags (single dash, e.g. -fsroot).
Settings: ~/.config/udpfsd-launcher/udpfsd-launcher.conf

Requires PySide6:  sudo dnf install python3-pyside6   (Windows: pip install PySide6)
Runs on Linux and Windows. udpfsd / udpfsd.exe is looked up on PATH, next to this
script, then in ~/.local/bin.
"""

import codecs
import os
import ipaddress
import re
import shutil
import signal
import sys
from pathlib import Path

from PySide6.QtCore import QProcess, QSettings, Qt, QTimer
from PySide6.QtGui import QFont, QFontDatabase, QTextCursor
from PySide6.QtNetwork import QAbstractSocket, QNetworkInterface
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QFormLayout, QFrame,
    QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit,
    QPushButton, QSpinBox, QTabWidget, QTextBrowser, QToolButton,
    QVBoxLayout, QWidget,
)

# Stamped by the build from the tag; see .github/workflows/build.yml.
VERSION = "dev"

# Binary to run. Bare name is resolved via PATH, then ~/.local/bin.
UDPFSD_CMD = "udpfsd"

DEFAULT_PORT = 62966
DEFAULT_CACHE = 32
DEFAULT_METRICS_PERIOD = "10s"
STOP_GRACE_MS = 5000
LOG_MAX_LINES = 5000
IS_WINDOWS = sys.platform == "win32"
# Folder the launcher lives in. In the Windows build the script is in _internal,
# and udpfsd.exe goes beside udpfsd-launcher.exe one level up.
SCRIPT_DIR = Path(__file__).resolve().parent
if SCRIPT_DIR.name == "_internal":
    SCRIPT_DIR = SCRIPT_DIR.parent
PEER_RE = re.compile(r"\[(\d+\.\d+\.\d+\.\d+):\d+\]")

HELP_HTML = f"""
<h2>Quick start</h2>
<ol>
<li><b>Pick your games folder</b> &ndash; click <i>Browse&hellip;</i> and choose the folder with your PS2 games.</li>
<li><b>Click <i>Start server</i>.</b> The status line shows <i>Running</i> and this PC's address.</li>
<li><b>On the PS2</b>, open <tt>udpfs:/</tt> in your file browser or game loader.
    When the PS2 connects, the status line shows <i>PS2 connected: &lt;its address&gt;</i>.</li>
<li>When done, click <i>Stop server</i> or close the window.</li>
</ol>

<h2>Before the first time</h2>
<ul>
<li><b>Same network.</b> PS2 and PC must be in the same network, e.g. PC
    <tt>192.168.1.10</tt>, PS2 <tt>192.168.1.21</tt>.</li>
<li><b>Firewall.</b> If the PS2 never shows up as connected, allow UDP port {DEFAULT_PORT}:<br>
    Linux (firewalld): <tt>sudo firewall-cmd --permanent --add-port={DEFAULT_PORT}/udp &amp;&amp; sudo firewall-cmd --reload</tt><br>
    Windows: allow <tt>udpfsd.exe</tt> on <i>Private networks</i> when Windows asks on the first start,
    and make sure the PC's network is set to Private.</li>
</ul>

<h2>What the options mean</h2>
<ul>
<li><b>Games folder</b> &ndash; everything inside it is visible to the PS2 as <tt>udpfs:/</tt>.</li>
<li><b>Allow PS2 to write here</b> &ndash; needed only to copy files <i>from</i> the PS2 to this PC,
    or to delete/rename files here from the PS2. Leave off otherwise.</li>
<li><b>Detailed log</b> &ndash; logs every request and the transfer speed. Use when something isn't working.</li>
<li><b>Advanced</b> &ndash; normally leave alone. Hover over any option for an explanation.</li>
</ul>

<h2>Something isn't working?</h2>
<ul>
<li><b>"udpfsd wasn't found"</b> &ndash; put <tt>udpfsd</tt> (Windows: <tt>udpfsd.exe</tt>) next to this
    launcher, in <tt>~/.local/bin</tt>, or anywhere on PATH.</li>
<li><b>Status never says "PS2 connected"</b> &ndash; the PS2 isn't reaching this PC: check
    that both are in the same network, and the firewall rule above.</li>
<li><b>Several addresses in the status line</b> &ndash; this PC has more than one network card.
    Put the one the PS2 is on into <i>Advanced &rarr; Bind address</i>.</li>
<li><b>Copying is slow</b> &ndash; the PS2's network is slow by nature. For many or large games,
    connecting the drive to the PC is much faster.</li>
</ul>
"""

TIPS = {
    "folder": "The folder the PS2 will see as udpfs:/ - usually your PS2 games folder.",
    "start": "Starts or stops the server. The PS2 can only connect while it is running.",
    "allow_write": "Lets the PS2 add, change and delete files in the games folder. Needed only for copying from the PS2 to this PC.",
    "diag": "Shows extra details and transfer speeds in the log. Use when troubleshooting.",
    "bdpath": "Serve a whole disk image or drive instead of (or as well as) a folder. Leave empty normally.",
    "sector": "Block size of the disk image above. Leave at 512 unless you know otherwise.",
    "port": f"Port the PS2 uses to find this server. Leave at {DEFAULT_PORT} unless the PS2 side is set differently.",
    "bind": "Which network card to use, e.g. 192.168.1.5. Empty = all. Add :port (192.168.1.5:62967) "
            "for a fixed data port, which makes firewall rules easier.",
    "peer_timeout": "How long an idle PS2 stays connected before the server forgets it, e.g. 30m or 1h. Empty = 1h.",
    "compress": "Lets the PS2 open compressed .cso/.zso games as if they were normal .iso files.",
    "cache": "How many decompressed chunks to keep in memory per file. Default 32 is fine.",
    "metrics_period": f"How often the detailed log prints transfer speed, e.g. 5s or 1m. Empty = {DEFAULT_METRICS_PERIOD}.",
}


def resolve_cmd(cmd):
    """Return an absolute path to the binary, or None."""
    p = Path(cmd).expanduser()
    if p.is_absolute():
        return str(p) if p.is_file() else None
    found = shutil.which(cmd)
    if found:
        return found
    names = [cmd + ".exe", cmd] if IS_WINDOWS else [cmd]
    for folder in (SCRIPT_DIR, Path.home() / ".local/bin"):
        for n in names:
            if (folder / n).is_file():
                return str(folder / n)
    return None


def local_ipv4s():
    """Non-loopback IPv4 addresses of this PC."""
    out = []
    for a in QNetworkInterface.allAddresses():
        if a.protocol() == QAbstractSocket.NetworkLayerProtocol.IPv4Protocol and not a.isLoopback():
            out.append(a.toString())
    return out


class Launcher(QWidget):
    def __init__(self):
        super().__init__()
        self.settings = QSettings("udpfsd-launcher", "udpfsd-launcher")
        self.proc = None
        self.decoder = None
        self.peers = []  # PS2 addresses seen this run
        self.force_quit = False  # skip the quit dialog (Ctrl+C in terminal)
        self.kill_timer = QTimer(self, singleShot=True, interval=STOP_GRACE_MS)
        self.kill_timer.timeout.connect(self._force_kill)

        self.setWindowTitle(f"PS2 udpfs server {VERSION}")
        self.setMinimumSize(600, 560)
        self._build_ui()
        self._load_settings()
        self._sync_enabled()
        self._set_running(False)

    # ---------------- UI ----------------
    def _build_ui(self):
        root = QVBoxLayout(self)

        # Step 1: folder
        root.addWidget(self._heading("1. Games folder"))
        self.fsroot = QLineEdit(placeholderText="Click Browse… and pick your PS2 games folder")
        self.fsroot.setToolTip(TIPS["folder"])
        root.addWidget(self._with_button(self.fsroot, self._pick_dir))

        # Step 2: start
        root.addWidget(self._heading("2. Start the server"))
        self.toggle_btn = QPushButton()
        self.toggle_btn.setMinimumHeight(44)
        f = self.toggle_btn.font()
        f.setPointSizeF(f.pointSizeF() * 1.2)
        f.setBold(True)
        self.toggle_btn.setFont(f)
        self.toggle_btn.setToolTip(TIPS["start"])
        self.toggle_btn.clicked.connect(self._toggle)
        root.addWidget(self.toggle_btn)

        self.status = QLabel(wordWrap=True, textFormat=Qt.TextFormat.RichText)
        root.addWidget(self.status)

        # Step 3: hint
        root.addWidget(self._heading("3. On the PS2"))
        root.addWidget(QLabel("Open <b>udpfs:/</b> in your PS2 file browser or game loader",
                              textFormat=Qt.TextFormat.RichText))

        # Simple options
        row = QHBoxLayout()
        self.allow_write = QCheckBox("Allow PS2 to write here")
        self.allow_write.setToolTip(TIPS["allow_write"])
        self.diag = QCheckBox("Detailed log (troubleshooting)")
        self.diag.setToolTip(TIPS["diag"])
        row.addWidget(self.allow_write)
        row.addWidget(self.diag)
        row.addStretch()
        root.addLayout(row)

        # Advanced (collapsible)
        self.adv_btn = QToolButton(text="Advanced", checkable=True)
        self.adv_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.adv_btn.setAutoRaise(True)
        self.adv_btn.toggled.connect(self._on_adv_toggled)
        root.addWidget(self.adv_btn)
        self.adv = QGroupBox()
        root.addWidget(self.adv)
        f = QFormLayout(self.adv)

        self.bdpath = QLineEdit(placeholderText="empty = not used")
        self.bdpath.setToolTip(TIPS["bdpath"])
        self.bdpath.textChanged.connect(self._sync_enabled)
        f.addRow("Disk image / drive:", self._with_button(self.bdpath, self._pick_file))
        self.sector = QComboBox()
        self.sector.addItems(["512", "2048", "4096"])
        self.sector.setToolTip(TIPS["sector"])
        f.addRow("Sector size:", self.sector)

        self.port = QSpinBox(minimum=1, maximum=65535, value=DEFAULT_PORT)
        self.port.setToolTip(TIPS["port"])
        f.addRow("Discovery port:", self.port)
        self.bind = QLineEdit(placeholderText="empty = all network cards, any data port")
        self.bind.setToolTip(TIPS["bind"])
        f.addRow("Bind address / data port:", self.bind)
        self.peer_timeout = QLineEdit(placeholderText="1h")
        self.peer_timeout.setToolTip(TIPS["peer_timeout"])
        f.addRow("Idle PS2 timeout:", self.peer_timeout)

        self.compress = QCheckBox("Open .cso / .zso as .iso")
        self.compress.setChecked(True)
        self.compress.setToolTip(TIPS["compress"])
        self.compress.toggled.connect(self._sync_enabled)
        f.addRow("Compressed games:", self.compress)
        self.cache = QSpinBox(minimum=1, maximum=100000, value=DEFAULT_CACHE)
        self.cache.setToolTip(TIPS["cache"])
        f.addRow("Decompression cache:", self.cache)
        self.metrics_period = QLineEdit(placeholderText=DEFAULT_METRICS_PERIOD)
        self.metrics_period.setToolTip(TIPS["metrics_period"])
        f.addRow("Speed report every:", self.metrics_period)

        # Log / Help tabs
        self.tabs = QTabWidget()
        log_page = QWidget()
        lv = QVBoxLayout(log_page)
        lv.setContentsMargins(0, 0, 0, 0)
        self.log = QPlainTextEdit(readOnly=True)
        self.log.setMaximumBlockCount(LOG_MAX_LINES)
        self.log.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        lv.addWidget(self.log)
        clear = QPushButton("Clear log")
        clear.clicked.connect(self.log.clear)
        lv.addWidget(clear, alignment=Qt.AlignmentFlag.AlignRight)
        self.tabs.addTab(log_page, "Log")
        helpview = QTextBrowser(openExternalLinks=True)
        helpview.setHtml(HELP_HTML)
        self.tabs.addTab(helpview, "Help")
        root.addWidget(self.tabs, 1)

    def _heading(self, text):
        l = QLabel(text)
        f = l.font()
        f.setBold(True)
        l.setFont(f)
        return l

    def _with_button(self, edit, slot):
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        b = QPushButton("Browse…")
        b.clicked.connect(slot)
        h.addWidget(edit, 1)
        h.addWidget(b)
        return w

    def _on_adv_toggled(self, on):
        self.adv.setVisible(on)
        self.adv_btn.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow)

    def _pick_dir(self):
        d = QFileDialog.getExistingDirectory(self, "Pick your PS2 games folder",
                                             self.fsroot.text() or str(Path.home()))
        if d:
            self.fsroot.setText(d)

    def _pick_file(self):
        f, _ = QFileDialog.getOpenFileName(self, "Disk image / drive", self.bdpath.text() or ("/dev" if not IS_WINDOWS else str(Path.home())))
        if f:
            self.bdpath.setText(f)

    def _sync_enabled(self):
        self.sector.setEnabled(bool(self.bdpath.text().strip()))
        self.cache.setEnabled(self.compress.isChecked())

    def _set_running(self, running):
        self.toggle_btn.setText("Stop server" if running else "Start server")
        for w in (self.fsroot.parentWidget(), self.allow_write, self.diag, self.adv):
            w.setEnabled(not running)
        if running:
            self._update_status()
        else:
            self.status.setText("<span style='color: palette(mid);'>● Stopped</span>")

    def _update_status(self):
        bind_ip = self.bind.text().strip().rpartition(":")[0] if ":" in self.bind.text() else self.bind.text().strip()
        ips = [bind_ip] if bind_ip and bind_ip != "0.0.0.0" else local_ipv4s()
        where = ", ".join(f"<b>{ip}</b>" for ip in ips) if ips else "<i>no network address found</i>"
        lines = [f"<span style='color: palette(link);'>● Running</span> &nbsp;This PC: {where}"]
        if len(ips) > 1:
            lines.append("<i>Several network cards &ndash; if the PS2 can't connect, set the right one in "
                         "Advanced → Bind address.</i>")
        if self.peers:
            lines.append("PS2 connected: " + ", ".join(f"<b>{p}</b>" for p in self.peers))
        else:
            lines.append("Waiting for the PS2&hellip; (open <b>udpfs:/</b> on the PS2)")
        self.status.setText("<br>".join(lines))

    def _append(self, text):
        self.log.moveCursor(QTextCursor.MoveOperation.End)
        self.log.insertPlainText(text)
        self.log.moveCursor(QTextCursor.MoveOperation.End)

    def _note(self, msg):
        self._append(f"[launcher] {msg}\n")

    def _complain(self, msg):
        self._note(msg)
        QMessageBox.warning(self, "Can't start", msg)

    # ---------------- args ----------------
    def _build_args(self):
        fsroot = self.fsroot.text().strip()
        bdpath = self.bdpath.text().strip()
        if not fsroot and not bdpath:
            return None, "Pick your games folder first (step 1)."
        if fsroot and not Path(fsroot).expanduser().is_dir():
            return None, f"The games folder doesn't exist:\n{fsroot}"
        if bdpath and not Path(bdpath).expanduser().exists():
            return None, f"The disk image / drive doesn't exist:\n{bdpath}"

        args = []
        if fsroot:
            args += ["-fsroot", str(Path(fsroot).expanduser())]
        if bdpath:
            args += ["-bdpath", str(Path(bdpath).expanduser())]
            args += ["-sector-size", self.sector.currentText()]

        args += ["-port", str(self.port.value())]

        bind = self.bind.text().strip()
        if bind:
            host, sep, port = bind.rpartition(":") if ":" in bind else (bind, "", "")
            try:
                ipaddress.IPv4Address(host)
            except ValueError:
                return None, f"Bind address must look like 192.168.1.5 or 192.168.1.5:62967\n(got: {bind})"
            if sep and not (port.isdigit() and 0 <= int(port) <= 65535):
                return None, f"Bad data port in bind address: {bind}"
            args += ["-bind", bind if sep else f"{bind}:0"]

        if self.peer_timeout.text().strip():
            args += ["-peer-timeout", self.peer_timeout.text().strip()]
        if not self.allow_write.isChecked():
            args.append("-ro")
        if self.compress.isChecked():
            if self.cache.value() != DEFAULT_CACHE:
                args += ["-compression-cache-size", str(self.cache.value())]
        else:
            args.append("-no-compression")
        if self.diag.isChecked():
            args += ["-verbose", "-metrics",
                     "-metrics-period", self.metrics_period.text().strip() or DEFAULT_METRICS_PERIOD]
        return args, None

    # ---------------- process ----------------
    def _toggle(self):
        self.stop() if self.proc is not None else self.start()

    def start(self):
        if self.proc is not None:
            return
        cmd = resolve_cmd(UDPFSD_CMD)
        if not cmd:
            self._complain(f"The '{UDPFSD_CMD}' program wasn't found.\n"
                           "Put it next to this launcher or on PATH (see the Help tab).")
            return
        args, err = self._build_args()
        if err:
            self._complain(err)
            return

        self._save_settings()
        self.peers = []
        self.tabs.setCurrentIndex(0)
        self._note(f"starting: {cmd} {' '.join(args)}")
        self.decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.proc.readyReadStandardOutput.connect(self._on_output)
        self.proc.finished.connect(self._on_finished)
        self.proc.errorOccurred.connect(self._on_error)
        self.proc.start(cmd, args)
        self._set_running(True)

    def stop(self):
        if self.proc is None:
            return
        self._note("stopping")
        self.toggle_btn.setEnabled(False)
        if IS_WINDOWS:
            self.proc.kill()  # console programs don't react to terminate() on Windows
        else:
            self.proc.terminate()
            self.kill_timer.start()

    def _force_kill(self):
        if self.proc is not None:
            self._note("server didn't stop in time, forcing it")
            self.proc.kill()

    def _on_output(self):
        text = self.decoder.decode(bytes(self.proc.readAllStandardOutput()))
        self._append(text)
        new = [ip for ip in PEER_RE.findall(text) if ip not in self.peers]
        if new:
            for ip in dict.fromkeys(new):
                self.peers.append(ip)
                self._note(f"PS2 connected from {ip}")
            self._update_status()

    def _on_error(self, err):
        if err == QProcess.ProcessError.FailedToStart:
            self._note(f"failed to start: {self.proc.errorString()}")
            self._cleanup()

    def _on_finished(self, code, status):
        self._append(self.decoder.decode(b"", final=True))
        if status == QProcess.ExitStatus.CrashExit:
            self._note("server stopped (killed)")
        elif code == 0:
            self._note("server stopped")
        else:
            self._note(f"server exited with error (code {code}) - see the messages above")
        self._cleanup()

    def _cleanup(self):
        self.kill_timer.stop()
        if self.proc is not None:
            self.proc.deleteLater()
        self.proc = None
        self.toggle_btn.setEnabled(True)
        self._set_running(False)

    # ---------------- settings ----------------
    def _load_settings(self):
        s = self.settings
        self.fsroot.setText(s.value("root_dir", "", str))
        self.bdpath.setText(s.value("block_device", "", str))
        self.sector.setCurrentText(str(s.value("sector_size", 512, int)))
        self.port.setValue(s.value("port", DEFAULT_PORT, int))
        self.bind.setText(s.value("bind", "", str))
        self.peer_timeout.setText(s.value("peer_timeout", "", str))
        self.allow_write.setChecked(not s.value("read_only", True, bool))
        self.compress.setChecked(s.value("compress", True, bool))
        self.cache.setValue(s.value("cache", DEFAULT_CACHE, int))
        self.diag.setChecked(s.value("diagnostics", False, bool))
        self.metrics_period.setText(s.value("metrics_period", "", str))
        adv = s.value("advanced_open", False, bool)
        self.adv_btn.setChecked(adv)
        self._on_adv_toggled(adv)
        geom = s.value("geometry")
        if geom is not None:
            self.restoreGeometry(geom)

    def _save_settings(self):
        s = self.settings
        s.setValue("root_dir", self.fsroot.text().strip())
        s.setValue("block_device", self.bdpath.text().strip())
        s.setValue("sector_size", int(self.sector.currentText()))
        s.setValue("port", self.port.value())
        s.setValue("bind", self.bind.text().strip())
        s.setValue("peer_timeout", self.peer_timeout.text().strip())
        s.setValue("read_only", not self.allow_write.isChecked())
        s.setValue("compress", self.compress.isChecked())
        s.setValue("cache", self.cache.value())
        s.setValue("diagnostics", self.diag.isChecked())
        s.setValue("metrics_period", self.metrics_period.text().strip())
        s.setValue("advanced_open", self.adv_btn.isChecked())
        s.setValue("geometry", self.saveGeometry())

    def closeEvent(self, event):
        if not self.force_quit and self.proc is not None:
            reply = QMessageBox.question(
                self, "Quit", "The server is running. Stop it and quit?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        self._save_settings()
        if self.proc is not None:
            if IS_WINDOWS:
                self.proc.kill()
            else:
                self.proc.terminate()
            if not self.proc.waitForFinished(STOP_GRACE_MS):
                self.proc.kill()
                self.proc.waitForFinished(1000)
        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("udpfsd-launcher")
    app.setDesktopFileName("udpfsd-launcher")
    w = Launcher()

    def on_sigint(*_):
        w.force_quit = True
        w.close()

    signal.signal(signal.SIGINT, on_sigint)
    tick = QTimer(interval=250)  # lets Python handle Ctrl+C while Qt runs
    tick.timeout.connect(lambda: None)
    tick.start()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
