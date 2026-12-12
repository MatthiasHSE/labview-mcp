using LabVIEWMcp.Infra;
using LabVIEWMcp.Lvai;
using LabVIEWMcp.Tests.Fakes;
using LabVIEWMcp.Tests.Support;
using LabVIEWMcp.Tools;
using Xunit;

namespace LabVIEWMcp.Tests.Tools;

public sealed class BuildContractSelectionTests : IDisposable
{
    private readonly string _dir = Directory.CreateTempSubdirectory("contract-selection").FullName;

    public void Dispose()
    {
        try { Directory.Delete(_dir, recursive: true); } catch (IOException) { }
    }

    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public async Task VerifyRejectsAnAmbiguousNameBeforeExportAndAcceptsAnExplicitPath(bool reverseOrder)
    {
        const string first = """
            {"path":"A/Read.vi","owner":"Device.lvlib","kind":"existing",
             "inputs":[{"name":"Value","type":"double","conIdx":11,"connection":"required"}]}
            """;
        const string second = """
            {"path":"B/Read.vi","owner":"device.lvlib","kind":"existing",
             "inputs":[{"name":"Value","type":"double","conIdx":11,"connection":"required"}]}
            """;
        var contract = await WriteContractAsync(reverseOrder ? second + "," + first : first + "," + second);
        foreach (var folder in new[] { "A", "B" })
        {
            Directory.CreateDirectory(Path.Combine(_dir, folder));
            await File.WriteAllTextAsync(Path.Combine(_dir, folder, "Read.vi"), "fake VI");
        }

        await using var server = await LvaiTestServer.StartAsync();
        server.Service.XmlFileContent = """
            <VI _name="Read.vi">
              <Control _name="Value" conIdx="11" connection="required" type="double" uid="1" uid_parent="root" value="0"/>
            </VI>
            """;
        var tool = new BuildContractTools(server.Connection);

        foreach (var name in new[] { @"DEVICE.lvlib\3ARead.vi", "Read.vi" })
        {
            var answer = await tool.CheckBuildContractAsync(contract, "verify", vis: name, backend: "grpc");
            Assert.Equal("badArguments", Res.Str(answer, "errorKind"));
            Assert.Contains("ambiguous", Res.Str(answer, "error"));
        }
        Assert.Equal(0, server.Service.CountOf("ConvertVIToAIXML"));

        var selected = await tool.CheckBuildContractAsync(contract, "verify", vis: "A/Read.vi", backend: "grpc");

        Assert.True(Res.Bool(selected, "ok"), selected);
        var result = Assert.Single(Res.Arr(selected, "results"))!;
        Assert.Equal("A/Read.vi", result["vi"]!.GetValue<string>());
        Assert.Equal("match", result["status"]!.GetValue<string>());
        Assert.Equal(1, server.Service.CountOf("ConvertVIToAIXML"));
        var request = server.Service.Last<ConvertVIToAIXMLRequest>("ConvertVIToAIXML");
        Assert.Equal(Path.Combine(_dir, "A", "Read.vi"), request.ViPath);
    }

    [Fact]
    public async Task StubsRefuseACollisionBeforeCreatingOutput()
    {
        const string errorType = BuildContract.ErrorClusterType;
        var contract = await WriteContractAsync($$"""
            {"path":"A/Read.vi","owner":"Device.lvlib","kind":"existing"},
            {"path":"B/Read.vi","owner":"Device.lvlib","kind":"existing"},
            {"path":"Stubs/Leaf.vi","panePattern":4833,
             "inputs":[{"name":"error in","type":"{{errorType}}","conIdx":11,"connection":"required"}],
             "outputs":[{"name":"error out","type":"{{errorType}}","conIdx":15,"connection":"recommended"}]}
            """);
        await using var server = await LvaiTestServer.StartAsync();

        var answer = await new BuildContractTools(server.Connection)
            .GenerateContractStubsAsync(contract, vis: "Stubs/Leaf.vi");

        Assert.Equal("contractHasErrors", Res.Str(answer, "errorKind"));
        Assert.Contains("duplicateQualifiedName", answer);
        Assert.Equal(contract, Assert.Single(Directory.EnumerateFileSystemEntries(_dir)));
    }

    private async Task<string> WriteContractAsync(string vis)
    {
        var contract = Path.Combine(_dir, "build-contract.json");
        await File.WriteAllTextAsync(contract, $$"""{"vis":[{{vis}}]}""");
        return contract;
    }
}
