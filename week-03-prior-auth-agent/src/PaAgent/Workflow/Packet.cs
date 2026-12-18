using System.Text.Json.Nodes;

namespace PaAgent.Workflow;

/// <summary>
/// Drafts the review outcome in the shape Da Vinci PAS uses for a prior auth response: a FHIR ClaimResponse with
/// use = preauthorization. reviewAction uses the X12 306 codes PAS maps to: A1 certified (approved), A4 pended.
/// There is deliberately no code for "not certified": this agent cannot deny.
///
/// The packet is a DRAFT (status "draft"). Nothing in this project sends it anywhere: a nurse or doctor reviewer
/// signs it off first. It holds ids and codes only, never the member's name, address or phone.
/// </summary>
public static class Packet
{
    public static JsonObject Build(PaResult r, string payerName)
    {
        var approve = r.Decision == "APPROVE";
        var supporting = new JsonArray();
        var seq = 1;
        foreach (var c in r.Criteria)
        {
            foreach (var id in c.Evidence.Where(e => !c.InvalidEvidence.Contains(e)))
            {
                supporting.Add(new JsonObject
                {
                    ["sequence"] = seq++,
                    ["category"] = new JsonObject { ["text"] = $"{c.Id}: {c.Status}" },
                    ["valueReference"] = new JsonObject { ["reference"] = Reference(id, r) },
                });
            }
        }

        var response = new JsonObject
        {
            ["resourceType"] = "ClaimResponse",
            ["status"] = "draft",
            ["type"] = new JsonObject { ["text"] = r.Code?.StartsWith("RX-") == true ? "pharmacy" : "professional" },
            ["use"] = "preauthorization",
            ["patient"] = new JsonObject { ["reference"] = $"Patient/{r.PatientId}" },
            ["created"] = DateTime.UtcNow.ToString("yyyy-MM-dd"),
            ["insurer"] = new JsonObject { ["display"] = payerName },
            // In PAS this points at the Claim the provider submitted. Here the order id stands in for it.
            ["request"] = new JsonObject { ["identifier"] = new JsonObject { ["value"] = r.OrderId }, ["display"] = $"Prior auth request for order {r.OrderId}" },
            ["outcome"] = approve ? "complete" : "queued",
            ["disposition"] = approve
                ? $"Recommend approval: every criterion in {r.PolicyId} v{r.PolicyVersion} is met with cited evidence."
                : "Pended for clinical review: " + string.Join("; ", r.PendReasons),
            ["item"] = new JsonArray(new JsonObject
            {
                ["itemSequence"] = 1,
                ["productOrService"] = new JsonObject { ["coding"] = new JsonArray(new JsonObject { ["code"] = r.Code, ["display"] = r.CodeDisplay }) },
                ["servicedDate"] = r.DateOfService,
                ["reviewAction"] = new JsonObject
                {
                    ["code"] = new JsonObject
                    {
                        ["coding"] = new JsonArray(new JsonObject
                        {
                            ["system"] = "https://codesystem.x12.org/005010/306",
                            ["code"] = approve ? "A1" : "A4",
                            ["display"] = approve ? "Certified in total" : "Pended",
                        }),
                    },
                },
            }),
            ["supportingInfo"] = supporting,
            ["processNote"] = new JsonArray(new JsonObject
            {
                ["number"] = 1,
                ["type"] = "display",
                ["text"] = "Drafted by an AI reviewer. Needs sign-off by a clinical reviewer before it is sent.",
            }),
        };

        return new JsonObject
        {
            ["resourceType"] = "Bundle",
            ["type"] = "collection",
            ["entry"] = new JsonArray(new JsonObject { ["resource"] = response }),
            ["review"] = new JsonObject
            {
                ["policy"] = $"{r.PolicyId} v{r.PolicyVersion}",
                ["rule"] = r.Rule,
                ["rule_met"] = r.RuleMet,
                ["criteria"] = new JsonArray(r.Criteria.Select(c => (JsonNode)new JsonObject
                {
                    ["id"] = c.Id,
                    ["status"] = c.Status,
                    ["evidence"] = new JsonArray(c.Evidence.Select(e => (JsonNode)JsonValue.Create(e)!).ToArray()),
                    ["invalid_evidence"] = new JsonArray(c.InvalidEvidence.Select(e => (JsonNode)JsonValue.Create(e)!).ToArray()),
                    ["rationale"] = c.Rationale,
                }).ToArray()),
            },
        };
    }

    /// <summary>The synthetic ids say what they point at: w3-p01-c1 condition, -o1 lab, -m1 medication, -n1 note.</summary>
    private static string Reference(string id, PaResult r)
    {
        if (id == r.OrderId) return (r.Code?.StartsWith("RX-") == true ? "MedicationRequest/" : "ServiceRequest/") + id;
        var parts = id.Split('-');
        var kind = parts.Length >= 3 && parts[^1].Length > 1 ? parts[^1][0] : '?';
        return kind switch
        {
            'c' => $"Condition/{id}",
            'o' => $"Observation/{id}",
            'm' => $"MedicationRequest/{id}",
            'n' => $"DocumentReference/{id}",
            _ => id,
        };
    }
}
