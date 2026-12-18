using System.Text.Json.Nodes;

namespace PaAgent.Workflow;

/// <summary>One policy criterion after review. Status is met, not_met or insufficient.</summary>
public sealed class CriterionResult
{
    public string Id { get; init; } = "";
    public string Text { get; init; } = "";
    public string Status { get; set; } = "insufficient";
    public List<string> Evidence { get; init; } = [];
    public string Rationale { get; set; } = "";
    /// <summary>Citations that did not appear in any tool result. The workflow downgrades a "met" that rests on these.</summary>
    public List<string> InvalidEvidence { get; } = [];
    public bool Downgraded { get; set; }
}

/// <summary>Everything one prior auth review produced, whichever mode made it.</summary>
public sealed class PaResult
{
    public string Mode { get; init; } = "workflow";
    public string OrderId { get; init; } = "";
    public string? PatientId { get; set; }
    public string? Code { get; set; }
    public string? CodeDisplay { get; set; }
    public string? DateOfService { get; set; }
    public string? PrescriberSpecialty { get; set; }
    public string? MemberId { get; set; }
    public bool? Eligible { get; set; }
    public string? PlanId { get; set; }
    public bool? PaRequired { get; set; }
    public string? PolicyId { get; set; }
    public string? PolicyVersion { get; set; }
    public string? Rule { get; set; }
    public List<CriterionResult> Criteria { get; } = [];
    public bool? RuleMet { get; set; }

    /// <summary>APPROVE, PEND or NOT_REQUIRED in workflow mode. The single agent may also say DENY.</summary>
    public string Decision { get; set; } = "PEND";
    public List<string> PendReasons { get; } = [];
    public string ReviewerSummary { get; set; } = "";
    public string ModelOutput { get; set; } = "";
    public JsonObject? Packet { get; set; }
    public string? Error { get; set; }
}
