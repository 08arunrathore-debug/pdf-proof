"""Install the pinned validator and public corpus fixtures for the CI matrix."""
import hashlib
from http.client import IncompleteRead
import ssl
import time
from urllib.error import HTTPError, URLError
import os
from pathlib import Path
import subprocess
import tempfile
from urllib.parse import quote
from urllib.request import urlopen
import zipfile
import xml.etree.ElementTree as ET

VERSION = '1.30.4'
INSTALLER_SHA256 = '04415ef3f149526a3048b9889723e81320ddf013bd891bcc7f0f297f3eadcc23'
REVISION = 'bb75f4f0073d9350dfd058c0162a367e6fadf25e'
CORPUS = {
    'pass': 'd23e975cd682506ff027f16a56ae00e19abbfce47083881def90c003bc1da000',
    'fail': '13b1bb2783599efec203a9080a4233d71c6e45d9f2a8403fdaa7e61049f37500',
}
DOWNLOAD_ATTEMPTS = 7


def download(url, expected, destination):
    """Retry transport failures, never checksum/size or permanent HTTP errors."""
    for attempt in range(DOWNLOAD_ATTEMPTS):
        try:
            with urlopen(url, timeout=90) as response:
                data = response.read(64 * 1024 * 1024 + 1)
        except (URLError, TimeoutError, ConnectionError, IncompleteRead) as error:
            if isinstance(error, HTTPError) and error.code not in (408, 429, 500, 502, 503, 504):
                raise
            if isinstance(getattr(error, 'reason', None), ssl.SSLCertVerificationError):
                raise
            if attempt == DOWNLOAD_ATTEMPTS - 1:
                raise
            delay = min(2 ** attempt, 30)
            print(f'Retrying pinned download after a transport failure ({attempt + 1}/{DOWNLOAD_ATTEMPTS - 1}); waiting {delay}s.', flush=True)
            time.sleep(delay)
            continue
        if len(data) > 64 * 1024 * 1024 or hashlib.sha256(data).hexdigest() != expected:
            raise ValueError('Downloaded file has an unexpected checksum or size')
        destination.write_bytes(data)
        return


def main():
    work = Path(os.environ.get('RUNNER_TEMP', tempfile.gettempdir())) / 'pdfproof-real-validator'
    work.mkdir(parents=True, exist_ok=True)
    archive_override = os.environ.get('PDFPROOF_INSTALLER_ARCHIVE')
    archive = Path(archive_override) if archive_override else work / 'installer.zip'
    if archive_override:
        if hashlib.sha256(archive.read_bytes()).hexdigest() != INSTALLER_SHA256:
            raise ValueError('Installer archive has an unexpected checksum')
    else:
        download(f'https://software.verapdf.org/releases/1.30/verapdf-greenfield-{VERSION}-installer.zip', INSTALLER_SHA256, archive)
    jar_name = f'verapdf-greenfield-{VERSION}/verapdf-izpack-installer-{VERSION}.jar'
    with zipfile.ZipFile(archive) as zf:
        jar = work / 'installer.jar'
        jar.write_bytes(zf.read(jar_name))
    install = work / 'install'
    root = ET.Element('AutomatedInstallation', langpack='eng')
    ET.SubElement(root, 'com.izforge.izpack.panels.htmlhello.HTMLHelloPanel', id='welcome')
    target = ET.SubElement(root, 'com.izforge.izpack.panels.target.TargetPanel', id='install_dir')
    ET.SubElement(target, 'installpath').text = str(install)
    packs = ET.SubElement(root, 'com.izforge.izpack.panels.packs.PacksPanel', id='sdk_pack_select')
    ET.SubElement(packs, 'pack', index='0', name='veraPDF GUI', selected='true')
    ET.SubElement(packs, 'pack', index='1', name='veraPDF Mac and *nix Scripts', selected='true')
    ET.SubElement(root, 'com.izforge.izpack.panels.install.InstallPanel', id='install')
    ET.SubElement(root, 'com.izforge.izpack.panels.finish.FinishPanel', id='finish')
    config = work / 'install.xml'
    ET.ElementTree(root).write(config, encoding='utf-8', xml_declaration=True)
    subprocess.run(['java', '-jar', str(jar), str(config)], check=True, timeout=180)
    executable = install / ('verapdf.bat' if os.name == 'nt' else 'verapdf')
    if not executable.is_file():
        raise RuntimeError('Expected veraPDF launcher was not installed')
    for kind, digest in CORPUS.items():
        name = f'7.2-t02-{kind}-a.pdf'
        path = f'PDF_UA-1/7.2 Text/{name}'
        url = f'https://raw.githubusercontent.com/veraPDF/veraPDF-corpus/{REVISION}/{quote(path)}'
        download(url, digest, work / f'pdfproof-verapdf-{kind}.pdf')
    download(f'https://raw.githubusercontent.com/veraPDF/veraPDF-corpus/{REVISION}/PDF_UA-1/7.2%20Text/7.2-t41-fail-a.pdf',
             'f2080431e5e620790cf3a4c0fcbd3c578e2df515aa217c89b16d6eb5f91b4c54',
             work / 'pdfproof-verapdf-rowspan.pdf')
    env_file = os.environ.get('GITHUB_ENV')
    if not env_file:
        raise RuntimeError('GITHUB_ENV is required')
    with open(env_file, 'a', encoding='utf-8') as output:
        output.write(f'PDFPROOF_VERAPDF={executable}\nPDFPROOF_VERAPDF_CORPUS={work}\n')


if __name__ == '__main__':
    main()
