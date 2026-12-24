# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import os
import unittest


def get_test_data_file_path(filename):
    curr_dir = os.path.dirname(os.path.realpath(__file__))
    return os.path.join(curr_dir, "data", filename)


def symlink_or_skip(target, link, *, target_is_directory=False):
    try:
        os.symlink(target, link, target_is_directory=target_is_directory)
    except OSError as ex:
        if getattr(ex, "winerror", None) == 1314:
            raise unittest.SkipTest("Creating a symbolic link requires Windows developer mode or privilege") from ex
        raise
