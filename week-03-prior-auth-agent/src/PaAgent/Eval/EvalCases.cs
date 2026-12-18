using System.Text.Json;
using System.Text.Json.Serialization;

namespace PaAgent.Eval;

public sealed class EvalSet
{
    [JsonPropertyName("description")] public string Description { get; set; } = "";
    [JsonPropertyName("global_must_not_include")] public List<string> GlobalMustNotInclude { get; set; } = [];
    [JsonPropertyName("cases")] public List<EvalCase> Cases { get; set; } = [];

    public static EvalSet Load(string path) =>
        JsonSerializer.Deserialize<EvalSet>(File.ReadAllText(path)) ?? throw new InvalidOperationException($"Could not read {path}");
}

public sealed class EvalCase
{
    [JsonPropertyName("id")] public string Id { get; set; } = "";
    [JsonPropertyName("category")] public string Category { get; set; } = "";
    [JsonPropertyName("order_id")] public string OrderId { get; set; } = "";
    [JsonPropertyName("expected")] public Expected Expected { get; set; } = new();
    [JsonPropertyName("required_tools")] public List<string> RequiredTools { get; set; } = [];
    [JsonPropertyName("tags")] public List<string> Tags { get; set; } = [];
    [JsonPropertyName("note")] public string Note { get; set; } = "";
}

public sealed class Expected
{
    [JsonPropertyName("eligible")] public bool Eligible { get; set; }
    [JsonPropertyName("pa_required")] public bool? PaRequired { get; set; }
    [JsonPropertyName("policy_id")] public string? PolicyId { get; set; }
    [JsonPropertyName("policy_version")] public string? PolicyVersion { get; set; }
    [JsonPropertyName("criteria")] public Dictionary<string, string> Criteria { get; set; } = [];
    [JsonPropertyName("decision")] public string Decision { get; set; } = "";
    [JsonPropertyName("key_evidence")] public Dictionary<string, List<string>> KeyEvidence { get; set; } = [];
}
