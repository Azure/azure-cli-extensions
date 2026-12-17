# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

"""Build the Microsoft Azure Attestation (MAA) request body for an AMD SEV-SNP attestation report.

MAA verifies the report against AMD's certificate chain for the chip (VCEK -> ASK -> ARK). The chain comes from the
Azure host's THIM service, or from the AMD Key Distribution Service (KDS) if THIM is unavailable.

References:
- AMD "SEV Secure Nested Paging Firmware ABI Specification" (#56860), ATTESTATION_REPORT layout.
- AMD "VCEK Certificate and KDS Interface Specification" (#57230), KDS URLs and parameters.
"""

import base64
import http.client
import json
from pathlib import Path
import struct
import textwrap
from typing import Optional, Tuple
import urllib.parse
import urllib.request

from knack.log import get_logger

logger = get_logger(__name__)

REPORT_SIZE = 0x4A0
THIM_URL = 'http://169.254.169.254/metadata/THIM/amd/certification'
THIM_TIMEOUT = 5
KDS_URL = 'https://kdsintf.amd.com/vcek/v1'
KDS_TIMEOUT = 30

# (CPUID family, extended model) -> product name (#57230 Table 4).
PRODUCTS = {(0x19, 0x0): 'Milan', (0x19, 0x1): 'Genoa', (0x19, 0xA): 'Siena',
            (0x1A, 0x0): 'Turin', (0x1A, 0x1): 'Turin'}
# VCEK URL parameters per product: (name, byte of REPORTED_TCB), #57230.
_FAM_19H = (('blSPL', 0), ('teeSPL', 1), ('snpSPL', 6), ('ucodeSPL', 7))
_FAM_1AH = (('fmcSPL', 0), ('blSPL', 1), ('teeSPL', 2), ('snpSPL', 3), ('ucodeSPL', 7))
SPLS = {'Milan': _FAM_19H, 'Genoa': _FAM_19H, 'Siena': _FAM_19H, 'Turin': _FAM_1AH}


class SnpReport:
    """The fields of a 1184-byte SNP ATTESTATION_REPORT used to look up its certificates."""

    def __init__(self, raw: bytes):
        if len(raw) != REPORT_SIZE:
            raise ValueError('An SNP attestation report must be {} bytes, got {}'.format(REPORT_SIZE, len(raw)))
        self.version = struct.unpack_from('<I', raw)[0]
        if self.version < 2:
            raise ValueError('Unsupported SNP attestation report version {}; version 2 or later is required'.format(
                self.version))
        self.raw = raw
        self.tcb = raw[0x180:0x188]  # REPORTED_TCB
        self.chip_id = raw[0x1A0:0x1E0]

    @property
    def tcb_version(self) -> str:
        """REPORTED_TCB as a hex integer, the form THIM expects (bytes are little-endian)."""
        return self.tcb[::-1].hex().upper()

    def product(self) -> str:
        """The AMD product name from the report's CPUID fields (version 3 or later)."""
        if self.version < 3:
            raise ValueError('report version {} has no CPUID fields; version 3 or later is required to find the '
                             'AMD product'.format(self.version))
        family, model = self.raw[0x188], self.raw[0x189]
        product = PRODUCTS.get((family, model >> 4))
        if product is None:
            raise ValueError('unknown CPU family {:#x} model {:#x}'.format(family, model))
        return product


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode()


def _der_to_pem(der: bytes) -> str:
    body = '\n'.join(textwrap.wrap(base64.b64encode(der).decode(), 64))
    return '-----BEGIN CERTIFICATE-----\n{}\n-----END CERTIFICATE-----\n'.format(body)


def thim_certificates(report: SnpReport) -> str:
    """The Azure host's PEM VCEK, ASK and ARK from THIM."""
    query = urllib.parse.urlencode({'tcbVersion': report.tcb_version, 'platformId': report.chip_id.hex().upper()})
    request = urllib.request.Request('{}?{}'.format(THIM_URL, query), headers={'Metadata': 'true'})
    # Instance metadata must not go through a proxy.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request, timeout=THIM_TIMEOUT) as response:
        certificates = json.loads(response.read())
    return certificates['vcekCert'].strip() + '\n' + certificates['certificateChain'].strip() + '\n'


def _kds_get(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=KDS_TIMEOUT) as response:
        return response.read()


def kds_certificates(report: SnpReport) -> str:
    """The report chip's PEM VCEK at its REPORTED_TCB, and the product's ASK and ARK, from AMD KDS."""
    product = report.product()
    hwid = report.chip_id[:8] if product == 'Turin' else report.chip_id  # Turin uses an 8-byte hwID
    query = '&'.join('{}={}'.format(name, report.tcb[i]) for name, i in SPLS[product])
    vcek = _kds_get('{}/{}/{}?{}'.format(KDS_URL, product, hwid.hex(), query))
    chain_product = 'Genoa' if product == 'Siena' else product  # #57230 Table 4 note 2
    chain = _kds_get('{}/{}/cert_chain'.format(KDS_URL, chain_product)).decode()
    return _der_to_pem(vcek) + chain.strip() + '\n'


def certificates_for(report: SnpReport) -> Tuple[str, str]:
    """(source, PEM VCEK, ASK and ARK) for the report: from THIM, or from AMD KDS if THIM fails."""
    try:
        return 'thim', thim_certificates(report)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, http.client.HTTPException) as error:
        thim_error = error
        logger.info('Unable to get certificates from THIM (%s); using AMD KDS', error)
    try:
        return 'kds', kds_certificates(report)
    except (OSError, ValueError, http.client.HTTPException) as error:
        raise ValueError('Unable to get AMD certificates for the report. THIM: {}. AMD KDS: {}'.format(
            thim_error, error)) from error


def request_body(report: SnpReport, chain: str, runtime_data: Optional[bytes] = None) -> dict:
    """The MAA SevSnpVm attest request body: the report, its PEM VCEK -> ASK -> ARK chain and runtime data."""
    evidence = {'SnpReport': _b64url(report.raw), 'VcekCertChain': _b64url(chain.encode())}
    body = {'report': _b64url(json.dumps(evidence).encode())}
    if runtime_data is not None:
        body['runtimeData'] = {'data': _b64url(runtime_data), 'dataType': 'JSON'}
    return body


def get_collateral(report_file: str, output_file: str, runtime_data_file: Optional[str] = None,
                   force: bool = False) -> dict:
    """Write the MAA request body for a report file and return its path and certificate source."""
    output = Path(output_file).expanduser()
    report = SnpReport(Path(report_file).expanduser().read_bytes())
    runtime_data = Path(runtime_data_file).expanduser().read_bytes() if runtime_data_file is not None else None
    if output.exists() and not force:
        raise ValueError('Output file already exists: {}. Use --force to replace it'.format(output))
    source, chain = certificates_for(report)
    with output.open('w' if force else 'x', encoding='utf-8') as stream:
        json.dump(request_body(report, chain, runtime_data), stream, indent=2)
        stream.write('\n')
    return {'output': str(output.resolve()), 'source': source}
