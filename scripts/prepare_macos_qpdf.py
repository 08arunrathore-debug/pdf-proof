"""Build pinned qpdf with hosted macOS tools, avoiding Homebrew source upgrades.

CI-only setup: network is used here, never during a PDF scan. Existing CMake,
compiler, zlib and Homebrew jpeg-turbo are required. No system packages change.
"""
import hashlib
import os
import sys
from pathlib import Path
import subprocess
import tarfile
import urllib.request

VERSION = '12.4.3'
SHA256 = 'c65364f01a47bdbbe3347288fcb47974138192b780827ef815fc677429733563'
URL = f'https://github.com/qpdf/qpdf/releases/download/v{VERSION}/qpdf-{VERSION}.tar.gz'


def prepare(work, jpeg_prefix, env_file):
    work, jpeg_prefix, env_file = Path(work).resolve(), Path(jpeg_prefix).resolve(), Path(env_file)
    if not (jpeg_prefix / 'include/jpeglib.h').is_file():
        raise RuntimeError('Hosted runner jpeg-turbo development headers are missing')
    work.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(URL, timeout=90) as response:
        data = response.read(64 * 1024 * 1024 + 1)
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError('qpdf source checksum mismatch')
    archive = work / 'qpdf.tar.gz'
    archive.write_bytes(data)
    with tarfile.open(archive) as contents:
        contents.extractall(work, filter='data')
    source, build, prefix = work / f'qpdf-{VERSION}', work / 'build', work / 'install'
    subprocess.run(['cmake', '--version'], check=True, timeout=30)
    subprocess.run(['cmake', '-S', str(source), '-B', str(build),
                    '-DCMAKE_BUILD_TYPE=Release', f'-DCMAKE_INSTALL_PREFIX={prefix}',
                    f'-DCMAKE_PREFIX_PATH={jpeg_prefix}', '-DBUILD_STATIC_LIBS=OFF',
                    '-DBUILD_DOC=OFF', '-DINSTALL_MANUAL=OFF', '-DINSTALL_EXAMPLES=OFF',
                    '-DUSE_IMPLICIT_CRYPTO=OFF', '-DREQUIRE_CRYPTO_NATIVE=ON'],
                   check=True, timeout=120)
    subprocess.run(['cmake', '--build', str(build), '--target', 'libqpdf', '--parallel', '3'],
                   check=True, timeout=900)
    for component in ('lib', 'dev'):
        subprocess.run(['cmake', '--install', str(build), '--component', component],
                       check=True, timeout=60)
    if not (prefix / 'include/qpdf/Constants.h').is_file():
        raise RuntimeError('qpdf development headers were not installed')
    if not (prefix / 'lib/libqpdf.dylib').is_file():
        raise RuntimeError('qpdf macOS shared library was not installed')
    with env_file.open('a', encoding='utf-8') as output:
        output.write(f'CXXFLAGS=-I{prefix}/include\n')
        output.write(f'LDFLAGS=-L{prefix}/lib -Wl,-rpath,{prefix}/lib\n')
    print(f'qpdf {VERSION} source SHA-256 {SHA256}; private CI install complete')


if __name__ == '__main__':
    if sys.platform != 'darwin':
        raise SystemExit('This setup command requires macOS')
    jpeg = subprocess.run(['brew', '--prefix', 'jpeg-turbo'], capture_output=True,
                          text=True, check=True, timeout=30).stdout.strip()
    prepare(Path(os.environ['RUNNER_TEMP']) / 'pdfproof-qpdf', jpeg, os.environ['GITHUB_ENV'])
