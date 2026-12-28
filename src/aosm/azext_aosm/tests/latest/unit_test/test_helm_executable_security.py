# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------
import tarfile
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import MagicMock, patch

from azure.cli.core.azclierror import InvalidArgumentValueError

from azext_aosm.inputs.helm_chart_input import HelmChartInput


class TestHelmExecutableSecurity(TestCase):
    def _create_chart_input(self, **kwargs):
        chart_directory = (
            Path(__file__).parent.parent
            / "mock_cnf"
            / "helm-charts"
            / "nf-agent-cnf"
        )
        return HelmChartInput(
            artifact_name="test-valid",
            artifact_version="1.0.0",
            chart_path=chart_directory,
            **kwargs,
        )

    def test_validate_template_executes_resolved_helm_path(self):
        helm_chart_input = self._create_chart_input()

        with tempfile.TemporaryDirectory() as temp_dir:
            helm_path = str(Path(temp_dir, "helm.exe").resolve())
            completed_process = MagicMock(stdout=b"rendered template")

            with patch(
                "azext_aosm.inputs.helm_chart_input.resolve_executable",
                return_value=helm_path,
            ), patch(
                "azext_aosm.inputs.helm_chart_input.subprocess.run",
                return_value=completed_process,
            ) as mock_run:
                helm_chart_input.validate_template()

        self.assertEqual(mock_run.call_args.args[0][0], helm_path)
        self.assertTrue(Path(mock_run.call_args.args[0][0]).is_absolute())

    def test_validate_template_places_chart_name_after_end_of_options(self):
        helm_chart_input = self._create_chart_input()
        helm_chart_input.artifact_name = "--post-renderer=sh"
        completed_process = MagicMock(stdout=b"rendered template")

        with patch(
            "azext_aosm.inputs.helm_chart_input.resolve_executable",
            return_value="/usr/bin/helm",
        ), patch(
            "azext_aosm.inputs.helm_chart_input.subprocess.run",
            return_value=completed_process,
        ) as mock_run:
            helm_chart_input.validate_template()

        self.assertEqual(
            mock_run.call_args.args[0],
            [
                "/usr/bin/helm",
                "template",
                "--",
                "--post-renderer=sh",
                helm_chart_input.chart_path,
            ],
        )

    def test_validate_template_places_values_before_end_of_options(self):
        values_path = "/tmp/custom-values.yaml"
        helm_chart_input = self._create_chart_input()
        helm_chart_input.default_config_path = values_path
        helm_chart_input.artifact_name = "--post-renderer=sh"
        completed_process = MagicMock(stdout=b"rendered template")

        with patch(
            "azext_aosm.inputs.helm_chart_input.resolve_executable",
            return_value="/usr/bin/helm",
        ), patch(
            "azext_aosm.inputs.helm_chart_input.subprocess.run",
            return_value=completed_process,
        ) as mock_run:
            helm_chart_input.validate_template()

        self.assertEqual(
            mock_run.call_args.args[0],
            [
                "/usr/bin/helm",
                "template",
                "--values",
                values_path,
                "--",
                "--post-renderer=sh",
                helm_chart_input.chart_path,
            ],
        )

    def test_from_chart_path_rejects_invalid_directory_chart_names(self):
        for chart_name in ("--post-renderer=sh", "", 123):
            with self.subTest(
                chart_name=chart_name
            ), tempfile.TemporaryDirectory() as temp_dir:
                chart_path = Path(temp_dir)
                self._write_chart(chart_path, chart_name)

                with self.assertRaises(InvalidArgumentValueError):
                    HelmChartInput.from_chart_path(chart_path)

    def test_from_chart_path_rejects_invalid_packaged_chart_names(self):
        for chart_name in ("--post-renderer=sh", "", 123):
            with self.subTest(
                chart_name=chart_name
            ), tempfile.TemporaryDirectory() as temp_dir:
                root = Path(temp_dir)
                chart_path = root / "chart"
                chart_path.mkdir()
                self._write_chart(chart_path, chart_name)
                package_path = root / "chart.tgz"

                with tarfile.open(package_path, "w:gz") as package:
                    package.add(chart_path, arcname="chart")

                with self.assertRaises(InvalidArgumentValueError):
                    HelmChartInput.from_chart_path(package_path)

    @staticmethod
    def _write_chart(chart_path: Path, chart_name) -> None:
        chart_name_yaml = "" if chart_name == "" else str(chart_name)
        if isinstance(chart_name, int):
            chart_name_yaml = str(chart_name)

        (chart_path / "Chart.yaml").write_text(
            f"name: {chart_name_yaml}\nversion: 1.0.0\n",
            encoding="utf-8",
        )
        (chart_path / "values.yaml").write_text("{}\n", encoding="utf-8")
