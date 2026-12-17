# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

"""Check attestation collateral retrieval and the MAA request body with fake AMD certificates."""

import base64
import datetime
import http.client
import io
import json
import os
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import urllib.error

from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding
from cryptography.x509.oid import NameOID
from knack.util import CLIError

from azext_enclave import _attestation_collateral as collateral
from azext_enclave import custom
from ._helpers import create_cli

KDS = 'https://kdsintf.amd.com/vcek/v1'
TCB = bytes.fromhex('0a00000000001b58')
CHIP_ID = bytes(range(1, 65))
RUNTIME = b'{"keys": [{"kid": "transport"}]}'


def _cert(name: str) -> x509.Certificate:
    key = ec.generate_private_key(ec.SECP384R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    now = datetime.datetime.now(datetime.timezone.utc)
    return (x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now)
            .not_valid_after(now + datetime.timedelta(days=1)).sign(key, hashes.SHA384()))


def _report(version: int = 3, family: int = 0x19, model: int = 0x11) -> bytes:
    raw = bytearray(collateral.REPORT_SIZE)
    struct.pack_into('<I', raw, 0, version)
    raw[0x180:0x188] = TCB
    raw[0x188], raw[0x189] = family, model
    raw[0x1A0:0x1E0] = CHIP_ID
    return bytes(raw)


def _pem(*certificates) -> str:
    return b''.join(certificate.public_bytes(Encoding.PEM) for certificate in certificates).decode()


def _unb64url(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + '=' * (-len(text) % 4))


class AttestationCollateralTest(unittest.TestCase):
    """Exercise THIM, the AMD KDS fallback and the request body without network access."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.vcek, cls.ask, cls.ark = _cert('SEV-VCEK'), _cert('SEV-Genoa'), _cert('ARK-Genoa')
        cls.raw = _report()

    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(directory.name)
        Path('report.bin').write_bytes(self.raw)
        Path('runtime.json').write_bytes(RUNTIME)
        self.thim = {'vcekCert': _pem(self.vcek), 'certificateChain': _pem(self.ask, self.ark),
                     'tcbm': TCB[::-1].hex().upper()}
        self.thim_requests, self.kds_requests, self.kds_errors = [], [], []
        self.build_opener = self._patch(collateral.urllib.request, 'build_opener',
                                        return_value=SimpleNamespace(open=self._thim))
        self._patch(collateral.urllib.request, 'urlopen', self._kds)

    def _patch(self, target, name, *args, **kwargs):
        patcher = patch.object(target, name, *args, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def _thim(self, request, timeout):
        self.thim_requests.append((request, timeout))
        if isinstance(self.thim, Exception):
            raise self.thim
        return io.BytesIO(json.dumps(self.thim).encode())

    def _kds(self, url, timeout):
        self.kds_requests.append(url)
        if self.kds_errors:
            raise self.kds_errors.pop(0)
        return io.BytesIO(_pem(self.ask, self.ark).encode() if url.endswith('/cert_chain')
                          else self.vcek.public_bytes(Encoding.DER))

    def get(self, **kwargs) -> dict:
        kwargs.setdefault('runtime_data_file', 'runtime.json')
        return custom.get_collateral('report.bin', **kwargs)

    def body(self, path: str = 'maa-request.json') -> dict:
        return json.loads(Path(path).read_text(encoding='utf-8'))

    def chain_in_body(self, path: str = 'maa-request.json') -> str:
        return _unb64url(json.loads(_unb64url(self.body(path)['report']))['VcekCertChain']).decode()

    def test_report_validation(self) -> None:
        for raw, message in ((self.raw[:-1], 'must be 1184 bytes, got 1183'),
                             (self.raw + b'\0', 'must be 1184 bytes, got 1185'),
                             (b'\1\0\0\0' + self.raw[4:], 'version 1; version 2 or later is required')):
            with self.subTest(message=message):
                Path('report.bin').write_bytes(raw)
                with self.assertRaisesRegex(CLIError, message):
                    self.get()
        self.assertEqual(collateral.SnpReport(_report(version=2)).version, 2)
        self.assertEqual((self.thim_requests, self.kds_requests), ([], []))
        self.assertFalse(Path('maa-request.json').exists())

    def test_thim_query(self) -> None:
        report = collateral.SnpReport(self.raw)
        self.assertEqual(report.tcb_version, '581B00000000000A')
        collateral.thim_certificates(report)
        (request, timeout), = self.thim_requests
        self.assertEqual(request.full_url, 'http://169.254.169.254/metadata/THIM/amd/certification'
                         '?tcbVersion=581B00000000000A&platformId=' + CHIP_ID.hex().upper())
        self.assertEqual(request.get_header('Metadata'), 'true')
        self.assertEqual(timeout, 5)
        self.assertEqual(self.build_opener.call_args.args[0].proxies, {})

    def test_thim_success(self) -> None:
        self.assertEqual(self.get(), {'output': str(Path('maa-request.json').resolve()), 'source': 'thim'})
        self.assertEqual(self.kds_requests, [])
        self.assertEqual(self.chain_in_body(), _pem(self.vcek, self.ask, self.ark))

    def test_request_body_format(self) -> None:
        self.get()
        body = self.body()
        self.assertEqual(set(body), {'report', 'runtimeData'})
        self.assertNotIn('=', body['report'])
        evidence = json.loads(_unb64url(body['report']))
        self.assertEqual(set(evidence), {'SnpReport', 'VcekCertChain'})
        self.assertEqual(_unb64url(evidence['SnpReport']), self.raw)
        self.assertEqual(_unb64url(evidence['VcekCertChain']).decode(), _pem(self.vcek, self.ask, self.ark))
        self.assertEqual(body['report'], base64.urlsafe_b64encode(json.dumps(evidence).encode()).decode().rstrip('='))
        self.assertEqual(body['runtimeData'], {'data': base64.urlsafe_b64encode(RUNTIME).decode().rstrip('='),
                                               'dataType': 'JSON'})
        Path('maa-request.json').unlink()
        custom.get_collateral('report.bin')
        self.assertEqual(set(self.body()), {'report'})

    def test_thim_failure_uses_kds(self) -> None:
        for error in (urllib.error.URLError('timed out'), ValueError('bad JSON'), http.client.IncompleteRead(b'x'),
                      {'certificateChain': 'missing vcekCert'}):
            with self.subTest(error=error):
                self.thim, self.kds_requests = error, []
                self.assertEqual(self.get(force=True)['source'], 'kds')
                self.assertEqual(self.kds_requests, [
                    '{}/Genoa/{}?blSPL=10&teeSPL=0&snpSPL=27&ucodeSPL=88'.format(KDS, CHIP_ID.hex()),
                    KDS + '/Genoa/cert_chain'])
                # KDS returns a DER VCEK; the body holds the same certificate as PEM.
                self.assertEqual(self.chain_in_body(), _pem(self.vcek, self.ask, self.ark))

    def test_thim_and_kds_fail(self) -> None:
        self.thim = urllib.error.URLError('unreachable')
        for error, message in ((urllib.error.HTTPError('url', 404, 'Not Found', {}, None), 'HTTP Error 404'),
                               (http.client.IncompleteRead(b'partial'), r'IncompleteRead\(7 bytes read')):
            with self.subTest(message=message):
                self.kds_errors = [error]
                with self.assertRaisesRegex(CLIError, 'THIM: .*unreachable.*AMD KDS: .*' + message):
                    self.get()
        self.assertFalse(Path('maa-request.json').exists())

    def test_output_overwrite(self) -> None:
        Path('maa-request.json').write_text('old')
        with self.assertRaisesRegex(CLIError, 'already exists.*Use --force'):
            self.get()
        self.assertEqual(Path('maa-request.json').read_text(), 'old')
        self.assertEqual(self.thim_requests, [])
        self.get(force=True)
        self.assertIn('report', self.body())

    def test_kds_urls_per_product(self) -> None:
        tcb = 'blSPL=10&teeSPL=0&snpSPL=27&ucodeSPL=88'
        for family, model, urls in (
                (0x19, 0x01, ['{}/Milan/{}?{}'.format(KDS, CHIP_ID.hex(), tcb), KDS + '/Milan/cert_chain']),
                (0x19, 0xA0, ['{}/Siena/{}?{}'.format(KDS, CHIP_ID.hex(), tcb), KDS + '/Genoa/cert_chain']),
                (0x1A, 0x11, ['{}/Turin/{}?fmcSPL=10&blSPL=0&teeSPL=0&snpSPL=0&ucodeSPL=88'.format(
                    KDS, CHIP_ID[:8].hex()), KDS + '/Turin/cert_chain'])):
            with self.subTest(family=family, model=model):
                self.kds_requests = []
                collateral.kds_certificates(collateral.SnpReport(_report(family=family, model=model)))
                self.assertEqual(self.kds_requests, urls)

    def test_kds_needs_known_product(self) -> None:
        for report, message in ((_report(version=2), 'version 3 or later is required'),
                                (_report(family=0x17), 'unknown CPU family 0x17 model 0x11'),
                                (_report(family=0x1A, model=0x50), 'unknown CPU family 0x1a model 0x50')):
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                collateral.kds_certificates(collateral.SnpReport(report))
        self.assertEqual(self.kds_requests, [])

    def test_through_cli(self) -> None:
        cli, output = create_cli(os.getcwd()), io.StringIO()
        code = cli.invoke(['enclave', 'get-collateral', '--report-file', 'report.bin', '--runtime-data-file',
                           'runtime.json', '--output', 'json'], out_file=output)
        self.assertEqual(code, 0, str(cli.result.error))
        self.assertEqual(json.loads(output.getvalue()), {'output': str(Path('maa-request.json').resolve()),
                                                         'source': 'thim'})
        self.assertIn('runtimeData', self.body())
        code = cli.invoke(['enclave', 'get-collateral', '--report-file', 'report.bin', '--output-file', 'out.json',
                           '--force'], out_file=io.StringIO())
        self.assertEqual(code, 0, str(cli.result.error))
        self.assertEqual(set(self.body('out.json')), {'report'})


if __name__ == '__main__':
    unittest.main()
