using System.Text.Json.Nodes;

namespace PaMcpServer.Data;

/// <summary>
/// The provider's EHR, played by a synthetic FHIR R4 transaction bundle held in memory.
/// In production this would be a FHIR server (Epic, Azure Health Data Services, AWS HealthLake) behind SMART on FHIR auth.
/// </summary>
public sealed class EhrStore(List<JsonObject> resources)
{
    public const string DateOfServiceUrl = "urn:ai-architect-60-days:week3:date-of-service";
    public const string SpecialtyUrl = "urn:ai-architect-60-days:week3:prescriber-specialty";

    public static EhrStore Load(string path)
    {
        var bundle = JsonNode.Parse(File.ReadAllText(path))!.AsObject();
        return new EhrStore(bundle["entry"]!.AsArray().Select(e => e!["resource"]!.AsObject()).ToList());
    }

    public IEnumerable<JsonObject> OfType(string type) => resources.Where(r => (string?)r["resourceType"] == type);

    public JsonObject? Read(string type, string id) => OfType(type).FirstOrDefault(r => (string?)r["id"] == id);

    public List<JsonObject> ForPatient(string type, string patientId) =>
        OfType(type).Where(r =>
            (string?)r["subject"]?["reference"] == $"Patient/{patientId}" ||
            (string?)r["beneficiary"]?["reference"] == $"Patient/{patientId}").ToList();

    /// <summary>An order is a ServiceRequest (procedures, infused drugs) or a MedicationRequest (pharmacy drugs) that
    /// carries a date of service. Plain medication history entries have none.</summary>
    public JsonObject? Order(string id)
    {
        var r = Read("ServiceRequest", id) ?? Read("MedicationRequest", id);
        return r is not null && Extension(r, DateOfServiceUrl) is not null ? r : null;
    }

    public static string? Extension(JsonObject r, string url) =>
        (r["extension"] as JsonArray)?.Select(e => e!.AsObject())
            .Where(e => (string?)e["url"] == url)
            .Select(e => (string?)(e["valueDate"] ?? e["valueString"]))
            .FirstOrDefault();
}
