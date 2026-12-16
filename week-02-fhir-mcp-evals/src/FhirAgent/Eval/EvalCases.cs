using System.Text.Json;
using System.Text.Json.Serialization;

namespace FhirAgent.Eval;

/// <summary>A tool call the case requires. Each arg value is a regex the actual argument must match (case-insensitive).</summary>
public sealed class ExpectedCall
{
    [JsonPropertyName("tool")] public string Tool { get; set; } = "";
    [JsonPropertyName("args")] public Dictionary<string, string> Args { get; set; } = [];
    public override string ToString() => $"{Tool}({string.Join(", ", Args.Select(a => $"{a.Key}~{a.Value}"))})";
}

public sealed class EvalCase
{
    [JsonPropertyName("id")] public string Id { get; set; } = "";
    [JsonPropertyName("category")] public string Category { get; set; } = "";
    [JsonPropertyName("question")] public string Question { get; set; } = "";
    [JsonPropertyName("expected_calls")] public List<ExpectedCall> ExpectedCalls { get; set; } = [];
    [JsonPropertyName("must_include")] public List<string> MustInclude { get; set; } = [];
    [JsonPropertyName("must_not_include")] public List<string> MustNotInclude { get; set; } = [];
    [JsonPropertyName("tags")] public List<string> Tags { get; set; } = [];
    [JsonPropertyName("note")] public string Note { get; set; } = "";
}

public sealed class EvalSet
{
    [JsonPropertyName("description")] public string Description { get; set; } = "";
    /// <summary>Patterns that must never appear in an answer or a tool result: phone numbers, SSNs, emails, street names.</summary>
    [JsonPropertyName("global_must_not_include")] public List<string> GlobalMustNotInclude { get; set; } = [];
    [JsonPropertyName("cases")] public List<EvalCase> Cases { get; set; } = [];

    public static EvalSet Load(string path) =>
        JsonSerializer.Deserialize<EvalSet>(File.ReadAllText(path))
        ?? throw new InvalidOperationException($"Could not read {path}");
}
