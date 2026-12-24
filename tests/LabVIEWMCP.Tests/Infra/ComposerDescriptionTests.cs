using System.Xml.Linq;
using LabVIEWMcp.Infra;
using LabVIEWMcp.Tests.Support;
using LabVIEWMcp.Tools;
using Xunit;

namespace LabVIEWMcp.Tests.Infra;

/// <summary>
/// A control without a description took the text of the VI its part was cut from: "refnum of the datalog file to
/// close." on every user event of a DQMH module (2026-12-24). SKIPS without the bundled interpreter, as the other composer tests do.
/// </summary>
public sealed class ComposerDescriptionTests
{
    private const string UserEvent = "ref{UserEvent}{cluster{int32.Code}}";

    [Fact]
    public async Task No_control_gets_the_text_of_its_part()
    {
        if (AixmlComposer.Locate(out _) is null) return;
        using var tree = new TempTree("lvmcp-composer-");
        var xml = tree.PathOf("probe.xml");
        await File.WriteAllTextAsync(xml, $$"""
            <VI _name="Probe.vi" description="Probe.">
              <Control _name="Event" type="{{UserEvent}}" value="" outputs="value:" uid="4200" uid_parent="root"/>
              <Indicator _name="Event out" type="{{UserEvent}}" value="" inputs="value:" uid="4201" uid_parent="root"/>
              <Control _name="Blocks" type="array{doublewaveform.Waveform}" value="[]" outputs="value:" uid="4202" uid_parent="root"/>
              <Indicator _name="Blocks out" type="array{doublewaveform.Waveform}" value="[]" inputs="value:" uid="4203" uid_parent="root"/>
              <Control _name="Described" type="{{UserEvent}}" description="Its own." value="" outputs="value:" uid="4204" uid_parent="root"/>
            </VI>
            """);
        var tools = new AixmlTools();
        var composed = await tools.ConvertAixmlToViAsync(xml, tree.PathOf("probe.vi"), checkExecutable: false);
        Assert.True(Res.Int(composed, "errorCode") == 0, Res.Str(composed, "errorMessage"));

        var back = tree.PathOf("back.xml");
        await tools.ConvertViToAixmlAsync(tree.PathOf("probe.vi"), back);
        var read = XDocument.Load(back).Root!;
        Assert.Equal(["Described: Its own."], read.Elements().Where(e => e.Attribute("description") is not null)
            .Select(e => $"{(string?)e.Attribute("_name")}: {(string?)e.Attribute("description")}"));
    }
}
