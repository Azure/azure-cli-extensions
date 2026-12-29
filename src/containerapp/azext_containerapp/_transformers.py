# coding=utf-8
# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------
# pylint: disable=bare-except, line-too-long

import json
from knack.log import get_logger

from azure.cli.command_modules.containerapp._utils import safe_set, safe_get
from azure.cli.core.azclierror import ResourceNotFoundError

from .containerapp_env_telemetry_decorator import DATA_DOG_DEST, APP_INSIGHTS_DEST

logger = get_logger(__name__)


def transform_sensitive_values(response_json):
    for container in safe_get(response_json, "properties", "template", "containers", default=[]):
        if "env" in container:
            for env in container["env"]:
                if env.get("value"):
                    del env["value"]

    if safe_get(response_json, "properties", "template") and "scale" in response_json["properties"]["template"]:
        for rule in safe_get(response_json, "properties", "template", "scale", "rules", default=[]):
            for (key, val) in rule.items():
                if key != "name":
                    if val.get("metadata"):
                        val["metadata"] = dict((k, "") for k, v in val.get("metadata").items())

    if safe_get(response_json, "properties", "configuration", "eventTriggerConfig") and "scale" in response_json["properties"]["configuration"]["eventTriggerConfig"]:
        for rule in safe_get(response_json, "properties", "configuration", "eventTriggerConfig", "scale", "rules", default=[]):
            if rule.get("metadata"):
                rule["metadata"] = dict((k, "") for k, v in rule.get("metadata").items())

    return response_json


def transform_telemetry_data_dog_values(response_json):
    containerapp_env_def = response_json

    r = safe_get(containerapp_env_def, "properties", "openTelemetryConfiguration", "destinationsConfiguration", "dataDogConfiguration")

    if r is not None:
        if "key" in safe_get(containerapp_env_def, "properties", "openTelemetryConfiguration", "destinationsConfiguration", "dataDogConfiguration"):
            safe_set(r, "key", value=None)

        safe_set(r, "site", value=safe_get(containerapp_env_def, "properties", "openTelemetryConfiguration", "destinationsConfiguration", "dataDogConfiguration", "site"))

        enable_open_telemetry_traces = False
        existing_traces = safe_get(containerapp_env_def, "properties", "openTelemetryConfiguration", "tracesConfiguration", "destinations")
        if existing_traces and DATA_DOG_DEST in existing_traces:
            enable_open_telemetry_traces = True

        safe_set(r, "enableOpenTelemetryTraces", value=enable_open_telemetry_traces)

        enable_open_telemetry_metrics = False
        existing_metrics = safe_get(containerapp_env_def, "properties", "openTelemetryConfiguration", "metricsConfiguration", "destinations")
        if existing_metrics and DATA_DOG_DEST in existing_metrics:
            enable_open_telemetry_metrics = True

        safe_set(r, "enableOpenTelemetryMetrics", value=enable_open_telemetry_metrics)

    return r


def transform_telemetry_app_insights_values(response_json):
    containerapp_env_def = response_json

    r = safe_get(containerapp_env_def, "properties", "appInsightsConfiguration")

    if r is not None:
        if "connectionString" in safe_get(containerapp_env_def, "properties", "appInsightsConfiguration"):
            safe_set(r, "connectionString", value=None)

        enable_open_telemetry_traces = False
        existing_traces = safe_get(containerapp_env_def, "properties", "openTelemetryConfiguration", "tracesConfiguration", "destinations")
        if existing_traces and APP_INSIGHTS_DEST in existing_traces:
            enable_open_telemetry_traces = True

        safe_set(r, "enableOpenTelemetryTraces", value=enable_open_telemetry_traces)

        enable_open_telemetry_logs = False
        existing_logs = safe_get(containerapp_env_def, "properties", "openTelemetryConfiguration", "logsConfiguration", "destinations")
        if existing_logs and APP_INSIGHTS_DEST in existing_logs:
            enable_open_telemetry_logs = True

        safe_set(r, "enableOpenTelemetryLogs", value=enable_open_telemetry_logs)

    return r


# pylint: disable=too-many-nested-blocks
def transform_telemetry_otlp_values(response_json):
    containerapp_env_def = response_json

    existing_otlps = safe_get(containerapp_env_def, "properties", "openTelemetryConfiguration", "destinationsConfiguration", "otlpConfigurations")
    existing_traces = safe_get(containerapp_env_def, "properties", "openTelemetryConfiguration", "tracesConfiguration", "destinations")
    existing_logs = safe_get(containerapp_env_def, "properties", "openTelemetryConfiguration", "logsConfiguration", "destinations")
    existing_metrics = safe_get(containerapp_env_def, "properties", "openTelemetryConfiguration", "metricsConfiguration", "destinations")

    if existing_otlps is not None:
        for otlp in existing_otlps:
            if "headers" in otlp:
                headers_dict = otlp["headers"]
                if headers_dict:
                    for header in headers_dict:
                        if "value" in header:
                            header["value"] = None
                            enable_open_telemetry_traces = False

            otlp_name = safe_get(otlp, "name")

            enable_open_telemetry_traces = False
            if existing_traces and otlp_name in existing_traces:
                enable_open_telemetry_traces = True

            safe_set(otlp, "enableOpenTelemetryTraces", value=enable_open_telemetry_traces)

            enable_open_telemetry_logs = False
            if existing_logs and otlp_name in existing_logs:
                enable_open_telemetry_logs = True

            safe_set(otlp, "enableOpenTelemetryLogs", value=enable_open_telemetry_logs)

            enable_open_telemetry_metrics = False
            if existing_metrics and otlp_name in existing_metrics:
                enable_open_telemetry_metrics = True

            safe_set(otlp, "enableOpenTelemetryMetrics", value=enable_open_telemetry_metrics)

    return existing_otlps


def transform_telemetry_otlp_values_by_name_wrapper(args):
    def transform_telemetry_otlp_values_by_name(response_json):
        if '--otlp-name' in args:
            otlp_name = args[args.index("--otlp-name") + 1]
            if not otlp_name:
                raise ResourceNotFoundError("Otlp entry does not exist, please retry with different name")
            existing_otlps = safe_get(response_json, "properties", "openTelemetryConfiguration", "destinationsConfiguration", "otlpConfigurations")
            otlp = [p for p in existing_otlps if p["name"].lower() == otlp_name.lower()]
            if otlp:
                existing_otlps = otlp
            else:
                raise ResourceNotFoundError(f"Otlp entry with name --otlp-name {otlp_name} does not exist, please retry with different name")
            safe_set(response_json, "properties", "openTelemetryConfiguration", "destinationsConfiguration", "otlpConfigurations", value=existing_otlps)
            existing_otlps = transform_telemetry_otlp_values(response_json)
            if existing_otlps:
                return existing_otlps[0]

        raise ResourceNotFoundError(f"Otlp entry with name --otlp-name {otlp_name} does not exist, please retry with different name")

    return transform_telemetry_otlp_values_by_name


def transform_function_list(result):
    from collections import OrderedDict

    if not result:
        return []

    functions = result.get('value', []) if isinstance(result, dict) else result
    table = []
    for func in functions:
        if isinstance(func, dict):
            name = func.get('name', '')
            location = func.get('location', '')
            properties = func.get('properties', {})
            trigger_type = properties.get('triggerType', '').replace('Trigger', '')
            disabled = properties.get('isDisabled', False)

            table.append(OrderedDict([
                ('Name', name),
                ('Location', location),
                ('TriggerType', trigger_type),
                ('IsDisabled', str(disabled)),
                ('Language', properties.get('language', ''))
            ]))

    return table


def transform_function_show(result):
    from collections import OrderedDict

    if not result:
        return []

    properties = result.get('properties', {})
    table = []
    table.append(OrderedDict([('Property', 'Name'), ('Value', result.get('name', ''))]))
    table.append(OrderedDict([('Property', 'Location'), ('Value', result.get('location', ''))]))
    table.append(OrderedDict([('Property', 'TriggerType'), ('Value', properties.get('triggerType', ''))]))
    table.append(OrderedDict([('Property', 'IsDisabled'), ('Value', str(properties.get('isDisabled', False)))]))
    table.append(OrderedDict([('Property', 'Language'), ('Value', properties.get('language', ''))]))
    table.append(OrderedDict([('Property', 'InvokeUrl'), ('Value', properties.get('invokeUrlTemplate', ''))]))

    return table


def process_app_insights_response(response):
    if not response or 'tables' not in response:
        return []

    results = []
    for table in response['tables']:
        if 'columns' in table and 'rows' in table:
            columns = [col['name'] for col in table['columns']]
            for row in table['rows']:
                if len(row) == len(columns):
                    result_obj = {}
                    for i, value in enumerate(row):
                        result_obj[columns[i]] = value
                    results.append(result_obj)

    return results


def transform_function_traces(result):
    from collections import OrderedDict
    if not result:
        return []

    traces = result if isinstance(result, list) else []

    table = []
    for trace in traces:
        if isinstance(trace, dict):
            table.append(OrderedDict([
                ('Timestamp', trace.get('timestamp', '')),
                ('Success', trace.get('success', '')),
                ('ResultCode', trace.get('resultCode', '')),
                ('DurationInMilliSeconds', trace.get('durationInMilliSeconds', '')),
                ('InvocationId', trace.get('invocationId', '')),
                ('OperationId', trace.get('operationId', '')),
                ('OperationName', trace.get('operationName', '')),
                ('FunctionNameFromCustomDimension', trace.get('functionNameFromCustomDimension', ''))
            ]))

    return table


def transform_debug_command_output(raw_output):
    try:
        if "$id" in raw_output:
            del raw_output["$id"]

        if "output" in raw_output:
            output_str = raw_output["output"]
            try:
                parsed_output = json.loads(output_str)
                return parsed_output
            except json.JSONDecodeError:
                decoded_output = output_str.encode().decode('unicode_escape')
                return decoded_output
        else:
            return raw_output

    except (KeyError, UnicodeDecodeError):
        if "$id" in raw_output:
            del raw_output["$id"]
        return raw_output


def transform_function_keys_show(result):
    from collections import OrderedDict

    if not result:
        return []

    if isinstance(result, dict) and "value" in result:
        key_data = result["value"]
        table = []
        table.append(OrderedDict([('Property', 'Name'), ('Value', key_data.get('name', ''))]))
        table.append(OrderedDict([('Property', 'Value'), ('Value', key_data.get('value', ''))]))
        return table

    return []


def transform_function_keys_set(result):
    from collections import OrderedDict

    key_data = result.get("value") if isinstance(result, dict) else None
    if isinstance(key_data, dict):
        return [OrderedDict([('Property', 'Name'), ('Value', key_data.get('name', ''))])]

    return []


def transform_function_keys_list(result):
    from collections import OrderedDict
    if not result:
        return []

    if isinstance(result, dict) and "value" in result:
        value_data = result["value"]
        if isinstance(value_data, dict) and "keys" in value_data:
            keys = value_data["keys"]
            table = []
            for key in keys:
                if isinstance(key, dict):
                    table.append(OrderedDict([
                        ('Name', key.get('name', '')),
                        ('Value', key.get('value', ''))
                    ]))
            return table

    return []


def transform_containerapp_list_output_with_kind(apps):
    """Transform containerapp list output to include the 'kind' field."""
    result = []
    for app in apps:
        props = ['name', 'location', 'resourceGroup', 'provisioningState']
        item = {k: app[k] for k in app if k in props}
        item['kind'] = app.get('kind', None)
        try:
            item['fqdn'] = app['properties']['configuration']['ingress']['fqdn']
        except:  # pylint: disable=bare-except
            item['fqdn'] = None
        result.append(item)
    return result
