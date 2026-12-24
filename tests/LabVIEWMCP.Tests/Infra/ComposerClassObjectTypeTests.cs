using System.Xml.Linq;
using LabVIEWMcp.Infra;
using LabVIEWMcp.Tests.Support;
using LabVIEWMcp.Tools;
using Xunit;

namespace LabVIEWMcp.Tests.Infra;

/// <summary>
/// Class objects the edit route lost: the root class LabVIEW Object on a panel, a class inside a strict VI
/// reference and inside an uninitialized register, a library member beyond the caller's surroundings, and an
/// uninitialized Feedback Node whose type goes round in a cycle. Each was refused from the reader's own export
/// (2026-12-24, experiments/semantic-oracle/corpus.py on NI's shipping examples).
/// SKIPS without the bundled interpreter, as the other composer tests do.
/// </summary>
public sealed class ComposerClassObjectTypeTests
{
    private static async Task<string> ComposeAsync(TempTree tree, string xml, string vi)
    {
        var composed = await new AixmlTools().ConvertAixmlToViAsync(xml, vi, checkExecutable: false);
        Assert.True(Res.Int(composed, "errorCode") == 0, Res.Str(composed, "errorMessage"));
        var back = Path.ChangeExtension(vi, ".back.xml");
        await new AixmlTools().ConvertViToAixmlAsync(vi, back);
        return back;
    }

    /// <summary>compose, read, and compose what was read: the edit route with nothing edited</summary>
    private static async Task<string> TwiceAsync(TempTree tree, string aixml)
    {
        var xml = tree.PathOf("probe.xml");
        await File.WriteAllTextAsync(xml, aixml);
        var first = await ComposeAsync(tree, xml, tree.PathOf("probe.vi"));
        await ComposeAsync(tree, first, tree.PathOf("again.vi"));
        return await File.ReadAllTextAsync(first);
    }

    [Fact]
    public async Task The_root_class_on_a_panel_needs_no_class_file()
    {
        if (AixmlComposer.Locate(out _) is null) return;
        using var tree = new TempTree("lvmcp-composer-");
        var back = await TwiceAsync(tree, """
            <VI _name="Probe.vi" description="Root class probe.">
              <Control _name="object" type="ref{UDClassInst}" value="" uid="4201" uid_parent="root" outputs="value:4201.v"/>
              <Indicator _name="object out" type="ref{UDClassInst}" value="" uid="4202" uid_parent="root" inputs="value:4201.v"/>
            </VI>
            <?lvmcp classes uid="4201" names="LabVIEW Object"?>
            <?lvmcp classes uid="4202" names="LabVIEW Object"?>
            """);
        Assert.Contains("names=\"LabVIEW Object\"", back);
    }

    [Fact]
    public async Task An_uninitialized_register_of_objects_keeps_its_class()
    {
        if (AixmlComposer.Locate(out _) is null) return;
        using var tree = new TempTree("lvmcp-composer-");
        var back = await TwiceAsync(tree, """
            <VI _name="Probe.vi" description="Object register probe.">
              <Constant _name="Points" type="int32" value="1" outputs="value:4203.v" uid="4203" uid_parent="root"/>
              <Structure _name="For Loop" uid="4210" uid_parent="root" count="" maxin="4203.v" maxout="">
                <ShiftReg uid="4211" uid_parent="4210">
                  <Left uid="4212" uid_parent="4211" inputs="value:" outputs="value:4212.v"/>
                  <Right uid="4213" uid_parent="4211" inputs="value:4212.v" outputs="value:4213.v"/>
                </ShiftReg>
              </Structure>
              <Indicator _name="object out" type="ref{UDClassInst}" value="" uid="4202" uid_parent="root" inputs="value:4213.v"/>
            </VI>
            <?lvmcp classes uid="4202" names="LabVIEW Object"?>
            <?lvmcp srtype uid="4211" type="ref{UDClassInst}" classes="LabVIEW Object"?>
            """);
        Assert.Contains("type=\"ref{UDClassInst}\" classes=\"LabVIEW Object\"", back);
    }

    [Fact]
    public async Task A_class_inside_a_strict_vi_reference_is_named_by_the_reader()
    {
        if (AixmlComposer.Locate(out _) is null) return;
        using var tree = new TempTree("lvmcp-composer-");
        const string type = "ref{LV.VI}{function{78,0,0,1200{void,void,ref{UDClassInst}.object}}}";
        var back = await TwiceAsync(tree, $"""
            <VI _name="Probe.vi" description="Strict reference probe.">
              <Control _name="vi" type="{type}" value="" uid="4201" uid_parent="root" outputs="value:4201.v"/>
              <Indicator _name="vi out" type="{type}" value="" uid="4202" uid_parent="root" inputs="value:4201.v"/>
            </VI>
            <?lvmcp classes uid="4201" names="LabVIEW Object"?>
            <?lvmcp classes uid="4202" names="LabVIEW Object"?>
            """);
        Assert.Equal(2, back.Split("names=\"LabVIEW Object\"").Length - 1);
    }

    [Fact]
    public async Task A_library_member_far_from_the_caller_is_found_by_the_link_the_reader_kept()
    {
        if (AixmlComposer.Locate(out _) is null) return;
        using var tree = new TempTree("lvmcp-composer-");
        Directory.CreateDirectory(tree.PathOf(@"Far\Deep\Msg"));
        Directory.CreateDirectory(tree.PathOf(@"App\a\b\c"));
        var callee = tree.PathOf(@"Far\Deep\Msg\Callee Probe.vi");
        await File.WriteAllTextAsync(tree.PathOf("callee.xml"), """
            <VI _name="Callee Probe.vi" description="Callee probe.">
              <Control _name="x" type="double" value="0" uid="4201" uid_parent="root" outputs="value:4201.v" conIdx="8" connection="required"/>
              <Indicator _name="y" type="double" value="0" uid="4202" uid_parent="root" inputs="value:4201.v" conIdx="0" connection="recommended"/>
            </VI>
            <?lvmcp pane="4815"?>
            """);
        await ComposeAsync(tree, tree.PathOf("callee.xml"), callee);
        await File.WriteAllTextAsync(tree.PathOf(@"Far\FarProbe.lvlib"), """
            <?xml version='1.0' encoding='UTF-8'?>
            <Library LVVersion="26008000">
            	<Property Name="NI.Lib.Version" Type="Str">1.0.0.0</Property>
            	<Item Name="Callee Probe.vi" Type="VI" URL="../Deep/Msg/Callee Probe.vi"/>
            </Library>
            """);
        string Caller(string trailer) => $"""
            <VI _name="Caller.vi" description="Caller probe.">
              <Constant _name="x" type="double" value="2" uid="4201" uid_parent="root" outputs="value:4201.v"/>
              <Call uid="4205" uid_parent="root" target="FarProbe.lvlib\3ACallee Probe.vi" inputs="x:4201.v" outputs="y:4205.y"/>
              <Indicator _name="y" type="double" value="0" uid="4202" uid_parent="root" inputs="value:4205.y"/>
            </VI>
            {trailer}
            """;
        var xml = tree.PathOf(@"App\a\b\c\caller.xml");   // its folder is searched too
        var vi = tree.PathOf(@"App\a\b\c\Caller.vi");
        // the fixture is far enough: the name alone finds nothing
        await File.WriteAllTextAsync(xml, Caller(""));
        var refused = await new AixmlTools().ConvertAixmlToViAsync(xml, vi, checkExecutable: false);
        Assert.Contains("FarProbe.lvlib", Res.Str(refused, "errorMessage"));

        await File.WriteAllTextAsync(xml, Caller("<?lvmcp calllink uid=\"4205\" tp=\"1\" path=\"|||||Far|Deep|Msg|Callee Probe.vi\"?>"));
        var back = XDocument.Load(await ComposeAsync(tree, xml, vi)).Root!;
        Assert.Equal(@"FarProbe.lvlib\3ACallee Probe.vi", back.Descendants("Call").Single().Attribute("target")!.Value.Replace(":", @"\3A"));
    }

    [Fact]
    public async Task A_functional_global_on_a_feedback_node_keeps_its_type()
    {
        if (AixmlComposer.Locate(out _) is null) return;
        using var tree = new TempTree("lvmcp-composer-");
        var back = await TwiceAsync(tree, """
            <VI _name="Probe.vi" description="Feedback probe.">
              <Node _name="Feedback Node" uid="4205" uid_parent="root" inputs="initializer:,next value:4206.v" outputs="previous value:4205.v"/>
              <Node _name="Increment" uid="4206" uid_parent="root" inputs="x:4205.v" outputs="x+1:4206.v"/>
              <Indicator _name="calls" type="int32" value="0" uid="4202" uid_parent="root" inputs="value:4206.v"/>
            </VI>
            <?lvmcp srtype uid="4205" type="int32"?>
            """);
        Assert.Matches("lvmcp srtype uid=\"[0-9]+\" type=\"int32\"", back);
    }

    [Fact]
    public async Task A_class_constant_with_a_shown_label_keeps_it_shown()
    {
        if (AixmlComposer.Locate(out _) is null) return;
        using var tree = new TempTree("lvmcp-composer-");
        await File.WriteAllTextAsync(tree.PathOf("Probe Object.lvclass"), """
            <?xml version='1.0' encoding='UTF-8'?>
            <LVClass LVVersion="26008000">
            	<Property Name="NI.Lib.Version" Type="Str">1.0.0.0</Property>
            </LVClass>
            """);
        var back = await TwiceAsync(tree, """
            <VI _name="Probe.vi" description="Class constant probe.">
              <Constant _name="shown" type="ref{UDClassInst}" class="Probe Object.lvclass" value="" labelVisible="true" uid="4201" uid_parent="root" outputs="value:4201.v"/>
              <Constant _name="hidden" type="ref{UDClassInst}" class="Probe Object.lvclass" value="" uid="4202" uid_parent="root" outputs="value:4202.v"/>
            </VI>
            """);
        var constants = XDocument.Parse(back[..(back.IndexOf("</VI>", StringComparison.Ordinal) + 5)]).Descendants("Constant")
            .ToDictionary(c => c.Attribute("_name")!.Value, c => c.Attribute("labelVisible")?.Value);
        Assert.Equal("true", constants["shown"]);
        Assert.Null(constants["hidden"]);
    }
}
