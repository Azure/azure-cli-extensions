// Copyright (c) Microsoft Corporation. All rights reserved.
// Licensed under the MIT License. See License.txt in the project root.
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { test } = require('node:test');
const vm = require('node:vm');

const script = /<script nonce="[^"]+">([\s\S]*?)<\/script>/.exec(readFileSync(0, 'utf8'))[1]
  .replace(/const BOOT = .*;\r?\n/, 'const BOOT = boot;\n');
const type = 'storage.target', sid = `${type}-1`;
const createFields = ['targetStorageAccountId', 'targetFileShareName', 'targetFileShareProvisioningModel'];
const optionalCreateFields = ['targetFileShareTier', 'targetFileShareQuotaGiB',
  'targetFileShareProvisionedIops', 'targetFileShareProvisionedBandwidthMibps'];
const shareId = 'targetFileShareId', action = 'targetResourceAction';
const fields = Object.fromEntries([action, shareId, ...createFields, ...optionalCreateFields]
  .map(f => [f, { type: 'string', required: false, scope: 'Entity', isEditable: true }]));
fields[action].allowedValues = ['Create', 'Validate'];
const rules = [
  {
    if: { properties: { [action]: { const: 'Create' } }, required: [action] },
    then: { required: createFields, properties: { [shareId]: false } }
  },
  {
    if: { properties: { [action]: { const: 'Validate' } }, required: [action] },
    then: { required: [shareId], properties: Object.fromEntries(
      [...createFields, ...optionalCreateFields].map(f => [f, false])) }
  }
];
const createValues = Object.fromEntries(createFields.map(f => [f, 'value']));

function editor(data = {}, clauses = { allOf: rules }, extraFields = {}, entities) {
  const nodes = new Map();
  const element = id => {
    if (!nodes.has(id)) nodes.set(id, {
      textContent: '', innerHTML: '', hidden: false, disabled: false,
      dataset: {}, style: {}, listeners: {},
      classList: { add() {}, remove() {}, toggle() {} },
      addEventListener(name, fn) { this.listeners[name] = fn; },
      setAttribute() {}, removeAttribute() {}, focus() {},
      querySelector() { return null; }, querySelectorAll() { return []; }
    });
    return nodes.get(id);
  };
  const root = { inputs: { schema: { [type]: { ...fields, ...extraFields, ...clauses } },
    stepInputs: { [sid]: data } } };
  const context = vm.createContext({
    boot: { doc: { schema: root.inputs.schema, stepInputs: root.inputs.stepInputs },
      inputsRoot: root, spec: entities ? { workstreams: [{ steps: [{ stepId: sid, entities }] }] } : {}, meta: {} },
    document: {
      getElementById: element, querySelector() { return null; }, querySelectorAll() { return []; },
      addEventListener() {}
    },
    window: { addEventListener() {} }, navigator: {}, URL, setTimeout() {}, clearTimeout() {}
  }, { codeGeneration: { strings: false, wasm: false } });
  vm.runInContext(script, context);
  return { run: (code, bindings = {}) => {
    Object.assign(context, bindings);
    return vm.runInContext(code, context);
  }, nodes, data, root };
}
const exported = e => JSON.parse(e.run('buildInputsJson()')).inputs.stepInputs[sid];

function control(dataset = {}, children = [], value = '') {
  const node = {
    dataset, children, value,
    matches(selector) {
      return selector === '.cplx' ? 'kind' in dataset :
        selector === '[data-prop]' ? 'prop' in dataset :
        selector === 'tr[data-idx]' && 'idx' in dataset;
    },
    closest(selector) {
      for (let n = this; n; n = n.parent) if (n.matches(selector)) return n;
      return null;
    },
    contains(target) {
      for (let n = target; n; n = n.parent) if (n === this) return true;
      return false;
    },
    querySelectorAll(selector) {
      return children.flatMap(child => [
        ...(child.matches(selector) ? [child] : []), ...child.querySelectorAll(selector)
      ]);
    },
    querySelector(selector) { return this.querySelectorAll(selector)[0] || null; }
  };
  children.forEach(child => { child.parent = node; });
  return node;
}

const diskRule = {
  type: 'array', scope: 'Entity', isEditable: true,
  items: { type: 'object', properties: {
    diskSize: { type: 'integer', required: true },
    sourceDiskId: { type: 'string' },
    locked: { type: 'string', isEditable: false },
    volumes: { type: 'array', items: { type: 'object', properties: {
      mountPoint: { type: 'string', required: true }, sizeGb: { type: ['integer', 'null'] }
    } } },
    consentActions: { type: 'object', properties: { format: { type: 'boolean' } } }
  } }
};

test('editing one grid cell preserves nested values, locked properties, unknown siblings and absent keys', () => {
  const row = { diskSize: 10, volumes: [{ mountPoint: '/data', sizeGb: null }],
    consentActions: { format: true }, locked: 'keep', extra: { token: 'keep' } };
  const e = editor({ disks: [row] }, {}, { disks: diskRule });
  assert.doesNotMatch(e.nodes.get('form').innerHTML, /\[object Object\]/);
  const size = control({ prop: 'diskSize' }, [], '11');
  const locked = control({ prop: 'locked' }, [], 'overwrite');
  const box = control({ kind: 'grid', cplx: `D|${sid}|disks` }, [
    control({ idx: '0' }, [size, control({ prop: 'sourceDiskId' }), locked])
  ]);
  e.run('accessor(testBox.dataset.cplx).set(collectComplex(testBox, testTarget))',
    { testBox: box, testTarget: size });
  assert.deepEqual(exported(e).disks, [{ ...row, diskSize: 11 }]);
  assert.equal(row.diskSize, 10);
  assert.equal(Object.hasOwn(e.data.disks[0], 'sourceDiskId'), false);
  e.run('accessor(testBox.dataset.cplx).set(collectComplex(testBox, testTarget))', { testTarget: locked });
  assert.equal(e.data.disks[0].locked, 'keep');
});

test('nested workload grid edits and row add/remove preserve inheritance and sibling workloads', () => {
  const row = { diskSize: 10, volumes: [{ mountPoint: '/data', sizeGb: null }],
    consentActions: { format: true } };
  const e = editor({ disks: [row], workloadOverrides: { a: {}, b: { disks: [row] } } },
    {}, { disks: diskRule });
  const size = control({ prop: 'sizeGb' }, [], '4');
  const add = control({ arrAdd: '1' }), remove = control({ arrDel: '0' });
  const nested = control({ kind: 'grid' }, [control({ idx: '0' }, [size]), add, remove]);
  const box = control({ kind: 'grid', cplx: `O|${sid}|a|disks` }, [
    control({ idx: '0' }, [control({ prop: 'volumes' }, [nested])])
  ]);
  const update = target => e.run(
    'accessor(testBox.dataset.cplx).set(collectComplex(testBox, testTarget))',
    { testBox: box, testTarget: target });
  update(size);
  assert.deepEqual(exported(e).workloadOverrides.a.disks[0].volumes, [{ mountPoint: '/data', sizeGb: 4 }]);
  update(add);
  assert.deepEqual(exported(e).workloadOverrides.a.disks[0].volumes, [{ mountPoint: '/data', sizeGb: 4 }, {}]);
  update(remove);
  assert.deepEqual(exported(e).workloadOverrides.a.disks[0].volumes, [{}]);
  assert.deepEqual(e.data.disks, [row]);
  assert.deepEqual(e.data.workloadOverrides.b.disks, [row]);
  assert.deepEqual(e.data.workloadOverrides.a.disks[0].consentActions, row.consentActions);
});

test('fixed-property objects render tables and update only the selected typed property', () => {
  const poolRule = { type: 'object', scope: 'Entity', properties: {
    name: { type: 'string', required: true }, capacity: { type: 'integer', required: true },
    family: { type: 'string' }, enabled: { type: 'boolean' },
    settings: { type: 'object', properties: { label: { type: 'string' } } }
  } };
  const original = { name: 'HS_Gen5', capacity: 4, enabled: true };
  const e = editor({ poolSku: original }, {}, { poolSku: poolRule });
  assert.match(e.nodes.get('form').innerHTML, /data-kind="object"/);
  assert.doesNotMatch(e.nodes.get('form').innerHTML, /<textarea/);
  const capacity = control({ prop: 'capacity' }, [], '8');
  const enabled = control({ prop: 'enabled' }, [], 'false');
  const label = control({ prop: 'label' }, [], 'example');
  const box = control({ kind: 'object', cplx: `D|${sid}|poolSku` }, [
    capacity, enabled, control({ prop: 'settings' }, [control({ kind: 'object' }, [label])])
  ]);
  const update = target => e.run(
    'accessor(testBox.dataset.cplx).set(collectComplex(testBox, testTarget))',
    { testBox: box, testTarget: target });
  update(capacity);
  update(enabled);
  assert.deepEqual(exported(e).poolSku, { ...original, capacity: 8, enabled: false });
  assert.equal(Object.hasOwn(e.data.poolSku, 'family'), false);
  update(label);
  assert.deepEqual(exported(e).poolSku.settings, { label: 'example' });
  capacity.value = '';
  update(capacity);
  assert.match(e.run(`fieldError(rulesFor('${sid}').poolSku, DOC.stepInputs['${sid}'].poolSku)`), /capacity: Required/);
  assert.deepEqual(original, { name: 'HS_Gen5', capacity: 4, enabled: true });
});

test('clearing an optional object unsets it while partial and required objects retain validation', () => {
  for (const required of [false, true]) {
    const rule = { type: 'object', scope: 'Entity', required, properties: {
      name: { type: 'string', required: true }, capacity: { type: 'integer', required: true }
    } };
    const original = { name: 'sku', capacity: 4 };
    const e = editor({ poolSku: original }, {}, { poolSku: rule });
    const name = control({ prop: 'name' }), capacity = control({ prop: 'capacity' });
    const box = control({ kind: 'object', cplx: `D|${sid}|poolSku` }, [name, capacity]);
    const update = target => e.run(
      'accessor(testBox.dataset.cplx).set(collectComplex(testBox, testTarget))',
      { testBox: box, testTarget: target });
    update(name);
    assert.deepEqual(exported(e).poolSku, { name: null, capacity: 4 });
    assert.match(e.run(`fieldError(rulesFor('${sid}').poolSku, DOC.stepInputs['${sid}'].poolSku)`), /name: Required/);
    update(capacity);
    assert.deepEqual(exported(e).poolSku, required ? { name: null, capacity: null } : null);
    assert.equal(!!e.run(`fieldError(rulesFor('${sid}').poolSku, DOC.stepInputs['${sid}'].poolSku)`), required);
    assert.deepEqual(original, { name: 'sku', capacity: 4 });
  }
});

test('clearing object cells preserves false, zero, collections, locked data and unknown properties', () => {
  for (const [property, value] of [
    [{ type: 'boolean' }, false], [{ type: 'integer' }, 0],
    [{ type: 'array' }, []], [{ type: 'object' }, {}],
    [{ type: 'string', isEditable: false }, 'locked'],
    [{ type: 'string', isEditable: false }, null], [undefined, null]
  ]) {
    const rule = { type: 'object', scope: 'Entity', properties: {
      name: { type: 'string' }, ...(property ? { kept: property } : {})
    } };
    const e = editor({ options: { name: 'remove', kept: value } }, {}, { options: rule });
    const name = control({ prop: 'name' });
    const box = control({ kind: 'object', cplx: `D|${sid}|options` }, [name]);
    e.run('accessor(testBox.dataset.cplx).set(collectComplex(testBox, testTarget))',
      { testBox: box, testTarget: name });
    assert.deepEqual(exported(e).options, { name: null, kept: value });
  }
});

test('clearing nested optional objects preserves array rows and workload inheritance', () => {
  const row = { diskSize: 10, volumes: [{ mountPoint: '/data', sizeGb: 4 }],
    consentActions: { format: true }, extra: 'keep' };
  const e = editor({ disks: [row], workloadOverrides: { a: {}, b: {} } }, {}, { disks: diskRule });
  const format = control({ prop: 'format' });
  const box = control({ kind: 'grid', cplx: `O|${sid}|a|disks` }, [
    control({ idx: '0' }, [control({ prop: 'consentActions' }, [
      control({ kind: 'object' }, [format])
    ])])
  ]);
  e.run('accessor(testBox.dataset.cplx).set(collectComplex(testBox, testTarget))',
    { testBox: box, testTarget: format });
  const { consentActions, ...remaining } = row;
  assert.deepEqual(exported(e).workloadOverrides.a.disks, [remaining]);
  assert.deepEqual(e.data.disks, [row]);
  assert.deepEqual(e.data.workloadOverrides.b, {});
});

test('clearing all nested named fields unsets an optional parent without retaining empty required children', () => {
  const rule = { type: 'object', scope: 'Entity', properties: {
    settings: { type: 'object', required: true, properties: { label: { type: 'string', required: true } } }
  } };
  const e = editor({ options: { settings: { label: 'remove' } } }, {}, { options: rule });
  const label = control({ prop: 'label' });
  const box = control({ kind: 'object', cplx: `D|${sid}|options` }, [
    control({ prop: 'settings' }, [control({ kind: 'object' }, [label])])
  ]);
  e.run('accessor(testBox.dataset.cplx).set(collectComplex(testBox, testTarget))',
    { testBox: box, testTarget: label });
  assert.equal(exported(e).options, null);
});

test('objects with empty properties retain raw JSON editing and preserve value types', () => {
  for (const type of ['object', ['object', 'null']]) {
    const rule = { type, scope: 'Entity', properties: {} };
    const original = { count: 3, options: { enabled: true }, values: [false, 0], label: 'old' };
    const e = editor({ options: original }, {}, { options: rule });
    const html = e.nodes.get('form').innerHTML;
    assert.match(html, /data-kind="raw"/);
    assert.doesNotMatch(html, /data-kind="kv"/);
    const updated = { ...original, label: 'new' };
    const target = { value: JSON.stringify(updated), closest: () => box };
    const box = {
      dataset: { kind: 'raw', cplx: `D|${sid}|options` },
      querySelector: selector => {
        assert.equal(selector, 'textarea');
        return target;
      }
    };
    e.run('accessor(testBox.dataset.cplx).set(collectComplex(testBox, testTarget))',
      { testBox: box, testTarget: target });
    assert.deepEqual(exported(e).options, updated);
    assert.equal(original.label, 'old');
  }
});

test('nested scalar arrays with empty item properties remain editable lists with named row actions', () => {
  const rule = { type: 'object', scope: 'Entity', properties: {
    mountOptions: { type: 'array', items: { type: 'string', properties: {} } }
  } };
  const e = editor({ options: { mountOptions: ['nofail'] } }, {}, { options: rule });
  const html = e.nodes.get('form').innerHTML;
  assert.match(html, /data-kind="list"/);
  assert.doesNotMatch(html, /data-kind="grid"/);
  assert.match(html, /aria-label="Add mountOptions row"/);
  const item = control({ prop: 'v' }, [], 'ro');
  const box = control({ kind: 'object', cplx: `D|${sid}|options` }, [
    control({ prop: 'mountOptions' }, [control({ kind: 'list' }, [control({ idx: '0' }, [item])])])
  ]);
  e.run('accessor(testBox.dataset.cplx).set(collectComplex(testBox, testTarget))',
    { testBox: box, testTarget: item });
  assert.deepEqual(exported(e).options.mountOptions, ['ro']);
});

test('bulk removal clears saved and unsaved overrides when conditional fields are hidden', () => {
  for (const saved of [false, true]) {
    const e = editor({ [action]: 'Create', workloadOverrides: {
      a: { [action]: 'Validate', [shareId]: 'override-id', serviceValue: 'keep' }
    } }, undefined, { serviceValue: { type: 'string', scope: 'Entity', isEditable: false } });
    if (saved) e.run('savedSnapshot = JSON.stringify(DOC.stepInputs)');
    assert.doesNotThrow(() => e.nodes.get('entClear').listeners.click({
      preventDefault() {}, stopPropagation() {}
    }));
    assert.deepEqual(e.data.workloadOverrides.a, { serviceValue: 'keep' });
    assert.doesNotMatch(e.nodes.get('ovPane').innerHTML, /value="override-id"/);
    assert.equal(e.run(`effective('${sid}', 'a', '${action}')`), 'Create');
  }
});

test('Create requires all three inputs, excludes share ID, and gates command preparation', () => {
  const e = editor({ [action]: 'Create', [shareId]: 'stale-id' });
  assert.equal(e.run('uploadBlocked()'), true);
  assert.equal(e.nodes.get('copyBtn').disabled, true);
  assert.equal(e.run(`stepIssues('${sid}').length`), 3);
  assert.doesNotMatch(e.nodes.get('form').innerHTML, /data-row="[^"]+\|targetFileShareId"/);
  assert.equal(exported(e)[shareId], null);
  Object.assign(e.data, createValues);
  e.run('refreshValidation()');
  assert.equal(e.run('uploadBlocked()'), false);
  assert.equal(e.nodes.get('copyBtn').disabled, false);
  assert.equal(e.data[shareId], 'stale-id');
  for (const f of createFields) assert.equal(exported(e)[f], 'value');
});

test('Validate requires share ID and ignores excluded required fields and invalid values', () => {
  const e = editor({ [action]: 'Validate', ...createValues, targetFileShareQuotaGiB: 'invalid',
    workloadOverrides: { a: {} } }, undefined, {
    targetStorageAccountId: { ...fields.targetStorageAccountId, required: true, pattern: '^valid$' },
    targetFileShareQuotaGiB: { type: 'integer', required: true, scope: 'Entity' }
  });
  assert.equal(e.run(`stepIssues('${sid}').length`), 1);
  assert.equal(e.run(`stepIssues('${sid}')[0].f`), shareId);
  for (const f of [...createFields, ...optionalCreateFields]) {
    assert.doesNotMatch(e.nodes.get('form').innerHTML, new RegExp(`data-row="[^"]+\\|${f}"`));
    assert.equal(exported(e)[f], null);
  }
  e.data[shareId] = 'id';
  assert.equal(e.run('uploadBlocked()'), false);
  assert.equal(exported(e)[shareId], 'id');
});

test('required-only condition changes preserve values when fields become optional', () => {
  const e = editor({ [action]: 'Create', [shareId]: 'id', ...createValues,
    targetFileShareTier: 'premium', workloadOverrides: { a: {} } },
  { allOf: rules.map(rule => ({ if: rule.if, then: { required: rule.then.required } })) });
  e.run(`setValue('D|${sid}|${action}', 'Validate')`);
  const out = exported(e);
  for (const f of createFields) {
    assert.equal(out[f], 'value');
    assert.doesNotMatch(e.nodes.get('form').innerHTML, new RegExp(`${f}<span class="req"`));
  }
  assert.equal(out.targetFileShareTier, 'premium');
  assert.equal(out[shareId], 'id');
});

test('empty, missing, null, and unrecognized actions do not activate either branch', () => {
  for (const value of [undefined, null, '', 'Unknown']) {
    const data = value === undefined ? {} : { [action]: value };
    const e = editor(data);
    assert.equal(e.run(`inputState('${sid}').required.size`), 0);
    assert.equal(e.run(`inputState('${sid}').excluded.size`), 0);
    assert.equal(e.run('uploadBlocked()'), false);
  }
});

test('conditionally required values reject missing, null and empty input', () => {
  for (const value of [undefined, null, '']) {
    const e = editor({ [action]: 'Validate', [shareId]: value });
    assert.equal(e.run('uploadBlocked()'), true);
    assert.equal(e.run(`stepIssues('${sid}')[0].msg`), 'Required');
  }
});

test('changing action refreshes required markers in both panes without destroying values', () => {
  const e = editor({ [action]: 'Create', [shareId]: 'id', ...createValues, workloadOverrides: { a: {} } });
  const before = JSON.stringify(e.data);
  e.run(`setValue('D|${sid}|${action}', 'Validate')`);
  assert.match(e.nodes.get('form').innerHTML, /targetFileShareId<span class="req"/);
  assert.match(e.nodes.get('ovPane').innerHTML, /targetFileShareId<span class="req"/);
  assert.doesNotMatch(e.nodes.get('form').innerHTML, /data-row="[^"]+\|targetStorageAccountId"/);
  assert.doesNotMatch(e.nodes.get('ovPane').innerHTML, /data-row="[^"]+\|targetStorageAccountId"/);
  assert.doesNotMatch(e.nodes.get('form').innerHTML, /targetStorageAccountId<span class="req"/);
  assert.equal(exported(e)[shareId], 'id');
  for (const f of [...createFields, ...optionalCreateFields]) {
    assert.equal(exported(e)[f], null);
    assert.equal(exported(e).workloadOverrides.a[f], null);
  }
  e.run(`setValue('D|${sid}|${action}', 'Create')`);
  assert.match(e.nodes.get('form').innerHTML, /targetStorageAccountId<span class="req"/);
  assert.match(e.nodes.get('ovPane').innerHTML, /targetStorageAccountId<span class="req"/);
  assert.equal(exported(e)[shareId], null);
  assert.equal(JSON.stringify(e.data), before);
});

test('per-workload conditions use inherited action and honor independent action overrides', () => {
  const e = editor({ [action]: 'Create', ...createValues, [shareId]: 'shared-id',
    workloadOverrides: { a: {}, b: { [action]: 'Validate' } } });
  assert.equal(e.run('uploadBlocked()'), false);
  assert.equal(e.run(`contextRules('${sid}', 'a').${shareId}`), undefined);
  assert.equal(e.run(`contextRules('${sid}', 'b').targetStorageAccountId`), undefined);
  e.run(`selEntity = 'b'; renderOverrides()`);
  assert.match(e.nodes.get('ovPane').innerHTML, /data-row="[^"]+\|targetFileShareId"/);
  assert.doesNotMatch(e.nodes.get('ovPane').innerHTML, /data-row="[^"]+\|targetStorageAccountId"/);
  assert.doesNotMatch(e.nodes.get('form').innerHTML, /data-row="[^"]+\|targetFileShareId"/);
  for (const f of createFields)
    assert.match(e.nodes.get('form').innerHTML, new RegExp(`${f}<span class="req"`));
  const before = e.nodes.get('form').innerHTML;
  const dataBefore = JSON.stringify(e.data);
  e.run(`setValue('O|${sid}|b|${action}', 'Create')`);
  assert.equal(e.nodes.get('form').innerHTML, before);
  assert.match(e.nodes.get('ovPane').innerHTML, /targetStorageAccountId<span class="req"/);
  assert.equal(e.run(`contextRules('${sid}', 'a').${shareId}`), undefined);
  e.run(`setValue('O|${sid}|b|${action}', 'Validate')`);
  assert.equal(e.nodes.get('form').innerHTML, before);
  assert.equal(JSON.stringify(e.data), dataBefore);
  const out = exported(e);
  assert.equal(out[shareId], null);
  assert.equal(out.workloadOverrides.b[shareId], 'shared-id');
  for (const f of createFields) {
    assert.equal(out[f], null);
    assert.equal(out.workloadOverrides.a[f], 'value');
    assert.equal(out.workloadOverrides.b[f], null);
  }
  assert.equal(out.workloadOverrides.a[shareId], null);
  const reloaded = editor(out);
  assert.deepEqual(exported(reloaded), out);
  assert.equal(reloaded.run('uploadBlocked()'), false);
});

test('unselected step inputs keep defined fields and required flags regardless of workload conditions', () => {
  const e = editor({ workloadOverrides: { a: { [action]: 'Create' }, b: { [action]: 'Validate' } } },
    undefined,
    { [action]: { ...fields[action], required: true } });
  e.run('const marked = {}; mark = (path, error) => { marked[path] = error; }; refreshValidation();');
  const before = e.nodes.get('form').innerHTML;
  assert.match(before, /targetResourceAction<span class="req"/);
  for (const f of [shareId, ...createFields]) {
    assert.match(before, new RegExp(`data-row="[^"]+\\|${f}"`));
    assert.doesNotMatch(before, new RegExp(`${f}<span class="req"`));
    assert.equal(e.run(`marked['D|${sid}|${f}']`), null);
  }
  assert.equal(e.run('uploadBlocked()'), true);
  e.nodes.get('entSel').listeners.change({ target: { value: 'b' } });
  assert.equal(e.nodes.get('form').innerHTML, before);
  assert.match(e.nodes.get('ovPane').innerHTML, /targetFileShareId<span class="req"/);
  e.nodes.get('entSel').listeners.change({ target: { value: 'a' } });
  assert.equal(e.nodes.get('form').innerHTML, before);
  assert.equal(e.data[action], undefined);
});

test('filtered exports preserve complex inherited values and explicit workload overrides', () => {
  const settings = { folders: ['one', 'two'] };
  const e = editor({ [action]: 'Create', ...createValues, [shareId]: 'id', settings,
    workloadOverrides: { a: {}, b: { [action]: 'Validate' }, c: { settings: { folders: ['custom'] } } } },
    { allOf: [...rules, {
      if: { properties: { [action]: { const: 'Validate' } } }, then: { properties: { settings: false } }
    }] }, { settings: { type: 'object', scope: 'Entity', isEditable: true } });
  const before = JSON.stringify(e.root);
  const out = exported(e);
  assert.equal(out.settings, null);
  assert.deepEqual(out.workloadOverrides.a.settings, settings);
  assert.equal(out.workloadOverrides.b.settings, null);
  assert.deepEqual(out.workloadOverrides.c.settings, { folders: ['custom'] });
  assert.equal(JSON.stringify(e.root), before);
});

test('conditionally required appliance fields are marked and validated in the shared pane', () => {
  const e = editor({ [action]: 'Validate' }, undefined,
    Object.fromEntries(Object.entries(fields).map(([f, rule]) => [f, { ...rule, scope: 'Wave' }])));
  e.run('const marked = {}; mark = (path, error) => { marked[path] = error; }; refreshValidation();');
  assert.match(e.nodes.get('form').innerHTML, /targetFileShareId<span class="req"/);
  assert.equal(e.run(`marked['A|${sid}|${shareId}']`), 'Required');
  assert.equal(e.run('uploadBlocked()'), true);
});

test('shared inputs still show format validation errors', () => {
  const e = editor({ [action]: 'Create', [shareId]: 'invalid', ...createValues,
    workloadOverrides: { a: {}, b: { [action]: 'Validate' } } }, { allOf: [
    { if: { properties: { [action]: { const: 'Validate' } } }, then: { required: [shareId] } }
  ] }, {
    [shareId]: { ...fields[shareId], pattern: '^valid$' }
  });
  e.run('const marked = {}; mark = (path, error) => { marked[path] = error; }; refreshValidation();');
  assert.equal(e.run(`rulesFor('${sid}').${shareId}.required`), false);
  assert.match(e.run(`marked['D|${sid}|${shareId}']`), /Must match/);
  assert.equal(e.run(`entityErrors('${sid}', 'b')`), 1);
});

test('shared conditional errors appear once while retaining each workload issue', () => {
  for (const value of [null, 'invalid']) {
    const e = editor({ [action]: 'Validate', [shareId]: value, workloadOverrides: { a: {}, b: {} } },
      undefined, { [shareId]: { ...fields[shareId], pattern: '^valid$' } });
    e.run('const marked = {}; mark = (path, error) => { marked[path] = error; }; refreshValidation();');
    const expected = value === null ? 'Required' : 'Must match: valid';
    assert.equal(e.run(`marked['D|${sid}|${shareId}']`), expected);
    assert.equal(e.run(`stepIssues('${sid}').length`), 2);
    assert.equal(e.run(`entityErrors('${sid}', 'a')`), 1);
    assert.equal(e.run(`entityErrors('${sid}', 'b')`), 1);
    assert.equal(e.run('uploadBlocked()'), true);
    e.run(`setValue('O|${sid}|b|${shareId}', 'valid')`);
    assert.equal(e.run(`marked['D|${sid}|${shareId}']`), expected);
    assert.equal(e.run(`entityErrors('${sid}', 'b')`), 0);
    e.run(`setValue('D|${sid}|${shareId}', 'valid')`);
    assert.equal(e.run(`marked['D|${sid}|${shareId}']`), null);
    assert.equal(e.run('uploadBlocked()'), false);
  }
});

test('false properties retain null keys in excluded overrides including non-spec workloads without mutating editor data', () => {
  const e = editor({ [action]: 'Validate', [shareId]: 'id',
    workloadOverrides: { a: { targetFileShareName: 'stale' }, extra: { targetFileShareName: 'also-stale' } } },
  undefined, {}, ['a']);
  const out = exported(e);
  assert.equal(out.workloadOverrides.a.targetFileShareName, null);
  assert.equal(out.workloadOverrides.extra.targetFileShareName, null);
  assert.equal(e.data.workloadOverrides.a.targetFileShareName, 'stale');
});

test('empty workload overrides still inherit controller and required values', () => {
  const e = editor({ [action]: 'Validate', [shareId]: null,
    workloadOverrides: { a: { [action]: '' }, b: { [shareId]: 'override-id' } } });
  assert.equal(e.run(`entityErrors('${sid}', 'a')`), 1);
  assert.equal(e.run(`entityErrors('${sid}', 'b')`), 0);
  e.data[shareId] = 'shared';
  assert.equal(e.run('uploadBlocked()'), false);
});

test('false exclusion wins over conditional and descriptor required flags', () => {
  const e = editor({ [action]: 'Create', [shareId]: null }, { allOf: [
    { if: { properties: { [action]: { const: 'Create' } } },
      then: { required: [shareId], properties: { [shareId]: false } } }
  ] }, { [shareId]: { ...fields[shareId], required: true } });
  assert.equal(e.run('uploadBlocked()'), false);
  assert.equal(exported(e)[shareId], null);
  assert.doesNotMatch(e.nodes.get('form').innerHTML, /data-row="[^"]+\|targetFileShareId"/);
});

test('allOf remains metadata; malformed and unsupported rules fail visibly', () => {
  for (const clauses of [
    { allOf: 'invalid' }, { allOf: [null] }, { allOf: [{ if: {}, then: { required: 'bad' } }] },
    { allOf: [{ if: { properties: { [action]: { enum: ['Create'] } } }, then: {} }] },
    { allOf: [{ if: {}, then: { properties: { unknown: false } } }] },
    { allOf: [{ if: {}, then: { required: ['unknown'] } }] },
    { allOf: [{ if: {}, then: {}, else: {} }] }, { anyOf: [] }, { $ref: '#/missing' }
  ]) {
    const e = editor({}, clauses);
    assert.equal(e.run('uploadBlocked()'), true);
    assert.match(e.nodes.get('stepConditions').textContent, /rule|allOf/i);
    assert.equal(e.run(`stepFields('${sid}').includes('allOf')`), false);
  }
  assert.equal(editor({}, { allOf: [] }).run('uploadBlocked()'), false);
});

test('legacy schemas retain field checks, keyword-named parameters, exports and partial uploads', () => {
  const e = editor({ description: 'parameter', workloadOverrides: { a: {} } }, {}, {
    description: { type: 'string', required: false, isEditable: true },
    agent: { type: 'string', required: true, scope: 'Entity' }
  });
  assert.equal(e.run(`stepFields('${sid}').includes('description')`), true);
  assert.equal(e.run(`stepErrors('${sid}')`), 1);
  assert.equal(e.run('uploadBlocked()'), false);
  assert.equal(e.nodes.get('copyBtn').disabled, false);
  assert.deepEqual(exported(e), e.data);
});

test('multiple matching rules accumulate and exports preserve schema and never mutate editor data', () => {
  const e = editor({ [action]: 'Validate', [shareId]: 'id', ...createValues }, { allOf: [
    rules[1], { if: { required: [action] }, then: { required: ['extra'] } }
  ] }, { extra: { type: 'string', required: false, scope: 'Entity' } });
  const before = JSON.stringify(e.root);
  assert.equal(e.run('uploadBlocked()'), true);
  e.run('allIssues(); buildInputsJson(); showFile("Saved parameters.json.");');
  assert.equal(JSON.stringify(e.root), before);
  assert.deepEqual(JSON.parse(e.run('buildInputsJson()')).inputs.schema, e.root.inputs.schema);
  assert.match(e.nodes.get('savedNote').textContent, /draft/);
  e.nodes.get('copyBtn').listeners.click({ currentTarget: e.nodes.get('copyBtn') });
  assert.match(e.nodes.get('issueList').innerHTML, /extra/);
});
