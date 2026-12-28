# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import unittest
from unittest import mock

from azext_amg import custom, sync


class DashboardSyncTests(unittest.TestCase):
    def setUp(self):
        source_root = '/subscriptions/sub/resourceGroups/rg/providers/Microsoft.Dashboard/grafana/'
        self.source = source_root + 'source'
        self.destination = source_root + 'destination'

        patcher = mock.patch.multiple(
            sync, _health_endpoint_reachable=mock.DEFAULT, _get_data_plane_creds=mock.DEFAULT,
            _get_grafana_endpoint=mock.DEFAULT, list_folders=mock.DEFAULT, list_data_sources=mock.DEFAULT,
            list_dashboards=mock.DEFAULT, resolve_dashboard_v2_api_version=mock.DEFAULT,
            read_dashboard=mock.DEFAULT, send_grafana_get=mock.DEFAULT, send_grafana_post=mock.DEFAULT,
            delete_dashboard=mock.DEFAULT, _create_dashboard=mock.DEFAULT, print_styled_text=mock.DEFAULT,
        )
        self.mocks = patcher.start()
        self.addCleanup(patcher.stop)
        self.mocks['_get_data_plane_creds'].return_value = (None, 'test-token')
        self.mocks['_get_grafana_endpoint'].side_effect = ['https://source.example', 'https://destination.example']
        folders = [{'uid': 'dashboards', 'title': 'Dashboards'}, {'uid': 'panels', 'title': 'Shared panels'}]
        self.mocks['list_folders'].return_value = folders
        self.mocks['list_data_sources'].return_value = []
        self.mocks['list_dashboards'].return_value = [{'uid': 'dashboard'}]
        self.mocks['resolve_dashboard_v2_api_version'].return_value = None
        self.mocks['read_dashboard'].return_value = {
            'dashboard': {'title': 'Service health', 'panels': [{'libraryPanel': {'uid': 'panel'}}]},
            'meta': {'folderTitle': 'Dashboards', 'folderUid': 'dashboards'},
        }
        self.mocks['send_grafana_get'].return_value = (200, {
            'result': {'uid': 'panel', 'name': 'Requests', 'folderUid': 'panels', 'model': {}, 'kind': 1,
                       'meta': {'folderName': 'Shared panels'}},
        })
        self.mocks['send_grafana_post'].return_value = (200, {})

    def test_excluding_library_panel_preserves_destination_dashboard(self):
        cmd = object()
        custom.sync_dashboard(cmd, self.source, self.destination, folders_to_exclude=['Shared panels'])

        self.mocks['send_grafana_get'].assert_called_once()
        self.mocks['send_grafana_post'].assert_not_called()
        self.mocks['delete_dashboard'].assert_not_called()
        self.mocks['_create_dashboard'].assert_not_called()
        summary = self.mocks['print_styled_text'].call_args.args[0]
        self.assertIn('Service health', [label for _, label in summary])

    def test_sync_replaces_dashboard_after_syncing_its_library_panel(self):
        cmd = object()
        operations = mock.Mock()
        for name in ('send_grafana_post', 'delete_dashboard', '_create_dashboard'):
            operations.attach_mock(self.mocks[name], name)
        custom.sync_dashboard(cmd, self.source, self.destination)

        self.assertEqual([call[0] for call in operations.mock_calls],
                         ['send_grafana_post', 'delete_dashboard', '_create_dashboard'])
        self.mocks['delete_dashboard'].assert_called_once_with(
            cmd, 'destination', 'dashboard', resource_group_name='rg', ignore_error=True, subscription='sub')
        self.mocks['_create_dashboard'].assert_called_once_with(
            cmd, 'destination', definition=self.mocks['read_dashboard'].return_value,
            overwrite=True, folder_uid='dashboards', resource_group_name='rg', for_sync=True)

    def test_dry_run_does_not_write_dashboard_or_library_panel(self):
        custom.sync_dashboard(object(), self.source, self.destination, dry_run=True)

        self.mocks['send_grafana_get'].assert_called_once()
        self.mocks['send_grafana_post'].assert_not_called()
        self.mocks['delete_dashboard'].assert_not_called()
        self.mocks['_create_dashboard'].assert_not_called()


    def test_missing_library_panel_preserves_destination_dashboard(self):
        self._assert_failed_library_panel_read_preserves_dashboard(404)

    def test_library_panel_server_error_preserves_destination_dashboard(self):
        self._assert_failed_library_panel_read_preserves_dashboard(500)

    def _assert_failed_library_panel_read_preserves_dashboard(self, status):
        self.mocks['send_grafana_get'].return_value = (status, {'message': 'Panel lookup failed'})

        custom.sync_dashboard(object(), self.source, self.destination)

        self.mocks['send_grafana_get'].assert_called_once()
        self.mocks['send_grafana_post'].assert_not_called()
        self.mocks['delete_dashboard'].assert_not_called()
        self.mocks['_create_dashboard'].assert_not_called()
        summary = [label for _, label in self.mocks['print_styled_text'].call_args.args[0]]
        skipped = summary.index("\n\nDashboards skipped:")
        self.assertNotIn('Service health', summary[:skipped])
        self.assertIn('Service health', summary[skipped:])


if __name__ == '__main__':
    unittest.main()
