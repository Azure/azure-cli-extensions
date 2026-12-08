# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import unittest
from argparse import Namespace
from unittest import mock

from azure.cli.core import __version__ as core_version
from azure.cli.core.azclierror import InvalidArgumentValueError
from packaging.version import Version

from azext_storage_blob_preview import _client_factory, _validators

INVALID_ACCOUNT_NAMES = ['victim@evil.example:443/x/', 'evil.example/x?', 'localhost:8443/C?', 'a.b', 'a#b', '']
VALID_ACCOUNT_NAMES = ['myaccount', 'MyAccount', 'account01', 'my-account', 'myaccount-secondary']

# The account name check lives in core's get_account_url, which validates from 2.94.0 onwards.
requires_core_validation = unittest.skipIf(Version(core_version) < Version('2.94.0'),
                                           'core get_account_url validates account names from 2.94.0')


def _mock_cli_ctx():
    cli_ctx = mock.MagicMock()
    cli_ctx.cloud.suffixes.storage_endpoint = 'core.windows.net'
    cli_ctx.config.get.side_effect = lambda section, key, default=None: default
    return cli_ctx


def _mock_cmd():
    cmd = mock.MagicMock()
    cmd.cli_ctx = _mock_cli_ctx()
    cmd.arguments = {}
    return cmd


def _copy_namespace(**kwargs):
    values = {
        'source_url': None, 'source_container': None, 'source_blob': None, 'source_snapshot': None,
        'source_share': None, 'source_path': None, 'file_snapshot': None, 'source_account_name': None,
        'source_account_key': None, 'source_sas': None, 'token_credential': None, 'account_name': 'destacct',
        'account_key': None, 'sas_token': None, 'connection_string': None, 'container_name': 'destcont',
    }
    values.update(kwargs)
    return Namespace(**values)


@mock.patch('azext_storage_blob_preview._client_factory.prepare_client_kwargs_track2', return_value={})
@mock.patch('azext_storage_blob_preview._client_factory.get_sdk')
class TestClientFactoryAccountName(unittest.TestCase):

    @requires_core_validation
    def test_blob_service_rejects_invalid_account_name(self, get_sdk, _):
        for name in INVALID_ACCOUNT_NAMES:
            with self.subTest(name=name), self.assertRaises(InvalidArgumentValueError):
                _client_factory.cf_blob_service(_mock_cli_ctx(), {'account_name': name, 'token_credential': 'tok'})
        get_sdk.return_value.assert_not_called()

    @requires_core_validation
    def test_adls_service_rejects_invalid_account_name(self, get_sdk, _):
        for name in INVALID_ACCOUNT_NAMES:
            with self.subTest(name=name), self.assertRaises(InvalidArgumentValueError):
                _client_factory.cf_adls_service(_mock_cli_ctx(), {'account_name': name, 'token_credential': 'tok'})
        get_sdk.return_value.assert_not_called()

    def test_blob_service_valid_account_name(self, get_sdk, _):
        for name in VALID_ACCOUNT_NAMES:
            with self.subTest(name=name):
                _client_factory.cf_blob_service(_mock_cli_ctx(), {'account_name': name, 'account_key': 'key'})
                get_sdk.return_value.assert_called_with(
                    account_url='https://{}.blob.core.windows.net'.format(name), credential='key')

    def test_adls_service_valid_account_name(self, get_sdk, _):
        _client_factory.cf_adls_service(_mock_cli_ctx(), {'account_name': 'My-Account01', 'account_key': 'key'})
        get_sdk.return_value.assert_called_with(account_url='https://My-Account01.dfs.core.windows.net',
                                                credential='key')


@mock.patch('azext_storage_blob_preview._validators._query_account_key')
@mock.patch('azext_storage_blob_preview._validators.cf_blob_service')
class TestCopySourceAccountName(unittest.TestCase):

    @requires_core_validation
    def test_invalid_source_account_name_oauth(self, cf_blob_service, query_account_key):
        for name in INVALID_ACCOUNT_NAMES[:-1]:
            ns = _copy_namespace(source_container='cont', source_blob='blob', source_account_name=name,
                                 token_credential=mock.MagicMock())
            with self.subTest(name=name), self.assertRaises(InvalidArgumentValueError):
                _validators.validate_source_url(_mock_cmd(), ns)
        cf_blob_service.assert_not_called()
        query_account_key.assert_not_called()

    @requires_core_validation
    def test_invalid_source_account_name_key(self, cf_blob_service, query_account_key):
        for name in INVALID_ACCOUNT_NAMES[:-1]:
            ns = _copy_namespace(source_share='share', source_path='dir/file.txt', source_account_name=name,
                                 account_key='destkey')
            with self.subTest(name=name), self.assertRaises(InvalidArgumentValueError):
                _validators.validate_source_url(_mock_cmd(), ns)
        cf_blob_service.assert_not_called()
        query_account_key.assert_not_called()

    def test_valid_source_account_name_blob(self, cf_blob_service, query_account_key):
        ns = _copy_namespace(source_container='cont', source_blob='dir/my blob.txt', source_account_name='Src-Acct01',
                             source_sas='?sv=1&sig=abc', source_snapshot='2026-01-01T00:00:00Z', account_key='key')
        _validators.validate_source_url(_mock_cmd(), ns)
        self.assertEqual(ns.source_url, 'https://Src-Acct01.blob.core.windows.net/cont/dir/my%20blob.txt'
                                        '?sv=1&sig=abc&snapshot=2026-01-01T00:00:00Z')
        cf_blob_service.assert_not_called()
        query_account_key.assert_not_called()

    def test_valid_source_account_name_file(self, cf_blob_service, query_account_key):
        ns = _copy_namespace(source_share='share', source_path='dir/file.txt', source_account_name='srcacct',
                             source_sas='sv=1&sig=abc', file_snapshot='snap', account_key='key')
        _validators.validate_source_url(_mock_cmd(), ns)
        self.assertEqual(ns.source_url,
                         'https://srcacct.file.core.windows.net/share/dir/file.txt?sv=1&sig=abc&sharesnapshot=snap')

    def test_source_defaults_to_destination_account(self, cf_blob_service, query_account_key):
        ns = _copy_namespace(source_container='cont', source_blob='blob', account_name='DestAcct', sas_token='sv=1')
        _validators.validate_source_url(_mock_cmd(), ns)
        self.assertEqual(ns.source_url, 'https://DestAcct.blob.core.windows.net/cont/blob?sv=1')

    def test_source_uri_passthrough(self, cf_blob_service, query_account_key):
        uri = 'https://custom.endpoint.example:8443/cont/blob'
        ns = _copy_namespace(source_url=uri, source_sas='?sv=1')
        _validators.validate_source_url(_mock_cmd(), ns)
        self.assertEqual(ns.copy_source, uri + '?sv=1')

        ns = _copy_namespace(source_url=uri)
        _validators.validate_source_url(_mock_cmd(), ns)
        self.assertEqual(ns.source_url, uri)
        cf_blob_service.assert_not_called()
        query_account_key.assert_not_called()


if __name__ == '__main__':
    unittest.main()
