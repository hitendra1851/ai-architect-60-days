using System.Text.Json;
using System.Text.Json.Serialization;

namespace PaMcpServer.Data;

/// <summary>
/// The health plan's side: members, the list of codes that need prior auth per plan, and coverage policies.
/// Policies are VERSIONED. The version that applies is the one in effect on the date of service, not today's.
/// Real payers publish these as medical policies or as Da Vinci CRD/DTR rules; here they are one JSON file.
/// </summary>
public sealed class PayerStore
{
    [JsonPropertyName("payer")] public string Payer { get; set; } = "";
    [JsonPropertyName("plans")] public Dictionary<string, string> Plans { get; set; } = [];
    [JsonPropertyName("members")] public List<Member> Members { get; set; } = [];
    [JsonPropertyName("pa_requirements")] public List<PaRequirement> PaRequirements { get; set; } = [];
    [JsonPropertyName("policies")] public List<Policy> Policies { get; set; } = [];

    public static PayerStore Load(string path) =>
        JsonSerializer.Deserialize<PayerStore>(File.ReadAllText(path)) ?? throw new InvalidOperationException($"Could not read {path}");
}

public sealed class Member
{
    [JsonPropertyName("member_id")] public string MemberId { get; set; } = "";
    [JsonPropertyName("coverage_id")] public string CoverageId { get; set; } = "";
    [JsonPropertyName("plan_id")] public string PlanId { get; set; } = "";
    [JsonPropertyName("start")] public string Start { get; set; } = "";
    [JsonPropertyName("end")] public string? End { get; set; }
    [JsonPropertyName("status")] public string Status { get; set; } = "";
}

public sealed class PaRequirement
{
    [JsonPropertyName("plan_id")] public string PlanId { get; set; } = "";
    [JsonPropertyName("code")] public string Code { get; set; } = "";
    [JsonPropertyName("policy_id")] public string PolicyId { get; set; } = "";
}

public sealed class Policy
{
    [JsonPropertyName("policy_id")] public string PolicyId { get; set; } = "";
    [JsonPropertyName("title")] public string Title { get; set; } = "";
    [JsonPropertyName("versions")] public List<PolicyVersion> Versions { get; set; } = [];
}

public sealed class PolicyVersion
{
    [JsonPropertyName("version")] public string Version { get; set; } = "";
    [JsonPropertyName("effective_from")] public string EffectiveFrom { get; set; } = "";
    [JsonPropertyName("effective_to")] public string? EffectiveTo { get; set; }
    [JsonPropertyName("rule")] public string Rule { get; set; } = "";
    [JsonPropertyName("change_note")] public string? ChangeNote { get; set; }
    [JsonPropertyName("criteria")] public List<Criterion> Criteria { get; set; } = [];
}

public sealed class Criterion
{
    [JsonPropertyName("id")] public string Id { get; set; } = "";
    [JsonPropertyName("text")] public string Text { get; set; } = "";
}
