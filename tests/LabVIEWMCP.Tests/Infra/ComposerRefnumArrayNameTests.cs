using System.Xml.Linq;
using LabVIEWMcp.Infra;
using LabVIEWMcp.Tests.Support;
using LabVIEWMcp.Tools;
using Xunit;

namespace LabVIEWMcp.Tests.Infra;

/// <summary>
/// A constant array of refnums came out nameless: its part was cut from a constant without a label (`SelList[]` of a
/// DQMH scripting VI, 2026-12-25).
/// SKIPS without the bundled interpreter, as the other composer tests do.
/// </summary>
public sealed class ComposerRefnumArrayNameTests
{
    private static async Task<XElement> TwiceAsync(string body)
    {
        using var tree = new TempTree("lvmcp-composer-");
        await File.WriteAllTextAsync(tree.PathOf("probe.xml"), $"<VI _name=\"Probe.vi\" description=\"Probe.\">{body}</VI>");
        var tools = new AixmlTools();
        var made = await tools.ConvertAixmlToViAsync(tree.PathOf("probe.xml"), tree.PathOf("probe.vi"), checkExecutable: false);
        Assert.True(Res.Int(made, "errorCode") == 0, Res.Str(made, "errorMessage"));
        await tools.ConvertViToAixmlAsync(tree.PathOf("probe.vi"), tree.PathOf("back.xml"));
        var text = await File.ReadAllTextAsync(tree.PathOf("back.xml"));
        return XElement.Parse(text[..(text.IndexOf("</VI>", StringComparison.Ordinal) + 5)]);
    }

    [Fact]
    public async Task A_constant_array_of_refnums_keeps_its_name()
    {
        if (AixmlComposer.Locate(out _) is null) return;
        var back = await TwiceAsync("<Constant _name=\"SelList[]\" type=\"array{ref{LV.GObject}}\" value=\"[]\" uid=\"4200\" " +
            "uid_parent=\"root\" outputs=\"value:\"/>");
        Assert.Equal("SelList[]", (string?)back.Elements("Constant").Single().Attribute("_name"));
    }
}
