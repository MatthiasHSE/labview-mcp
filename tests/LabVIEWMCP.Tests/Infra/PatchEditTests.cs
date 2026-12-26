using System.Xml.Linq;
using LabVIEWMcp.Infra;
using LabVIEWMcp.Tests.Support;
using Xunit;

namespace LabVIEWMcp.Tests.Infra;

/// <summary>
/// patch_edit.py writes an AIXML edit into the ORIGINAL file: what the edit does not name keeps its uid, place and wires
/// (docs/in-place-edits.md section 17). The cases SKIP without the bundled interpreter.
/// </summary>
public sealed class PatchEditTests
{
    private const string Probe = """
        <VI _name="Probe.vi" description="Probe.">
          <Control _name="x" type="double" uid="4201" uid_parent="root" value="0" outputs="value:4201.v"/>
          <Control _name="pick" type="bool" uid="4202" uid_parent="root" value="false" outputs="value:4202.v"/>
          <Constant type="double" uid="4203" uid_parent="root" value="2" outputs="value:4203.v"/>
          <Structure _name="Case Structure" selectin="4202.v" uid="4210" uid_parent="root">
            <Tunnel _id="In1" uid="4211" uid_parent="4210" inputs="value:4201.v"/>
            <CaseFrame selector="True" uid="4220" uid_parent="4210" selectout="">
              <Tunnel _id="In1" uid="4221" uid_parent="4220" outputs="value:4221.v"/>
              <Node _name="Negate" uid="4222" uid_parent="4220" inputs="x:4221.v" outputs="-x:4222.n"/>
              <Tunnel _id="Out1" uid="4223" uid_parent="4220" inputs="value:4222.n"/>
            </CaseFrame>
            <CaseFrame selector="False" uid="4230" uid_parent="4210" selectout="">
              <Tunnel _id="In1" uid="4231" uid_parent="4230" outputs="value:4231.v"/>
              <Tunnel _id="Out1" uid="4233" uid_parent="4230" inputs="value:4231.v"/>
            </CaseFrame>
            <Tunnel _id="Out1" uid="4212" uid_parent="4210" outputs="value:4212.v"/>
          </Structure>
          <Node _name="Multiply" uid="4240" uid_parent="root" inputs="x:4212.v,y:4203.v" outputs="x*y:4240.p"/>
          <Indicator _name="out" type="double" uid="4241" uid_parent="root" value="0" inputs="value:4240.p"/>
        </VI>
        """;

    private sealed record Result(int Exit, string Error, XElement Before, XElement? After, bool Written);

    /// <summary>Composes the probe, exports it, edits the export and patches the file.</summary>
    private static async Task<Result?> PatchAsync(Action<XElement> edit, string? example = null)
    {
        if (AixmlComposer.Locate(out _) is not { } setup) return null;
        using var tree = new TempTree("lvmcp-patch-");
        string P(string n) => tree.PathOf(n);
        async Task<(int Exit, string Error)> Run(string script, params string[] args)
        {
            var run = await PyLabview.RunAsync(setup.Bundle, Path.Combine(setup.ComposerDirectory, script), args, 300, default);
            return (run.ExitCode, run.StdErr);
        }
        var vi = P("Probe.vi");
        if (example is not null) File.Copy(example, vi);
        else
        {
            await File.WriteAllTextAsync(P("p.xml"), Probe);
            Assert.Equal(0, (await Run("aixml2vi.py", P("p.xml"), vi)).Exit);
        }
        Assert.Equal(0, (await Run("vi2aixml.py", vi, P("was.xml"))).Exit);
        var doc = XDocument.Load(P("was.xml"), LoadOptions.PreserveWhitespace);
        var before = new XElement(doc.Root!);
        edit(doc.Root!);
        await File.WriteAllTextAsync(P("want.xml"), doc.Root!.ToString(SaveOptions.DisableFormatting)
            + string.Concat(doc.Root!.NodesAfterSelf().Select(n => n.ToString())));
        var (exit, error) = await Run("patch_edit.py", vi, P("was.xml"), P("want.xml"), P("Out.vi"));
        XElement? after = null;
        if (exit == 0)
        {
            Assert.Equal(0, (await Run("vi2aixml.py", P("Out.vi"), P("is.xml"))).Exit);
            after = XDocument.Load(P("is.xml")).Root;
        }
        return new Result(exit, error, before, after, File.Exists(P("Out.vi")));
    }

    private static XElement Uid(XElement vi, string uid) => vi.Descendants().Single(e => e.Attribute("uid")?.Value == uid);
    private static void Add(XElement parent, string xml) => parent.Add(XElement.Parse(xml));

    /// <summary>Every element of the original is there again, under its own uid, with every attribute it had.</summary>
    private static void AssertUntouched(XElement before, XElement after, params string[] changed)
    {
        var now = after.Descendants().Where(e => e.Attribute("uid") is not null).ToDictionary(e => e.Attribute("uid")!.Value);
        foreach (var e in before.Descendants().Where(e => e.Attribute("uid") is not null))
        {
            var uid = e.Attribute("uid")!.Value;
            if (changed.Contains(uid)) continue;
            Assert.True(now.TryGetValue(uid, out var same), $"{e.Name} {uid} is gone");
            Assert.Equal(e.Attributes().Select(a => a.ToString()).Order(), same!.Attributes().Select(a => a.ToString()).Order());
        }
    }

    [Fact]
    public async Task A_node_and_an_indicator_join_and_everything_else_stays()
    {
        var r = await PatchAsync(vi =>
        {
            var net = Uid(vi, "4240").Attribute("outputs")!.Value.Split(':')[1];
            Add(vi, $"<Node _name=\"Square Root\" uid=\"90001\" uid_parent=\"root\" inputs=\"x:{net}\" outputs=\"sqrt(x):90001.r\"/>");
            Add(vi, "<Indicator _name=\"root\" type=\"double\" uid=\"90002\" uid_parent=\"root\" value=\"0\" inputs=\"value:90001.r\"/>");
        });
        if (r is null) return;
        Assert.True(r.Exit == 0, r.Error);
        AssertUntouched(r.Before, r.After!);
        var node = r.After!.Descendants("Node").Single(e => e.Attribute("_name")!.Value == "Square Root");
        var made = r.After!.Elements("Indicator").Single(e => e.Attribute("_name")!.Value == "root");
        Assert.Contains(Uid(r.After!, "4240").Attribute("outputs")!.Value.Split(':')[1], node.Attribute("inputs")!.Value);
        Assert.Contains(made.Attribute("inputs")!.Value.Split(':')[1], node.Attribute("outputs")!.Value);
    }

    [Fact]
    public async Task A_changed_constant_keeps_its_wire()
    {
        // its old wire stayed behind without a source at first, and LabVIEW ended while loading the file (2026-12-26)
        string? uid = null;
        var r = await PatchAsync(vi =>
        {
            var c = vi.Elements("Constant").Single();
            (uid, c.Attribute("value")!.Value) = (c.Attribute("uid")!.Value, "3");
        });
        if (r is null) return;
        Assert.True(r.Exit == 0, r.Error);
        var c = r.After!.Elements("Constant").Single();
        Assert.Equal("3", c.Attribute("value")!.Value);
        Assert.Contains(c.Attribute("outputs")!.Value.Split(':')[1], Uid(r.After!, "4240").Attribute("inputs")!.Value);
        AssertUntouched(r.Before, r.After!, uid!, "4240");
    }

    [Fact]
    public async Task A_new_tunnel_leaves_every_frame()
    {
        var r = await PatchAsync(vi =>
        {
            var frames = vi.Descendants("CaseFrame").ToList();
            for (var i = 0; i < 2; i++)
            {
                var f = frames[i].Attribute("uid")!.Value;
                Add(frames[i], $"<Constant type=\"int32\" uid=\"9001{i}\" uid_parent=\"{f}\" value=\"{i + 7}\" outputs=\"value:9001{i}.v\"/>");
                Add(frames[i], $"<Tunnel _id=\"Out2\" uid=\"9002{i}\" uid_parent=\"{f}\" inputs=\"value:9001{i}.v\"/>");
            }
            Add(Uid(vi, "4210"), "<Tunnel _id=\"Out2\" uid=\"90030\" uid_parent=\"4210\" outputs=\"value:90030.v\"/>");
            Add(vi, "<Indicator _name=\"which\" type=\"int32\" uid=\"90031\" uid_parent=\"root\" value=\"0\" inputs=\"value:90030.v\"/>");
        });
        if (r is null) return;
        Assert.True(r.Exit == 0, r.Error);
        AssertUntouched(r.Before, r.After!);
        Assert.Equal(["7", "8"], r.After!.Descendants("CaseFrame").Select(f => f.Elements("Constant").Single().Attribute("value")!.Value));
        var outer = Uid(r.After!, "4210").Elements("Tunnel").Count(t => t.Attribute("_id")!.Value.StartsWith("Out", StringComparison.Ordinal));
        Assert.Equal(2, outer);
    }

    [Fact]
    public async Task What_it_cannot_carry_is_refused_by_name_and_nothing_is_written()
    {
        var r = await PatchAsync(vi => vi.Elements("Indicator").Single().Remove());
        if (r is null) return;
        Assert.Equal(2, r.Exit);
        Assert.Contains("CANNOT PATCH (panelRemoved)", r.Error);
        Assert.False(r.Written);
    }

    [Fact]
    public async Task An_example_the_composer_refuses_is_edited_all_the_same()
    {
        // a Timed Loop with wired timing: refused as a whole by the composer
        if (ShippingExamples.Find(@"Structures\Timed Loop\Timed Loop Offset.vi") is not { } example) return;
        var r = await PatchAsync(vi =>
        {
            Add(vi, "<Constant type=\"double\" uid=\"990001\" uid_parent=\"root\" value=\"7.5\" outputs=\"value:990001.v\"/>");
            Add(vi, "<Indicator _name=\"added\" type=\"double\" uid=\"990002\" uid_parent=\"root\" value=\"0\" inputs=\"value:990001.v\"/>");
        }, example);
        if (r is null) return;
        Assert.True(r.Exit == 0, r.Error);
        AssertUntouched(r.Before, r.After!);
        Assert.Contains(r.After!.Elements("Indicator"), e => e.Attribute("_name")!.Value == "added");
    }
}
