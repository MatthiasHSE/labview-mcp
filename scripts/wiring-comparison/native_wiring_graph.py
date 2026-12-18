"""Emit AIXML for the project-held wiring and test helpers."""
from html import escape


ERROR = "cluster{bool.status,int32.code,string.source}"


def ai(value):
    return str(value).replace('\\', '\\5C').replace(':', '\\3A').replace(',', '\\2C').replace('\n', '\\0A').replace('\r', '\\0D')


class Graph:
    """Small helper-local XML emitter; all cross-structure nets use explicit tunnels."""
    def __init__(self, counter=None, parent='root', mapping=None, outer=None, binder=None):
        self.counter = counter if counter is not None else [4200]
        self.parent, self.mapping = parent, dict(mapping or {})
        self.lines, self.nets = [], set()
        self.outer, self.binder, self.outer_nets = outer, binder, {}

    def uid(self):
        self.counter[0] += 1
        return str(self.counter[0])

    def net(self, value):
        if not value:
            return value
        if value in self.mapping:
            return self.mapping[value]
        if value in self.nets or self.outer is None:
            return value
        source = self.outer.net(value)
        if source not in self.outer_nets:
            self.outer_nets[source] = self.binder(self, source)
        self.mapping[value] = self.outer_nets[source]
        return self.mapping[value]

    def element(self, tag, **attributes):
        self.lines.append('<' + tag + ' ' + ' '.join(f'{k}="{escape(str(v), quote=True)}"' for k, v in attributes.items()) + '/>')

    def node(self, name, inputs=(), outputs=(), **attributes):
        uid = self.uid()
        result = {name: f'{uid}.{ai(name)}' for name in outputs}
        self.nets.update(result.values())
        self.element('Node', _name=ai(name), **attributes,
                     inputs=','.join(f'{ai(k)}:{self.net(v)}' for k, v in (inputs.items() if isinstance(inputs, dict) else inputs)),
                     outputs=','.join(f'{ai(k)}:{v}' for k, v in result.items()), uid=uid, uid_parent=self.parent)
        return result

    def constant(self, typ, value):
        uid = self.uid()
        net = f'{uid}.value'
        self.nets.add(net)
        self.element('Constant', type=typ, value=ai(value) if typ == 'string' else value,
                     outputs=f'value:{net}', uid=uid, uid_parent=self.parent)
        return net

    def control(self, name, typ, value):
        uid = self.uid()
        net = f'{uid}.value'
        self.nets.add(net)
        pane = {'conIdx': '8', 'connection': 'required'} if name == 'error in' and typ == ERROR else {}
        self.element('Control', _name=ai(name), type=typ, value=value, outputs=f'value:{net}', uid=uid, uid_parent='root', **pane)
        return net

    def indicator(self, name, typ, value):
        default = ('[]' if typ.startswith('array{') else '[false,0,]' if typ == ERROR else
                   'false' if typ == 'bool' else '' if typ in ('string', 'path') or typ.startswith('ref{') else '0')
        pane = {'conIdx': '0', 'connection': 'recommended'} if name == 'error out' and typ == ERROR else {}
        self.element('Indicator', _name=ai(name), type=typ, value=default, inputs=f'value:{self.net(value)}', uid=self.uid(), uid_parent='root', **pane)

    def add(self, x, y):
        return self.node('Add', {'x': x, 'y': y}, ['x+y'])['x+y']

    def equal(self, x, y):
        return self.node('Equal?', {'x': x, 'y': y}, ['x = y?'])['x = y?']

    def size(self, array):
        return self.node('Array Size', {'array': array}, ['size(s)'])['size(s)']

    def index(self, array, index):
        return self.node('Index Array', {'array': array, 'index': index}, ['element'])['element']

    def append(self, array, element):
        return self.node('Build Array', [('array', array), ('element', element)], ['appended array'], concat='true')['appended array']

    def branch(self, selector, state, yes, no):
        uid = self.uid()
        headers, inputs = [], {}
        def bind(child, source):
            if source not in inputs:
                name = f'In{len(inputs) + 1}'
                inputs[source] = name
                headers.append(f'<Tunnel _id="{name}" inputs="value:{escape(source, quote=True)}" uid="{self.uid()}" uid_parent="{uid}"/>')
            tid = child.uid()
            value = f'{tid}.value'
            child.element('Tunnel', _id=inputs[source], outputs=f'value:{value}', uid=tid, uid_parent=child.parent)
            child.nets.add(value)
            return value
        frames = []
        for label, fn in [('True', yes), ('False', no)]:
            frame = self.uid()
            child = Graph(self.counter, frame, outer=self, binder=bind)
            frames.append((label, frame, child, fn(child, dict(state))))
        result = {}
        for number, key in enumerate(state, start=1):
            tid = self.uid()
            value = f'{tid}.value'
            result[key] = value
            self.nets.add(value)
            for _, frame, child, output in frames:
                child.element('Tunnel', _id=f'Out{number}', inputs=f'value:{child.net(output[key])}', uid=child.uid(), uid_parent=frame)
            headers.append(f'<Tunnel _id="Out{number}" outputs="value:{value}" uid="{tid}" uid_parent="{uid}"/>')
        content = ''.join(f'<CaseFrame selector="{label}" uid="{frame}" uid_parent="{uid}">' + ''.join(child.lines) + '</CaseFrame>' for label, frame, child, _ in frames)
        self.lines.append(f'<Structure _name="Case Structure" uid="{uid}" uid_parent="{self.parent}" selectin="{escape(self.net(selector), quote=True)}">' + ''.join(headers) + content + '</Structure>')
        return result

    def each(self, array, state, fn):
        uid = self.uid()
        def bind(child, source):
            tid = child.uid()
            value = f'{tid}.value'
            child.element('Tunnel', _id=f'In{tid}', inputs=f'value:{source}', outputs=f'value:{value}', uid=tid, uid_parent=uid)
            child.nets.add(value)
            return value
        child = Graph(self.counter, uid, outer=self, binder=bind)
        shift_values, shifts = {}, []
        for key, net in state.items():
            sr, left, right = self.uid(), self.uid(), self.uid()
            value = f'{left}.value'
            child.mapping[net] = value
            child.nets.add(value)
            shift_values[key] = value
            shifts.append((key, net, sr, left, right))
        if array in state.values():
            raise ValueError('Indexed source cannot also be a loop state')
        tid = child.uid()
        item = f'{tid}.value'
        child.mapping[array] = item
        child.nets.add(item)
        child.element('Tunnel', _id=f'In{tid}', inputs=f'value:{self.net(array)}', outputs=f'value:{item}', uid=tid, uid_parent=uid, mode='index')
        child.nets.add(f'{uid}.value')
        output = fn(child, item, shift_values, f'{uid}.value')
        result = {}
        for key, net, sr, left, right in shifts:
            value = f'{right}.value'
            result[key] = value
            self.nets.add(value)
            child.lines.append(f'<ShiftReg uid="{sr}" uid_parent="{uid}"><Left inputs="value:{escape(self.net(net), quote=True)}" outputs="value:{left}.value" uid="{left}" uid_parent="{sr}"/><Right inputs="value:{escape(child.net(output[key]), quote=True)}" outputs="value:{value}" uid="{right}" uid_parent="{sr}"/></ShiftReg>')
        self.lines.append(f'<Structure _name="For Loop" count="{uid}.value" maxin="" maxout="" uid="{uid}" uid_parent="{self.parent}">' + ''.join(child.lines) + '</Structure>')
        return result


def number(g, value): return g.constant('int32', str(value))


def string(g, value): return g.constant('string', value)


def boolean(g, value): return g.constant('bool', 'true' if value else 'false')


def op(g, name, inputs, output):
    return g.node(name, inputs, [output])[output]


def not_(g, x):
    return op(g, 'Not', {'x': x}, '.not. x?')


def and_(g, x, y):
    return op(g, 'And', {'x': x, 'y': y}, 'x .and. y?')


def or_(g, x, y):
    return op(g, 'Or', {'x': x, 'y': y}, 'x .or. y?')


def ge(g, x, y):
    return op(g, 'Greater Or Equal?', {'x': x, 'y': y}, 'x >= y?')


def valid(g, ref):
    return not_(g, op(g, 'Not A Number/Path/Refnum?', {'number/path/refnum': ref}, 'NaN/Path/Refnum?'))


def search(g, array, element):
    return op(g, 'Search 1D Array', {'1D array': array, 'element': element}, 'index of element')


def member(g, array, element):
    return ge(g, search(g, array, element), number(g, 0))


def no_error(g, error):
    parts = g.node('Unbundle By Name', {'input cluster': error}, ['status', 'code'], fields='status,code')
    return and_(g, not_(g, parts['status']), g.equal(parts['code'], number(g, 0)))


def require(g, s, condition, message):
    progress = s
    # Validation only alters these two fields. Native work still consumes the
    # returned error wire, so unrelated telemetry need not cross this Case.
    s = {'error': s['error'], 'diagnostics': s['diagnostics']}
    def failed(d, t):
        failure = d.constant(ERROR, '[true,5001,' + ai(message) + ']')
        t['error'] = d.node('Merge Errors', [('error in', t['error']), ('error in', failure)], ['error out'])['error out']
        t['diagnostics'] = d.append(t['diagnostics'], string(d, message))
        return t
    # Do not replace a prior native error/warning with a derived validation error.
    accepted = or_(g, condition, not_(g, no_error(g, s['error'])))
    s = g.branch(accepted, s, lambda d, t: t, failed)
    return dict(progress, **s)


def first_error(g, prior, current):
    result = g.branch(no_error(g, prior), {'error': current}, lambda d, t: t,
                      lambda d, t: {'error': prior})
    return result['error']


def guarded(g, s, fn):
    return g.branch(no_error(g, s['error']), s, fn, lambda d, t: t)


def read(g, s, cls, ref, fields):
    prior = s['error']
    result = g.node('Property Node', {'reference': ref, 'error in (no error)': s['error']}, fields + ['error out'],
                    type='{LV.' + cls + '}', fields=','.join('read+' + ai(x) for x in fields))
    s['error'] = first_error(g, prior, result['error out'])
    return result, s


def cast(g, s, ref, cls):
    prior = s['error']
    result = g.node('To More Specific Class', {'reference': ref, 'target class': g.constant('ref{LV.' + cls + '}', ''), 'error in': s['error']}, ['specific class reference', 'error out'])
    s['error'] = first_error(g, prior, result['error out'])
    return result['specific class reference'], s


def path(g, text):
    return op(g,"String To Path",{"string":text},"path")


def invoke(g,s,kind,target,ref,ports=()):
    result=g.node("Invoke Node",{"reference":ref,"error in (no error)":s["error"],**dict(ports)},["error out"],
                  type="{LV."+kind+"}",target=ai(target))
    s["error"]=first_error(g,s["error"],result["error out"])
    return s


def index_named(g,s,refs,wanted):
    scan={"error":s["error"],"found":number(g,0),"term":g.constant("ref{LV.Terminal}","")}
    def one(d,term,row,_):
        values,row=read(d,row,"Terminal",term,["Name"])
        def matched(f,state):
            state["found"]=f.add(state["found"],number(f,1))
            state["term"]=term
            return state
        return d.branch(d.equal(values["Name"],string(d,wanted)),row,matched,lambda _,x:x)
    result=g.each(refs,scan,one)
    s["error"]=result["error"]
    s=require(g,s,g.equal(result["found"],number(g,1)),"Expected one terminal named "+wanted)
    return result["term"],s


def close(g, state, ref):
    def release(child, row):
        # The Case error tunnel waits for the prior work. Cleanup uses a fresh
        # cluster so a prior failure or warning cannot suppress the close.
        result = child.node('Close Reference', {
            'reference': ref, 'error in (no error)': child.constant(ERROR, '[false,0,]'),
        }, ['error out'])
        row['error'] = first_error(child, row['error'], result['error out'])
        return row

    return dict(state, **g.branch(valid(g, ref), {'error': state['error']}, release, lambda _, row: row))


def close_all(g, state, refs):
    released = g.each(refs, {'error': state['error']}, lambda child, ref, row, _index: close(child, row, ref))
    return dict(state, **released)


def finish(name, g, state, target, apply, refs):
    def save(child, row):
        saved = child.node('Invoke Node', {'reference': target, 'error in (no error)': row['error']},
                           ['error out'], type='{LV.VI}', target=ai('Save.Instrument'))
        row['error'] = saved['error out']
        return row

    save_requested = and_(g, and_(g, apply, state['changed']), no_error(g, state['error']))
    state = g.branch(save_requested, state, save, lambda _, row: row)
    owner_app, app, project = refs
    state = close(g, state, target)
    apps = op(g, 'Build Array', [('element', owner_app), ('element', app)], 'appended array')
    # Equal application objects may have distinct refnums. A serial loop tests
    # validity after each release and skips an alias that is now invalid.
    state = close_all(g, state, apps)
    state = close(g, state, project)
    g.indicator('save attempted', 'bool', save_requested)
    g.indicator('error out', ERROR, state['error'])
    g.indicator('diagnostics', 'array{string}', state['diagnostics'])
    return f'<VI _name="{name}.vi">\n' + '\n'.join(g.lines) + '\n</VI>\n<?lvmcp pane="4815"?>\n'
