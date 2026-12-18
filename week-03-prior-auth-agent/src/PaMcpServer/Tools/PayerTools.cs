using System.ComponentModel;
using System.Text.Json.Nodes;
using Microsoft.Extensions.Logging;
using ModelContextProtocol.Server;
using PaMcpServer.Data;
using static PaMcpServer.Tools.ToolHelpers;

namespace PaMcpServer.Tools;

/// <summary>
/// Payer-side tools. In the workflow these are called by CODE, not by the model: eligibility, "does this need prior
/// auth?" and "which policy version applies?" are lookups with one right answer, so there is nothing for a model to
/// decide. Only the single-agent comparison mode hands them to the model.
/// </summary>
[McpServerToolType]
public sealed class PayerTools(PayerStore payer, ILogger<PayerTools> log)
{
    [McpServerTool(Name = "check_eligibility", ReadOnly = true, Idempotent = true, OpenWorld = false)]
    [Description("Check whether a member's coverage is active on the date of service. Returns eligible, plan_id and the " +
                 "coverage period.")]
    public string CheckEligibility(
        [Description("The member_id from the order, for example 'NW100001'.")] string member_id,
        [Description("Date of service, YYYY-MM-DD.")] string date_of_service)
    {
        if (!ValidId(member_id)) return Error("member_id must look like 'NW100001'.");
        if (!TryDate(date_of_service, out var dos)) return Error("date_of_service must be YYYY-MM-DD.");
        var m = payer.Members.FirstOrDefault(x => x.MemberId == member_id);
        if (m is null) return Error($"No member '{member_id}'.");

        TryDate(m.Start, out var start);
        var ended = TryDate(m.End, out var end) && dos > end;
        var eligible = dos >= start && !ended && m.Status == "active";
        var result = new JsonObject
        {
            ["member_id"] = member_id,
            ["eligible"] = eligible,
            ["plan_id"] = m.PlanId,
            ["plan_name"] = payer.Plans.GetValueOrDefault(m.PlanId),
            ["coverage_start"] = m.Start,
            ["coverage_end"] = m.End,
            ["reason"] = eligible ? "coverage active on date of service" : ended ? $"coverage ended {m.End}" : $"coverage status {m.Status}",
        };
        log.LogInformation("tool=check_eligibility member={Id} dos={Dos} eligible={E}", member_id, date_of_service, eligible);
        return result.ToJsonString(Compact);
    }

    [McpServerTool(Name = "get_pa_requirement", ReadOnly = true, Idempotent = true, OpenWorld = false)]
    [Description("Ask whether a drug or procedure code needs prior authorization under a plan, and if so which policy applies.")]
    public string GetPaRequirement(
        [Description("plan_id from check_eligibility, for example 'NW-MA-GOLD'.")] string plan_id,
        [Description("The drug or procedure code from the order.")] string code)
    {
        if (!payer.Plans.ContainsKey(plan_id ?? "")) return Error($"Unknown plan_id '{plan_id}'.");
        var req = payer.PaRequirements.FirstOrDefault(r => r.PlanId == plan_id && r.Code == code?.Trim());
        log.LogInformation("tool=get_pa_requirement plan={Plan} code={Code} required={R}", plan_id, code, req is not null);
        return new JsonObject
        {
            ["plan_id"] = plan_id,
            ["code"] = code,
            ["pa_required"] = req is not null,
            ["policy_id"] = req?.PolicyId,
        }.ToJsonString(Compact);
    }

    [McpServerTool(Name = "get_policy", ReadOnly = true, Idempotent = true, OpenWorld = false)]
    [Description("Get the coverage policy criteria that apply on the date of service. Policies change over time; this " +
                 "returns the version in effect on date_of_service, its criteria (each with an id) and the rule that " +
                 "combines them.")]
    public string GetPolicy(
        [Description("policy_id from get_pa_requirement, for example 'POL-GLP1-T2D'.")] string policy_id,
        [Description("Date of service, YYYY-MM-DD. Required: the version depends on it.")] string date_of_service)
    {
        var p = payer.Policies.FirstOrDefault(x => x.PolicyId == policy_id);
        if (p is null) return Error($"No policy '{policy_id}'.");
        if (!TryDate(date_of_service, out var dos)) return Error("date_of_service must be YYYY-MM-DD.");
        var v = p.Versions.FirstOrDefault(x =>
            TryDate(x.EffectiveFrom, out var from) && dos >= from &&
            (x.EffectiveTo is null || (TryDate(x.EffectiveTo, out var to) && dos <= to)));
        if (v is null) return Error($"No version of {policy_id} is in effect on {date_of_service}.");

        log.LogInformation("tool=get_policy policy={Id} dos={Dos} version={V}", policy_id, date_of_service, v.Version);
        return new JsonObject
        {
            ["policy_id"] = p.PolicyId,
            ["title"] = p.Title,
            ["version"] = v.Version,
            ["effective_from"] = v.EffectiveFrom,
            ["effective_to"] = v.EffectiveTo,
            ["rule"] = v.Rule,
            ["change_note"] = v.ChangeNote,
            ["criteria"] = new JsonArray(v.Criteria.Select(c => (JsonNode)new JsonObject { ["id"] = c.Id, ["text"] = c.Text }).ToArray()),
        }.ToJsonString(Compact);
    }
}
