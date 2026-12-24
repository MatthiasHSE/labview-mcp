using LabVIEWMcp.Infra;
using LabVIEWMcp.Tests.Support;
using LabVIEWMcp.Tools;
using Xunit;

namespace LabVIEWMcp.Tests.Infra;

/// <summary>
/// Primitives only LabVIEW's own table names read back as ?primResID (2026-12-24, experiments/semantic-oracle/ops_strings.py).
/// SKIPS without the bundled interpreter.
/// </summary>
public sealed class ComposerReaderPrimitiveNameTests
{
    private static async Task<string?> ComposeAndReadBackAsync(TempTree tree, string body)
    {
        if (AixmlComposer.Locate(out _) is null) return null;
        var xml = tree.PathOf("probe.xml");
        await File.WriteAllTextAsync(xml, $"""
            <VI _name="Probe.vi" description="String probe.">
            {body}
            </VI>
            """);
        var tools = new AixmlTools();
        var composed = await tools.ConvertAixmlToViAsync(xml, tree.PathOf("probe.vi"), checkExecutable: false);
        Assert.True(Res.Int(composed, "errorCode") == 0, Res.Str(composed, "errorMessage"));
        var back = tree.PathOf("back.xml");
        await tools.ConvertViToAixmlAsync(tree.PathOf("probe.vi"), back);
        var again = await tools.ConvertAixmlToViAsync(back, tree.PathOf("again.vi"), checkExecutable: false);
        Assert.True(Res.Int(again, "errorCode") == 0, Res.Str(again, "errorMessage"));
        return await File.ReadAllTextAsync(back);
    }

    /// <summary>The reader did not read LabVIEW's own primitive names, so a composed Rotate String
    /// came back as `?primResID 1536` and the edit was refused.</summary>
    [Theory]
    [InlineData("Rotate String", "string:4203.v", "first char last:4210.v", "string")]
    [InlineData("Octal String To Number", "string:4203.v", "number:4210.v", "uint32")]
    public async Task A_primitive_only_LabVIEWs_table_names_reads_back_by_name(string name, string inputs, string outputs, string type)
    {
        using var tree = new TempTree("lvmcp-composer-");
        var back = await ComposeAndReadBackAsync(tree, $"""
              <Constant _name="Text" type="string" value="17" outputs="value:4203.v" uid="4203" uid_parent="root"/>
              <Node _name="{name}" inputs="{inputs}" outputs="{outputs}" uid="4210" uid_parent="root"/>
              <Indicator _name="Out" type="{type}" value="{(type == "string" ? "" : "0")}" inputs="value:4210.v" uid="4212" uid_parent="root"/>
            """);
        if (back is null) return;
        Assert.Contains($"_name=\"{name}\"", back);
    }
}
