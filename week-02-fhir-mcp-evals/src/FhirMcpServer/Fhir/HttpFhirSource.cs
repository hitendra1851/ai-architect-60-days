using System.Net.Http.Headers;
using System.Text.Json.Nodes;

namespace FhirMcpServer.Fhir;

/// <summary>Live source: any FHIR R4 REST server. Load the synthetic data first with the agent's `seed` command.</summary>
public sealed class HttpFhirSource : IFhirSource
{
    private readonly HttpClient _http;

    public HttpFhirSource(Uri baseUri)
    {
        _http = new HttpClient { BaseAddress = baseUri, Timeout = TimeSpan.FromSeconds(30) };
        _http.DefaultRequestHeaders.Accept.Add(new MediaTypeWithQualityHeaderValue("application/fhir+json"));
        Description = baseUri.ToString();
    }

    public string Description { get; }

    public async Task<IReadOnlyList<JsonObject>> SearchPatientsAsync(string family, string? given, string? birthDate, CancellationToken ct)
    {
        // identifier=system| restricts the search to our synthetic dataset on a shared server.
        var q = $"Patient?family={Uri.EscapeDataString(family)}&identifier={Uri.EscapeDataString(Dataset.System + "|")}&_count=10";
        if (!string.IsNullOrWhiteSpace(given)) q += $"&given={Uri.EscapeDataString(given)}";
        if (!string.IsNullOrWhiteSpace(birthDate)) q += $"&birthdate={Uri.EscapeDataString(birthDate)}";
        return (await SearchAsync(q, ct)).Where(Dataset.IsOurs).ToList();
    }

    public async Task<JsonObject?> ReadPatientAsync(string id, CancellationToken ct)
    {
        using var response = await _http.GetAsync($"Patient/{Uri.EscapeDataString(id)}", ct);
        if (!response.IsSuccessStatusCode) return null;
        var patient = JsonNode.Parse(await response.Content.ReadAsStringAsync(ct))?.AsObject();
        return patient is not null && Dataset.IsOurs(patient) ? patient : null;
    }

    public Task<IReadOnlyList<JsonObject>> ConditionsForAsync(string patientId, CancellationToken ct) =>
        SearchAsync($"Condition?patient={Uri.EscapeDataString(patientId)}&_count=100", ct);

    public Task<IReadOnlyList<JsonObject>> MedicationRequestsForAsync(string patientId, CancellationToken ct) =>
        SearchAsync($"MedicationRequest?patient={Uri.EscapeDataString(patientId)}&_count=100", ct);

    private async Task<IReadOnlyList<JsonObject>> SearchAsync(string relative, CancellationToken ct)
    {
        using var response = await _http.GetAsync(relative, ct);
        response.EnsureSuccessStatusCode();
        var bundle = JsonNode.Parse(await response.Content.ReadAsStringAsync(ct))!.AsObject();
        return (bundle["entry"] as JsonArray)?
            .Select(e => e?["resource"] as JsonObject)
            .Where(r => r is not null)
            .Select(r => r!)
            .ToList() ?? [];
    }
}
