using LabVIEWMcp.Infra;
using LabVIEWMcp.Tests.Support;
using LabVIEWMcp.Tools;
using Xunit;

namespace LabVIEWMcp.Tests.Infra;

/// <summary>
/// A Conditional Disable condition mixing `||` and `&amp;&amp;` was refused, its precedence not measured; LabVIEW
/// binds `&amp;&amp;` tighter and keeps parentheses (2026-12-24).
/// SKIPS without the bundled interpreter, as the other composer tests do.
/// </summary>
public sealed class ComposerMixedDisableConditionTests
{
    private static async Task<(int Code, string Message, string Back)> ComposeAsync(TempTree tree, string body)
    {
        var xml = tree.PathOf("probe.xml");
        await File.WriteAllTextAsync(xml, "<VI _name=\"Probe.vi\" description=\"Probe.\">" + body + "</VI>");
        var tools = new AixmlTools();
        var made = await tools.ConvertAixmlToViAsync(xml, tree.PathOf("probe.vi"), checkExecutable: false);
        var code = Res.Int(made, "errorCode");
        if (code != 0) return (code, made.ToString() ?? "", "");
        await tools.ConvertViToAixmlAsync(tree.PathOf("probe.vi"), tree.PathOf("back.xml"));
        return (0, "", await File.ReadAllTextAsync(tree.PathOf("back.xml")));
    }

    [Fact]
    public async Task A_mixed_condition_composes_and_reads_back()
    {
        if (AixmlComposer.Locate(out _) is null) return;
        using var tree = new TempTree("lvmcp-composer-");
        var (code, message, back) = await ComposeAsync(tree, """
            <Node _name="Conditional Disable Structure" uid="4210" uid_parent="root">
            <Diagram selector=" Default " uid="4211" uid_parent="4210"><Constant _name="A" type="int32" value="0" outputs="value:4212.v" uid="4212" uid_parent="4211"/><Tunnel _id="Out1" inputs="value:4212.v" uid="4213" uid_parent="4211"/></Diagram>
            <Diagram selector=" TARGET_TYPE==Windows||RUN_TIME_ENGINE==True&amp;&amp;UNDEF==1 " uid="4214" uid_parent="4210"><Constant _name="B" type="int32" value="1" outputs="value:4215.v" uid="4215" uid_parent="4214"/><Tunnel _id="Out1" inputs="value:4215.v" uid="4216" uid_parent="4214"/></Diagram>
            <Tunnel _id="Out1" outputs="value:4217.v" uid="4217" uid_parent="4210"/>
            </Node>
            <Indicator _name="Live" type="int32" value="0" inputs="value:4217.v" uid="4218" uid_parent="root"/>
            """);
        Assert.True(code == 0, message);
        Assert.Contains("TARGET_TYPE==Windows||RUN_TIME_ENGINE==True&amp;&amp;UNDEF==1", back);
    }

    [Fact]
    public async Task Parentheses_survive_the_round_trip()
    {
        if (AixmlComposer.Locate(out _) is null) return;
        using var tree = new TempTree("lvmcp-composer-");
        var (code, message, back) = await ComposeAsync(tree, """
            <Node _name="Conditional Disable Structure" uid="4210" uid_parent="root">
            <Diagram selector=" Default " uid="4211" uid_parent="4210"><Constant _name="A" type="int32" value="0" outputs="value:4212.v" uid="4212" uid_parent="4211"/><Tunnel _id="Out1" inputs="value:4212.v" uid="4213" uid_parent="4211"/></Diagram>
            <Diagram selector=" (TARGET_TYPE==Windows||RUN_TIME_ENGINE==True)&amp;&amp;UNDEF==1 " uid="4214" uid_parent="4210"><Constant _name="B" type="int32" value="1" outputs="value:4215.v" uid="4215" uid_parent="4214"/><Tunnel _id="Out1" inputs="value:4215.v" uid="4216" uid_parent="4214"/></Diagram>
            <Tunnel _id="Out1" outputs="value:4217.v" uid="4217" uid_parent="4210"/>
            </Node>
            <Indicator _name="Live" type="int32" value="0" inputs="value:4217.v" uid="4218" uid_parent="root"/>
            """);
        Assert.True(code == 0, message);
        Assert.Contains("(TARGET_TYPE==Windows||RUN_TIME_ENGINE==True)&amp;&amp;UNDEF==1", back);
    }
}
