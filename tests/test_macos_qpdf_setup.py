import io
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import prepare_macos_qpdf as setup


def test_missing_runner_headers_fail_before_download(tmp_path, monkeypatch):
    monkeypatch.setattr(setup.urllib.request, 'urlopen', lambda *a, **k: pytest.fail('must not download'))
    with pytest.raises(RuntimeError, match='headers are missing'):
        setup.prepare(tmp_path / 'work', tmp_path / 'jpeg', tmp_path / 'env')
    assert not (tmp_path / 'env').exists()


def test_bad_source_checksum_fails_before_extract_or_build(tmp_path, monkeypatch):
    jpeg = tmp_path / 'jpeg/include'
    jpeg.mkdir(parents=True)
    (jpeg / 'jpeglib.h').write_text('synthetic header')
    monkeypatch.setattr(setup.urllib.request, 'urlopen', lambda *a, **k: io.BytesIO(b'wrong archive'))
    monkeypatch.setattr(setup.subprocess, 'run', lambda *a, **k: pytest.fail('must not build'))
    with pytest.raises(ValueError, match='checksum'):
        setup.prepare(tmp_path / 'work', jpeg.parent, tmp_path / 'env')
    assert not (tmp_path / 'env').exists()


def test_pinned_shared_library_build_avoids_brew_upgrade(tmp_path, monkeypatch):
    import hashlib
    import tarfile
    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode='w:gz') as tar:
        header = tarfile.TarInfo(f'qpdf-{setup.VERSION}/CMakeLists.txt')
        header.size = 0
        tar.addfile(header, io.BytesIO())
    data = archive.getvalue()
    monkeypatch.setattr(setup, 'SHA256', hashlib.sha256(data).hexdigest())
    monkeypatch.setattr(setup.urllib.request, 'urlopen', lambda *a, **k: io.BytesIO(data))
    jpeg = tmp_path / 'jpeg/include'
    jpeg.mkdir(parents=True)
    (jpeg / 'jpeglib.h').write_text('synthetic header')
    work = tmp_path / 'work'
    commands = []
    def run(command, **kwargs):
        commands.append(command)
        assert kwargs['check'] and 0 < kwargs['timeout'] <= 900
        if '--install' in command:
            include, lib = work / 'install/include/qpdf', work / 'install/lib'
            include.mkdir(parents=True, exist_ok=True)
            lib.mkdir(parents=True, exist_ok=True)
            (include / 'Constants.h').touch()
            (lib / 'libqpdf.dylib').touch()
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(setup.subprocess, 'run', run)
    setup.prepare(work, jpeg.parent, tmp_path / 'env')
    assert all(command[0] == 'cmake' for command in commands)
    assert '-DUSE_IMPLICIT_CRYPTO=OFF' in commands[1]
    assert '-DREQUIRE_CRYPTO_NATIVE=ON' in commands[1]
    assert commands[2][-4:] == ['--target', 'libqpdf', '--parallel', '3']
    assert 'CXXFLAGS=-I' in (tmp_path / 'env').read_text()
    assert '-Wl,-rpath,' in (tmp_path / 'env').read_text()
