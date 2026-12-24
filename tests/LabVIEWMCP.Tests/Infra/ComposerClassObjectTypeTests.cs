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
}
