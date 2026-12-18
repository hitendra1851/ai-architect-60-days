using System.Diagnostics;
using System.Text.Json;
using System.Text.Json.Nodes;
using Microsoft.Agents.AI;
using PaAgent.Mcp;

namespace PaAgent.Workflow;

/// <summary>
/// The prior auth review as a FIXED workflow. Code owns the order of steps and every step that has one right
/// answer; the model is used at exactly one step, reading clinical records against criteria.
///
///   1 intake        code   read the order (patient, code, date of service, prescriber, member id)
///   2 eligibility   code   is coverage active on the date of service?            no  -> PEND
///   3 requirement   code   does this plan need prior auth for this code?          no  -> NOT_REQUIRED
///   4 policy        code   which policy VERSION is in effect on the date of service?
///   5 review        MODEL  for each criterion: met / not_met / insufficient, with cited record ids
///   6 validate      code   every citation must be a real id from this case's tool results, else downgrade
///   7 decide        code   evaluate the policy rule (AND/OR) -> APPROVE, otherwise PEND. There is no DENY.
///   8 packet        code   draft a PAS-shaped ClaimResponse for a clinical reviewer to sign off
/// </summary>
public sealed class PaWorkflow(McpServers servers, Func<AIAgent> reviewerFactory, string payerName)
{
    public async Task<PaResult> RunAsync(string orderId, CancellationToken ct)
    {
        var r = new PaResult { Mode = "workflow", OrderId = orderId };
        servers.Log.Actor = "workflow";

        // 1 intake
        using (Step("pa.intake"))
        {
            var order = await servers.CallAsync("get_order", new() { ["order_id"] = orderId }, ct);
            if (order["error"] is not null) return Pend(r, "order could not be read: " + order["error"]);
            r.PatientId = (string?)order["patient_id"];
            r.Code = (string?)order["code"];
            r.CodeDisplay = (string?)order["display"];
            r.DateOfService = (string?)order["date_of_service"];
            r.PrescriberSpecialty = (string?)order["prescriber_specialty"];
            r.MemberId = (string?)order["member_id"];
        }

        // 2 eligibility
        using (var span = Step("pa.eligibility"))
        {
            var e = await servers.CallAsync("check_eligibility",
                new() { ["member_id"] = r.MemberId, ["date_of_service"] = r.DateOfService }, ct);
            r.Eligible = (bool?)e["eligible"] ?? false;
            r.PlanId = (string?)e["plan_id"];
            span?.SetTag("pa.eligible", r.Eligible);
            if (r.Eligible != true) return Pend(r, $"eligibility: {(string?)e["reason"] ?? (string?)e["error"]}");
        }

        // 3 requirement
        using (var span = Step("pa.requirement"))
        {
            var q = await servers.CallAsync("get_pa_requirement", new() { ["plan_id"] = r.PlanId, ["code"] = r.Code }, ct);
            r.PaRequired = (bool?)q["pa_required"];
            r.PolicyId = (string?)q["policy_id"];
            span?.SetTag("pa.required", r.PaRequired);
            if (r.PaRequired == false)
            {
                r.Decision = "NOT_REQUIRED";
                return r;
            }
            if (r.PaRequired is null) return Pend(r, "requirement lookup failed: " + q["error"]);
        }

        // 4 policy version in effect on the date of service
        JsonObject policy;
        using (var span = Step("pa.policy"))
        {
            policy = await servers.CallAsync("get_policy",
                new() { ["policy_id"] = r.PolicyId, ["date_of_service"] = r.DateOfService }, ct);
            if (policy["error"] is not null) return Pend(r, "policy lookup failed: " + policy["error"]);
            r.PolicyVersion = (string?)policy["version"];
            r.Rule = (string?)policy["rule"];
            foreach (var c in policy["criteria"]!.AsArray())
                r.Criteria.Add(new CriterionResult { Id = (string)c!["id"]!, Text = (string)c["text"]! });
            span?.SetTag("pa.policy_version", r.PolicyVersion);
        }

        // 5 review: the one model step. It only gets the clinical tools.
        var reviewStart = servers.Log.Calls.Count;
        using (Step("pa.review"))
        {
            servers.Log.Actor = "reviewer";
            var task = new JsonObject
            {
                ["order_id"] = orderId,
                ["patient_id"] = r.PatientId,
                ["service"] = new JsonObject { ["code"] = r.Code, ["display"] = r.CodeDisplay },
                ["date_of_service"] = r.DateOfService,
                ["prescriber_specialty"] = r.PrescriberSpecialty,
                ["policy"] = new JsonObject { ["policy_id"] = r.PolicyId, ["version"] = r.PolicyVersion, ["title"] = (string?)policy["title"] },
                ["criteria"] = policy["criteria"]!.DeepClone(),
            };
            try
            {
                var response = await reviewerFactory().RunAsync(
                    Prompts.ReviewTask(task.ToJsonString(new JsonSerializerOptions { WriteIndented = true })), cancellationToken: ct);
                r.ModelOutput = response.Text;
            }
            catch (Exception ex) when (ex is not OperationCanceledException)
            {
                r.Error = ex.GetType().Name + ": " + ex.Message;
            }
            finally
            {
                servers.Log.Actor = "workflow";
            }
        }

        // 6 validate: parse, then check every citation against what the tools actually returned in this case.
        using (Step("pa.validate"))
        {
            var answer = JsonAnswer.Parse(r.ModelOutput);
            if (answer is null) r.PendReasons.Add("the reviewer's answer could not be read");
            r.ReviewerSummary = (string?)answer?["summary"] ?? "";
            var seen = string.Join("\n", servers.Log.Calls.Skip(reviewStart).Select(c => c.Result));
            foreach (var item in answer?["criteria"] as JsonArray ?? [])
            {
                var c = r.Criteria.FirstOrDefault(x => x.Id == (string?)item?["id"]);
                if (c is null) continue; // the model invented a criterion: ignore it
                var status = ((string?)item!["status"] ?? "").Trim().ToLowerInvariant();
                c.Status = status is "met" or "not_met" ? status : "insufficient";
                c.Rationale = (string?)item["rationale"] ?? "";
                c.Evidence.AddRange(JsonAnswer.Strings(item["evidence_ids"]));
                foreach (var id in c.Evidence)
                {
                    var real = id == orderId || seen.Contains($"\"{id}\"", StringComparison.Ordinal);
                    if (!real) c.InvalidEvidence.Add(id);
                }
                if (c.Status == "met" && c.Evidence.Count == c.InvalidEvidence.Count)
                {
                    c.Status = "insufficient";
                    c.Downgraded = true;
                }
            }
        }

        // 7 decide: code, never the model.
        using (var span = Step("pa.decide"))
        {
            var met = r.Criteria.Where(c => c.Status == "met").Select(c => c.Id).ToHashSet();
            r.RuleMet = RuleEvaluator.Evaluate(r.Rule ?? "", met);
            if (r.RuleMet == true && r.Error is null)
            {
                r.Decision = "APPROVE";
            }
            else
            {
                r.Decision = "PEND";
                if (r.Error is not null) r.PendReasons.Add("the review did not finish");
                foreach (var c in r.Criteria.Where(c => c.Status != "met"))
                    r.PendReasons.Add($"{c.Id} {c.Status.Replace('_', ' ')}" + (c.Downgraded ? " (its citations were not in the records)" : ""));
            }
            span?.SetTag("pa.decision", r.Decision);
        }

        // 8 packet
        r.Packet = Packet.Build(r, payerName);
        return r;
    }

    private PaResult Pend(PaResult r, string reason)
    {
        r.Decision = "PEND";
        r.PendReasons.Add(reason);
        return r;
    }

    private static Activity? Step(string name) => Tracing.Source.StartActivity(name);
}
