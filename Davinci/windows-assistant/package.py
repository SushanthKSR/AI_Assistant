"""Build a portable source archive without credentials, browser data, or caches."""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parent
FILES = [
    'README.md', '.gitignore', 'serve.py', 'provider.py', 'package.py',
    'workspace.html', 'workspace.css', 'workspace.mjs', 'voice.mjs', 'developer-core.mjs', 'drawing.mjs',
    'index.html', 'style.css', 'app.mjs', 'core.mjs', 'start.command', 'start.bat',
    'tests/core.test.mjs', 'tests/developer.test.mjs', 'tests/voice.test.mjs', 'tests/test_server.py',
]

def main():
    target = ROOT / 'dist' / 'northstar-developer-workspace.zip'
    target.parent.mkdir(exist_ok=True)
    with ZipFile(target, 'w', ZIP_DEFLATED) as archive:
        for name in FILES:
            archive.write(ROOT / name, 'northstar/' + name)
    with ZipFile(target) as archive:
        assert archive.testzip() is None
        assert set(archive.namelist()) == {'northstar/' + name for name in FILES}
    print(f'{target}\n{len(FILES)} files · {target.stat().st_size:,} bytes')

if __name__ == '__main__':
    main()
