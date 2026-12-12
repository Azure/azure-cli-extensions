# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import unittest
from argparse import Namespace
from unittest import mock

from azure.cli.core.azclierror import InvalidArgumentValueError

from azext_storage_blob_preview import _client_factory, _validators

INVALID_ACCOUNT_NAMES = ['victim@evil.example:443/x/', 'evil.example/x?', 'localhost:8443/C?', 'a.b', 'a#b', '']
VALID_ACCOUNT_NAMES = ['myaccount', 'MyAccount', 'account01', 'my-account', 'myaccount-secondary']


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

    def test_blob_service_rejects_invalid_account_name(self, get_sdk, _):
        for name in INVALID_ACCOUNT_NAMES:
            with self.subTest(name=name), self.assertRaises(InvalidArgumentValueError):
                _client_factory.cf_blob_service(_mock_cli_ctx(), {'account_name': name, 'token_credential': 'tok'})
        get_sdk.return_value.assert_not_called()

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

    def test_invalid_source_account_name_oauth(self, cf_blob_service, query_account_key):
        for name in INVALID_ACCOUNT_NAMES[:-1]:
            ns = _copy_namespace(source_container='cont', source_blob='blob', source_account_name=name,
                                 token_credential=mock.MagicMock())
            with self.subTest(name=name), self.assertRaises(InvalidArgumentValueError):
                _validators.validate_source_url(_mock_cmd(), ns)
        cf_blob_service.assert_not_called()
        query_account_key.assert_not_called()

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

    def test_validator_sets_same_account_flag(self, cf_blob_service, query_account_key):
        cases = [
            ({'account_name': 'destacct', 'account_key': 'key'}, True),
            ({'account_name': 'destacct', 'account_key': 'key', 'source_account_name': 'otheracct',
              'source_sas': 'sv=2'}, False),
            ({'account_name': 'DestAcct', 'account_key': 'key'}, False),
            ({'account_name': 'destacct', 'account_key': 'key', 'source_sas': 'sv=1'}, False),
        ]
        for extra, expected in cases:
            ns = _copy_namespace(source_container='cont', source_blob='blob', **extra)
            with self.subTest(extra=extra):
                _validators.validate_source_url(_mock_cmd(), ns)
                self.assertIs(ns.source_is_validated_same_account, expected)

        ns = _copy_namespace(source_url='https://destacct.blob.core.windows.net/cont/blob')
        _validators.validate_source_url(_mock_cmd(), ns)
        self.assertIs(ns.source_is_validated_same_account, False)


@mock.patch('azext_storage_blob_preview._validators._query_account_key', return_value='querykey')
class TestAccountKeyLookup(unittest.TestCase):

    def test_invalid_account_name_not_queried(self, query_account_key):
        for name in INVALID_ACCOUNT_NAMES[:-1] + ['DefaultEndpointsProtocol=https;AccountName=a;AccountKey=c2VjcmV0']:
            ns = Namespace(account_name=name, account_key=None, sas_token=None, connection_string=None)
            with self.subTest(name=name), self.assertRaises(InvalidArgumentValueError) as ctx, \
                    mock.patch.object(_validators, 'logger') as logger:
                _validators.validate_client_parameters(_mock_cmd(), ns)
            self.assertNotIn(name, str(ctx.exception))
            logger.warning.assert_not_called()
        query_account_key.assert_not_called()

    def test_custom_endpoint_not_queried(self, query_account_key):
        ns = Namespace(account_name='evil.example/x?', account_url='https://custom.endpoint.example', account_key=None,
                       sas_token=None, connection_string=None)
        with self.assertRaisesRegex(InvalidArgumentValueError, 'no credentials provided'):
            _validators.validate_client_parameters(_mock_cmd(), ns)
        query_account_key.assert_not_called()

    def test_valid_account_name_queried(self, query_account_key):
        ns = Namespace(account_name='My-Acct01', account_key=None, sas_token=None, connection_string=None)
        _validators.validate_client_parameters(_mock_cmd(), ns)
        query_account_key.assert_called_once_with(mock.ANY, 'My-Acct01')
        self.assertEqual(ns.account_key, 'querykey')


DEST_KEY = 'ZGVzdGluYXRpb25rZXk='


class _TokenCredential:
    def get_token(self, *_, **__):
        raise AssertionError('no token should be requested in these tests')


class TestCopySourceCredential(unittest.TestCase):

    def setUp(self):
        from azure.cli.core.mock import DummyCli
        from azure.cli.core.profiles import get_sdk, register_resource_type
        from azext_storage_blob_preview.profiles import CUSTOM_DATA_STORAGE_BLOB
        # the extension's command loader normally registers this
        register_resource_type('latest', CUSTOM_DATA_STORAGE_BLOB, '2021-12-02')
        self.cmd = mock.MagicMock()
        self.cmd.cli_ctx = DummyCli()
        self.cmd.get_models.side_effect = lambda name, resource_type=None: get_sdk(self.cmd.cli_ctx,
                                                                                   CUSTOM_DATA_STORAGE_BLOB, name)
        self.blob_client_type = get_sdk(self.cmd.cli_ctx, CUSTOM_DATA_STORAGE_BLOB, '_blob_client#BlobClient')
        service_type = get_sdk(self.cmd.cli_ctx, CUSTOM_DATA_STORAGE_BLOB, '_blob_service_client#BlobServiceClient')
        patcher = mock.patch.object(service_type, 'get_user_delegation_key')
        self.get_user_delegation_key = patcher.start()
        self.addCleanup(patcher.stop)

    def _dest(self, account_url='https://destacct.blob.core.windows.net', credential=DEST_KEY):
        client = self.blob_client_type(account_url=account_url, container_name='dcont', blob_name='dblob',
                                       credential=credential)
        client.upload_blob_from_url = mock.MagicMock(return_value={})
        client.start_copy_from_url = mock.MagicMock(return_value={})
        return client

    def _copy(self, client, source_url, **kwargs):
        from azext_storage_blob_preview.operations import blob as blob_ops
        blob_ops.copy_blob(self.cmd, client, source_url, requires_sync=None, destination_blob_type='BlockBlob',
                           **kwargs)
        return client.upload_blob_from_url.call_args.kwargs['source_url']

    def test_foreign_source_gets_no_credential(self):
        sources = [
            'https://destacct.blob.core.windows.net.evil.example/c/b',
            'https://DestAcct.blob.core.windows.net:8443/c/b',
            'http://destacct.blob.core.windows.net/c/b',
            'https://otheracct.blob.core.windows.net/c/b',
            'https://evil.example/c/b',
        ]
        for credential in (DEST_KEY, _TokenCredential()):
            for source in sources:
                with self.subTest(source=source, credential=type(credential).__name__):
                    self.assertEqual(self._copy(self._dest(credential=credential), source), source)
        self.get_user_delegation_key.assert_not_called()

    def test_custom_endpoint_source_gets_no_credential(self):
        # with a custom endpoint the SDK cannot derive account names, so both are None
        for source in ('https://evil.example/c/b', 'https://custom.endpoint.example/c/b'):
            client = self._dest(account_url='https://custom.endpoint.example', credential=_TokenCredential())
            with self.subTest(source=source):
                self.assertEqual(self._copy(client, source), source)
        self.get_user_delegation_key.assert_not_called()

    def test_same_account_source_reuses_credential(self):
        for source in ('https://destacct.blob.core.windows.net/c/b', 'https://DestAcct.blob.core.windows.net/c/b'):
            with self.subTest(source=source):
                url = self._copy(self._dest(), source)
                self.assertTrue(url.lower().startswith('https://destacct.blob.core.windows.net/'))
                self.assertIn('sig=', url)

        self.get_user_delegation_key.return_value = mock.MagicMock()
        with mock.patch('azext_storage_blob_preview.operations.blob.generate_sas_blob_uri',
                        return_value='https://destacct.blob.core.windows.net/c/b?sig=x') as generate:
            self._copy(self._dest(credential=_TokenCredential()), 'https://destacct.blob.core.windows.net/c/b')
        self.assertTrue(generate.call_args.kwargs['as_user'])

    def test_copy_blob_uses_same_account_flag(self):
        # the destination uses a custom endpoint, so only the validator flag can make the source reuse its credential
        source = 'https://destacct.blob.core.windows.net/c/b'
        for flag, signed in ((True, True), (False, False)):
            client = self._dest(account_url='https://custom.endpoint.example',
                                credential={'account_name': 'destacct', 'account_key': DEST_KEY})
            with self.subTest(flag=flag):
                url = self._copy(client, source, source_is_validated_same_account=flag)
                self.assertEqual('sig=' in url, signed)
                if not signed:
                    self.assertEqual(url, source)
        self.get_user_delegation_key.assert_not_called()

    def test_flag_not_passed_to_sdk(self):
        from azext_storage_blob_preview.operations import blob as blob_ops
        client = self._dest()
        blob_ops.copy_blob(self.cmd, client, 'https://evil.example/c/b', requires_sync=None,
                           source_is_validated_same_account=False)
        self.assertNotIn('source_is_validated_same_account', client.start_copy_from_url.call_args.kwargs)
        self.assertEqual(client.start_copy_from_url.call_args.kwargs['source_url'], 'https://evil.example/c/b')


class TestBlobTierValidators(unittest.TestCase):

    def setUp(self):
        from azure.cli.core.mock import DummyCli
        from azure.cli.core.profiles import get_sdk, register_resource_type
        from azext_storage_blob_preview.profiles import CUSTOM_DATA_STORAGE_BLOB
        register_resource_type('latest', CUSTOM_DATA_STORAGE_BLOB, '2021-12-02')
        self.cmd = mock.MagicMock()
        self.cmd.cli_ctx = DummyCli()
        self.cmd.get_models.side_effect = lambda name: get_sdk(self.cmd.cli_ctx, CUSTOM_DATA_STORAGE_BLOB, name)

    def test_page_blob_tier(self):
        ns = Namespace(tier='P10', blob_type='page')
        _validators.page_blob_tier_validator(self.cmd, ns)
        self.assertEqual(ns.premium_page_blob_tier.value, 'P10')

        with self.assertRaisesRegex(ValueError, r'Choose among P4, P6, P10, .*P80$') as ctx:
            _validators.page_blob_tier_validator(self.cmd, Namespace(tier='Hot', blob_type='page'))
        self.assertNotIn('capitalize', str(ctx.exception))

    def test_block_blob_tier(self):
        ns = Namespace(tier='Cool', blob_type='block')
        _validators.block_blob_tier_validator(self.cmd, ns)
        self.assertEqual(ns.standard_blob_tier.value, 'Cool')

        with self.assertRaisesRegex(ValueError, r'^Unknown block blob tier name\. Choose among Archive, Cool, Cold, Hot$'):
            _validators.block_blob_tier_validator(self.cmd, Namespace(tier='P10', blob_type='block'))


if __name__ == '__main__':
    unittest.main()
