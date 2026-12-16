using System.Text.Json.Nodes;

namespace FhirMcpServer.Fhir;

/// <summary>Where FHIR resources come from. Tools never talk to a server directly; they go through this.</summary>
public interface IFhirSource
{
    string Description { get; }
    Task<IReadOnlyList<JsonObject>> SearchPatientsAsync(string family, string? given, string? birthDate, CancellationToken ct);
    Task<JsonObject?> ReadPatientAsync(string id, CancellationToken ct);
    Task<IReadOnlyList<JsonObject>> ConditionsForAsync(string patientId, CancellationToken ct);
    Task<IReadOnlyList<JsonObject>> MedicationRequestsForAsync(string patientId, CancellationToken ct);
}

public static class Dataset
{
    /// <summary>Every synthetic resource carries this identifier system or tag. Tools only ever return resources in it,
    /// so on a shared public sandbox you never pick up someone else's test patients.</summary>
    public const string System = "urn:ai-architect-60-days:week2";

    public static bool IsOurs(JsonObject resource) =>
        (resource["identifier"] as JsonArray)?.Any(i => (string?)i?["system"] == System) == true ||
        (resource["meta"]?["tag"] as JsonArray)?.Any(t => (string?)t?["system"] == System) == true;
}
