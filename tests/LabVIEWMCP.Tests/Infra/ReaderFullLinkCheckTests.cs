using System.Xml.Linq;
using LabVIEWMcp.Infra;
using LabVIEWMcp.Tests.Support;
using Xunit;

namespace LabVIEWMcp.Tests.Infra;

public sealed class ReaderFullLinkCheckTests
{
    // #226. The VI was saved against Types/Mode.ctl, not the older replacement beside it.
    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public async Task A_relocated_typedef_supplies_both_the_path_and_the_type(bool full)
    {
        if (AixmlComposer.Locate(out _) is not { } setup) return;
        var fixtures = RepoTree.Path("tests", "LabVIEWMCP.Tests", "Fixtures");
        var composed = Path.Combine(fixtures, "bind-typedef", "composed");
        var dir = Directory.CreateTempSubdirectory("relocated links ").FullName;
        try
        {
            var folder = Directory.CreateDirectory(Path.Combine(dir, "F")).FullName;
            var vi = Path.Combine(folder, "Mode Name.vi");
            File.Copy(Path.Combine(composed, "F", "Mode Name.vi"), vi);
            var sibling = Path.Combine(folder, "Mode.ctl");
            File.Copy(Path.Combine(fixtures, "reader", "issue136-enum", "Mode.ctl"), sibling);
            File.SetLastWriteTimeUtc(sibling, DateTime.UnixEpoch);

            async Task CheckAsync(string name, string expectedPath, string expectedType, bool drift)
            {
                var xml = Path.Combine(dir, name);
                string[] args = full ? [vi, xml, "--full-link-check"] : [vi, xml];
                var run = await PyLabview.RunAsync(setup.Bundle, Path.Combine(setup.ComposerDirectory, "vi2aixml.py"),
                                                   args, 60, default);
                Assert.True(run.ExitCode == 0, run.StdErr + run.StdOut);
                var text = File.ReadAllText(xml);
                var mode = XElement.Parse(text).Elements("Control").Single(e => (string?)e.Attribute("_name") == "Mode");
                Assert.Equal(expectedPath, mode.Attribute("ctl")!.Value.Replace(@"\5C", @"\"));
                Assert.Equal(expectedType, (string?)mode.Attribute("type"));
                Assert.DoesNotContain("status=\"unresolved\"", text);
                Assert.Equal(drift, text.Contains("status=\"drift\""));
            }

            await CheckAsync("sibling.xml", sibling, "uint16{Off,Stop}", true);
            var saved = Path.Combine(Directory.CreateDirectory(Path.Combine(dir, "Types")).FullName, "Mode.ctl");
            File.Copy(Path.Combine(composed, "Types", "Mode.ctl"), saved);
            await CheckAsync("saved.xml", saved, "uint16{Off,Voltage,Current}", false);
        }
        finally
        {
            try { Directory.Delete(dir, true); } catch (IOException) { } catch (UnauthorizedAccessException) { }
        }
    }

    // Two pairs of real files of equal size (5799 and 3669 bytes). A restore can keep a
    // file's write time too. In the third case only Inner changes, so even hashing Outer
    // would not tell the reader that its fully resolved type is stale.
    [Theory]
    [InlineData("issue136-subvi", "Sub.vi", "v3/Sub.vi", "panel-layout/LabVIEW P5 Middle Slots.vi",
                "Gain:,error in:4201.value", "top in:,left in:4210.value,error in:4201.value,low in:")]
    [InlineData("issue136-enum", "Mode.ctl", "Mode.ctl", "typedef-file/Gain.ctl",
                "uint16{Off,Stop}", "double")]
    [InlineData("issue136", "Inner.ctl", "Inner.ctl", "typedef-file/Gain.ctl",
                "cluster{cluster{double.A,double.B}.Inner,int32.Count}", "cluster{double.Inner,int32.Count}")]
    public async Task A_resident_full_check_reads_the_current_link(string fixture, string link, string first,
                                                                 string second, string before, string after)
    {
        if (AixmlComposer.Locate(out _) is not { } setup || !PythonWorkers.Enabled) return;
        var fixtures = RepoTree.Path("tests", "LabVIEWMCP.Tests", "Fixtures");
        var source = Path.Combine(fixtures, "reader", fixture);
        var dir = Directory.CreateTempSubdirectory("full links ").FullName;
        try
        {
            foreach (var file in Directory.GetFiles(source))
                File.Copy(file, Path.Combine(dir, Path.GetFileName(file)));

            var target = Path.Combine(dir, link);
            var original = Path.Combine(source, first);
            var replacement = Path.Combine(fixtures, second);
            if (link != "Inner.ctl")
                Assert.Equal(new FileInfo(original).Length, new FileInfo(replacement).Length);

            async Task<string> ReadAsync(string version, string output)
            {
                File.Copy(version, target, true);
                File.SetLastWriteTimeUtc(target, DateTime.UnixEpoch);
                var xml = Path.Combine(dir, output);
                var run = await PythonWorkers.TryRunAsync(setup.Bundle, Path.Combine(setup.ComposerDirectory, "vi2aixml.py"),
                    [Path.Combine(dir, "Caller.vi"), xml, "--full-link-check"], 60, default);
                Assert.NotNull(run);
                Assert.True(run.ExitCode == 0, run.StdErr + run.StdOut);
                var text = File.ReadAllText(xml);
                Assert.Contains("<?lvmcp linkcheck mode=\"full\"", text);
                var vi = XElement.Parse(text);
                if (link == "Sub.vi") return vi.Descendants("Call").Single().Attribute("inputs")!.Value;
                var name = link == "Mode.ctl" ? "Mode" : "Outer";
                return vi.Descendants("Constant").Single(e => (string?)e.Attribute("_name") == name)
                         .Attribute("type")!.Value;
            }

            Assert.Equal(before, await ReadAsync(original, "warm.xml"));
            Assert.Equal(after, await ReadAsync(replacement, "changed.xml"));
            // Exercise a second transition in case the worker retired after the first read.
            Assert.Equal(before, await ReadAsync(original, "restored.xml"));
        }
        finally
        {
            try { Directory.Delete(dir, true); } catch (IOException) { } catch (UnauthorizedAccessException) { }
        }
    }
}
