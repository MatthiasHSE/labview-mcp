using System.Xml.Linq;
using LabVIEWMcp.Infra;
using LabVIEWMcp.Tests.Support;
using LabVIEWMcp.Tools;
using Xunit;

namespace LabVIEWMcp.Tests.Infra;

/// <summary>
/// Constructs of NI's shipping examples the composer refused, or wrote as something else, until
/// 2026-12-25. Each was run in LabVIEW 2026 with the values the comments name. SKIPS without the
/// bundled interpreter, as the other composer tests do.
/// </summary>
public sealed class ComposerFormerRefusalTests
{
    /// <summary>One of NI's shipping examples, of either bitness; null where none is installed or LabVIEW is hidden.</summary>
    private static string? ExampleVi(string relative) =>
        LabViewPresence.Hidden ? null
            : new[] { InstalledLabView.Ni, @"C:\Program Files\National Instruments" }.Where(Directory.Exists)
                .SelectMany(d => Directory.EnumerateDirectories(d, "LabVIEW 20*"))
                .Select(d => Path.Combine(d, "examples", relative)).LastOrDefault(File.Exists);

    /// <summary>Composes a VI of these elements; answers its block diagram and what the reader makes of it.</summary>
    private static async Task<(XDocument Heap, XDocument Main, string Read)?> ComposeAsync(string elements, string trailer = "")
    {
        if (AixmlComposer.Locate(out _) is not { } setup) return null;
        using var tree = new TempTree("lvmcp-composer-");
        var xml = tree.PathOf("probe.xml");
        await File.WriteAllTextAsync(xml, $"<VI _name=\"Probe.vi\" description=\"Probe.\">\n{elements}\n</VI>\n{trailer}");
        var (vi, back, bundle) = (tree.PathOf("Probe.vi"), tree.PathOf("back.xml"), tree.PathOf("bundle"));
        var run = await PyLabview.RunAsync(setup.Bundle, Path.Combine(setup.ComposerDirectory, "aixml2vi.py"),
            [xml, vi, "--keep", bundle], 300, default);
        Assert.True(run.ExitCode == 0, run.StdErr);
        run = await PyLabview.RunAsync(setup.Bundle, Path.Combine(setup.ComposerDirectory, "vi2aixml.py"), [vi, back], 300, default);
        Assert.True(run.ExitCode == 0, run.StdErr);
        return (XDocument.Load(Path.Combine(bundle, "Probe_BDHb.xml")), XDocument.Load(Path.Combine(bundle, "Probe.xml")),
            await File.ReadAllTextAsync(back));
    }

    [Theory]
    [InlineData("disabled index (row):,index (col):4202.v")]
    [InlineData("index (row):4202.v,disabled index (col):")]
    public async Task A_row_or_a_column_is_deleted_from_a_2D_array(string indices)
    {
        // [[1,2,3],[4,5,6]] without column 1 is [[1,3],[4,6]], and the portion [2,5]. Without a length
        // the portion was typed as ONE ELEMENT of the array, for a row as well.
        if (await ComposeAsync($$"""
            <Constant _name="a" type="array.2{int32}" uid="4201" uid_parent="root" value="[[1,2,3],[4,5,6]]" outputs="value:4201.v"/>
            <Constant _name="i" type="int32" uid="4202" uid_parent="root" value="1" outputs="value:4202.v"/>
            <Node _name="Delete From Array" uid="4210" uid_parent="root" dimensions="2" inputs="array:4201.v,length:,{{indices}}" outputs="deleted portion:4210.d,array w/ subset deleted:4210.a"/>
            <Node _name="Index Array" uid="4220" uid_parent="root" inputs="array:4210.d,index:4202.v" outputs="element:4220.e"/>
            <Indicator _name="second" type="int32" uid="4230" uid_parent="root" value="0" inputs="value:4220.e"/>
            """) is not { } vi) return;
        var node = vi.Heap.Descendants().Single(e => e.Attribute("class")?.Value == "aDelete");
        if (indices.StartsWith("disabled"))
        {
            Assert.Contains("dimensions=\"2\"", vi.Read);
            Assert.Contains("index (col):4202", vi.Read);
            Assert.Equal([0x210000, 0x400000], node.Element("dcoList")!.Elements()
                .Select(e => node.Descendants("dco").Single(d => d.Attribute("uid")?.Value == e.Attribute("uid")!.Value))
                .Select(d => (int)d.Element("objFlags")!));
        }
    }

    [Fact]
    public async Task Format_Into_File_and_Scan_From_File_take_as_many_values_as_the_format_names()
    {
        // "%d %.2f %s" with 7, 2.5 and abc was written to a file and scanned back.
        if (await ComposeAsync("""
            <Constant _name="p" type="path" uid="4201" uid_parent="root" value="" outputs="value:4201.v"/>
            <Constant _name="s" type="string" uid="4202" uid_parent="root" value="%d %f %s" outputs="value:4202.v"/>
            <Constant _name="i" type="int32" uid="4203" uid_parent="root" value="7" outputs="value:4203.v"/>
            <Constant _name="d" type="double" uid="4204" uid_parent="root" value="2.5" outputs="value:4204.v"/>
            <Constant _name="t" type="string" uid="4205" uid_parent="root" value="abc" outputs="value:4205.v"/>
            <Node _name="Format Into File" uid="4220" uid_parent="root" inputs="format string:4202.v,input file:4201.v,error in:,input 1:4203.v,input 2:4204.v,input 3:4205.v" outputs="output file refnum:,error out:4220.e"/>
            <Node _name="Scan From File" uid="4250" uid_parent="root" inputs="format string:4202.v,input file:4201.v,error in:4220.e,default value 1:4203.v,default value 2:4204.v,default value 3:4205.v" outputs="output file refnum:,error out:,output 1:4250.a,output 2:4250.b,output 3:4250.c"/>
            <Indicator _name="c" type="string" uid="4260" uid_parent="root" value="" inputs="value:4250.c"/>
            """) is not { } vi) return;
        Assert.Matches("Format Into File\"[^>]*input 3:4205[^>]*", vi.Read);
        Assert.Matches("Scan From File\"[^>]*output 3:", vi.Read);
        Assert.DoesNotContain("default value 4", vi.Read);
        Assert.DoesNotContain("input 4", vi.Read);
    }

    [Fact]
    public async Task A_constant_whose_part_has_no_label_keeps_its_name()
    {
        // NI's Set Collection - Word Counting.vi: `empty set` came back nameless, and so did arrays of refnums
        if (await ComposeAsync("""
            <Constant _name="empty set" type="set{string}" uid="4201" uid_parent="root" labelVisible="true" value="" outputs="value:"/>
            <Constant _name="no events" type="array{ref{UserEvent}{bool.Stop}}" uid="4202" uid_parent="root" value="[]" outputs="value:"/>
            """) is not { } vi) return;
        Assert.Matches("Constant _name=\"empty set\"[^>]* labelVisible=\"true\"", vi.Read);
        Assert.Contains("Constant _name=\"no events\"", vi.Read);
    }

    [Fact]
    public async Task Arithmetic_on_clusters_answers_the_cluster()
    {
        // NI's PDE Flexible Element_Grid Points.vi multiplies an array of points by a number: the result was typed a double
        if (await ComposeAsync("""
            <Constant _name="pts" type="array{cluster{double.X,double.Y}}" uid="4201" uid_parent="root" value="[[1,2]]" outputs="value:4201.v"/>
            <Constant _name="two" type="double" uid="4202" uid_parent="root" value="2" outputs="value:4202.v"/>
            <Node _name="Multiply" uid="4210" uid_parent="root" inputs="x:4201.v,y:4202.v" outputs="x*y:4210.o"/>
            <Node _name="Build Array" uid="4212" uid_parent="root" concat="true" inputs="array:4210.o,array:4201.v" outputs="appended array:4212.o"/>
            <Indicator _name="all" type="array{cluster{double.X,double.Y}}" uid="4220" uid_parent="root" value="[]" inputs="value:4212.o"/>
            """) is not { } vi) return;
        Assert.Contains("array:4210.x*y,array:4201.value", vi.Read);
    }

    [Fact]
    public async Task A_cluster_of_numbers_becomes_a_cluster_of_strings()
    {
        // NI's Get Table Values.vi wires it on into Cluster To Array, which had no cluster to type its array from
        if (await ComposeAsync("""
            <Constant _name="pt" type="cluster{double.X,double.Y}" uid="4201" uid_parent="root" value="[1.5,20]" outputs="value:4201.v"/>
            <Node _name="Number To Fractional String" uid="4210" uid_parent="root" inputs="number:4201.v" outputs="F-format string:4210.o"/>
            <Node _name="Cluster To Array" uid="4211" uid_parent="root" inputs="cluster:4210.o" outputs="array:4211.o"/>
            <Indicator _name="s" type="array{string}" uid="4220" uid_parent="root" value="[]" inputs="value:4211.o"/>
            """) is not { } vi) return;
        Assert.Contains("inputs=\"value:4211.array\"", vi.Read);
    }

    [Fact]
    public async Task The_constant_e_is_composed()
    {
        if (await ComposeAsync("""
            <FixedConst _name="E" uid="4201" uid_parent="root" outputs="value:4201.v"/>
            <Indicator _name="x" type="double" uid="4220" uid_parent="root" value="0" inputs="value:4201.v"/>
            """) is not { } vi) return;
        Assert.Contains("FixedConst _name=\"E\"", vi.Read);
        Assert.Contains("4005BF0A8B145769", vi.Heap.ToString());
    }

    [Fact]
    public async Task A_combo_box_item_may_hold_a_quote()
    {
        if (await ComposeAsync("""
            <Control _name="cb" type="string" style="Combo Box" items="plain,&quot;quoted&quot;,a&quot;b" uid="4201" uid_parent="root" value="plain" outputs="value:"/>
            """) is not { } vi) return;
        Assert.Contains("items=\"plain,&quot;quoted&quot;,a&quot;b\"", vi.Read);
    }

    [Theory]
    [InlineData("&lt;Logging Event&gt;: User Event")]
    [InlineData("&lt;LogRecord&gt;: User Event")]
    public async Task A_user_event_is_registered_under_the_name_the_event_structure_gives_it(string selector)
    {
        // A logger in the shipping examples: a SubVI hands the event out as `Logging Event`, its payload is called LogRecord
        if (await ComposeAsync($"""
            <Control _name="Logging Event" type="ref{"{UserEvent}{string.LogRecord}"}" uid="4201" uid_parent="root" value="" outputs="value:4201.v"/>
            <Node _name="Register For Events" uid="4202" uid_parent="root" inputs="event registration refnum:,error in (no error):,event source:4201.v" outputs="event registration refnum:4202.r,error out:"/>
            <Structure _name="Event Structure" uid="4203" uid_parent="root">
              <Tunnel _id="In1" uid="4204" uid_parent="4203" inputs="value:4202.r"/>
              <CaseFrame selector="{selector}" uid="4205" uid_parent="4203">
                <Tunnel _id="In1" uid="4206" uid_parent="4205" outputs="value:"/>
                <Node _name="Event Data Node" uid="4207" uid_parent="4205" fields="LogRecord" outputs="LogRecord:4207.d"/>
                <Indicator _name="last" type="string" uid="4208" uid_parent="4205" value="" inputs="value:4207.d"/>
              </CaseFrame>
            </Structure>
            """) is not { } vi) return;
        Assert.Contains(selector.Replace(": ", "\\3A "), vi.Read);
        Assert.Contains("LogRecord\" outputs=\"LogRecord:", vi.Read);
    }

    [Fact]
    public async Task An_unnamed_user_event_is_the_registrations_only_one()
    {
        // NI's SM Wait for Transition.vi: the refnum control's event carries no label, the frame says ` User Event `
        if (await ComposeAsync("""
            <Control _name="Reg" type="ref{EventReg}{ref{UserEvent}{string.Msg}}" uid="4201" uid_parent="root" value="" outputs="value:4201.v"/>
            <Structure _name="Event Structure" uid="4203" uid_parent="root">
              <Tunnel _id="In1" uid="4204" uid_parent="4203" inputs="value:4201.v"/>
              <CaseFrame selector=" User Event " uid="4205" uid_parent="4203">
                <Tunnel _id="In1" uid="4206" uid_parent="4205" outputs="value:"/>
                <Node _name="Event Data Node" uid="4207" uid_parent="4205" fields="Msg" outputs="Msg:4207.d"/>
                <Indicator _name="last" type="string" uid="4208" uid_parent="4205" value="" inputs="value:4207.d"/>
              </CaseFrame>
            </Structure>
            """) is not { } vi) return;
        Assert.Contains("User Event \"", vi.Read);
        Assert.Contains("fields=\"Msg\"", vi.Read);
    }

    [Fact]
    public async Task A_method_of_a_parent_class_is_composed_on_the_subclass()
    {
        // NI's Create Data Image.vi: Get Image was cut from every graph but the XY graph. Run: a 24 bit image, no error
        if (await ComposeAsync("""
            <Constant _name="depth" type="int32" uid="4201" uid_parent="root" value="24" outputs="value:4201.v"/>
            <Indicator _name="XY" type="cluster{array{int32},array{double}}" style="graph21716" uid="4202" uid_parent="root" value="[[],[]]" inputs="value:"/>
            <Node _name="Invoke Node" uid="4210" uid_parent="root" target="Get Image" type="{LV.XYGraph}" link="XY" inputs="image depth:4201.v" outputs="image data:4210.d,error out:"/>
            """) is not { } vi) return;
        var node = vi.Heap.Descendants().Single(e => e.Attribute("class")?.Value == "invokeNode");
        Assert.Equal("\"XYGraph\"", node.Element("nodeName")!.Value);
        Assert.Equal("104012812", node.Element("methCode")!.Value);
        Assert.Contains("target=\"Get Image\" type=\"{LV.XYGraph}\"", vi.Read);
    }

    [Fact]
    public async Task The_XML_parsers_methods_are_composed()
    {
        // run with New.vi before and DUXAppendChild behind them: <Data>Data</Data>
        if (await ComposeAsync("""
            <Control _name="doc" type="ref{GenClass.XML_Document.DOMUserDefRef}" uid="4200" uid_parent="root" value="" outputs="value:4200.v"/>
            <Constant _name="tag" type="string" uid="4201" uid_parent="root" value="Data" outputs="value:4201.v"/>
            <Node _name="Invoke Node" uid="4210" uid_parent="root" target="DUXCreateElement" type="{GenClass.XML_Document.DOMUserDefRef}" inputs="doc:4200.v,Tag Name:4201.v" outputs="doc:4210.d,error out:4210.e,New Element:4210.n"/>
            <Node _name="Invoke Node" uid="4214" uid_parent="root" target="DUXGetXML" type="{GenClass.XML_Document.DOMUserDefRef}" inputs="doc:4210.d,error in (no error):4210.e" outputs="doc:,error out:,XML:4214.x"/>
            <Indicator _name="xml" type="string" uid="4220" uid_parent="root" value="" inputs="value:4214.x"/>
            """) is not { } vi) return;
        Assert.Matches("target=\"DUXCreateElement\"[^>]*Tag Name:4201", vi.Read);
        Assert.Matches("target=\"DUXGetXML\"[^>]*XML:4214.XML", vi.Read);
    }

    [Theory]
    [InlineData(@"Object-Oriented Programming\Actors and Interfaces\Nested\Nested Messages\Lookup Value Msg\Send Lookup Value.vi",
        "_name=\"Message Priority [^>]*ctl=\"[^\"]*Message Priority.ctl\"", "typedef not carried")]
    // ctl= on an array names its ELEMENT's typedef: a matrix written so came back with a matrix per element
    [InlineData(@"Numerics\Numeric Functions.vi", "typedef not carried: Control 'Real Matrix Addend 1'", "Real Matrix[^>]* ctl=")]
    public async Task A_typedef_of_the_installation_is_named_or_reported(string example, string expected, string unwanted)
    {
        // NI's `<vilib>|...|X.ctl` links were dropped with no word: 75 bindings in 56 shipping examples
        if (AixmlComposer.Locate(out _) is not { } setup) return;
        var vi = ExampleVi(example);
        if (vi is null) return;
        using var tree = new TempTree("lvmcp-reader-");
        var back = tree.PathOf("back.xml");
        var run = await PyLabview.RunAsync(setup.Bundle, Path.Combine(setup.ComposerDirectory, "vi2aixml.py"), [vi, back], 300, default);
        Assert.True(run.ExitCode == 0, run.StdErr);
        var read = await File.ReadAllTextAsync(back);
        Assert.Matches(expected, read);
        Assert.DoesNotMatch(unwanted, read);
    }

    [Theory]
    [InlineData("link=\"log\"", "", "")]
    [InlineData("", "reference:4209.log,", "<Node _name=\"VI Server Reference\" uid=\"4209\" uid_parent=\"root\" element=\"log\" outputs=\"log:4209.log\"/>")]
    public async Task Append_String_is_composed_on_a_string(string link, string reference, string source)
    {
        // newer than the method catalogue, which said a plain string has no such method. Run: "a" + "bc" -> "abc"
        if (await ComposeAsync($$"""
            <Constant _name="more" type="string" uid="4201" uid_parent="root" value="bc" outputs="value:4201.v"/>
            <Indicator _name="log" type="string" uid="4202" uid_parent="root" value="a" inputs="value:"/>
            {{source}}
            <Node _name="Invoke Node" uid="4210" uid_parent="root" target="Append String" type="{LV.String}" {{link}} inputs="{{reference}}string:4201.v" outputs="error out:"/>
            """) is not { } vi) return;
        Assert.Matches("target=\"Append String\"[^>]*string:4201.value", vi.Read);
    }

    [Theory]
    [InlineData("group name:4201.v", 1)]
    [InlineData("group name:", 2)]
    public async Task TDMS_List_Contents_answers_one_groups_channels_as_a_1D_array(string group, int dimensions)
    {
        var index = dimensions == 1 ? "index:" : "index (row):4203.v,index (col):4203.v";
        if (await ComposeAsync($$"""
            <Constant _name="group" type="string" uid="4201" uid_parent="root" value="G" outputs="value:4201.v"/>
            <Constant _name="at" type="int32" uid="4203" uid_parent="root" value="0" outputs="value:4203.v"/>
            <Control _name="file" type="ref{TDMSFile}" uid="4202" uid_parent="root" value="" outputs="value:4202.v"/>
            <Node _name="TDMS List Contents" uid="4210" uid_parent="root" inputs="tdms file:4202.v,{{group}}" outputs="group/channel names:4210.n"/>
            <Node _name="Index Array" uid="4211" uid_parent="root" inputs="array:4210.n,{{index}}" outputs="element:4211.e"/>
            <Indicator _name="first" type="string" uid="4220" uid_parent="root" value="" inputs="value:4211.e"/>
            """) is not { } vi) return;
        Assert.Contains("inputs=\"value:4211.element\"", vi.Read);
    }

    [Fact]
    public async Task A_labelled_empty_string_constant_keeps_its_name()
    {
        // it names the user event NI's Pre Launch Init.vi creates from it; <FixedConst> has no place for a label
        if (AixmlComposer.Locate(out _) is not { } setup) return;
        var vi = ExampleVi(@"Design Patterns\Actor Framework\Classes\Customer\Pre Launch Init.vi");
        if (vi is null) return;
        using var tree = new TempTree("lvmcp-reader-");
        var back = tree.PathOf("back.xml");
        var run = await PyLabview.RunAsync(setup.Bundle, Path.Combine(setup.ComposerDirectory, "vi2aixml.py"), [vi, back], 300, default);
        Assert.True(run.ExitCode == 0, run.StdErr);
        Assert.Matches("<Constant _name=\"Item\" type=\"string\"", await File.ReadAllTextAsync(back));
    }

    [Fact]
    public async Task Not_A_Refnum_unregisters_an_event()
    {
        // run in LabVIEW: the event fired afterwards does not arrive, the Event Structure times out
        if (await ComposeAsync("""
            <FixedConst _name="NREF" uid="4201" uid_parent="root" outputs="value:4201.v"/>
            <Constant _name="Tick" type="int32" uid="4202" uid_parent="root" value="7" outputs="value:4202.v"/>
            <Node _name="Create User Event" uid="4211" uid_parent="root" inputs="user event datatype:4202.v" outputs="user event:4211.u"/>
            <Node _name="Register For Events" uid="4212" uid_parent="root" inputs="event source:4211.u" outputs="event registration refnum:4212.r"/>
            <Node _name="Register For Events" uid="4213" uid_parent="root" inputs="event registration refnum:4212.r,event source:4201.v" outputs="event registration refnum:4213.r"/>
            """) is not { } vi) return;
        Assert.Matches("uid=\"4213\"[^>]*event source:4201.value", vi.Read);
    }

    [Fact]
    public async Task A_registration_refnum_may_hold_clusters_of_user_events()
    {
        const string type = "ref{EventReg}{cluster{ref{UserEvent}{bool.Stop}.Stop,ref{UserEvent}{double.Count}.Count}.Worker Events}";
        if (await ComposeAsync($$"""
            <Control _name="reg" type="{{type}}" uid="4201" uid_parent="root" value="" outputs="value:4201.v"/>
            <Indicator _name="reg out" type="{{type}}" uid="4202" uid_parent="root" value="" inputs="value:4201.v"/>
            """) is not { } vi) return;
        Assert.Contains($"_name=\"reg out\" type=\"{type}\"", vi.Read);
    }
}
