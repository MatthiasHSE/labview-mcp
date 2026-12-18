"""Emit the verified held-project runner for the synthetic array/settings fixture.

The target has samples[-], settings, and error in controls, and scaled samples[-],
out of range count[-], and error out indicators. The generated VI sets and reads
the typed inputs, runs synchronously on the held project VI, and reads the outputs.
Generation only writes AIXML. It never invokes LabVIEW or opens a project.
"""
from native_wiring_graph import (
    ERROR, Graph, ai, boolean, first_error, guarded, no_error, number, op, read, require, string,
)


SETTINGS = 'cluster{double.gain[-],double.offset[-],double.lower limit[-],double.upper limit[-]}'
ARRAY = 'array{double}'


def build():
    g = Graph()
    g.element('FreeLabel', comment='Hold one project VI through set, read and run.', uid=g.uid(), uid_parent='root')
    project_path = g.control('project path', 'string', '')
    vi_path = g.control('vi path', 'string', '')
    samples = g.control('samples', ARRAY, '[]')
    settings = g.control('settings', SETTINGS, '[1,0,-1,1]')
    data_error = g.control('target error', ERROR, '[false,0,]')
    s = {'error': g.control('error in', ERROR, '[false,0,]'), 'diagnostics': g.constant('array{string}', '[]')}
    strings = ['observed project path', 'observed vi path', 'observed vi name', 'project application context', 'vi application context']
    flags = ['same application?', 'input readback completed', 'run completed', 'mutation started']
    typed = {'observed samples': (ARRAY, '[]'), 'observed settings': (SETTINGS, '[1,0,-1,1]'),
             'observed error in': (ERROR, '[false,0,]'), 'observed scaled samples': (ARRAY, '[]'),
             'observed count': ('int32', '0'), 'observed error out': (ERROR, '[false,0,]')}
    for name in strings: s[name] = string(g, '')
    for name in flags: s[name] = boolean(g, False)
    for name, (typ, default) in typed.items(): s[name] = g.constant(typ, default)
    project, s = read(g, s, 'Application', '', ['Project:Active Project'])
    project = project['Project:Active Project']
    pr, s = read(g, s, 'Project', project, ['Path', 'Application'])
    s['observed project path'] = op(g, 'Path To String', {'path': pr['Path']}, 'string')
    s = require(g, s, g.equal(pr['Path'], op(g, 'String To Path', {'string': project_path}, 'path')), 'Expected project path mismatch')
    opened = g.node('Open VI Reference', {'application reference (local)': pr['Application'], 'vi path': op(g, 'String To Path', {'string': vi_path}, 'path'), 'error in (no error)': s['error']}, ['vi reference', 'error out'])
    s['error'] = first_error(g, s['error'], opened['error out'])
    vi = opened['vi reference']
    props, s = read(g, s, 'VI', vi, ['Path', 'Name', 'Execution:State', 'OwningApp'])
    s['observed vi path'] = op(g, 'Path To String', {'path': props['Path']}, 'string')
    s['observed vi name'] = props['Name']
    s['same application?'] = g.equal(props['OwningApp'], pr['Application'])
    pc, s = read(g, s, 'Application', pr['Application'], ['Application:Context Name'])
    vc, s = read(g, s, 'Application', props['OwningApp'], ['Application:Context Name'])
    s['project application context'] = pc['Application:Context Name']
    s['vi application context'] = vc['Application:Context Name']
    s = require(g, s, g.equal(props['Path'], op(g, 'String To Path', {'string': vi_path}, 'path')), 'Expected VI path mismatch')
    s = require(g, s, s['same application?'], 'VI owning application differs from project')
    s = require(g, s, g.equal(props['Execution:State'], number(g, 1)), 'Target is not idle executable')

    def invoke(d, t, method, values=None, outputs=()):
        result = d.node('Invoke Node', {'reference': vi, 'error in (no error)': t['error'], **(values or {})}, list(outputs) + ['error out'], type='{LV.VI}', target=ai(method))
        t['error'] = first_error(d, t['error'], result['error out'])
        return result, t

    for name, value in [('samples[-]', samples), ('settings', settings), ('error in', data_error)]:
        def put(d, t, name=name, value=value):
            t['mutation started'] = boolean(d, True)
            _, t = invoke(d, t, 'Ctrl Val.Set', {'Control Name': string(d, name), 'Value': value})
            return t
        s = guarded(g, s, put)

    def get_value(name, field):
        typ, default = typed[field]
        def get(d, t):
            result, t = invoke(d, t, 'Ctrl Val.Get', {'Control Name': string(d, name)}, ['Get Control Value Variant'])
            value = d.node('Variant To Data', {'Variant': result['Get Control Value Variant'], 'type': d.constant(typ, default), 'error in': t['error']}, ['data', 'error out'])
            t['error'] = first_error(d, t['error'], value['error out'])
            t[field] = value['data']
            return t
        return get

    for name, field in [('samples[-]', 'observed samples'), ('settings', 'observed settings'), ('error in', 'observed error in')]:
        s = guarded(g, s, get_value(name, field))
    s['input readback completed'] = no_error(g, s['error'])
    def run(d, t):
        _, t = invoke(d, t, 'Run VI', {'Wait until done': boolean(d, True), 'Auto Dispose Ref': boolean(d, False)})
        t['run completed'] = no_error(d, t['error'])
        return t
    s = guarded(g, s, run)
    for name, field in [('scaled samples[-]', 'observed scaled samples'), ('out of range count[-]', 'observed count'), ('error out', 'observed error out')]:
        s = guarded(g, s, get_value(name, field))
    for ref in [vi, props['OwningApp'], pr['Application'], project]:
        close = g.node('Close Reference', {'reference': ref, 'error in (no error)': s['error']}, ['error out'])
        s['error'] = first_error(g, s['error'], close['error out'])
    for name in strings: g.indicator(name, 'string', s[name])
    for name in flags: g.indicator(name, 'bool', s[name])
    for name, (typ, _) in typed.items(): g.indicator(name, typ, s[name])
    g.indicator('diagnostics', 'array{string}', s['diagnostics'])
    g.indicator('error out', ERROR, s['error'])
    return '<VI _name="Samples Held Project Runner.vi" description="Task-only typed array/settings runner. Exact project and VI identity guards precede writes. Input readback precedes synchronous run on the same held reference; outputs follow. Never saves target or changes defaults.">' + ''.join(g.lines) + '</VI>\n<?lvmcp pane="4815"?>\n'
