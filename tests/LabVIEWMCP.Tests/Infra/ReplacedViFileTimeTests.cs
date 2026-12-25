using LabVIEWMcp.Infra;
using LabVIEWMcp.Tests.Support;
using Xunit;

namespace LabVIEWMcp.Tests.Infra;

/// <summary>
/// LabVIEW runs the code it compiled for the old file when a VI written over another has the same path
/// and size and the file times lie 16 s or less apart: a constant changed from 2 to 5 went on answering
/// with 2, in silence (2026-12-25). So a replaced VI is at least 17 s younger than the one before it.
/// The composer test SKIPS without the bundled interpreter.
/// </summary>
public sealed class ReplacedViFileTimeTests
{
    private static double Seconds(string file, DateTime since) => (System.IO.File.GetLastWriteTimeUtc(file) - since).TotalSeconds;

    [Theory]
    [InlineData("a.vi", 0, 17)]
    [InlineData("a.ctl", -16, 17)]
    [InlineData("a.vi", 16, 17)]
    [InlineData("a.vi", 40, 40)]
    [InlineData("a.vi", -90000, -90000)]      // a backup of yesterday put back is not taken for the edit
    [InlineData("a.xml", 0, 0)]
    public void A_file_written_over_a_VI_is_not_taken_for_it(string name, int younger, int expected)
    {
        using var tree = new TempTree("lvmcp-filetime-");
        var (from, to, was) = (tree.PathOf("new.bin"), tree.PathOf(name), DateTime.UtcNow.AddSeconds(-100));
        foreach (var move in new[] { false, true })
        {
            System.IO.File.WriteAllText(to, "old");
            System.IO.File.WriteAllText(from, "new");
            System.IO.File.SetLastWriteTimeUtc(to, was);
            System.IO.File.SetLastWriteTimeUtc(from, was.AddSeconds(younger));
            if (move) GuardedFile.Move(from, to, overwrite: true); else GuardedFile.Copy(from, to, overwrite: true);
            Assert.Equal("new", System.IO.File.ReadAllText(to));
            Assert.Equal(expected, Seconds(to, was), 1);
        }
    }

    [Fact]
    public async Task A_VI_composed_over_another_is_not_taken_for_it()
    {
        if (AixmlComposer.Locate(out _) is not { } setup) return;
        using var tree = new TempTree("lvmcp-filetime-");
        var (xml, vi) = (tree.PathOf("a.xml"), tree.PathOf("a.vi"));
        async Task Compose(string value)
        {
            System.IO.File.WriteAllText(xml, "<VI name=\"a.vi\" description=\"d\">" +
                $"<Constant uid=\"4200\" _name=\"k\" type=\"double\" value=\"{value}\" outputs=\"value:4200.value\"/>" +
                "<Indicator uid=\"4201\" _name=\"r\" type=\"double\" value=\"0\" inputs=\"value:4200.value\"/></VI>");
            var run = await PyLabview.RunAsync(setup.Bundle, Path.Combine(setup.ComposerDirectory, "aixml2vi.py"), [xml, vi], 300, default);
            Assert.True(run.ExitCode == 0, run.StdErr);
        }
        await Compose("2");
        var first = System.IO.File.GetLastWriteTimeUtc(vi);
        System.IO.File.SetLastWriteTimeUtc(vi, first = DateTime.UtcNow);
        await Compose("5");
        Assert.InRange(Seconds(vi, first), 16.5, 3600);
    }
}
