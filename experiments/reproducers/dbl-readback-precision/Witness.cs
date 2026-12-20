using System.Globalization;
using System.Text.Json.Nodes;
using System.Xml.Linq;
using LabVIEWMcp.Infra;

static void Expect(bool condition, string message)
{
    if (!condition)
        throw new InvalidOperationException(message);
}

var vectors = new[]
{
    (Sample: Math.BitDecrement(1.0), Bits: 0x3fefffffffffffffUL,
        Literal: "0.9999999999999999", Below: true),
    (Sample: 1.0, Bits: 0x3ff0000000000000UL, Literal: "1", Below: false),
};

foreach (var (sample, bits, expectedLiteral, below) in vectors)
{
    var literal = ComValues.Format(sample);
    Expect(literal == expectedLiteral, "Unexpected AIXML literal");
    var parsed = double.Parse(literal, CultureInfo.InvariantCulture);
    Expect(BitConverter.DoubleToUInt64Bits(parsed) == bits, "Literal did not preserve the binary64 value");
    Expect((sample < 1.0) == below, "Unexpected strict comparison result");

    var xml = ComValues.ToLabviewXml("Echo", "double", sample)!;
    var val = xml.Element("Val")!.Value;
    Expect(val == "1.00000000000000", "Unexpected formatter text");
    foreach (var includeXml in new[] { true, false })
    {
        var entry = new JsonObject { ["xml"] = xml.ToString(), ["literal"] = literal };
        LvNativeValue.Fill(entry, xml, includeXml);
        Expect(entry["value"]?.GetValue<double>() == 1, "Expected the rounded JSON number");
        Expect(entry.ContainsKey("xml") == includeXml, "Unexpected XML field retention");
        Expect(entry["literal"]?.GetValue<string>() == literal, "Literal changed during projection");
    }

    var exactXml = new XElement("DBL", new XElement("Name", "Echo"), new XElement("Val", literal));
    Expect(LvNativeValue.TryDecode(exactXml, out var exact) && exact?.GetValue<double>() == sample,
        "Expected the same decoder to preserve a full-precision Val");

    Console.WriteLine($"bits={bits:x16} below={below} literal={literal} Val={val} JSON=1");
}
