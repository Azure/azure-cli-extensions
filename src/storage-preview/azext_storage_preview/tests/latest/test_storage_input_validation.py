# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import os
import shutil
import tempfile
import unittest
from argparse import Namespace
from unittest import mock

from azure.cli.core.azclierror import FileOperationError, InvalidArgumentValueError

from azext_storage_preview import _client_factory, _validators
from azext_storage_preview.operations import file as file_ops

INVALID_ACCOUNT_NAMES = ['victim@evil.example:443/x/', 'evil.example/x?', 'localhost:8443/C?', 'a.b', 'a#b']
VALID_ACCOUNT_NAMES = ['myaccount', 'MyAccount', 'account01', 'my-account', 'myaccount-secondary']
UNRECOGNIZED_URLS = [
    'https://evil.example\\.file.core.windows.net/share',
    'https://2130706433:8443\\.file.core.windows.net/share',
    'https://myacct.file.core.windows.net.evil.example/share',
    'https://myacct.file.evil.example/share',
    'https://evil.example:443.file.core.windows.net/share',
    # userinfo that looks like the account host and port; built at runtime so it isn't mistaken for a credential
    'https://{}@evil.example/share'.format('myacct.file.core.windows.net:443'),
    'https://user@evil.example/myacct.file.core.windows.net/share',
]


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


@mock.patch('azext_storage_preview._client_factory.prepare_client_kwargs_track2', return_value={})
@mock.patch('azext_storage_preview._client_factory.get_sdk')
class TestClientFactoryAccountName(unittest.TestCase):

    def test_client_factory_rejects_invalid_account_name(self, get_sdk, _):
        for factory in (_client_factory.cf_blob_service, _client_factory.cf_share_service,
                        _client_factory.cf_adls_service):
            for name in INVALID_ACCOUNT_NAMES:
                with self.subTest(factory=factory.__name__, name=name), self.assertRaises(InvalidArgumentValueError):
                    factory(_mock_cli_ctx(), {'account_name': name, 'account_key': 'key'})
        get_sdk.return_value.assert_not_called()

    def test_client_factory_valid_account_name(self, get_sdk, _):
        for name in VALID_ACCOUNT_NAMES:
            with self.subTest(name=name):
                _client_factory.cf_share_service(_mock_cli_ctx(), {'account_name': name, 'account_key': 'key'})
                get_sdk.return_value.assert_called_with(account_url='https://{}.file.core.windows.net'.format(name),
                                                        credential='key')
                _client_factory.cf_blob_service(_mock_cli_ctx(), {'account_name': name, 'sas_token': 'sas'})
                get_sdk.return_value.assert_called_with(account_url='https://{}.blob.core.windows.net'.format(name),
                                                        credential='sas', connection_timeout=None)
                _client_factory.cf_adls_service(_mock_cli_ctx(), {'account_name': name, 'sas_token': 'sas'})
                get_sdk.return_value.assert_called_with(account_url='https://{}.dfs.core.windows.net'.format(name),
                                                        credential='sas', logging_enable=True)


def _copy_namespace(**kwargs):
    values = {
        'copy_source': None, 'source_container': None, 'source_blob': None, 'source_snapshot': None,
        'source_share': None, 'source_path': None, 'file_snapshot': None, 'source_account_name': None,
        'source_account_key': None, 'source_sas': None, 'account_name': 'destacct', 'account_key': 'destkey',
        'sas_token': None, 'connection_string': None, 'share_name': 'destshare',
    }
    values.update(kwargs)
    return Namespace(**values)


@mock.patch('azext_storage_preview._validators._query_account_key')
class TestCopySourceAccountName(unittest.TestCase):

    def test_copy_source_rejects_invalid_account_name(self, query_account_key):
        for name in INVALID_ACCOUNT_NAMES:
            ns = _copy_namespace(source_share='share', source_path='dir/file.txt', source_account_name=name)
            with self.subTest(name=name), self.assertRaises(InvalidArgumentValueError):
                _validators.validate_source_uri(_mock_cmd(), ns)
        query_account_key.assert_not_called()

    def test_valid_source_account_name(self, query_account_key):
        ns = _copy_namespace(source_container='cont', source_blob='dir/my blob.txt', source_account_name='Src-Acct01',
                             source_sas='?sv=1&sig=abc', source_snapshot='2026-01-01T00:00:00Z')
        _validators.validate_source_uri(_mock_cmd(), ns)
        self.assertEqual(ns.copy_source, 'https://Src-Acct01.blob.core.windows.net/cont/dir/my%20blob.txt'
                                         '?sv=1&sig=abc&snapshot=2026-01-01T00:00:00Z')

        ns = _copy_namespace(source_share='share', source_path='dir/file.txt', source_account_name='srcacct',
                             source_sas='sv=1', file_snapshot='snap')
        _validators.validate_source_uri(_mock_cmd(), ns)
        self.assertEqual(ns.copy_source, 'https://srcacct.file.core.windows.net/share/dir/file.txt?sv=1&sharesnapshot=snap')
        query_account_key.assert_not_called()

    def test_source_uri_passthrough(self, query_account_key):
        uri = 'https://custom.endpoint.example:8443/share/file.txt'
        ns = _copy_namespace(copy_source=uri, source_sas='?sv=1')
        _validators.validate_source_uri(_mock_cmd(), ns)
        self.assertEqual(ns.copy_source, uri + '?sv=1')
        query_account_key.assert_not_called()


def _batch_copy_namespace(**kwargs):
    values = {'source_account_name': None, 'source_account_key': None, 'source_uri': None, 'source_sas': None,
              'source_container': None, 'source_share': None, 'account_name': 'destacct', 'account_key': 'destkey',
              'sas_token': None}
    values.update(kwargs)
    return Namespace(**values)


@mock.patch('azext_storage_preview.util.create_short_lived_share_sas_track2', return_value='gensas')
@mock.patch('azext_storage_preview.util.create_short_lived_container_sas_track2', return_value='gensas')
@mock.patch('azext_storage_preview._validators.cf_share_service')
@mock.patch('azext_storage_preview._validators.cf_blob_service')
@mock.patch('azext_storage_preview._validators._query_account_key', return_value='querykey')
class TestCopyBatchSource(unittest.TestCase):

    def _assert_no_calls(self, *mocks):
        for m in mocks:
            m.assert_not_called()

    def test_copy_batch_rejects_invalid_source_account_name(self, *mocks):
        for name in INVALID_ACCOUNT_NAMES:
            for extra in ({}, {'source_account_key': 'key'}):
                ns = _batch_copy_namespace(source_account_name=name, source_container='cont', **extra)
                with self.subTest(name=name, extra=extra), self.assertRaises(InvalidArgumentValueError):
                    _validators.get_source_file_or_blob_service_client_track2(_mock_cmd(), ns)
        self._assert_no_calls(*mocks)

    def test_unrecognized_source_uri(self, *mocks):
        for url in UNRECOGNIZED_URLS:
            for sas in (None, 'sv=1&sig=abc'):
                ns = _batch_copy_namespace(source_uri=url, source_sas=sas)
                with self.subTest(url=url, sas=sas), self.assertRaises(InvalidArgumentValueError) as ctx:
                    _validators.get_source_file_or_blob_service_client_track2(_mock_cmd(), ns)
                self.assertNotIn('sig=abc', str(ctx.exception))
        self._assert_no_calls(*mocks)

    def test_valid_source(self, query_account_key, cf_blob_service, cf_share_service, *_):
        ns = _batch_copy_namespace(source_uri='https://SrcAcct.file.core.windows.net/share?sv=1&sig=abc')
        _validators.get_source_file_or_blob_service_client_track2(_mock_cmd(), ns)
        cf_share_service.assert_called_once_with(mock.ANY, {'account_name': 'SrcAcct', 'account_key': None,
                                                            'sas_token': 'sv=1&sig=abc'})

        ns = _batch_copy_namespace(source_account_name='Src-Acct01', source_account_key='key',
                                   source_container='cont')
        _validators.get_source_file_or_blob_service_client_track2(_mock_cmd(), ns)
        cf_blob_service.assert_called_once_with(mock.ANY, {'account_name': 'Src-Acct01', 'account_key': 'key',
                                                           'sas_token': 'gensas'})
        query_account_key.assert_not_called()


class TestFileBatchUrls(unittest.TestCase):

    def test_unrecognized_source_url(self):
        for url in UNRECOGNIZED_URLS:
            ns = Namespace(source=url, account_name=None)
            with self.subTest(url=url), self.assertRaises(InvalidArgumentValueError):
                _validators.process_file_batch_source_parameters(_mock_cmd(), ns)

    def test_unrecognized_destination_url(self):
        source = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, source)
        for url in UNRECOGNIZED_URLS:
            ns = Namespace(source=source, destination=url, account_name=None)
            with self.subTest(url=url), self.assertRaises(InvalidArgumentValueError):
                _validators.process_file_upload_batch_parameters(_mock_cmd(), ns)

    def test_valid_urls(self):
        ns = Namespace(source='https://MyAcct.file.core.windows.net/myshare', account_name=None)
        _validators.process_file_batch_source_parameters(_mock_cmd(), ns)
        self.assertEqual((ns.share_name, ns.account_name), ('myshare', 'MyAcct'))

        ns = Namespace(source='myshare', account_name='acct')
        _validators.process_file_batch_source_parameters(_mock_cmd(), ns)
        self.assertEqual((ns.share_name, ns.account_name), ('myshare', 'acct'))

        source = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, source)
        ns = Namespace(source=source, destination='https://MyAcct.file.core.windows.net/myshare', account_name=None)
        _validators.process_file_upload_batch_parameters(_mock_cmd(), ns)
        self.assertEqual((ns.share_name, ns.account_name), ('myshare', 'MyAcct'))


class _FakeFileClient:
    def __init__(self, path):
        self.path = path
        self.url = 'https://acct.file.core.windows.net/share/' + path

    def get_file_properties(self, **_):
        return Namespace(name=self.path)

    def download_file(self, **_):
        download = mock.MagicMock()
        download.readinto.side_effect = lambda stream: stream.write(self.path.encode())
        return download


class _FakeShareClient:
    account_name = 'acct'

    def __init__(self, tree):
        self.tree = tree
        self.requested = []

    def list_directories_and_files(self, directory):
        return [{'name': name, 'is_directory': is_dir} for name, is_dir in self.tree.get(directory, [])]

    def get_file_client(self, path):
        self.requested.append(path)
        return _FakeFileClient(path)


class TestFileDownloadPaths(unittest.TestCase):

    def setUp(self):
        # nested in a sandbox, so even a regression cannot write next to other temp files
        sandbox = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, sandbox)
        self.destination = os.path.join(sandbox, 'a', 'dest')
        os.makedirs(self.destination)

    def _written(self):
        return sorted(os.path.relpath(os.path.join(root, f), self.destination)
                      for root, _, files in os.walk(self.destination) for f in files)

    @mock.patch.object(file_ops, 'download_file')
    def test_download_batch_rejects_escaping_paths(self, download_file):
        trees = [
            {'': [('ok.txt', False), ('../evil.txt', False)]},
            {'': [('ok.txt', False), ('..', True)], '..': [('evil.txt', False)]},
            {'': [('ok.txt', False), ('dir', True)], 'dir': [('../../evil.txt', False)]},
        ]
        if os.name == 'nt':
            # backslash and drive letters are only path syntax on Windows
            trees += [
                {'': [('ok.txt', False), ('..\\evil.txt', False)]},
                {'': [('ok.txt', False), ('C:/evil.txt', False)]},
                {'': [('ok.txt', False), ('C:evil.txt', False)]},
            ]
        for tree in trees:
            for dryrun in (False, True):
                client = _FakeShareClient(tree)
                with self.subTest(tree=tree, dryrun=dryrun), self.assertRaises(FileOperationError):
                    file_ops.storage_file_download_batch(client, 'share', self.destination, dryrun=dryrun)
                self.assertEqual(client.requested, [])
        download_file.assert_not_called()
        self.assertEqual(self._written(), [])

    def test_download_batch_nested_files(self):
        tree = {'': [('top.txt', False), ('dir', True)], 'dir': [('sub', True), ('a.txt', False)],
                'dir/sub': [('b.txt', False)]}
        expected = sorted(['top.txt', os.path.join('dir', 'a.txt'), os.path.join('dir', 'sub', 'b.txt')])

        with mock.patch.object(file_ops, 'logger') as logger:
            self.assertEqual(file_ops.storage_file_download_batch(_FakeShareClient(tree), 'share', self.destination,
                                                                  dryrun=True), [])
        logged = sorted(c.args[3] for c in logger.warning.call_args_list if len(c.args) == 4)
        self.assertEqual(logged, sorted(os.path.join(self.destination, p) for p in expected))
        self.assertEqual(self._written(), [])

        client = _FakeShareClient(tree)
        result = file_ops.storage_file_download_batch(client, 'share', self.destination)
        self.assertEqual(sorted(client.requested), ['dir/a.txt', 'dir/sub/b.txt', 'top.txt'])
        self.assertEqual(len(result), 3)
        self.assertEqual(self._written(), expected)
        with open(os.path.join(self.destination, 'dir', 'sub', 'b.txt'), 'rb') as f:
            self.assertEqual(f.read(), b'dir/sub/b.txt')

    def test_download_file_to_directory(self):
        names = ['..', 'dir/..'] + (['..\\evil.txt', 'C:evil.txt'] if os.name == 'nt' else [])
        with mock.patch.object(file_ops, 'open', create=True) as open_mock:
            for name in names:
                client = mock.MagicMock()
                client.get_file_properties.return_value.name = name
                with self.subTest(name=name), self.assertRaises(FileOperationError):
                    file_ops.download_file(client, destination_path=self.destination)
                client.download_file.assert_not_called()
        open_mock.assert_not_called()

        file_ops.download_file(_FakeFileClient('dir/ok.txt'), destination_path=self.destination)
        self.assertEqual(self._written(), ['ok.txt'])


AZCOPY_URL_VALIDATORS = [
    (_validators.validate_azcopy_upload_destination_url,
     {'destination_container': 'cont', 'destination_path': 'dir/f.txt'}, 'destination'),
    (_validators.validate_azcopy_download_source_url, {'source_container': 'cont', 'source_path': 'dir/f.txt'},
     'source'),
    (_validators.validate_azcopy_target_url, {'target_container': 'cont', 'target_path': 'dir/f.txt'}, 'target'),
]


@mock.patch('azext_storage_preview.sdkutil.get_blob_service_by_type')
class TestAzCopyAccountName(unittest.TestCase):

    def test_azcopy_rejects_invalid_account_name(self, get_blob_service_by_type):
        get_blob_service_by_type.return_value.__name__ = 'BlockBlobService'
        for validator, args, _ in AZCOPY_URL_VALIDATORS:
            for name in INVALID_ACCOUNT_NAMES:
                ns = Namespace(account_name=name, **args)
                with self.subTest(validator=validator.__name__, name=name), \
                        self.assertRaises(InvalidArgumentValueError):
                    validator(_mock_cmd(), ns)
        get_blob_service_by_type.return_value.assert_not_called()

    def test_azcopy_valid_account_name(self, get_blob_service_by_type):
        from azext_storage_preview.vendored_sdks.azure_storage.v2018_03_28.blob.blockblobservice import \
            BlockBlobService
        get_blob_service_by_type.return_value = BlockBlobService
        for validator, args, attr in AZCOPY_URL_VALIDATORS:
            for name in VALID_ACCOUNT_NAMES:
                ns = Namespace(account_name=name, **args)
                with self.subTest(validator=validator.__name__, name=name):
                    validator(_mock_cmd(), ns)
                    self.assertEqual(getattr(ns, attr), 'https://{}.blob.core.windows.net/cont/dir/f.txt'.format(name))


@mock.patch('azext_storage_preview._validators._query_account_key', return_value='querykey')
class TestAccountKeyLookup(unittest.TestCase):

    def test_invalid_account_name_not_queried(self, query_account_key):
        for name in INVALID_ACCOUNT_NAMES:
            ns = Namespace(account_name=name, account_key=None, sas_token=None, connection_string=None)
            with self.subTest(name=name), self.assertRaises(InvalidArgumentValueError) as ctx:
                _validators.validate_client_parameters(_mock_cmd(), ns)
            self.assertNotIn(name, str(ctx.exception))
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


if __name__ == '__main__':
    unittest.main()
