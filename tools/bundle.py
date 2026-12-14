#!/usr/bin/env python3
"""Assemble the Windows release.

    python tools/bundle.py OUT

Run with the Python the release should carry, on Windows, with PySide6
installed. OUT gets _internal/: that Python's own files, unpacked as it
ships them, with the standard library compiled into one zip, the parts of
PySide6 the launcher uses, and the script. The exe (launcher/) goes beside
_internal/ as udpfsd-launcher.exe and starts
_internal\\pythonw.exe _internal\\udpfsd-launcher.py.

python3XY._pth makes that Python use only what is listed in it: no
PYTHONPATH, no user site-packages, nothing from another Python installed
on the machine.
"""
import os
import shutil
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Standard library packages the launcher never reaches.
SKIP = {'test', 'tests', 'idle_test', 'idlelib', 'turtledemo', 'ensurepip',
        'venv', 'lib2to3', 'tkinter', 'site-packages', '__pycache__'}

# What the script imports from PySide6, and the Qt DLLs behind it. Qt6Svg
# is for the SVG icon and image plugins.
PYSIDE_MODULES = {'QtCore', 'QtGui', 'QtWidgets', 'QtNetwork'}
QT_DLLS = {'Qt6Core', 'Qt6Gui', 'Qt6Widgets', 'Qt6Network', 'Qt6Svg'}
QT_PLUGINS = {'platforms': {'qwindows'}, 'styles': None, 'iconengines': None,
              'imageformats': None}
PYSIDE_DIRS = {'support'}


def keep(path):
    return not (set(os.path.normpath(path).split(os.sep)) & SKIP)


def pyside(site, dest):
    """PySide6 and shiboken6 from SITE into DEST, without the Qt modules,
    tools, QML, translations and headers the launcher does not use."""
    src = os.path.join(site, 'PySide6')
    out = os.path.join(dest, 'PySide6')
    os.makedirs(out)
    for name in os.listdir(src):
        path = os.path.join(src, name)
        stem, ext = os.path.splitext(name)
        ext = ext.lower()
        if os.path.isdir(path):
            if name in PYSIDE_DIRS:
                shutil.copytree(path, os.path.join(out, name),
                                ignore=shutil.ignore_patterns('__pycache__'))
        elif ext == '.py' \
                or ext == '.pyd' and stem in PYSIDE_MODULES \
                or ext == '.dll' and (stem in QT_DLLS or not stem.startswith('Qt')
                                      and stem not in ('opengl32sw', 'pyside6qml.abi3')):
            shutil.copy2(path, out)
    for kind, names in QT_PLUGINS.items():
        folder = os.path.join(src, 'plugins', kind)
        os.makedirs(os.path.join(out, 'plugins', kind))
        for name in os.listdir(folder):
            stem = os.path.splitext(name)[0]
            if name.endswith('.dll') and (names is None or stem in names) and stem != 'qpdf':
                shutil.copy2(os.path.join(folder, name), os.path.join(out, 'plugins', kind))
    shutil.copytree(os.path.join(site, 'shiboken6'), os.path.join(dest, 'shiboken6'),
                    ignore=shutil.ignore_patterns('__pycache__', 'include', 'lib', '*.lib'))


def main(argv):
    if len(argv) != 2 or sys.platform != 'win32':
        raise SystemExit(__doc__)
    home = sys.base_prefix
    tag = 'python%d%d' % sys.version_info[:2]
    internal = os.path.join(argv[1], '_internal')
    if os.path.exists(internal):
        shutil.rmtree(internal)
    os.makedirs(internal)

    # The interpreter, its DLL and the C runtime beside it.
    for name in os.listdir(home):
        if name.lower() in ('python.exe', 'pythonw.exe', 'license.txt') \
                or name.lower().endswith('.dll'):
            shutil.copy2(os.path.join(home, name), internal)

    # Extension modules and OpenSSL; not Tcl/Tk or the test modules.
    os.makedirs(os.path.join(internal, 'DLLs'))
    for name in os.listdir(os.path.join(home, 'DLLs')):
        low = name.lower()
        if low.endswith(('.pyd', '.dll')) and not low.startswith(('_test', '_tkinter', 'tcl', 'tk')):
            shutil.copy2(os.path.join(home, 'DLLs', name), os.path.join(internal, 'DLLs'))

    # The standard library, compiled into one zip that zipimport reads.
    lib = os.path.join(home, 'Lib')
    with zipfile.PyZipFile(os.path.join(internal, tag + '.zip'), 'w',
                           zipfile.ZIP_DEFLATED) as z:
        for name in sorted(os.listdir(lib)):
            path = os.path.join(lib, name)
            if not keep(path):
                continue
            if os.path.isdir(path) and os.path.exists(os.path.join(path, '__init__.py')):
                z.writepy(path, filterfunc=keep)
            elif name.endswith('.py'):
                z.writepy(path)

    import PySide6
    pyside(os.path.dirname(os.path.dirname(PySide6.__file__)),
           os.path.join(internal, 'Lib', 'site-packages'))

    with open(os.path.join(internal, tag + '._pth'), 'w', newline='\r\n') as fh:
        fh.write('%s.zip\n.\nDLLs\nLib\\site-packages\n' % tag)

    shutil.copy2(os.path.join(ROOT, 'udpfsd-launcher.py'), internal)

    files = sum(len(f) for _r, _d, f in os.walk(internal))
    size = sum(os.path.getsize(os.path.join(r, n)) for r, _d, f in os.walk(internal) for n in f)
    print('%s: %d files, %.1f MB, from %s' % (internal, files, size / 1e6, home))


if __name__ == '__main__':
    main(sys.argv)
