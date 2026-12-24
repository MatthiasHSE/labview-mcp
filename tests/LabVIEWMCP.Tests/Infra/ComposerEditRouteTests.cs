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
}
