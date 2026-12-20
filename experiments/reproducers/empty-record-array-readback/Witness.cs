using System.Text.Json.Nodes;
using System.Xml.Linq;
using LabVIEWMcp.Infra;

// Repeat the projection performed by RunTools using synthetic raw values.
static JsonObject Project(string type, object raw, bool includeXml)
{
    var xml = ComValues.ToLabviewXml("Reading", type, raw);
    var literal = ComValues.Format(raw);
    var entry = new JsonObject
    {
        ["value"] = xml is null ? literal : xml.Element("Val")?.Value,
        ["xml"] = xml?.ToString(),
        ["literal"] = literal,
        ["problem"] = null,
    };
    LvNativeValue.Fill(entry, xml, includeXml);
    return entry;
}

static void Expect(bool condition, string message)
{
    if (!condition)
        throw new InvalidOperationException(message);
}

const string recordArray = "array{cluster{int32.ID,double.Reading}}";
foreach (bool includeXml in new[] { true, false })
{
    var empty = Project(recordArray, Array.Empty<object>(), includeXml);
    Expect(empty["value"]?.GetValue<string>() == "[]", "Expected stock string fallback");
    Expect(empty["literal"]?.GetValue<string>() == "[]", "Expected array literal");
    Expect(empty["xml"] is null, "Expected missing reconstructed XML");
    Expect(empty.ContainsKey("problem") && empty["problem"] is null, "Expected a clean read");

    var numeric = Project("array{double}", Array.Empty<double>(), includeXml);
    Expect(numeric["value"] is JsonArray { Count: 0 }, "Expected an empty numeric array");
    var populated = Project(recordArray, new[] { new object[] { 17, 2.5 } }, includeXml);
    Expect(JsonNode.DeepEquals(populated["value"], JsonNode.Parse("[{\"ID\":17,\"Reading\":2.5}]")),
        "Expected an array containing a record");
    var text = Project("string", "[]", includeXml);
    Expect(text["value"]?.GetValue<string>() == "[]", "Expected ordinary text to stay a string");
}

var zeroLengthXml = XElement.Parse("""
    <Array><Name>Reading</Name><Dimsize>0</Dimsize><Cluster><Name></Name><NumElts>2</NumElts>
      <I32><Name>ID</Name><Val></Val></I32><DBL><Name>Reading</Name><Val></Val></DBL>
    </Cluster></Array>
    """);
Expect(LvNativeValue.TryDecode(zeroLengthXml, out var decoded) && decoded is JsonArray { Count: 0 },
    "Expected the decoder to accept a zero-length cluster array template");

Console.WriteLine("Reproduced the stock string fallback with XML on and off. All controls passed.");
