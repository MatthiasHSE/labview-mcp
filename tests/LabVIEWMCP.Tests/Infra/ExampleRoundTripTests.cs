using System.Xml.Linq;
using LabVIEWMcp.Infra;
using LabVIEWMcp.Tests.Support;
using Xunit;

namespace LabVIEWMcp.Tests.Infra;

/// <summary>
/// What NI's shipping examples lost or gained when only exported and composed again (2026-12-25). Reads the
/// installation only; SKIPS without the bundled interpreter or the example.
/// </summary>
public sealed class ExampleRoundTripTests
{
    private const string Channels = @"Channels\Replacing The Function At The Heart Of An Algorithm At Run Time\";

    /// <summary>The export of an example and of its copy; null where a prerequisite is missing.</summary>
    private static async Task<(string Before, string After)?> RoundTripAsync(string example)
    {
        if (AixmlComposer.Locate(out _) is not { } setup || ShippingExamples.Find(example) is not { } original) return null;
        using var tree = new TempTree("lvmcp-roundtrip-");
        var folder = Path.GetDirectoryName(original)!;
        async Task<string> Tool(string script, params string[] arguments)
        {
            var run = await PyLabview.RunAsync(setup.Bundle, Path.Combine(setup.ComposerDirectory, script), arguments, 300, default);
            Assert.True(run.ExitCode == 0, run.StdErr);
            return await File.ReadAllTextAsync(arguments[1]);
        }
        var before = await Tool("vi2aixml.py", original, tree.PathOf("before.xml"));
        await Tool("aixml2vi.py", tree.PathOf("before.xml"), tree.PathOf("Copy.vi"), "--search", folder);
        return (before, await Tool("vi2aixml.py", tree.PathOf("Copy.vi"), tree.PathOf("after.xml")));
    }

    private static int Count(string text, string part) => text.Split(part).Length - 1;

    [Theory]
    [InlineData(@"Application Control\Palette Editing API\Insert an Empty Slot.vi", "inputs=\"reference:,")]
    [InlineData(@"Dialog and User Interface\Events\Dynamic Event Generation.vi", "event registration refnum:,")]
    [InlineData(@"Mathematics\Fitting\Sum of 3 Gaussians with offset fit.vi", "output control:,")]
    public async Task An_unwired_terminal_is_in_the_first_export_as_in_the_second(string example, string terminal)
    {
        // left out of the first: two flag bits LabVIEW sets on some, and a typedef'd slot's label
        if (await RoundTripAsync(example) is not { } t) return;
        Assert.Contains(terminal, t.Before);
        Assert.Equal(Count(t.After, terminal), Count(t.Before, terminal));
    }

    [Fact]
    public async Task A_wire_to_a_typedefd_slot_of_Call_By_Reference_is_read()
    {
        // read as `?`, and the composer refused the document
        if (await RoundTripAsync(Channels + "Bubble Sort Person Array Using Refnum.vi") is not { } t) return;
        Assert.DoesNotMatch("[\",][?]:", t.Before);
    }

    [Theory]
    [InlineData(@"Controls and Indicators\Numeric\Numeric with Units.vi", "unit=\"ft\"", 4)]
    [InlineData(@"Malleable VIs\Class Adaptation\Compressor Cooler\Read Temperature.vi", "unit=\"degC\"", 1)]
    [InlineData(@"Malleable VIs\Class Adaptation\Compressor Cooler\Read Temperature.vi", "unit=\"Cdeg\"", 1)]
    public async Task The_unit_a_number_is_shown_in_survives(string example, string unit, int times)
    {
        // feet came back as metres and degC as K, a constant's unit hidden, and no export said so
        if (await RoundTripAsync(example) is not { } t) return;
        Assert.Equal(times, Count(t.Before, unit));
        Assert.Equal(times, Count(t.After, unit));
        Assert.Equal(Count(t.Before, "format="), Count(t.After, "format="));
    }

    [Theory]
    [InlineData("double", "ft")]
    [InlineData("double{m}", "")]
    public async Task A_unit_no_number_can_show_is_refused(string type, string unit)
    {
        if (AixmlComposer.Locate(out _) is not { } setup) return;
        using var tree = new TempTree("lvmcp-roundtrip-");
        var xml = tree.PathOf("probe.xml");
        await File.WriteAllTextAsync(xml, $"""
            <VI _name="Probe.vi" description="Probe.">
              <Control _name="x" type="{type}" unit="{unit}" uid="4201" uid_parent="root" value="0" outputs="value:"/>
            </VI>
            """);
        var run = await PyLabview.RunAsync(setup.Bundle, Path.Combine(setup.ComposerDirectory, "aixml2vi.py"),
            [xml, tree.PathOf("Probe.vi")], 300, default);
        Assert.Contains("UNSUPPORTED", run.StdErr);
        Assert.Contains("unit=", run.StdErr);
    }

    [Theory]
    [InlineData(@"Design Patterns\Registration Map\Do Cleaning Service.vi")]                                // shift registers
    [InlineData(@"Collections\Map Collection - Comparing Test Results.vi")]                                // a tunnel
    [InlineData(@"Performance\Variant Attribute Lookup Table\Lookup Or Add Variant Attribute.vi")]         // in-place nodes
    public async Task A_comment_stays_on_what_it_is_attached_to(string example)
    {
        // the text came back as a free label
        if (await RoundTripAsync(example) is not { } t) return;
        Assert.Equal(Count(t.Before, "<FreeLabel"), Count(t.After, "<FreeLabel"));
        Assert.Equal(Count(t.Before, " comment="), Count(t.After, " comment="));
    }

    [Theory]
    [InlineData(@"Mathematics\Linear Algebra\Norm of a Matrix and Fixpoint.vi", 2)]     // and a constant
    [InlineData(@"control\PID\Manual-Automatic Control.vi", 4)]
    public async Task A_ring_control_stays_bound_to_its_typedef(string example, int links)
    {
        // left to LabVIEW's Replace, so composing alone lost the link
        if (await RoundTripAsync(example) is not { } t) return;
        Assert.Equal(links, Count(t.Before, " ctl="));
        Assert.Equal(links, Count(t.After, " ctl="));
        Assert.DoesNotContain("File Progress", t.After);    // the caption of the slide part's donor
    }

    [Theory]
    [InlineData(@"Design Patterns\Actor Framework\Utilities\Build Order.vi", "Beverage.lvclass")]
    [InlineData(@"Object-Oriented Programming\Actors and Interfaces\Caller B\Caller B\Actor Core.vi", "Parent of Caller B.lvclass")]
    public async Task A_class_the_VI_links_is_found_wherever_it_lies(string example, string owner)
    {
        // refused: in the same project, but outside the folders searched by name
        if (await RoundTripAsync(example) is not { } t) return;
        Assert.Contains($"<?lvmcp ownerlink name=\"{owner}\" path=\"|", t.Before);
    }

    [Theory]
    [InlineData(@"Dialog and User Interface\Menu\Customizing Shortcut Menus\Customizing Shortcut Menus.vi", "disabled index (col):")]        // Delete From Array
    [InlineData(@"File IO\TDMS\Advanced Read and Write\Asynchronous Read and Write\TDMS Advanced Ring Buffer.vi", "dimensions=\"2\"")]    // Index Array
    public async Task A_node_on_a_2D_array_keeps_its_two_indices(string example, string named)
    {
        // rows were deleted with a 1D node's one index; a sub-array was read as 1D
        if (await RoundTripAsync(example) is not { } t) return;
        Assert.Contains(named, t.Before);
        Assert.Equal(Count(t.Before, named), Count(t.After, named));
    }

    [Theory]
    [InlineData(@"Graphics and Sound\2D Picture Control\subVIs\robot - Rectangle Converter.vi", "outputs=\"element:")]
    [InlineData(@"File IO\XML\Parse XML\Load XML with Parser API.vi", "inputs=\"DOM document out:")]
    [InlineData(@"File IO\XML\Parse XML\Load XML with Parser API.vi", "inputs=\"Node List:")]
    public async Task A_terminal_keeps_the_name_the_file_gives_it(string example, string named)
    {
        // Unbundle took the wire's field names, a node of the XML parser `reference` or its part's donor's
        if (await RoundTripAsync(example) is not { } t) return;
        Assert.NotEqual(0, Count(t.Before, named));
        Assert.Equal(Count(t.Before, named), Count(t.After, named));
    }

    [Theory]
    [InlineData(@"File IO\TDMS\Advanced Read and Write\In Memory Network Read and Write\TDMS In Memory Read from Network.vi")]
    [InlineData(@"Connectivity\Dot NET Core\support\Callback - DNCoreEventHappened.vi")]
    public async Task A_VI_whose_links_stay_binary_is_read(string example)
    {
        // the class links were looked up in a folder already removed: the reader ended with FileNotFoundError
        if (AixmlComposer.Locate(out _) is not { } setup || ShippingExamples.Find(example) is not { } original) return;
        using var tree = new TempTree("lvmcp-roundtrip-");
        var run = await PyLabview.RunAsync(setup.Bundle, Path.Combine(setup.ComposerDirectory, "vi2aixml.py"),
            [original, tree.PathOf("export.xml")], 300, default);
        Assert.True(run.ExitCode == 0, run.StdErr);
    }

    [Fact]
    public async Task A_fixed_point_default_survives()
    {
        // decoded inside a cluster only: the export said nothing and the copy started with 0
        if (await RoundTripAsync(@"Numerics\Fixed-Point Cast.vi") is not { } t) return;
        static List<string> Values(string xml) => XDocument.Parse(xml).Descendants()
            .Where(e => ((string?)e.Attribute("type"))?.StartsWith("fixed{") == true)
            .Select(e => e.Attribute("_name")!.Value + "=" + e.Attribute("value")!.Value).Order().ToList();
        Assert.Contains("<+/-\\2C 6\\2C 3>=-4", Values(t.Before));
        Assert.Equal(Values(t.Before), Values(t.After));
    }

    [Fact]
    public async Task An_error_cluster_without_a_description_gets_none()
    {
        // the composer's error cluster brought the text of NI's palette control
        if (await RoundTripAsync(@"Controls and Indicators\Web Browser\Trivial One Page Web Server.vi") is not { } t) return;
        Assert.Equal(2, Count(t.Before, "description=\"\""));
        Assert.DoesNotContain("can accept error information", t.After);
    }

    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public async Task A_channel_call_without_its_instance_file_is_refused_or_named(bool optIn)
    {
        // the export carries the pane the caller holds; composing from it is a measurement, never a checked VI
        if (AixmlComposer.Locate(out _) is not { } setup
            || ShippingExamples.Find(@"Channels\Basics\Channel Basics Lesson 1.vi") is not { } original) return;
        using var tree = new TempTree("lvmcp-roundtrip-");
        var export = tree.PathOf("export.xml");
        var read = await PyLabview.RunAsync(setup.Bundle, Path.Combine(setup.ComposerDirectory, "vi2aixml.py"), [original, export], 300, default);
        Assert.True(read.ExitCode == 0, read.StdErr);
        var text = await File.ReadAllTextAsync(export);
        Assert.Equal(2, Count(text, "<?lvmcp channelpane "));
        // an instance no machine has, so the test does not depend on what LabVIEW generated here
        await File.WriteAllTextAsync(export, text.Replace("Stream-i32", "Stream-lvmcp-no-such-type"));
        // the switch is read from the environment: set in a process of its own, not in a shared worker
        var launcher = tree.PathOf("run.py");
        var composer = Path.Combine(setup.ComposerDirectory, "aixml2vi.py");
        await File.WriteAllTextAsync(launcher, $"""
            import os, runpy, sys
            os.environ["AIXML2VI_TRY_CHANNEL_PANE"] = "{(optIn ? "1" : "0")}"
            sys.path.insert(0, os.path.dirname(r"{composer}"))
            sys.argv[0] = r"{composer}"
            runpy.run_path(r"{composer}", run_name="__main__")
            """);
        var run = await PyLabview.RunProcessAsync(setup.Bundle, launcher, [export, tree.PathOf("Copy.vi")], 300, default);
        Assert.Equal(optIn, run.ExitCode == 0);
        Assert.Equal(optIn ? 2 : 0, Count(run.StdOut, "channelInstanceMissing "));
        Assert.Equal(optIn, File.Exists(tree.PathOf("Copy.vi")));
    }
}
