# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

"""Validate public command examples without executing operations."""

import argparse
import base64
import json
import os
import re
import shlex
import tempfile
import unittest
from unittest.mock import patch

import yaml
from azext_networkcloud import NetworkcloudCommandsLoader
from azure.cli.core.aaz import AAZUndefined
from azure.cli.core.aaz._command_ctx import AAZCommandCtx
from azure.cli.core.mock import DummyCli
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from knack.parser import CLICommandParser

_SHARED_ARGUMENTS = {
    "created",
    "custom",
    "deleted",
    "exists",
    "if_match",
    "if_none_match",
    "interval",
    "no_wait",
    "pagination_limit",
    "pagination_token",
    "skip_token",
    "subscription",
    "timeout",
    "top",
    "updated",
    "yes",
}


class ExampleParser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


class TestCommandExamples(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cli_ctx = DummyCli()
        cls.ssh_public_key = (
            rsa.generate_private_key(65537, 2048)
            .public_key()
            .public_bytes(
                serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH
            )
            .decode()
        )
        loader = NetworkcloudCommandsLoader(cli_ctx=cls.cli_ctx)
        cls.commands = loader.load_command_table(None)
        # Customizations mutate cached schemas; isolate this audit from other unit tests.
        command_classes = {
            base
            for command in cls.commands.values()
            for base in type(command).__mro__
            if base.__module__.startswith("azext_networkcloud.")
        }
        for command_class in command_classes:
            for attribute in ("_args_schema", "_arguments_schema"):
                cache = patch.object(command_class, attribute, None, create=True)
                cache.start()
                cls.addClassCleanup(cache.stop)
        for command in cls.commands.values():
            command.load_arguments()

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(directory.name)
        home = patch.dict(os.environ, {"HOME": directory.name})
        home.start()
        self.addCleanup(home.stop)
        os.mkdir(".ssh")
        with open(".ssh/id_rsa.pub", "w", encoding="utf-8") as stream:
            stream.write(self.ssh_public_key)
        with open(
            "aggregator-or-single-rack-definition.json", "w", encoding="utf-8"
        ) as stream:
            json.dump(
                {
                    "rackSerialNumber": "rackSerialNumber",
                    "rackSkuId": "/subscriptions/00000000-0000-0000-0000-000000000000/"
                    "providers/Microsoft.NetworkCloud/rackSkus/rackSkuName",
                },
                stream,
            )
        network = patch(
            "requests.sessions.Session.request",
            side_effect=AssertionError("Example validation must not send requests"),
        )
        network.start()
        self.addCleanup(network.stop)

    @staticmethod
    def examples(command):
        help_data = (
            yaml.safe_load(command.help)
            if isinstance(command.help, str)
            else command.help
        )
        return help_data.get("examples", [])

    def parse_example(self, command, example):
        parser = ExampleParser(
            prog=f"az {command.name}", add_help=False, allow_abbrev=False
        )
        for argument in command.arguments.values():
            CLICommandParser._add_argument(parser, argument)
        parser.add_argument("--subscription")
        parser.set_defaults(**{action.dest: AAZUndefined for action in parser._actions})
        tokens = shlex.split(example["text"])
        prefix = ["az", *command.name.split()]
        prefix_length = len(prefix)
        self.assertEqual(tokens[:prefix_length], prefix)
        next_token = base64.b64encode(
            json.dumps({"next_link": None, "offset": 0}).encode()
        ).decode()
        tokens = [
            (
                next_token
                if token == "$NEXT_TOKEN"
                else token.replace("$SSH_PUBLIC_KEY", self.ssh_public_key).replace(
                    "$HOME", os.environ["HOME"]
                )
            )
            for token in tokens[prefix_length:]
        ]
        return vars(parser.parse_args(tokens))

    def test_examples_are_valid(self):
        for name, command in self.commands.items():
            for example in self.examples(command):
                with self.subTest(command=name, example=example["name"]):
                    context = AAZCommandCtx(
                        cli_ctx=self.cli_ctx,
                        schema=command.get_arguments_schema(),
                        command_args=self.parse_example(command, example),
                    )
                    context.format_args()

    def test_parameter_values_are_double_quoted(self):
        token = (
            r'(?:(?:--[\w-]+|[A-Za-z_][\w.-]*)=)?"(?:\\.|[^"\\])*"|--[\w-]+|-[A-Za-z]'
        )
        for name, command in self.commands.items():
            for example in self.examples(command):
                with self.subTest(command=name, example=example["name"]):
                    arguments = example["text"].removeprefix(f"az {name}").strip()
                    if arguments:
                        self.assertRegex(
                            arguments, rf"^(?:{token})(?:\s+(?:{token}))*$"
                        )

    def test_resource_arguments_have_examples(self):
        for name, command in self.commands.items():
            with self.subTest(command=name):
                examples = self.examples(command)
                self.assertTrue(examples, f"No examples for {name}")
                used = {
                    dest
                    for example in examples
                    for dest, value in self.parse_example(command, example).items()
                    if value is not AAZUndefined
                }
                missing = set(command.arguments) - used - _SHARED_ARGUMENTS
                self.assertFalse(
                    missing, f"Parameters without examples: {sorted(missing)}"
                )

    def test_shared_arguments_have_examples(self):
        available = {"subscription"}
        used = set()
        for command in self.commands.values():
            available.update(set(command.arguments) & _SHARED_ARGUMENTS)
            for example in self.examples(command):
                used.update(
                    dest
                    for dest, value in self.parse_example(command, example).items()
                    if value is not AAZUndefined
                )
        missing = available - used
        self.assertFalse(
            missing, f"Shared parameters without examples: {sorted(missing)}"
        )
