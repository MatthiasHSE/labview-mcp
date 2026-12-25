"""Fixed EDITS of NI's shipping examples: a change in words, the change on the exported AIXML, a reference. For edit_run.py.

task(id, vi, text, sets, edit, expect, skip, run)
  vi      under <LabVIEW>/examples
  sets    the control values of each run
  edit    changes a Doc, by uid: what it does not name stays byte for byte
  expect  (inputs, outputs of the untouched original) -> the values the change asks for, by indicator. Every other indicator
          must answer what the original answered for the same inputs. A str that starts with "=~" is a regular expression
  skip    indicators no comparison is possible for: the time of the run
  run     the VI to run where it is not the edited one: a class member runs through its caller
WRONG holds falsified edits: the negative control of the score."""
import math, re
T = []


def task(n, vi, text, sets, edit, expect, skip=(), run=None):
    T.append(dict(id=n, vi=vi, text=text, sets=sets, edit=edit, expect=expect, skip=skip, run=run or vi, tree="tree2" if run else "tree"))


class Range(tuple):
    """An expected value that is known only within limits."""
    def __new__(c, *a): return tuple.__new__(c, a)


class AnyOrder(tuple): """These elements in any order."""


class Doc:
    """Text edits on an exported document, addressed by uid, so that everything not touched stays byte for byte."""
    def __init__(self, s): self.s = s; self.n = 200000

    def tag(self, uid):
        m = [x for x in re.finditer(r'<(\w+)\b[^>]*?\suid="%s"[^>]*>' % uid, self.s)]
        assert len(m) == 1, "uid %s: %d elements" % (uid, len(m)); return m[0]

    def get(self, uid, k):
        m = re.search(r'\s%s="([^"]*)"' % re.escape(k), self.tag(uid)[0]); return m and m[1]

    def attr(self, uid, k, v):
        m = self.tag(uid); t = m[0]; new = '%s="%s"' % (k, v)
        t2, n = re.subn(r'(?<=\s)%s="[^"]*"' % re.escape(k), lambda _: new, t, count=1)
        if not n: t2 = re.sub(r"\s*(/?)>$", lambda q: " " + new + (" /" if q[1] else "") + ">", t)
        self.s = self.s[:m.start()] + t2 + self.s[m.end():]

    def net(self, uid, term, k=0):
        """The net of an output terminal; one that is not wired yet gets a name."""
        ps = [p.partition(":") for p in self.get(uid, "outputs").split(",")]; at = [i for i, p in enumerate(ps) if p[0] == term]
        assert len(at) > k, "uid %s has no output %s: %s" % (uid, term, [p[0] for p in ps]); i = at[k]
        if not ps[i][2]: ps[i] = (term, ":", "%s.%s" % (uid, term)); self.attr(uid, "outputs", ",".join(map("".join, ps)))
        return ps[i][2]

    def wire(self, uid, term, net, k=0):
        ps = [p.partition(":") for p in self.get(uid, "inputs").split(",")]; at = [i for i, p in enumerate(ps) if p[0] == term]
        assert len(at) > k, "uid %s has no input %s: %s" % (uid, term, [p[0] for p in ps])
        ps[at[k]] = (term, ":", net); self.attr(uid, "inputs", ",".join(map("".join, ps)))

    def add(self, parent, xml):
        """An element as the last child of `parent`; {u} is its uid. Answers the uid."""
        self.n += 1; u = str(self.n); xml = xml.replace("{u}", u).replace("{p}", str(parent)); xml = re.sub(r'(<\w+)', r'\1 uid="%s" uid_parent="%s"' % (u, parent), xml, count=1) if ' uid="' not in xml else xml
        if parent == "root": i = self.s.rindex("</VI>")
        else:
            m = self.tag(parent); assert not m[0].endswith("/>"), "uid %s holds nothing" % parent; d = 0
            for x in re.finditer(r"<(/?)%s\b[^>]*?(/?)>" % m[1], self.s[m.start():]):
                d += -1 if x[1] else 0 if x[2] else 1
                if not d: i = m.start() + x.start(); break
        self.s = self.s[:i] + xml + "\n" + self.s[i:]; return u

    def ind(self, name, typ, net, more="", value=None, parent="root"):
        v = value if value is not None else "[]" if typ.startswith("array") else "false" if typ == "bool" else "" if typ == "string" else "0"
        return self.add(parent, '<Indicator _name="%s" type="%s" value="%s" inputs="value:%s" %s/>' % (name, typ, v, net, more))

    def ctl(self, name, typ, value, more="", parent="root"):
        return self.add(parent, '<Control _name="%s" type="%s" value="%s" outputs="value:{u}.value" %s/>' % (name, typ, value, more)) + ".value"

    def const(self, typ, value, parent="root"):
        return self.add(parent, '<Constant type="%s" value="%s" outputs="value:{u}.value" />' % (typ, value)) + ".value"

    def node(self, name, ins, outs, more="", parent="root"):
        """ins {terminal: net} or [(terminal, net)]; answers the net of the first output"""
        ins = list(ins.items()) if isinstance(ins, dict) else ins
        u = self.add(parent, '<Node _name="%s" %sinputs="%s" outputs="%s" />' % (name, more and more + " ", ",".join("%s:%s" % p for p in ins),
            ",".join("%s:%s" % (o, "{u}." + o if i == 0 else "") for i, o in enumerate(outs))))
        return u + "." + outs[0]

    def tunnel(self, parent, id, inp=None, more=""):
        """A tunnel half: a loop's has both, a structure's outer or a frame's inner one has one."""
        u = self.add(parent, '<Tunnel _id="%s" %s %s />' % (id, "" if inp is None else 'inputs="value:%s"' % inp, more)); return u


# ---------------------------------------------------------------- strings, arrays, loops
def e01(d):
    n = d.node("Array Max &amp; Min", {"array": d.net(145, "value")}, ["max value", "max index (indices)", "min value", "min index (indices)"])
    d.ind("Largest", "double", n)
task("e01", r"Strings\Extract Numbers with Match Pattern.vi", "Also output the largest of the extracted numbers as `Largest`.",
     [{}, {"String": "a 7 b -2.5 c 19.25 d"}], e01, lambda i, o: {"Largest": max(o["Extracted Numbers"])})


def e02(d):
    t = d.ctl("Threshold", "double", "2")
    d.s = d.s.replace(d.tag(51)[0], "", 1); d.n += 1      # Greater Than 0? becomes Greater?
    tn = d.add(100, '<Tunnel _id="In2" inputs="value:%s" outputs="value:{u}.value" />' % t)
    d.add(100, '<Node uid="51" uid_parent="100" _name="Greater?" inputs="x:161.value,y:%s.value" outputs="x &gt; y?:51.x &gt; 0?" />' % tn)
    d.ind("Number Above", "int32", d.node("Array Size", {"array": "427.value"}, ["size(s)"]))
def x02(i, o):
    v = i.get("Input Array", [6, 3.9, -5.8, 0, -2.6, -1, 2.2, -4.3]); t = i.get("Threshold", 2)
    a = [x for x in v if x > t]; return {"Greater than Zero": a, "Less than or Equal to Zero": [x for x in v if not x > t], "Number Above": len(a)}
task("e02", r"Arrays\Separate Array Values.vi", "Compare with a new control `Threshold` (default 2) instead of zero, and add `Number Above`, how many values are above it.",
     [{}, {"Threshold": 0}], e02, x02)


def e03(d):
    v = d.get(286, "value"); d.attr(286, "value", v[:-1] + ",^]")
    f = d.add(629, '<CaseFrame selector="&quot;^&quot;" uid="{u}" uid_parent="{p}" selectout="">\n</CaseFrame>')
    a, b = (d.add(f, '<Tunnel _id="In%d" outputs="value:{u}.value" />' % k) for k in (1, 2))
    p = d.node("Power Of X", {"x": b + ".value", "y": a + ".value"}, ["x^y"], parent=f)
    d.add(f, '<Tunnel _id="Out1" inputs="value:%s" />' % p)
task("e03", r"Strings\Parse Postfix (RPN) String.vi", "Add the operator `^`: a b ^ is a to the power of b.",
     [{}, {"Postfix (RPN) String": "2 3 ^ 1 +"}, {"Postfix (RPN) String": "9 4 - 7 *"}], e03, lambda i, o: {"Result": 9.0} if "^" in str(i) else {})


def e04(d):
    n = d.node("Collection Size", {"collection": d.net(1865, "value")}, ["size"]); d.ind("Different Words", "int32", n)
task("e04", r"Collections\Map Collection - Word Counting.vi", "Also output how many different words were counted, `Different Words`.",
     [{}, {"Count the words in this text:": "b a the B c"}], e04, lambda i, o: {"Different Words": o["Word count as text:"].count(": ")})


def e05(d):
    d.attr(84, "value", "15")
    d.ind("Sum", "int32", d.node("Add Array Elements", {"numeric array": d.net(231, "value")}, ["sum"]))
def x05(i, o):
    v = [-5, -4, -3, -2, -1] + list(range(10)); return {"Multiple Delay Output (Feedback Node)": v, "Multiple Delay Output (Shift Register)": v, "Sum": sum(v)}
task("e05", r"Structures\Feedback Node\Feedback Node - Setting a Delay Value.vi", "Run 15 iterations instead of 10, and output the sum of the Feedback Node's values as `Sum`.", [{}], e05, x05)


def e06(d):
    c = d.const("double", "-inf"); s = d.add(79, '<ShiftReg uid="{u}" uid_parent="{p}">\n</ShiftReg>')
    l = d.add(s, '<Left inputs="value:%s" outputs="value:{u}.value" />' % c)
    m = d.add(79, '<Node _name="Max &amp; Min" inputs="x:94.value,y:%s.value" outputs="min(x\\2Cy):,max(x\\2Cy):{u}.max(x\\2Cy)" />' % l)
    r = d.add(s, '<Right inputs="value:%s.max(x\\2Cy)" outputs="value:{u}.value" />' % m)
    d.ind("Largest", "double", r + ".value"); d.ind("Sum", "double", d.net(88, "value"))
A06 = [3.5, -1.0, 12.25, 7.0]
task("e06", r"Structures\Parallel For Loop\Parallel For Loop Reduction.vi", "Output the loop's sum as `Sum`, and let the loop also find the largest element, `Largest`.",
     [{"Array": A06}, {"Array": [-4.0, -8.5]}], e06, lambda i, o: {"Sum": sum(i["Array"]), "Largest": max(i["Array"])})


def e07(d):
    # in-range elements leave the inner loop, the outer loop (concatenated), the case, as the others do
    t = d.add(589, '<Tunnel _id="Out2" mode="index" outputs="value:{u}.value" cond="%s" inputs="value:657.value" />' % d.net(103, "In Range?"))
    t = d.add(563, '<Tunnel _id="Out2" mode="concat" outputs="value:{u}.value" inputs="value:%s.value" />' % t)
    d.add(511, '<Tunnel _id="Out2" inputs="value:%s.value" />' % t); d.add(503, '<Tunnel _id="Out2" inputs="value:1679.value" />')
    t = d.add(493, '<Tunnel _id="Out2" outputs="value:{u}.value" />'); d.ind("In Range Elements", "array{double.Numeric}", t + ".value")
def x07(i, o):
    v = [5, 3, 1, 10, 59, 12, 33, 2, 39, 91, 7, 10, 7, 8, 25]; return {"In Range Elements": [x for x in v if i.get("Minimum", 2) <= x <= i.get("Maximum", 5)]}
task("e07", r"Structures\Shift Registers and Tunnels\Loop Tunnel Modes.vi", "Also output the elements that are inside the range, `In Range Elements`.", [{}, {"Minimum": 7, "Maximum": 33}], e07, x07)


# ---------------------------------------------------------------- waveforms, clusters, typedefs, matrices
def e08(d):
    d.attr(127, "items", d.get(127, "items") + ",Average")
    f = d.add(148, '<CaseFrame selector="4" uid="{u}" uid_parent="{p}" selectout="">\n</CaseFrame>')
    a, b = (d.add(f, '<Tunnel _id="In%d" outputs="value:{u}.value" />' % k) for k in (1, 2)); h = d.const("double", "0.5", f)
    n = d.add(f, '<Node _name="Add with Error Terminals" inputs="y:%s.value,x:%s.value,error in (no error):" outputs="x+y:{u}.x+y,error out:{u}.error out" />' % (a, b))
    m = d.add(f, '<Node _name="Multiply" inputs="y:%s,x:%s.x+y" outputs="x*y:{u}.x*y" />' % (h, n))   # with a scalar the primitive has no wired error terminals
    d.add(f, '<Tunnel _id="Out1" inputs="value:%s.x*y" />' % m); d.add(f, '<Tunnel _id="Out2" inputs="value:%s.error out" />' % n)
    y = d.node("Get Waveform Components", {"waveform": d.net(286, "value")}, ["Y"], 'fields="Y"')
    d.ind("Peak", "double", d.node("Array Max &amp; Min", {"array": y}, ["max value", "max index (indices)", "min value", "min index (indices)"]))
def x08(i, o):
    tri = lambda k: (k if k < 5 else 10 - k if k < 15 else k - 20) / 5 * 0.5 + 0.51
    w = [(math.sin(2 * math.pi * k / 100), tri(k % 20)) for k in range(100)]
    return {"Peak": max({0: a + b, 1: a - b, 4: (a + b) / 2}[i["Operation"]] for a, b in w)}
task("e08", r"Waveform\Waveform - Common Mathematical Operations.vi", "Add a fifth operation `Average` (half the sum of the two waveforms), and output the largest sample of the final waveform as `Peak`.",
     [{"Operation": 0}, {"Operation": 4}, {"Operation": 1}], e08, x08)


def e09(d):
    d.ind("Unflattened Sum", "double", d.node("Add Array Elements", {"numeric array": d.net(810, "value")}, ["sum"]))
    d.attr(1745, "value", "[Data,1,1]")
task("e09", r"Strings\Unflatten From JSON.vi", "Read cell (1,1) instead of (1,3) as `Unflattened Cell`, and output the sum of the whole data table as `Unflattened Sum`.",
     [{}], e09, lambda i, o: {"Unflattened Cell": 0.25, "Unflattened Sum": 0.5}, skip=("JSON", "Unflattened Time"))


def e10(d):
    d.ind("Matrix Total", "double", d.node("Add Array Elements", {"numeric array": d.net(605, "A + B")}, ["sum"]))
    d.ind("Numeric Product", "double", d.node("Multiply", {"x": "1746.value", "y": "16415.value"}, ["x*y"]))
task("e10", r"Numerics\Numeric Functions.vi", "Also output the sum of all elements of the matrix sum as `Matrix Total`, and the product of the two numeric addends as `Numeric Product`.",
     [{}, {"Numeric Addend 1": 4, "Numeric Addend 2": -2.5}], e10,
     lambda i, o: {"Matrix Total": sum(map(sum, o["Real Matrix Sum"])), "Numeric Product": i.get("Numeric Addend 1", 1) * i.get("Numeric Addend 2", 2)}, skip=("Time Stamp Control", "Time Stamp Control 2", "Array Sum"))
# two indicators are called `Array Sum`; read by name LabVIEW answers the other one after the round trip. Both were checked under
# names of their own (`_name` of uid 836 changed in the document).


# ---------------------------------------------------------------- classes
DD = "Object-Oriented Programming\\Dynamic Dispatching\\"
def e11(d):
    d.attr(100, "inputs", d.get(100, "inputs") + ",element:65.value")
    d.ind("Number of Shapes", "int32", d.node("Array Size", {"array": d.net(100, "appended array")}, ["size(s)"]))
task("e11", DD + "Dynamic Dispatching.vi", "Put a second square at the end of the list, and output the number of shapes as `Number of Shapes`.",
     [{}], e11, lambda i, o: {"names": o["names"] + ["Square"], "Number of Shapes": 4})


def e12(d):
    c = d.const("string", "Regular ")
    d.wire(189, "value", d.node("Concatenate Strings", [("string", c), ("string", "206.value")], ["concatenated string"]))
task("e12", DD + r"Square\Identify.vi", "The square's `Class name` shall read `Regular Square`: put `Regular ` in front of the constant.",
     [{}], e12, lambda i, o: {"names": ["Regular Square" if x == "Square" else x for x in o["names"]]}, run=DD + "Dynamic Dispatching.vi")


def e13(d):
    f = d.ctl("Factor", "double", "1"); p = d.node("Multiply", {"x": "257.value", "y": f}, ["x*y"]); d.wire(78, "Data member A", p)
    d.ind("Written Number", "double", p)
task("e13", r"Object-Oriented Programming\Data Encapsulation\Data Encapsulation.vi", "Multiply `Number` by a new control `Factor` (default 1) before it is written to the object, and show the product as `Written Number`.",
     [{"Number": 2}, {"Number": 2, "Factor": 3}], e13,
     lambda i, o: {"Written Number": i["Number"] * i.get("Factor", 1), "Resulting String": "=~^%d[.,]000000$" % (i["Number"] * i.get("Factor", 1))})


# ---------------------------------------------------------------- mathematics, graphs, connector panes
def e14(d):
    d.attr(3772, "value", "3")
    a = d.node("Absolute Value", {"x": d.node("Subtract", {"x": "1025.value", "y": "725.Best Fit"}, ["x-y"])}, ["abs(x)"])
    d.ind("Largest Deviation", "double", d.node("Array Max &amp; Min", {"array": a}, ["max value", "max index (indices)", "min value", "min index (indices)"]))
def x14(i, o):
    y, f = o["Waveform Graph"]; c = ["%.3f" % x for x in o["Coefficients"]]
    return {"Largest Deviation": max(abs(a - b) for a, b in zip(y, f)), "Equation": "=~Y = " + " \\+ ".join(re.escape(x).replace(r"\.", "[.,]") for x in c[:2]) + ".*" + re.escape(c[2]).replace(r"\.", "[.,]") + "X2$"}
task("e14", r"Mathematics\Fitting\Predicting Cost.vi", "Show the coefficients in `Equation` with 3 decimals instead of 2, and output the largest absolute deviation between Y and the best fit as `Largest Deviation`.",
     [{}, {"Y": [100, 80, 130, 260, 40]}], e14, x14)


def e15(d):
    s = [d.node("Array Size", {"array": d.net(u, "value")}, ["size(s)"]) for u in (419, 426)]
    d.ind("Outlier Count", "int32", d.node("Add", {"x": s[0], "y": s[1]}, ["x+y"]), 'conIdx="1" connection="recommended" ')
task("e15", r"Mathematics\Probability and Statistics\subVIs\Boxplot - Compute Outliers.vi", "Add an output `Outlier Count`, the number of near and far outliers together, on a free terminal of the connector pane.",
     [{"Raw data": [1, 5, 6, 7, 20, 11, -9, 2], "U1": 10, "U2": 15, "L1": 2, "L2": -3}, {}], e15, lambda i, o: {"Outlier Count": len(o["Far outliers"]) + len(o["Near outliers"])})


def e16(d):
    c = d.node("Not", {"x": d.net(100, "found?")}, [".not. x?"], parent=2666)
    d.add(2666, '<Tunnel _id="Out4" inputs="value:%s" />' % c); d.add(855, '<Tunnel _id="Out4" inputs="value:%s" />' % d.const("bool", "false", 855))
    t = d.add(826, '<Tunnel _id="Out4" outputs="value:{u}.value" />'); d.ind("Was Added", "bool", t + ".value", 'conIdx="2" connection="recommended" ')
task("e16", r"Performance\Variant Attribute Lookup Table\Modify Or Add Variant Attribute.vi", "Add an output `Was Added` on a free terminal: true when the attribute did not exist yet, false after an error.",
     [{"Attribute Name": "x", "Increment": 5, "Initial Value For New Attributes": 10}], e16, lambda i, o: {"Was Added": True})


def e17(d):
    d.attr(195, "value", "7"); d.ind("Sum", "int32", d.net(143, "x+y"))
task("e17", r"Structures\Disable Structures\Conditional Disable Structure.vi", "The Windows case shall answer 7 instead of 0, and X + Y shall be shown as `Sum`.",
     [{}, {"X": 5, "Y": -8}], e17, lambda i, o: {"Result": 7, "Sum": i.get("X", 1) + i.get("Y", 2)})


def e18(d):
    d.attr(2522, "value", "0")
    d.ind("Peak", "double", d.node("Array Max &amp; Min", {"array": d.net(2493, "x^2")}, ["max value", "max index (indices)", "min value", "min index (indices)"]))
def spectrum(x):
    n = len(x); c = [math.cos(2 * math.pi * k / n) for k in range(n)]; s = [math.sin(2 * math.pi * k / n) for k in range(n)]
    f = [math.hypot(sum(v * c[j * k % n] for j, v in enumerate(x)), sum(v * s[j * k % n] for j, v in enumerate(x))) for k in range(n)]
    return f[n // 2:] + f[:n // 2]
def x18(i, o):
    x0 = [math.sin(2 * math.pi * k / 1024) + math.sin(2 * math.pi * 1.524 * k / 1024) for k in range(1024)]; x = [v * v for v in x0]
    return {"Peak": max(x), "Sum[x(n) x(n)] ": sum(x), "1/N Sum[|X(k)|^2]": sum(x), "Waveform Graph": x, "Fourier Transform": spectrum(x0)}
task("e18", r"Signal Processing\Transforms\Parseval's Theorem.vi", "Switch the noise off (amplitude 0), and output the largest squared sample as `Peak`.", [{}], e18, x18)


def e19(d):
    d.attr(9449, "value", "[1,1,2,2,3]")
    b = d.node("Boolean To (0\\2C1)", {"Boolean": d.net(9079, "value")}, ["0\\2C 1"], parent=8881)
    d.ind("Changes", "int32", d.node("Add Array Elements", {"numeric array": b}, ["sum"], parent=8881), parent=8881)
task("e19", r"Malleable VIs\Basics\Malleable VIs Basics Lesson 1.vi", "Test the values 1, 1, 2, 2, 3 instead of 1, 1, 2, 0, and output how often the value changed as `Changes`.",
     [{}], e19, lambda i, o: {"Value Changed": [True, False, True, False, True], "Changes": 3, "Shuffled 1D Array": AnyOrder(o["Shuffled 1D Array"])})


def e20(d):
    d.wire(1373, "Offset", d.ctl("Sine Offset", "double", "3"))
    c = d.add("root", '<Call target="Waveform Min Max.vi" inputs="error in (no error):,waveform in:1373.Sine" outputs="error out:,Y min:,Y max:{u}.Y max,waveform out:,min time:,max time:" />')
    d.ind("Sine Maximum", "double", c + ".Y max")
task("e20", r"Express VIs\Express VI - Append Signals.vi", "Add a control `Sine Offset` (default 3), use it as the offset of the simulated sine, and output the sine's largest value as `Sine Maximum`.",
     [{}, {"Sine Offset": 0}], e20, lambda i, o: {"Sine Maximum": Range(3.98, 4.0) if not i else Range(0.98, 1.0)})


def e21(d):
    d.attr(1644, "value", "[12/95,1/96,2/96,3/96,4/96]")
    n = d.node("Array Size", {"array": "979.number"}, ["size(s)"]); d.ind("Months of Data", "int32", n)
def x21(i, o):
    g = o["Forecast Graph"]; x, y = g[2]; e = i["Forecast Method"]      # one more month on the same line or curve
    last = y[-1] ** 2 / y[-2] if e else 2 * y[-1] - y[-2]
    return {"Months of Data": len(g[0][0]), "Forecast Graph": [g[0], g[1], [x + [2 * x[-1] - x[-2]], y + [last]]],
            "Forecast Table": o["Forecast Table"] + [["4/96", "=~^%s$" % ("%.2f" % last).replace(".", "[.,]")]]}
task("e21", r"Mathematics\Fitting\Financial Forecasting.vi", "Forecast April 1996 (`4/96`) too, and output the number of months in the sales data as `Months of Data`.",
     [{"Forecast Method": 0}, {"Forecast Method": 1}], e21, x21)


def e22(d):
    d.ind("Largest Average", "double", d.node("Array Max &amp; Min", {"array": d.net(2285, "value")}, ["max value", "max index (indices)", "min value", "min index (indices)"]))
    d.attr(9241, "value", "Keep")
task("e22", r"Mathematics\Probability and Statistics\ANOVA of synthetic fiber.vi", "Write `Keep` instead of `Accept` as the hypothesis text, and output the largest of the averages as `Largest Average`.",
     [{}, {"Level of significance": 0}], e22, lambda i, o: {"Largest Average": max(o["average"]), "Hypothesis of Ho": "Keep" if i else "Reject"})


def e23(d):
    d.attr(609, "value", " | "); d.ind("Smallest", "double", d.add(91, '<Tunnel _id="Out2" outputs="value:{u}.value" cond="true" />') + ".value", 'conIdx="2" connection="recommended" ')
    d.add(124, '<Tunnel _id="Out2" inputs="value:%s" />' % d.net(697, "min value")); d.add(98, '<Tunnel _id="Out2" inputs="value:" />')
A23 = [12.31, 14.2, 15.07, 11.9, 13.33, 18.4, 16.25, 12.75]
task("e23", r"Mathematics\Probability and Statistics\subVIs\Stem-and-Leaf Plot.vi", "Put blanks around the bar between stem and leaves, and add an output `Smallest` with the smallest value, 0 without data, on a free terminal.",
     [{"Data array": A23, "Number of divisions": 4}, {}], e23, lambda i, o: {"Smallest": min(A23) if i else 0.0, "Stem-and-Leaf Display": o["Stem-and-Leaf Display"].replace("|", " | ")})


def w03(d):
    e03(d); m = re.search(r'<Node[^>]*_name="Power Of X"[^>]*>', d.s)[0]; a, b = re.search(r'x:([^,]*),y:([^"]*)"', m).groups()
    d.s = d.s.replace(m, m.replace("x:%s,y:%s" % (a, b), "x:%s,y:%s" % (b, a)))                       # b to the power of a
def w07(d): e07(d); d.attr(103, "includeHigh", "false")                                                # both limits' work changes
def w09(d): e09(d); d.attr(2383, "value", "[Data,1]")                                                  # only an untouched output changes
def w13(d): e13(d); d.wire(78, "Data member A", "257.value")                                           # shown, but not written
def w16(d): e16(d); d.s = "\n".join(x for x in d.s.split("\n") if not ('_id="Out4"' in x and 'uid_parent="855"' in x))   # a frame leaves the output out
WRONG = {"e03": (w03, "requested wrong"), "e07": (w07, "requested wrong"), "e09": (w09, "untouched wrong"), "e13": (w13, "requested wrong"), "e16": (w16, "broken")}
