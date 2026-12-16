using System.Net.Http.Headers;
using System.Text;
using System.Text.Json.Nodes;
using FhirAgent.Mcp;

namespace FhirAgent;

/// <summary>
/// Loads the synthetic bundle into a FHIR R4 server as one transaction. Every entry is a PUT with a fixed id
/// (Patient/w2-p01 and so on), so running it twice updates instead of duplicating.
/// Public sandboxes are shared and wiped from time to time: anyone can read what you put there, so only ever load
/// synthetic data, and re-seed if the ids stop resolving.
/// </summary>
public static class Seeder
{
    public static async Task<int> RunAsync(string baseUrl)
    {
        if (baseUrl == "fixtures")
        {
            Console.Error.WriteLine("seed needs a server: dotnet run -- seed --fhir http://localhost:8080/fhir");
            return 2;
        }
        var bundlePath = Path.Combine(FhirServer.ServerDirectory(), "data", "synthetic-bundle.json");
        var bundle = await File.ReadAllTextAsync(bundlePath);
        var count = JsonNode.Parse(bundle)!["entry"]!.AsArray().Count;

        using var http = new HttpClient { BaseAddress = new Uri(baseUrl.TrimEnd('/') + "/"), Timeout = TimeSpan.FromMinutes(2) };
        http.DefaultRequestHeaders.Accept.Add(new MediaTypeWithQualityHeaderValue("application/fhir+json"));

        Console.WriteLine($"Posting {count} synthetic resources to {http.BaseAddress} as one transaction...");
        using var response = await http.PostAsync("", new StringContent(bundle, Encoding.UTF8, "application/fhir+json"));
        var body = await response.Content.ReadAsStringAsync();
        if (!response.IsSuccessStatusCode)
        {
            Console.Error.WriteLine($"Server said {(int)response.StatusCode}: {body[..Math.Min(body.Length, 800)]}");
            return 1;
        }

        var results = JsonNode.Parse(body)?["entry"]?.AsArray()
            .Select(e => (string?)e?["response"]?["status"] ?? "?")
            .GroupBy(s => s.Split(' ')[0])
            .Select(g => $"{g.Count()} x {g.Key}") ?? [];
        Console.WriteLine($"Done: {string.Join(", ", results)} (201 = created, 200 = updated).");

        using var check = await http.GetAsync("Patient/w2-p01");
        Console.WriteLine(check.IsSuccessStatusCode
            ? "Check: Patient/w2-p01 reads back. Now run the eval with --fhir " + baseUrl
            : $"Check: Patient/w2-p01 did not read back ({(int)check.StatusCode}). The server may not allow client-assigned ids.");
        return check.IsSuccessStatusCode ? 0 : 1;
    }
}
