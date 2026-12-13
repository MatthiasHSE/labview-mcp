using System.Text.Json.Nodes;
using System.Xml.Linq;
using LabVIEWMcp.Infra;
using LabVIEWMcp.Tests.Support;
using LabVIEWMcp.Tools;
using Xunit;

namespace LabVIEWMcp.Tests.Tools;

public sealed class ComposerTypedefDotTests
{
    // #230, #231. The same source feeds two Factor inputs. The second call also takes
    // the first call's typed result. Counting dots alone misses a swap between inputs.
    [Theory]
    [InlineData("Constant", "Gain.ctl", "")]
    [InlineData("Control", "Gain.ctl", "")]
    [InlineData("Constant", "State Num.ctl", "9,11")]
    [InlineData("Constant", null, "9,11")]
    public async Task Each_call_input_compares_its_own_typedef(string source, string? second, string marked)
    {
        var setup = AixmlComposer.Locate(out _);
        if (setup is null) return;
        var dir = Directory.CreateTempSubdirectory("dottypes").FullName;
        try
        {
            var fixtures = RepoTree.Path("tests", "LabVIEWMCP.Tests", "Fixtures");
            File.Copy(Path.Combine(fixtures, "bind-typedef", "Types", "Gain.ctl"), Path.Combine(dir, "Gain.ctl"));
            File.Copy(Path.Combine(fixtures, "reader", "caption", "State Num.ctl"), Path.Combine(dir, "State Num.ctl"));

            void Bind(XElement element, string? file)
            {
                if (file != null)
                    element.SetAttributeValue("ctl", Path.Combine(dir, file).Replace(@"\", @"\5C"));
            }

            async Task Compose(string name, XElement vi)
            {
                vi.SetAttributeValue("_name", name + ".vi");
                var xml = Path.Combine(dir, name + ".xml");
                await File.WriteAllTextAsync(xml, vi.ToString());
                var run = await PyLabview.RunAsync(setup.Bundle, Path.Combine(setup.ComposerDirectory, "aixml2vi.py"),
                    ["--lv-version", "26", "--default-pane", "4815", xml, Path.Combine(dir, name + ".vi")], 120, default);
                Assert.True(run.ExitCode == 0, run.StdErr);
                Assert.DoesNotContain("typedefNotBound", run.StdOut);
            }

            foreach (var name in new[] { "Scale", "Add" })
            {
                var vi = XElement.Parse("""
                    <VI description="Calculate and pass the error through.">
                      <FreeLabel uid="4600" uid_parent="root" comment="Pass through the incoming error"/>
                      <Control uid="4610" uid_parent="root" _name="Value" type="double" value="0" conIdx="11" connection="required" outputs="value:4610.value"/>
                      <Control uid="4611" uid_parent="root" _name="Factor" type="double" value="0" conIdx="9" connection="required" outputs="value:4611.value"/>
                      <Control uid="4612" uid_parent="root" _name="error in" type="cluster{bool.status,int32.code,string.source}" value="[false,0,]" conIdx="8" connection="required" outputs="value:4612.value"/>
                      <Node uid="4620" uid_parent="root" _name="Add" inputs="x:4610.value,y:4611.value" outputs="x+y:4620.result"/>
                      <Indicator uid="4640" uid_parent="root" _name="Result" type="double" value="0" conIdx="3" connection="recommended" inputs="value:4620.result"/>
                      <Indicator uid="4641" uid_parent="root" _name="error out" type="cluster{bool.status,int32.code,string.source}" value="[false,0,]" conIdx="0" connection="recommended" inputs="value:4612.value"/>
                    </VI>
                    """);
                if (name == "Scale")
                {
                    vi.Element("Node")!.SetAttributeValue("_name", "Multiply");
                    vi.Element("Node")!.SetAttributeValue("outputs", "x*y:4620.result");
                    Bind(vi.Elements("Control").ElementAt(1), "Gain.ctl");
                    Bind(vi.Element("Indicator")!, "Gain.ctl");
                }
                else
                    foreach (var input in vi.Elements("Control").Take(2)) Bind(input, second);
                await Compose(name, vi);
            }

            var caller = XElement.Parse("""
                <VI description="Share a coefficient across two calls.">
                  <FreeLabel uid="4600" uid_parent="root" comment="Share the coefficient"/>
                  <Control uid="4610" uid_parent="root" _name="X" type="double" value="0" conIdx="11" connection="required" outputs="value:4610.value"/>
                  <Control uid="4611" uid_parent="root" _name="error in" type="cluster{bool.status,int32.code,string.source}" value="[false,0,]" conIdx="8" connection="required" outputs="value:4611.value"/>
                  <Constant uid="4621" uid_parent="root" _name="Factor" type="double" value="2" outputs="value:4621.value"/>
                  <Call uid="4630" uid_parent="root" target="Scale.vi" inputs="Value:4610.value,Factor:4621.value,error in:4611.value" outputs="Result:4630.Result,error out:4630.error out"/>
                  <Call uid="4631" uid_parent="root" target="Add.vi" inputs="Value:4630.Result,Factor:4621.value,error in:4630.error out" outputs="Result:4631.Result,error out:4631.error out"/>
                  <Indicator uid="4640" uid_parent="root" _name="Result" type="double" value="0" conIdx="3" connection="recommended" inputs="value:4631.Result"/>
                  <Indicator uid="4641" uid_parent="root" _name="error out" type="cluster{bool.status,int32.code,string.source}" value="[false,0,]" conIdx="0" connection="recommended" inputs="value:4631.error out"/>
                </VI>
                """);
            var factor = caller.Element("Constant")!;
            factor.Name = source;
            Bind(factor, "Gain.ctl");
            await Compose("Caller", caller);
            var json = Path.Combine(dir, "dots.json");
            var read = await PyLabview.RunAsync(setup.Bundle, Path.Combine(setup.ComposerDirectory, "vi2aixml.py"),
                [Path.Combine(dir, "Caller.vi"), Path.Combine(dir, "out.xml"), "--coercion-dots", json], 120, default);
            Assert.True(read.ExitCode == 0, read.StdErr);
            var calls = JsonNode.Parse(await File.ReadAllTextAsync(json))!["calls"]!.AsArray();
            Assert.Equal(2, calls.Count);
            foreach (var target in new[] { "Scale.vi", "Add.vi" })
            {
                var terms = calls.Single(c => (string?)c!["subVi"] == target)!["terminals"]!.AsArray();
                Assert.Equal(5, terms.Count);
                var slots = terms.Where(t => (bool)t!["coercionDot"]!).Select(t => (int)t!["paneSlot"]!).Order();
                Assert.Equal(target == "Scale.vi" ? "" : marked, string.Join(",", slots));
            }
        }
        finally { Directory.Delete(dir, recursive: true); }
    }
}
