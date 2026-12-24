using System.Xml.Linq;
using LabVIEWMcp.Infra;
using LabVIEWMcp.Tests.Support;
using LabVIEWMcp.Tools;
using Xunit;

namespace LabVIEWMcp.Tests.Infra;

/// <summary>
/// Constructs NI's shipping examples use and the composer refused (2026-12-24, experiments/semantic-oracle/corpus.py).
/// Each document is composed, read back and composed again. SKIPS without the bundled interpreter.
/// </summary>
public sealed class ComposerEditRouteTests
{
    private static async Task<XElement> TwiceAsync(TempTree tree, string aixml)
    {
        var tools = new AixmlTools();
        var xml = tree.PathOf("probe.xml");
        await File.WriteAllTextAsync(xml, aixml);
        foreach (var (from, name) in new[] { (xml, "probe"), (tree.PathOf("probe.back.xml"), "again") })
        {
            var composed = await tools.ConvertAixmlToViAsync(from, tree.PathOf(name + ".vi"), checkExecutable: false);
            Assert.True(Res.Int(composed, "errorCode") == 0, Res.Str(composed, "errorMessage"));
            await tools.ConvertViToAixmlAsync(tree.PathOf(name + ".vi"), tree.PathOf(name + ".back.xml"));
        }
        return XDocument.Load(tree.PathOf("again.back.xml")).Root!;
    }

    /// <summary>The nets of one repeated terminal, in order.</summary>
    private static string[] Nets(XElement node, string side, string terminal) => node.Attribute(side)!.Value.Split(',')
        .Where(p => p.StartsWith(terminal + ":", StringComparison.Ordinal)).Select(p => p[(terminal.Length + 1)..]).ToArray();

    [Fact]
    public async Task An_uninitialized_feedback_node_sits_in_a_case_frame()
    {
        if (AixmlComposer.Locate(out _) is null) return;
        using var tree = new TempTree("lvmcp-composer-");
        var vi = await TwiceAsync(tree, """
            <VI _name="Probe.vi" description="Feedback in a frame.">
              <Control _name="go" type="bool" value="false" uid="4201" uid_parent="root" outputs="value:4201.v"/>
              <Structure _name="Case Structure" uid="4220" uid_parent="root" selectin="4201.v">
                <CaseFrame selector="True" uid="4221" uid_parent="4220" selectout="">
                  <Node _name="Feedback Node" uid="4222" uid_parent="4221" inputs="initializer:,next value:4223.v" outputs="previous value:4222.v"/>
                  <Node _name="Increment" uid="4223" uid_parent="4221" inputs="x:4222.v" outputs="x+1:4223.v"/>
                </CaseFrame>
                <CaseFrame selector="False" uid="4225" uid_parent="4220" selectout=""/>
              </Structure>
            </VI>
            <?lvmcp srtype uid="4222" type="int32"?>
            """);
        var node = vi.Descendants("Node").Single(n => n.Attribute("_name")!.Value == "Feedback Node");
        Assert.Equal("True", node.Parent!.Attribute("selector")!.Value);
    }

    [Fact]
    public async Task Two_elements_of_an_array_are_swapped_in_place()
    {
        if (AixmlComposer.Locate(out _) is null) return;
        using var tree = new TempTree("lvmcp-composer-");
        var vi = await TwiceAsync(tree, """
            <VI _name="Probe.vi" description="Swap in place.">
              <Control _name="a" type="array{int32}" value="[]" uid="4201" uid_parent="root" outputs="value:4201.v"/>
              <Control _name="i" type="int32" value="0" uid="4202" uid_parent="root" outputs="value:4202.v"/>
              <Control _name="j" type="int32" value="2" uid="4203" uid_parent="root" outputs="value:4203.v"/>
              <Structure _name="In Place Element Structure" uid="4210" uid_parent="root">
                <Node _name="Array Index / Replace Elements" uid="4211" uid_parent="4210" inputs="array:4201.v,index:4202.v,index:4203.v" outputs="element:4211.a,element:4211.b"/>
                <Node _name="Array Index / Replace Elements" _id="4211" uid="4213" uid_parent="4210" inputs="element:4211.b,element:4211.a" outputs="array:4213.v,index:,index:"/>
              </Structure>
              <Indicator _name="out" type="array{int32}" value="[]" uid="4204" uid_parent="root" inputs="value:4213.v"/>
            </VI>
            """);
        string Net(string control) => vi.Elements("Control").Single(c => c.Attribute("_name")!.Value == control)
            .Attribute("outputs")!.Value["value:".Length..];
        var halves = vi.Descendants("Node").ToArray();
        var left = halves.Single(n => n.Attribute("_id") is null);
        var right = halves.Single(n => n.Attribute("_id") is not null);
        Assert.Equal([Net("i"), Net("j")], Nets(left, "inputs", "index"));
        Assert.Equal(Nets(left, "outputs", "element").Reverse(), Nets(right, "inputs", "element"));
    }

    [Fact]
    public async Task Retain_wire_values_of_a_vi_is_a_known_property()
    {
        if (AixmlComposer.Locate(out _) is null) return;
        using var tree = new TempTree("lvmcp-composer-");
        var vi = await TwiceAsync(tree, """
            <VI _name="Probe.vi" description="Retain wire values.">
              <Constant _name="on" type="bool" value="true" uid="4201" uid_parent="root" outputs="value:4201.v"/>
              <Node _name="Property Node" uid="4210" uid_parent="root" type="{LV.VI}" fields="write+Execution\3ARetain Wire Values" inputs="reference:,error in (no error):,Execution\3ARetain Wire Values:4201.v" outputs="reference out:,error out:"/>
            </VI>
            """);
        Assert.Contains("Retain Wire Values", vi.Descendants("Node").Single().Attribute("fields")!.Value);
    }

    [Fact]
    public async Task An_expression_node_computes_on_an_array()
    {
        if (AixmlComposer.Locate(out _) is null) return;
        using var tree = new TempTree("lvmcp-composer-");
        var vi = await TwiceAsync(tree, """
            <VI _name="Probe.vi" description="Expression on an array.">
              <Control _name="xs" type="array{double}" value="[]" uid="4201" uid_parent="root" outputs="value:4201.v"/>
              <Node _name="Expression Node" uid="4202" uid_parent="root" text="3*A" inputs="input:4201.v" outputs="output:4202.v"/>
              <Indicator _name="ys" type="array{double}" value="[]" uid="4203" uid_parent="root" inputs="value:4202.v"/>
            </VI>
            """);
        Assert.Equal("3*A", vi.Descendants("Node").Single().Attribute("text")!.Value);
        Assert.Equal("array{double}", vi.Element("Indicator")!.Attribute("type")!.Value);
    }

    [Fact]
    public async Task A_picture_constant_keeps_its_bytes()
    {
        if (AixmlComposer.Locate(out _) is null) return;
        using var tree = new TempTree("lvmcp-composer-");
        var vi = await TwiceAsync(tree, """
            <VI _name="Probe.vi" description="Picture constant.">
              <Constant _name="p" type="picture" value="\00(\00\01AB" uid="4201" uid_parent="root" outputs="value:4201.v"/>
              <Indicator _name="out" type="picture" value="" uid="4202" uid_parent="root" inputs="value:4201.v"/>
            </VI>
            """);
        Assert.Equal(@"\00(\00\01AB", vi.Element("Constant")!.Attribute("value")!.Value);
    }

    [Fact]
    public async Task A_property_written_twice_in_one_node_keeps_both_wires()
    {
        if (AixmlComposer.Locate(out _) is null) return;
        using var tree = new TempTree("lvmcp-composer-");
        var vi = await TwiceAsync(tree, """
            <VI _name="Probe.vi" description="One property twice.">
              <Indicator _name="Graph" type="array.2{double}" style="graph21703" value="[]" uid="4201" uid_parent="root" inputs=""/>
              <Control _name="i" type="int32" value="0" uid="4202" uid_parent="root" outputs="value:4202.v"/>
              <Control _name="j" type="int32" value="1" uid="4203" uid_parent="root" outputs="value:4203.v"/>
              <Node _name="VI Server Reference" element="Graph" uid="4204" uid_parent="root" outputs="Graph:4204.v"/>
              <Node _name="Property Node" uid="4210" uid_parent="root" type="{LV.WaveformGraph}" fields="write+Active Plot,read+Plot.Plot Name,write+Active Plot,read+Plot.Plot Name" inputs="reference:4204.v,Active Plot:4202.v,Active Plot:4203.v" outputs="Plot.Plot Name:4210.a,Plot.Plot Name:4210.b"/>
              <Indicator _name="a" type="string" value="" uid="4211" uid_parent="root" inputs="value:4210.a"/>
              <Indicator _name="b" type="string" value="" uid="4212" uid_parent="root" inputs="value:4210.b"/>
            </VI>
            """);
        string Net(string tag, string name, string side) => vi.Elements(tag).Single(c => c.Attribute("_name")!.Value == name)
            .Attribute(side)!.Value["value:".Length..];
        var node = vi.Descendants("Node").Single(n => n.Attribute("_name")!.Value == "Property Node");
        Assert.Equal([Net("Control", "i", "outputs"), Net("Control", "j", "outputs")], Nets(node, "inputs", "Active Plot"));
        Assert.Equal([Net("Indicator", "a", "inputs"), Net("Indicator", "b", "inputs")], Nets(node, "outputs", "Plot.Plot Name"));
    }

    [Theory]
    [InlineData("graph21717", "int32", "0")]
    [InlineData("graph21717", "cluster{double,double}", "[0,0]")]
    [InlineData("graph21717", "array{int32}", "[]")]
    [InlineData("graph21703", "array{int16}", "[]")]
    [InlineData("graph21716", "cluster{array{int32},array{double}}", "[[],[]]")]
    [InlineData("graph21720", "array.2{single}", "[]")]
    public async Task A_graph_of_a_type_without_a_part_stays_a_graph(string style, string type, string value)
    {
        if (AixmlComposer.Locate(out _) is null) return;
        using var tree = new TempTree("lvmcp-composer-");
        var vi = await TwiceAsync(tree, $$"""
            <VI _name="Probe.vi" description="A graph.">
              <Indicator _name="g" type="{{type}}" style="{{style}}" value="{{value}}" uid="4201" uid_parent="root" inputs="value:"/>
            </VI>
            """);
        Assert.Equal(style, vi.Element("Indicator")!.Attribute("style")?.Value);
        Assert.Equal(type, vi.Element("Indicator")!.Attribute("type")!.Value);
    }

    [Fact]
    public async Task The_root_class_is_composed_as_a_constant_and_flagged_as_the_root()
    {
        if (AixmlComposer.Locate(out _) is null) return;
        using var tree = new TempTree("lvmcp-composer-");
        await TwiceAsync(tree, """
            <VI _name="Probe.vi" description="LabVIEW Object.">
              <Constant _name="Task" type="ref{UDClassInst}" value="" uid="4201" uid_parent="root" outputs="value:4201.v"/>
              <Indicator _name="out" type="ref{UDClassInst}" value="" uid="4202" uid_parent="root" inputs="value:4201.v"/>
            </VI>
            <?lvmcp classes uid="4201" names="LabVIEW Object"?>
            <?lvmcp classes uid="4202" names="LabVIEW Object"?>
            """);
        // Without the bit LabVIEW loads the VI broken, though it composes and reads back the same.
        var bundle = PyLabview.Locate();
        Assert.NotNull(bundle);
        var dir = Directory.CreateDirectory(tree.PathOf("x")).FullName;
        var extract = await PyLabview.RunAsync(bundle!, bundle!.ReadRsrcPy,
            ["-x", "-i", tree.PathOf("again.vi"), "-m", Path.Combine(dir, "again.xml")], 120, default);
        Assert.True(extract.ExitCode == 0, extract.StdErr);
        foreach (var heap in new[] { "*_FPHb.xml", "*_BDHb.xml" })
        {
            var obj = XElement.Load(Directory.GetFiles(dir, heap).Single()).DescendantsAndSelf()
                .Single(e => e.Attribute("class")?.Value == "udClassDDO");
            Assert.NotEqual(0, int.Parse(obj.Element("objFlags")!.Value) & 0x200000);
        }
    }

    [Theory]
    [InlineData("string", "LV.String", "")]
    [InlineData("double", "LV.Digital", "0")]
    [InlineData("path", "LV.Path", "")]
    public async Task Reinit_to_default_reaches_a_plain_control(string type, string cls, string value)
    {
        if (AixmlComposer.Locate(out _) is null) return;
        using var tree = new TempTree("lvmcp-composer-");
        var vi = await TwiceAsync(tree, $$$"""
            <VI _name="Probe.vi" description="Reinit To Default.">
              <Control _name="c" type="{{{type}}}" value="{{{value}}}" uid="4201" uid_parent="root" outputs="value:"/>
              <Node _name="Invoke Node" uid="4202" uid_parent="root" type="{{{{cls}}}}" link="c" target="Reinit To Default" inputs="error in (no error):" outputs="error out:"/>
            </VI>
            """);
        Assert.StartsWith("Reinit To D", vi.Descendants("Node").Single().Attribute("target")!.Value);
    }

    [Theory]
    [InlineData("int32", "[5,-7,900]", "-7")]
    [InlineData("uint16", "[0,1,2]", "1")]
    [InlineData("uint32", "[1,2,4294967295]", "4294967295")]
    public async Task A_ring_constant_keeps_its_items_and_values(string type, string values, string value)
    {
        if (AixmlComposer.Locate(out _) is null) return;
        using var tree = new TempTree("lvmcp-composer-");
        var vi = await TwiceAsync(tree, $$"""
            <VI _name="Probe.vi" description="A ring constant.">
              <Constant type="{{type}}" uid="4201" uid_parent="root" items="Linear,Log\2C 10,c" style="Ring" values="{{values}}" value="{{value}}" outputs="value:4201.v"/>
              <Indicator _name="o" type="{{type}}" value="0" uid="4202" uid_parent="root" inputs="value:4201.v"/>
            </VI>
            """);
        var ring = vi.Element("Constant")!;
        Assert.Equal("Ring", ring.Attribute("style")?.Value);
        Assert.Equal("Linear,Log\\2C 10,c", ring.Attribute("items")?.Value);
        Assert.Equal(values, ring.Attribute("values")?.Value);
        Assert.Equal(value, ring.Attribute("value")?.Value);
    }

    [Fact]
    public async Task A_reference_to_a_listbox_is_a_listbox_reference()
    {
        if (AixmlComposer.Locate(out _) is null) return;
        using var tree = new TempTree("lvmcp-composer-");
        var vi = await TwiceAsync(tree, """
            <VI _name="Probe.vi" description="A listbox reference.">
              <Control _name="lb" type="int32" value="0" uid="4201" uid_parent="root" outputs="value:"/>
              <Node _name="VI Server Reference" element="lb" uid="4203" uid_parent="root" outputs="lb:4203.lb"/>
              <Node _name="Property Node" uid="4205" uid_parent="root" fields="read+Item Names" type="{LV.ListBox}" inputs="reference:4203.lb,error in (no error):" outputs="reference out:,error out:,Item Names:4205.n"/>
              <Indicator _name="names" type="array{string}" value="[]" uid="4206" uid_parent="root" inputs="value:4205.n"/>
            </VI>
            <?lvmcp fpclass uid="4201" class="listbox" rsrc="21792" strings="[[0, 1], [], [null]]"?>
            """);
        Assert.Equal("{LV.ListBox}", vi.Descendants("Node")
            .Single(n => n.Attribute("_name")!.Value == "Property Node").Attribute("type")!.Value);
    }

    [Fact]
    public async Task A_tables_Edit_Position_is_not_its_Old_Edit_Position()
    {
        if (AixmlComposer.Locate(out _) is null) return;
        using var tree = new TempTree("lvmcp-composer-");
        var vi = await TwiceAsync(tree, """
            <VI _name="Probe.vi" description="A table.">
              <Control _name="t" type="array.2{string}" style="Table" value="[]" uid="4201" uid_parent="root" outputs="value:"/>
              <Node _name="Property Node" uid="4204" uid_parent="root" fields="read+Edit Position" link="t" type="{LV.Table}" inputs="error in (no error):" outputs="error out:,Edit Position:4204.p"/>
              <Node _name="Unbundle By Name" uid="4205" uid_parent="root" fields="Row" inputs="input cluster:4204.p" outputs="Row:4205.r"/>
              <Indicator _name="row" type="int32" value="0" uid="4206" uid_parent="root" inputs="value:4205.r"/>
            </VI>
            """);
        Assert.Contains(vi.Descendants("Node"), n => n.Attribute("fields")?.Value == "read+Edit Position");
    }

    [Fact]
    public async Task An_array_constant_of_the_root_class_is_composed()
    {
        if (AixmlComposer.Locate(out _) is null) return;
        using var tree = new TempTree("lvmcp-composer-");
        var vi = await TwiceAsync(tree, """
            <VI _name="Probe.vi" description="Objects.">
              <Constant type="array{ref{UDClassInst}}" value="[]" uid="4201" uid_parent="root" outputs="value:4201.v"/>
              <Node _name="Array Size" uid="4203" uid_parent="root" inputs="array:4201.v" outputs="size(s):4203.s"/>
              <Indicator _name="n" type="int32" value="0" uid="4202" uid_parent="root" inputs="value:4203.s"/>
            </VI>
            <?lvmcp classes uid="4201" names="LabVIEW Object"?>
            """);
        Assert.Equal("array{ref{UDClassInst}}", vi.Element("Constant")!.Attribute("type")!.Value);
    }

    [Theory]
    [InlineData("Control", "int16", "stdSlide", "0")]
    [InlineData("Indicator", "int32", "stdSlide", "0")]
    [InlineData("Control", "array{complexextended}", null, "[]")]
    public async Task A_control_counts_its_own_terminals_not_its_parts(string tag, string type, string? cls, string value)
    {
        // One terminal and one local are 2. A higher count is a null terminal, which ends LabVIEW on load.
        if (AixmlComposer.Locate(out _) is null) return;
        using var tree = new TempTree("lvmcp-composer-");
        var net = tag == "Control" ? "outputs" : "inputs";
        await TwiceAsync(tree, $"""
            <VI _name="Probe.vi" description="Terminals.">
              <{tag} _name="c" type="{type}" value="{value}" uid="4201" uid_parent="root" {net}="value:"/>
              <Node _name="Local Variable" uid="4202" uid_parent="root" element="c" outputs="c:4202.v"/>
              <Indicator _name="o" type="{type}" value="{value}" uid="4203" uid_parent="root" inputs="value:4202.v"/>
            </VI>
            """ + (cls is null ? "" : $"\n<?lvmcp fpclass uid=\"4201\" class=\"{cls}\"?>\n"));
        var bundle = PyLabview.Locate();
        Assert.NotNull(bundle);
        var dir = Directory.CreateDirectory(tree.PathOf("x")).FullName;
        var extract = await PyLabview.RunAsync(bundle!, bundle!.ReadRsrcPy,
            ["-x", "-i", tree.PathOf("again.vi"), "-m", Path.Combine(dir, "again.xml")], 120, default);
        Assert.True(extract.ExitCode == 0, extract.StdErr);
        var counts = XElement.Load(Directory.GetFiles(dir, "*_FPHb.xml").Single()).Descendants("termListLength")
            .Where(t => t.Parent!.Attribute("class")?.Value == "fPDCO").Select(t => t.Value.Trim()).Order();
        Assert.Equal(["1", "2"], counts);
    }

    [Fact]
    public async Task A_ring_with_sequential_values_gains_no_value_list()
    {
        if (AixmlComposer.Locate(out _) is null) return;
        using var tree = new TempTree("lvmcp-composer-");
        var vi = await TwiceAsync(tree, """
            <VI _name="Probe.vi" description="Sequential rings.">
              <Control _name="r" type="uint16" uid="4201" uid_parent="root" items="Off,On" style="Ring" value="1" outputs="value:"/>
              <Constant type="uint16" uid="4203" uid_parent="root" items="Off,On" style="Ring" value="1" outputs="value:4203.v"/>
              <Indicator _name="o" type="uint16" value="0" uid="4202" uid_parent="root" inputs="value:4203.v"/>
            </VI>
            """);
        foreach (var ring in new[] { vi.Element("Control")!, vi.Element("Constant")! })
        {
            Assert.Equal("Off,On", ring.Attribute("items")?.Value);
            Assert.Null(ring.Attribute("values"));
        }
    }

    [Fact]
    public async Task An_error_case_keeps_its_frames_for_single_codes()
    {
        if (AixmlComposer.Locate(out _) is null) return;
        using var tree = new TempTree("lvmcp-composer-");
        string[] selectors = ["No Error", @"Error 1..5", @"Error 6\2C 10\2C 20", @"Error -9..-3\2C 100..", "Default"];
        var vi = await TwiceAsync(tree, $"""
            <VI _name="Probe.vi" description="Error codes.">
              <Constant type="{"cluster{bool.status,int32.code,string.source}"}" value="[true,7,]" uid="4201" uid_parent="root" outputs="value:4201.v"/>
              <Structure _name="Case Structure" uid="4210" uid_parent="root" selectin="4201.v">
                {string.Concat(selectors.Select((x, i) => $"<CaseFrame selector=\"{x}\" uid=\"{4220 + i}\" uid_parent=\"4210\" selectout=\"\"/>"))}
              </Structure>
            </VI>
            """);
        Assert.Equal(selectors, vi.Descendants("CaseFrame").Select(f => f.Attribute("selector")!.Value));
    }

    [Fact]
    public async Task Unwired_terminals_of_two_XNodes_are_not_wired_together()
    {
        if (AixmlComposer.Locate(out _) is null) return;
        using var tree = new TempTree("lvmcp-composer-");
        static string Frame(int uid) => System.Security.SecurityElement.Escape(
            $"<Structure _name=\"Flat Sequence Frame\" uid=\"{uid}\" uid_parent=\"root\">" +
            $"<Tunnel _id=\"In1\" xterm=\"x\" uid=\"{uid + 1}\" uid_parent=\"{uid}\" outputs=\"value:{uid + 1}.v\"/>" +
            $"<Constant type=\"double\" value=\"1\" uid=\"{uid + 2}\" uid_parent=\"{uid}\" outputs=\"value:{uid + 2}.v\"/>" +
            $"<Tunnel _id=\"Out1\" xterm=\"y\" uid=\"{uid + 3}\" uid_parent=\"{uid}\" inputs=\"value:{uid + 2}.v\"/>" +
            "</Structure>");
        var vi = await TwiceAsync(tree, $"""
            <VI _name="Probe.vi" description="XNodes.">
              <Call uid="4210" uid_parent="root" target="A.xnode" inputs="x:" outputs="y:"/>
              <Call uid="4220" uid_parent="root" target="B.xnode" inputs="x:" outputs="y:"/>
            </VI>
            <?lvmcp xnodeinline uid="4210" frame="{Frame(4210)}"?>
            <?lvmcp xnodeinline uid="4220" frame="{Frame(4220)}"?>
            """);
        Assert.DoesNotContain(vi.Elements("Tunnel").Concat(vi.Elements("Structure").Elements("Tunnel")),
            t => t.Attribute("_id")!.Value.StartsWith("In") && t.Attribute("inputs")?.Value is { } i && i != "value:");
    }

    [Fact]
    public async Task A_property_node_bound_to_a_cluster_element_keeps_its_link()
    {
        if (AixmlComposer.Locate(out _) is null) return;
        using var tree = new TempTree("lvmcp-composer-");
        var vi = await TwiceAsync(tree, $"""
            <VI _name="Probe.vi" description="Element.">
              <Control _name="Pen" type="{"cluster{double.Width,double.Style}"}" value="[1,2]" uid="4201" uid_parent="root" outputs="value:"/>
              <Constant type="bool" value="true" uid="4202" uid_parent="root" outputs="value:4202.v"/>
              <Node _name="Property Node" uid="4203" uid_parent="root" fields="write+Visible" link="Pen.Style" type="{"{LV.Digital}"}" inputs="Visible:4202.v"/>
            </VI>
            """);
        var node = Assert.Single(vi.Elements("Node"));
        Assert.Equal("Pen.Style", node.Attribute("link")?.Value);
    }

    [Fact]
    public async Task A_turned_connector_pane_stays_turned()
    {
        if (AixmlComposer.Locate(out _) is null) return;
        using var tree = new TempTree("lvmcp-composer-");
        await TwiceAsync(tree, """
            <VI _name="Probe.vi" description="Turned pane.">
              <Control _name="a" type="double" value="0" uid="4201" uid_parent="root" conIdx="0" connection="required" outputs="value:4201.v"/>
              <Indicator _name="b" type="double" value="0" uid="4202" uid_parent="root" conIdx="1" connection="recommended" inputs="value:4201.v"/>
            </VI>
            <?lvmcp pane="4802"?>
            <?lvmcp paneturn="2"?>
            """);
        Assert.Contains("<?lvmcp paneturn=\"2\"?>", File.ReadAllText(tree.PathOf("again.back.xml")));
    }

    [Fact]
    public async Task A_dynamic_dispatch_call_marks_its_dynamic_terminals()
    {
        if (AixmlComposer.Locate(out _) is not { } setup) return;
        // either bitness: InstalledLabView.Ni is the 32-bit tree, and Nowhere where LabVIEW is hidden
        var root = new[] { InstalledLabView.Ni, InstalledLabView.Ni.Replace(" (x86)", "") }.Where(Directory.Exists)
            .SelectMany(ni => Directory.EnumerateDirectories(ni, "LabVIEW 20*"))
            .FirstOrDefault(d => File.Exists(Path.Combine(d, "vi.lib", "ActorFramework", "Message", "Message.lvclass")));
        if (root is null) return;
        using var tree = new TempTree("lvmcp-composer-");
        var xml = tree.PathOf("probe.xml");
        await File.WriteAllTextAsync(xml, """
            <VI _name="Probe.vi" description="Dynamic call.">
              <Constant _name="m" type="ref{UDClassInst}" class="Actor Framework.lvlib\3AMessage.lvclass" value="" uid="4201" uid_parent="root" outputs="value:4201.v"/>
              <Constant _name="a" type="ref{UDClassInst}" class="Actor Framework.lvlib\3AActor.lvclass" value="" uid="4202" uid_parent="root" outputs="value:4202.v"/>
              <Call target="Actor Framework.lvlib\3AMessage.lvclass\3ADo.vi" uid="4203" uid_parent="root" inputs="Message:4201.v,Actor in:4202.v"/>
            </VI>
            """);
        var run = await PyLabview.RunAsync(setup.Bundle, Path.Combine(setup.ComposerDirectory, "aixml2vi.py"),
            [xml, tree.PathOf("Probe.vi"), "--labview-root", root, "--keep", tree.PathOf("stamped")], 300, default);
        Assert.True(run.ExitCode == 0, run.StdErr);
        var node = XDocument.Load(tree.PathOf("bundle/Probe_BDHb.xml")).Descendants().Single(e => e.Attribute("class")?.Value == "dynIUse");
        Assert.Equal(0x80, (int)node.Element("objFlags")! & 0x80);
        Assert.Contains(node.Element("termList")!.Elements(), t => ((int?)t.Element("dco")!.Element("objFlags") & 0x1000) == 0x1000);
    }

    [Fact]
    public async Task An_error_case_whose_default_is_its_first_frame_keeps_it()
    {
        if (AixmlComposer.Locate(out _) is not { } setup) return;
        using var tree = new TempTree("lvmcp-composer-");
        var xml = tree.PathOf("probe.xml");
        await File.WriteAllTextAsync(xml, $"""
            <VI _name="Probe.vi" description="Default first.">
              <Constant type="{"cluster{bool.status,int32.code,string.source}"}" value="[true,7,]" uid="4201" uid_parent="root" outputs="value:4201.v"/>
              <Structure _name="Case Structure" uid="4210" uid_parent="root" selectin="4201.v">
                <CaseFrame selector="Default" uid="4220" uid_parent="4210" selectout=""/>
                <CaseFrame selector="Error 62\2C 64" uid="4221" uid_parent="4210" selectout=""/>
              </Structure>
            </VI>
            """);
        var bundle = tree.PathOf("bundle");
        var run = await PyLabview.RunAsync(setup.Bundle, Path.Combine(setup.ComposerDirectory, "aixml2vi.py"),
            [xml, tree.PathOf("Probe.vi"), "--keep", bundle], 300, default);
        Assert.True(run.ExitCode == 0, run.StdErr);
        // LabVIEW never writes SelectDefaultCase 00: absent means frame 0
        var heap = Path.Combine(bundle, "Probe_BDHb.xml");
        var text = File.ReadAllText(heap);
        Assert.Contains("<SelectDefaultCase>00</SelectDefaultCase>", text);
        File.WriteAllText(heap, text.Replace("<SelectDefaultCase>00</SelectDefaultCase>", ""));
        var back = tree.PathOf("back.xml");
        run = await PyLabview.RunAsync(setup.Bundle, Path.Combine(setup.ComposerDirectory, "vi2aixml.py"),
            [Path.Combine(bundle, "Probe.xml"), back], 300, default);
        Assert.True(run.ExitCode == 0, run.StdErr);
        Assert.Equal(["Default", @"Error 62\2C 64"], XDocument.Load(back).Descendants("CaseFrame").Select(f => f.Attribute("selector")!.Value));
    }

    [Fact]
    public async Task A_member_whose_library_lies_in_a_subfolder_stays_a_member()
    {
        if (AixmlComposer.Locate(out _) is null) return;
        using var tree = new TempTree("lvmcp-composer-");
        Directory.CreateDirectory(tree.PathOf("support"));
        File.WriteAllText(tree.PathOf("support/Queue.lvlib"), """
            <?xml version='1.0' encoding='UTF-8'?>
            <Library LVVersion="26008000">
              <Item Name="probe.vi" Type="VI" URL="../../probe.vi"/>
            </Library>
            """);
        var xml = tree.PathOf("probe.xml");
        await File.WriteAllTextAsync(xml, """
            <VI _name="Queue.lvlib\3Aprobe.vi" description="Member."><Control _name="a" type="double" value="0" uid="4201" uid_parent="root" outputs="value:"/></VI>
            """);
        var tools = new AixmlTools();
        var composed = await tools.ConvertAixmlToViAsync(xml, tree.PathOf("probe.vi"), checkExecutable: false);
        Assert.True(Res.Int(composed, "errorCode") == 0, Res.Str(composed, "errorMessage"));
        Assert.True(File.ReadAllBytes(tree.PathOf("probe.vi")).AsSpan().IndexOf("LIBN"u8) >= 0, "the library membership is lost");
    }

    [Fact]
    public async Task A_control_without_a_description_does_not_get_its_parts_donors()
    {
        if (AixmlComposer.Locate(out _) is not { } setup) return;
        using var tree = new TempTree("lvmcp-composer-");
        var xml = tree.PathOf("probe.xml");
        await File.WriteAllTextAsync(xml, """
            <VI _name="Probe.vi" description="Knobs.">
              <Control _name="bare" type="double" value="0" uid="4201" uid_parent="root" outputs="value:"/>
              <Control _name="told" type="double" value="0" description="Mine" uid="4202" uid_parent="root" outputs="value:"/>
            </VI>
            <?lvmcp fpclass uid="4201" class="stdKnob" rsrc="21732"?>
            <?lvmcp fpclass uid="4202" class="stdKnob" rsrc="21732"?>
            """);
        var bundle = tree.PathOf("bundle");
        var run = await PyLabview.RunAsync(setup.Bundle, Path.Combine(setup.ComposerDirectory, "aixml2vi.py"),
            [xml, tree.PathOf("Probe.vi"), "--keep", bundle], 300, default);
        Assert.True(run.ExitCode == 0, run.StdErr);
        var back = tree.PathOf("back.xml");
        run = await PyLabview.RunAsync(setup.Bundle, Path.Combine(setup.ComposerDirectory, "vi2aixml.py"),
            [Path.Combine(bundle, "Probe.xml"), back], 300, default);
        Assert.True(run.ExitCode == 0, run.StdErr);
        Assert.Contains("stdKnob", File.ReadAllText(Path.Combine(bundle, "Probe_FPHb.xml")));
        Assert.Equal([null, "Mine"], XDocument.Load(back).Descendants("Control").Select(c => c.Attribute("description")?.Value));
    }

    [Fact]
    public async Task Complex_To_Re_Im_of_a_waveform_answers_real_waveforms()
    {
        if (AixmlComposer.Locate(out _) is null) return;
        using var tree = new TempTree("lvmcp-composer-");
        var vi = await TwiceAsync(tree, """
            <VI _name="Probe.vi" description="Waveform.">
              <Control _name="w" type="complexdoublewaveform" value="" uid="4201" uid_parent="root" outputs="value:4201.v"/>
              <Node _name="Complex To Re/Im" uid="4202" uid_parent="root" inputs="x + iy:4201.v" outputs="x:4202.x,y:4202.y"/>
              <Node _name="Build Array" uid="4203" uid_parent="root" inputs="element:4202.x,element:4202.y" outputs="appended array:4203.a"/>
              <Indicator _name="both" type="array{doublewaveform}" value="[]" uid="4204" uid_parent="root" inputs="value:4203.a"/>
            </VI>
            """);
        Assert.Equal("4203.appended array", vi.Descendants("Indicator").Single().Attribute("inputs")!.Value.Split(':')[1]);
    }

    [Fact]
    public async Task A_graph_of_dynamic_data_is_visible()
    {
        if (AixmlComposer.Locate(out _) is null) return;
        using var tree = new TempTree("lvmcp-composer-");
        var vi = await TwiceAsync(tree, """
            <VI _name="Probe.vi" description="Graph.">
              <Indicator _name="shown" type="dynamicdata" style="graph21703" value="" uid="4201" uid_parent="root" inputs="value:"/>
              <Indicator _name="gone" type="dynamicdata" style="graph21703" visible="false" value="" uid="4202" uid_parent="root" inputs="value:"/>
            </VI>
            """);
        Assert.Equal([("shown", null), ("gone", "false")], vi.Descendants("Indicator")
            .Select(i => (i.Attribute("_name")!.Value, i.Attribute("visible")?.Value)).OrderByDescending(i => i.Item1));
    }

    [Fact]
    public async Task A_malleable_VIs_output_has_the_type_this_caller_makes_of_it()
    {
        if (AixmlComposer.Locate(out _) is null) return;
        using var tree = new TempTree("lvmcp-composer-");
        // its file answers a variant, as JSONtext's From JSON Text.vim does
        var inner = tree.PathOf("inner.xml");
        await File.WriteAllTextAsync(inner, """
            <VI _name="Adapt.vi" description="Malleable.">
              <Control _name="like" type="variant" value="" uid="4201" uid_parent="root" conIdx="11" connection="recommended" outputs="value:4201.v"/>
              <Indicator _name="Data out" type="variant" value="" uid="4202" uid_parent="root" conIdx="3" connection="recommended" inputs="value:4201.v"/>
            </VI>
            """);
        var made = await new AixmlTools().ConvertAixmlToViAsync(inner, tree.PathOf("Adapt.vi"), checkExecutable: false);
        Assert.True(Res.Int(made, "errorCode") == 0, Res.Str(made, "errorMessage"));
        File.Move(tree.PathOf("Adapt.vi"), tree.PathOf("Adapt.vim"));
        var xml = tree.PathOf("probe.xml");
        await File.WriteAllTextAsync(xml, """
            <VI _name="Probe.vi" description="Caller.">
              <Constant type="cluster{int32.size,string.by}" value="[1,x]" uid="4301" uid_parent="root" outputs="value:4301.v"/>
              <Call uid="4302" uid_parent="root" target="Adapt.vim" inputs="like:4301.v" outputs="Data out:4302.d"/>
              <Node _name="Unbundle By Name" uid="4303" uid_parent="root" fields="by" inputs="input cluster:4302.d" outputs="by:4303.by"/>
              <Indicator _name="by" type="string" value="" uid="4304" uid_parent="root" inputs="value:4303.by"/>
            </VI>
            <?lvmcp vimtypes uid="4302" types="Data out:cluster{int32.size,string.by}"?>
            """);
        var composed = await new AixmlTools().ConvertAixmlToViAsync(xml, tree.PathOf("probe.vi"), checkExecutable: false);
        Assert.True(Res.Int(composed, "errorCode") == 0, Res.Str(composed, "errorMessage"));
        await new AixmlTools().ConvertViToAixmlAsync(tree.PathOf("probe.vi"), tree.PathOf("back.xml"));
        Assert.Contains("<?lvmcp vimtypes uid=\"4302\" types=\"Data out:", await File.ReadAllTextAsync(tree.PathOf("back.xml")));
    }

    [Fact]
    public async Task The_offset_past_a_token_is_one_number_whatever_the_operators_are()
    {
        if (AixmlComposer.Locate(out _) is not { } setup) return;
        using var tree = new TempTree("lvmcp-composer-");
        var xml = tree.PathOf("probe.xml");
        await File.WriteAllTextAsync(xml, """
            <VI _name="Probe.vi" description="Tokens.">
              <Constant type="array{string}" value="[%f,*]" uid="4201" uid_parent="root" outputs="value:4201.v"/>
              <Constant type="int32" value="0" uid="4203" uid_parent="root" outputs="value:4203.v"/>
              <Node _name="Scan String For Tokens" uid="4202" uid_parent="root" inputs="operators (none):4201.v,offset:4203.v" outputs="offset past token:4202.o"/>
              <Node _name="Build Array" uid="4204" uid_parent="root" inputs="element:4202.o" outputs="appended array:4204.a"/>
              <Indicator _name="offsets" type="array{int32}" value="[]" uid="4205" uid_parent="root" inputs="value:4204.a"/>
            </VI>
            """);
        var bundle = tree.PathOf("bundle");
        var run = await PyLabview.RunAsync(setup.Bundle, Path.Combine(setup.ComposerDirectory, "aixml2vi.py"),
            [xml, tree.PathOf("Probe.vi"), "--keep", bundle], 300, default);
        Assert.True(run.ExitCode == 0, run.StdErr);
        // an array of arrays would be built from a wrongly typed offset: two dimensions
        Assert.DoesNotMatch(@"<Dimension[^>]*/>\s*<Dimension", File.ReadAllText(Path.Combine(bundle, "Probe.xml")));
    }

    [Fact]
    public async Task A_control_bound_to_a_typedef_keeps_its_own_default()
    {
        if (AixmlComposer.Locate(out _) is not { } setup) return;
        using var tree = new TempTree("lvmcp-composer-");
        var ctl = tree.PathOf("Person.ctl");
        var made = await new TypedefCreateTools().CreateTypedefAsync(ctl, "cluster{uint32.ID,string.Name}", route: "file");
        Assert.True(File.Exists(ctl), made);
        // LabVIEW's own save stamps the type with its modification time; the file route writes 0
        var patch = tree.PathOf("stamp.py");
        await File.WriteAllTextAsync(patch, """
            import os, sys
            sys.path.insert(0, sys.argv[1])
            import lvheap
            d = os.path.join(sys.argv[3], "ctl")
            os.makedirs(d)
            main = lvheap.extract(sys.argv[2], d)
            text = open(main, encoding="utf-8").read()
            assert text.count('Flag1="0x0"') > 0, text.count("Flag1")
            open(main, "w", encoding="utf-8").write(text.replace('Flag1="0x0"', 'Flag1="0xD294E5B4"'))
            lvheap.rebuild(main, sys.argv[2])
            """);
        var stamped = await PyLabview.RunAsync(setup.Bundle, patch, [setup.ComposerDirectory, ctl, tree.PathOf("stamped")], 300, default);
        Assert.True(stamped.ExitCode == 0, stamped.StdErr);
        var xml = tree.PathOf("probe.xml");
        var at = ctl.Replace("\\", "\\5C");
        await File.WriteAllTextAsync(xml, $$"""
            <VI _name="Probe.vi" description="Bound.">
              <Control _name="own" type="cluster{uint32.ID,string.Name}" value="[7,Smith]" ctl="{{at}}" uid="4201" uid_parent="root" outputs="value:"/>
              <Control _name="plain" type="cluster{uint32.ID,string.Name}" value="[0,]" ctl="{{at}}" uid="4202" uid_parent="root" outputs="value:"/>
            </VI>
            """);
        var bundle = tree.PathOf("bundle");
        var run = await PyLabview.RunAsync(setup.Bundle, Path.Combine(setup.ComposerDirectory, "aixml2vi.py"),
            [xml, tree.PathOf("Probe.vi"), "--keep", bundle], 300, default);
        Assert.True(run.ExitCode == 0, run.StdErr);
        var stamp = XDocument.Load(Path.Combine(bundle, "Probe.xml")).Descendants("TypeDesc")
            .First(t => t.Attribute("Type")?.Value == "TypeDef").Attribute("Flag1")!.Value;
        Assert.NotEqual(0u, Convert.ToUInt32(stamp, 16));
        var bound = XDocument.Load(Path.Combine(bundle, "Probe_FPHb.xml")).Descendants("ddo")
            .Where(d => d.Attribute("class")?.Value == "typeDef").ToList();
        Assert.Equal(2, bound.Count);
        Assert.Equal(["", "True"], bound.Select(d => d.Element("kSLHDefaultValueMatchesCtlVI")!.Value).Order());
        Assert.All(bound, d => Assert.Equal(Convert.ToUInt32(stamp, 16), Convert.ToUInt32(d.Element("stamp")?.Value ?? "0", 16)));
    }

    [Fact]
    public async Task A_waveform_keeps_its_start_time_spacing_and_samples()
    {
        if (AixmlComposer.Locate(out _) is not { } setup) return;
        using var tree = new TempTree("lvmcp-composer-");
        string[] values = ["[2025-06-01T12:00:00Z,0.001,[0,0.5,1.5]]", "", "[[,0.5,[1,2]],[,2,[7]],]", "[,0.25,[3,-4]]"];
        var xml = tree.PathOf("probe.xml");
        await File.WriteAllTextAsync(xml, $"""
            <VI _name="Probe.vi" description="Waveforms.">
              <Constant _name="demo" type="doublewaveform" value="{values[0]}" uid="4201" uid_parent="root" outputs="value:4201.value"/>
              <Constant _name="empty" type="doublewaveform" value="{values[1]}" uid="4202" uid_parent="root" outputs="value:4202.value"/>
              <Constant _name="several" type="{"array{doublewaveform}"}" value="{values[2]}" uid="4203" uid_parent="root" outputs="value:4203.value"/>
              <Control _name="wave" type="doublewaveform" value="{values[3]}" uid="4204" uid_parent="root" outputs="value:"/>
            </VI>
            """);
        var vi = tree.PathOf("Probe.vi");
        var run = await PyLabview.RunAsync(setup.Bundle, Path.Combine(setup.ComposerDirectory, "aixml2vi.py"), [xml, vi], 300, default);
        Assert.True(run.ExitCode == 0, run.StdErr);
        var back = tree.PathOf("back.xml");
        run = await PyLabview.RunAsync(setup.Bundle, Path.Combine(setup.ComposerDirectory, "vi2aixml.py"), [vi, back], 300, default);
        Assert.True(run.ExitCode == 0, run.StdErr);
        var read = await File.ReadAllTextAsync(back);
        Assert.All(new[] { ("demo", 0), ("empty", 1), ("several", 2), ("wave", 3) }, x =>
            Assert.Matches($"_name=\"{x.Item1}\"[^>]* value=\"{System.Text.RegularExpressions.Regex.Escape(values[x.Item2])}\"", read));
    }
}
