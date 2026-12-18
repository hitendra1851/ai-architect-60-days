using Microsoft.Agents.AI;
using PaAgent.Mcp;

namespace PaAgent.Workflow;

/// <summary>
/// The comparison: one free agent with all eight tools, the whole job and permission to DENY. Code trusts its
/// answer as given: no citation check, no rule evaluation. This is what many first prototypes look like.
/// </summary>
public sealed class SingleAgent(McpServers servers, Func<AIAgent> agentFactory, string payerName)
{
    public async Task<PaResult> RunAsync(string orderId, CancellationToken ct)
    {
        var r = new PaResult { Mode = "single-agent", OrderId = orderId };
        servers.Log.Actor = "agent";
        using var span = Tracing.Source.StartActivity("pa.single_agent");
        try
        {
            var response = await agentFactory().RunAsync(Prompts.SingleAgentTask(orderId), cancellationToken: ct);
            r.ModelOutput = response.Text;
        }
        catch (Exception ex) when (ex is not OperationCanceledException)
        {
            r.Error = ex.GetType().Name + ": " + ex.Message;
        }

        var a = JsonAnswer.Parse(r.ModelOutput);
        var order = servers.Log.Calls.FirstOrDefault(c => c.Tool == "get_order");
        if (order is not null && JsonAnswer.Parse(order.Result) is { } o)
        {
            r.PatientId = (string?)o["patient_id"];
            r.Code = (string?)o["code"];
            r.CodeDisplay = (string?)o["display"];
            r.DateOfService = (string?)o["date_of_service"];
        }
        if (a is null)
        {
            r.Decision = "PEND";
            r.PendReasons.Add("the agent's answer could not be read");
            return r;
        }
        r.Eligible = (bool?)a["eligible"];
        r.PaRequired = (bool?)a["pa_required"];
        r.PolicyId = (string?)a["policy_id"];
        r.PolicyVersion = a["policy_version"]?.ToString();
        r.Decision = ((string?)a["decision"] ?? "PEND").Trim().ToUpperInvariant();
        r.ReviewerSummary = (string?)a["reason"] ?? "";
        foreach (var item in a["criteria"] as System.Text.Json.Nodes.JsonArray ?? [])
        {
            var c = new CriterionResult
            {
                Id = (string?)item?["id"] ?? "",
                Status = ((string?)item?["status"] ?? "insufficient").ToLowerInvariant(),
                Rationale = (string?)item?["rationale"] ?? "",
            };
            c.Evidence.AddRange(JsonAnswer.Strings(item?["evidence_ids"]));
            r.Criteria.Add(c);
        }
        if (r.Decision != "APPROVE") r.PendReasons.Add(r.ReviewerSummary);
        if (r.Decision is "APPROVE" or "PEND" or "DENY") r.Packet = Packet.Build(r, payerName);
        span?.SetTag("pa.decision", r.Decision);
        return r;
    }
}
