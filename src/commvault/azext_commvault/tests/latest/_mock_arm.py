# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

"""A local mock of Azure Resource Manager that serves one OpenAPI (Swagger) specification.

It routes each request to the specification's operation, reports whatever the specification doesn't allow (an unknown
path, another api-version, a missing bearer token, a request body that breaks the schema or carries unknown or read-only
properties) and answers with the specification's example responses. Long-running operations finish on the first poll.
"""

import copy
import glob
import json
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import jsonschema

USER_CONTEXT_TOKEN_HEADER = 'x-ms-liftr-cv-user-context-token'
_METHODS = ('get', 'put', 'post', 'patch', 'delete')


def _read(path):
    with open(path, encoding='utf-8') as file:
        return json.load(file)


def _load(swagger_path):
    """Return the swagger and all definitions it uses. Definitions of referenced files become `<file>.<name>`."""
    swagger_path = os.path.normpath(os.path.abspath(swagger_path))
    swagger = _read(swagger_path)
    definitions, loaded = {}, set()

    def localize(node, path):
        if isinstance(node, dict):
            ref = node.get('$ref')
            if isinstance(ref, str) and '#/definitions/' in ref:
                file_part, name = ref.split('#/definitions/')
                target = os.path.normpath(os.path.join(os.path.dirname(path), file_part)) if file_part else path
                if target != swagger_path:
                    load(target)
                    name = f'{os.path.splitext(os.path.basename(target))[0]}.{name}'
                node['$ref'] = '#/definitions/' + name
            for value in node.values():
                localize(value, path)
        elif isinstance(node, list):
            for value in node:
                localize(value, path)

    def load(path):
        if path not in loaded:
            loaded.add(path)
            document_definitions = _read(path).get('definitions', {})
            prefix = os.path.splitext(os.path.basename(path))[0]
            definitions.update({f'{prefix}.{name}': value for name, value in document_definitions.items()})
            localize(document_definitions, path)

    localize(swagger, swagger_path)
    definitions.update(swagger.get('definitions', {}))
    return swagger, definitions


def _json_schema_definitions(definitions):
    """Adapt the swagger definitions to JSON schema: read-only properties are never required in a request and
    `x-nullable` allows null."""
    definitions = copy.deepcopy(definitions)

    def adapt(node):
        if isinstance(node, dict):
            properties = node.get('properties')
            if properties and 'required' in node:
                node['required'] = [name for name in node['required']
                                    if not (properties.get(name) or {}).get('readOnly')]
            if node.get('x-nullable') and isinstance(node.get('type'), str):
                node['type'] = [node['type'], 'null']
            for value in node.values():
                adapt(value)
        elif isinstance(node, list):
            for value in node:
                adapt(value)
    adapt(definitions)
    return definitions


class _Operation:  # pylint: disable=too-few-public-methods
    def __init__(self, path, method, operation):
        self.method = method.upper()
        self.operation_id = operation['operationId']
        self.long_running = bool(operation.get('x-ms-long-running-operation'))
        self.regex = re.compile('^' + re.sub(r'\\\{[^}]+\\\}', '[^/]+', re.escape(path.rstrip('/'))) + '/?$',
                                re.IGNORECASE)
        body = next((p for p in operation.get('parameters', []) if p.get('in') == 'body'), None)
        self.body_schema = body['schema'] if body else None
        self.body_required = bool(body and body.get('required'))


class MockArm:
    """Serve `swagger_path` on a free local port. `requests` lists every request after the last `reset()`."""

    def __init__(self, swagger_path, api_version):
        self.api_version = api_version
        swagger, self._definitions = _load(swagger_path)
        self._schema_definitions = _json_schema_definitions(self._definitions)
        self._operations = [_Operation(path, method, item[method])
                            for path, item in swagger['paths'].items() for method in _METHODS if method in item]
        self._examples = {}
        for example_path in glob.glob(os.path.join(os.path.dirname(swagger_path), 'examples', '*.json')):
            example = _read(example_path)
            if 'operationId' in example:
                self._examples.setdefault(example['operationId'], []).append(example)
        self._lock = threading.Lock()
        self._polls = {}
        self.requests = []
        self._server = ThreadingHTTPServer(('127.0.0.1', 0), _Handler)
        self._server.arm = self
        self.url = f'http://127.0.0.1:{self._server.server_address[1]}'

    def start(self):
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def stop(self):
        self._server.shutdown()
        self._server.server_close()

    def reset(self):
        with self._lock:
            self.requests = []

    def _resolve(self, schema):
        while isinstance(schema, dict) and '$ref' in schema:
            schema = self._definitions[schema['$ref'].split('/')[-1]]
        return schema

    def _properties(self, schema):
        schema = self._resolve(schema)
        properties = dict(schema.get('properties', {}))
        for part in schema.get('allOf', []):
            properties.update(self._properties(part))
        return properties

    def _additional_properties(self, schema):
        schema = self._resolve(schema)
        if 'additionalProperties' in schema:
            return schema['additionalProperties']
        return next((value for value in (self._additional_properties(part) for part in schema.get('allOf', []))
                     if value is not None), None)

    def _undeclared_properties(self, schema, value, path='$'):
        """Unknown and read-only properties, which JSON schema validation of the swagger doesn't report."""
        schema = self._resolve(schema)
        problems = []
        if isinstance(value, dict):
            properties = self._properties(schema)
            additional = self._additional_properties(schema)
            for name, item in value.items():
                if name in properties:
                    if self._resolve(properties[name]).get('readOnly') or properties[name].get('readOnly'):
                        problems.append(f'read-only property sent: {path}.{name}')
                    problems += self._undeclared_properties(properties[name], item, f'{path}.{name}')
                elif isinstance(additional, dict):
                    problems += self._undeclared_properties(additional, item, f'{path}.{name}')
                elif additional is not True and (properties or schema.get('allOf')):
                    problems.append(f'unknown property: {path}.{name}')
        elif isinstance(value, list) and schema.get('items'):
            for index, item in enumerate(value):
                problems += self._undeclared_properties(schema['items'], item, f'{path}[{index}]')
        return problems

    def _check(self, operation, query, headers, body):
        problems = []
        if query.get('api-version') != self.api_version:
            problems.append(f"api-version is {query.get('api-version')!r}, expected {self.api_version!r}")
        if not (headers.get('Authorization') or '').lower().startswith('bearer '):
            problems.append('no bearer token in the Authorization header')
        if operation.body_schema is None:
            if body not in (None, {}):
                problems.append('the operation takes no request body')
        elif body is None:
            if operation.body_required:
                problems.append('the required request body is missing')
        else:
            if 'json' not in (headers.get('Content-Type') or '').lower():
                problems.append(f"the Content-Type is {headers.get('Content-Type')!r}")
            validator = jsonschema.Draft7Validator({**operation.body_schema, 'definitions': self._schema_definitions})
            problems += [f"schema: {'/'.join(map(str, error.absolute_path))}: {error.message[:200]}"
                         for error in validator.iter_errors(body)]
            problems += self._undeclared_properties(operation.body_schema, body)
        return problems

    def handle(self, method, raw_path, headers, raw_body):
        """Return `(status, body, headers)` for a request and record it."""
        url = urlparse(raw_path)
        poll = re.match(r'^/__poll/(\d+)$', url.path)
        if poll:
            with self._lock:
                final = self._polls.get(int(poll.group(1)))
            if final is None:
                return 404, None, {}
            if final == 'status':
                return 200, {'status': 'Succeeded'}, {}
            return final[0], final[1], {}

        operation = next((o for o in self._operations if o.method == method and o.regex.match(url.path)), None)
        record = {'method': method, 'path': url.path, 'operation': operation and operation.operation_id,
                  'user_context_token': USER_CONTEXT_TOKEN_HEADER in {name.lower() for name in headers.keys()}}
        try:
            body = json.loads(raw_body.decode('utf-8-sig')) if raw_body else None
            problems = [] if operation else ['no operation of the specification matches the request']
        except ValueError as ex:
            body, problems = None, [f'the request body is not JSON: {ex}']
        if operation:
            query = {name: values[0] for name, values in parse_qs(url.query).items()}
            problems += self._check(operation, query, headers, body)
        example = operation and max(self._examples.get(operation.operation_id, []),
                                    key=lambda e: len(e.get('responses', {})), default=None)
        if operation and not example:
            problems.append('the specification has no example to answer with')
        if not example:
            record.update(status=404, problems=problems)
            with self._lock:
                self.requests.append(record)
            return 404, {'error': {'code': 'NotFound', 'message': '; '.join(problems)}}, {}

        responses = example['responses']
        codes = sorted(int(code) for code in responses)
        status = next((code for code in ((201, 202) if operation.long_running else ()) if code in codes), None)
        status = status or next((code for code in codes if code in (200, 201)), codes[0])
        response = responses[str(status)]
        final = next(((code, responses[str(code)].get('body')) for code in (200, 204) if code in codes), (204, None))
        response_headers = {}
        for name, value in (response.get('headers') or {}).items():
            if name.lower() in ('azure-asyncoperation', 'location'):
                with self._lock:
                    poll_id = len(self._polls) + 1
                    self._polls[poll_id] = 'status' if name.lower() == 'azure-asyncoperation' else final
                response_headers[name] = f'{self.url}/__poll/{poll_id}'
                response_headers['Retry-After'] = '0'
            else:
                response_headers[name] = str(value)
        response_body = response.get('body')
        if isinstance(response_body, dict):
            # the examples' next links point at hosts that a client would really call
            response_body = {name: value for name, value in response_body.items() if name != 'nextLink'}
        record.update(status=status, problems=problems)
        with self._lock:
            self.requests.append(record)
        return status, response_body, response_headers


class _Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, format, *args):  # pylint: disable=redefined-builtin
        pass

    def _respond(self):
        length = int(self.headers.get('Content-Length') or 0)
        status, body, headers = self.server.arm.handle(self.command, self.path, self.headers,
                                                       self.rfile.read(length) if length else b'')
        payload = json.dumps(body).encode('utf-8') if body is not None and status != 204 else b''
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(payload)))
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(payload)

    do_GET = do_PUT = do_POST = do_PATCH = do_DELETE = _respond
