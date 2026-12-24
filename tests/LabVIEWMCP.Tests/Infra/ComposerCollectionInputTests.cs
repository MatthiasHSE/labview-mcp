using LabVIEWMcp.Infra;
using LabVIEWMcp.Tests.Support;
using LabVIEWMcp.Tools;
using Xunit;

namespace LabVIEWMcp.Tests.Infra;

/// <summary>
/// A map or set primitive with its collection input unwired was written with a map type that names
/// no key and no value, and LabVIEW died opening the VI (issue #289). It is refused by name.
/// SKIPS without the bundled interpreter, as the other composer tests do.
/// </summary>
public sealed class ComposerCollectionInputTests
{
    [Theory]
    [InlineData("Insert Into Map", "map in", "key:4201.v,value:4202.v", "map out:")]
    [InlineData("Remove From Map", "map in", "key:4201.v", "map out:")]
    [InlineData("Look In Map", "map", "key:4201.v,default value:4202.v", "value:")]
    [InlineData("Read Map Max &amp; Min Keys", "map", "", "maximum:")]
    [InlineData("Insert Into Set", "set in", "element:4201.v", "set out:")]
    [InlineData("Remove From Set", "set in", "element:4201.v", "set out:")]
    [InlineData("Element of Set?", "set", "element:4201.v", "found?:")]
    [InlineData("Read Set Max &amp; Min", "set", "", "maximum:")]
    public async Task An_unwired_collection_is_refused_by_name_and_a_wired_one_composes(
        string node, string collection, string others, string outputs)
    {
        if (AixmlComposer.Locate(out _) is null) return;
        using var tree = new TempTree("lvmcp-composer-");
        var type = collection.StartsWith("map", StringComparison.Ordinal) ? "map{string,double}" : "set{string}";
        var rest = others.Length > 0 ? "," + others : "";

        // listed without a wire, and not listed at all
        foreach (var inputs in new[] { $"{collection}:{rest}", others })
        {
            var refused = await Compose(tree, "bad", type, node, inputs, outputs);
            Assert.NotEqual(0, Res.Int(refused, "errorCode"));
            Assert.Contains($"required input '{collection}' is not wired", Res.Str(refused, "errorMessage"));
            Assert.False(File.Exists(tree.PathOf("bad.vi")));
        }

        var composed = await Compose(tree, "good", type, node, $"{collection}:4203.v{rest}", outputs);
        Assert.True(Res.Int(composed, "errorCode") == 0, Res.Str(composed, "errorMessage"));

        var dangling = await Compose(tree, "dangling", type, node, $"{collection}:4999.v{rest}", outputs);
        Assert.Contains("net '4999.v' has no source", Res.Str(dangling, "errorMessage"));
    }

    private static async Task<string> Compose(
        TempTree tree, string name, string type, string node, string inputs, string outputs)
    {
        var xml = tree.PathOf(name + ".xml");
        await File.WriteAllTextAsync(xml, $"""
            <VI _name="{name}.vi" description="Collection input probe.">
              <Control _name="key" type="string" value="" outputs="value:4201.v" uid="4201" uid_parent="root"/>
              <Control _name="number" type="double" value="0" outputs="value:4202.v" uid="4202" uid_parent="root"/>
              <Constant _name="empty" type="{type}" value="" outputs="value:4203.v" uid="4203" uid_parent="root"/>
              <Node _name="{node}" inputs="{inputs}" outputs="{outputs}" uid="4210" uid_parent="root"/>
            </VI>
            """);
        return await new AixmlTools().ConvertAixmlToViAsync(xml, tree.PathOf(name + ".vi"), checkExecutable: false);
    }
}
