using System.Text.Json.Nodes;

namespace FhirMcpServer.Fhir;

/// <summary>Offline source: the synthetic transaction bundle, held in memory. Search rules copy FHIR's defaults
/// (string search = case-insensitive "starts with").</summary>
public sealed class FixtureFhirSource(List<JsonObject> resources) : IFhirSource
{
    public string Description => "bundled synthetic data";

    public static FixtureFhirSource Load(string path)
    {
        var bundle = JsonNode.Parse(File.ReadAllText(path))!.AsObject();
        var list = bundle["entry"]!.AsArray().Select(e => e!["resource"]!.AsObject()).ToList();
        return new FixtureFhirSource(list);
    }

    private IEnumerable<JsonObject> OfType(string type) =>
        resources.Where(r => (string?)r["resourceType"] == type);

    public Task<IReadOnlyList<JsonObject>> SearchPatientsAsync(string family, string? given, string? birthDate, CancellationToken ct)
    {
        static bool Starts(string? value, string prefix) =>
            value is not null && value.StartsWith(prefix.Trim(), StringComparison.OrdinalIgnoreCase);

        var hits = OfType("Patient").Where(p =>
        {
            var names = p["name"]?.AsArray().Select(n => n!.AsObject()).ToList() ?? [];
            var familyOk = names.Any(n => Starts((string?)n["family"], family));
            var givenOk = string.IsNullOrWhiteSpace(given) ||
                          names.Any(n => n["given"]?.AsArray().Any(g => Starts((string?)g, given)) == true);
            var dobOk = string.IsNullOrWhiteSpace(birthDate) || (string?)p["birthDate"] == birthDate.Trim();
            return familyOk && givenOk && dobOk;
        });
        return Task.FromResult<IReadOnlyList<JsonObject>>(hits.Select(Clone).ToList());
    }

    public Task<JsonObject?> ReadPatientAsync(string id, CancellationToken ct) =>
        Task.FromResult(OfType("Patient").Where(p => (string?)p["id"] == id).Select(Clone).FirstOrDefault());

    public Task<IReadOnlyList<JsonObject>> ConditionsForAsync(string patientId, CancellationToken ct) =>
        Task.FromResult<IReadOnlyList<JsonObject>>(BySubject("Condition", patientId));

    public Task<IReadOnlyList<JsonObject>> MedicationRequestsForAsync(string patientId, CancellationToken ct) =>
        Task.FromResult<IReadOnlyList<JsonObject>>(BySubject("MedicationRequest", patientId));

    private List<JsonObject> BySubject(string type, string patientId) =>
        OfType(type).Where(r => (string?)r["subject"]?["reference"] == $"Patient/{patientId}").Select(Clone).ToList();

    private static JsonObject Clone(JsonObject o) => o.DeepClone().AsObject();
}
