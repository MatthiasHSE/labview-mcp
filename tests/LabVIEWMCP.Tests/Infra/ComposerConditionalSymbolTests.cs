using System.Text.Json.Nodes;
using System.Xml.Linq;
using LabVIEWMcp.Infra;
using LabVIEWMcp.Tests.Support;
using LabVIEWMcp.Tools;
using Xunit;

namespace LabVIEWMcp.Tests.Infra;

/// <summary>
/// A composed Conditional Disable Structure carries one V2CC and one H2CC record per symbol its
/// conditions test, as LabVIEW saves them. Without them LabVIEW never evaluated the conditions
/// again, and a VI composed for Windows ran its Windows frame on an RT target (issue #288).
/// Measured in LabVIEW 2026: with the wrong frame stored as the active one, it runs the right one.
/// SKIPS without the bundled interpreter, as the other composer tests do.
/// </summary>
public sealed class ComposerConditionalSymbolTests
{
    [Theory]
    [InlineData("TARGET_TYPE==RT", "TARGET_TYPE==Windows", "TARGET_TYPE=Windows")]
    [InlineData("MY_SYMBOL==1", "Default", "MY_SYMBOL=")]
    [InlineData("TARGET_TYPE==RT||TARGET_TYPE==Mac||RUN_TIME_ENGINE==True", "Default", "TARGET_TYPE=Windows|RUN_TIME_ENGINE=False")]
    [InlineData("TARGET_TYPE==Windows&&RUN_TIME_ENGINE!=True", "Default", "TARGET_TYPE=Windows|RUN_TIME_ENGINE=False")]
    public async Task Every_symbol_is_linked_to_the_structure_and_the_condition_reads_back(
        string first, string second, string symbols)
    {
        if (AixmlComposer.Locate(out _) is null) return;
        using var tree = new TempTree("lvmcp-composer-");
        var xml = tree.PathOf("probe.xml");
        await File.WriteAllTextAsync(xml, $"""
            <VI _name="Probe.vi" description="Which frame runs.">
              <Node _name="Conditional Disable Structure" uid="4210" uid_parent="root">
                <Diagram selector=" {first.Replace("&", "&amp;")} " uid="4220" uid_parent="4210">
                  <Tunnel _id="Out1" uid="4221" uid_parent="4220" inputs="value:4222.v"/>
                  <Constant _name="A" type="string" uid="4222" uid_parent="4220" value="A" outputs="value:4222.v"/>
                </Diagram>
                <Diagram selector=" {second} " uid="4230" uid_parent="4210">
                  <Tunnel _id="Out1" uid="4231" uid_parent="4230" inputs="value:4232.v"/>
                  <Constant _name="B" type="string" uid="4232" uid_parent="4230" value="B" outputs="value:4232.v"/>
                </Diagram>
                <Tunnel _id="Out1" uid="4240" uid_parent="4210" cond="true" outputs="value:4240.v"/>
              </Node>
              <Indicator _name="Frame" type="string" uid="4250" uid_parent="root" value="" inputs="value:4240.v"/>
            </VI>
            """);
        var tools = new AixmlTools();
        var vi = tree.PathOf("probe.vi");
        var composed = await tools.ConvertAixmlToViAsync(xml, vi, checkExecutable: false);
        Assert.True(Res.Int(composed, "errorCode") == 0, Res.Str(composed, "errorMessage"));

        var extracted = JsonNode.Parse(await new PyLabviewTools().ExtractAsync(vi, tree.PathOf("x"), annotate: false, 120, default))!;
        var main = XElement.Load(extracted["mainXml"]!.GetValue<string>());
        foreach (var kind in new[] { "V2CC", "H2CC" })
            Assert.Equal(symbols, string.Join("|", main.Descendants(kind)
                .Select(r => $"{r.Element("CCSymbolStr")!.Value}={r.Element("String")!.Value}")));
        Assert.All(main.Descendants("H2CC"), r =>
            Assert.Equal(4210, Convert.ToInt32(r.Descendants("Offset").Single().Value, 16)));

        var back = tree.PathOf("back.xml");
        await tools.ConvertViToAixmlAsync(vi, back);
        Assert.Equal(new[] { $" {first} ", $" {second} " },
            XElement.Load(back).Descendants("Diagram").Select(d => (string?)d.Attribute("selector")));
    }
}
