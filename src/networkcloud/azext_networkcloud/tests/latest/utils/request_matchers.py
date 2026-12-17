# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

"""Additional request matching for fields added to migrated playback fixtures."""

import json


def match_updated_fields(request, recording):
    """Compare refreshed fields without requiring unrelated historical body changes."""
    actual = json.loads(request.body or "{}")
    expected = json.loads(recording.body or "{}")
    fields = (
        ("properties", "networkFabricSettings"),
        ("properties", "subnetId"),
        ("safeguardMode",),
    )
    missing = object()
    for path in fields:
        actual_value = actual
        expected_value = expected
        for key in path:
            actual_value = (
                actual_value.get(key, missing)
                if isinstance(actual_value, dict)
                else missing
            )
            expected_value = (
                expected_value.get(key, missing)
                if isinstance(expected_value, dict)
                else missing
            )
        assert actual_value == expected_value, f"{'.'.join(path)} differs"
