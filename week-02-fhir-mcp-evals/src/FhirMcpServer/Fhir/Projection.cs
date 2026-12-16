using System.Text.Json.Nodes;

namespace FhirMcpServer.Fhir;

/// <summary>
/// The "minimum necessary" view. Each tool returns only the fields its job needs.
/// No address, phone, email, SSN or free-text notes ever leave the server in normal mode.
/// That keeps PHI out of prompts and traces, cuts tokens, and removes a prompt-injection path (notes are free text).
/// </summary>
public static class Projection
{
    private static readonly string[] ActiveClinical = ["active", "recurrence", "relapse"];
    private static readonly string[] NeverReturn = ["entered-in-error", "refuted"];

    public static JsonObject Patient(JsonObject p)
    {
        var name = p["name"]?.AsArray().FirstOrDefault()?.AsObject();
        var given = string.Join(" ", name?["given"]?.AsArray().Select(g => (string?)g) ?? []);
        return new JsonObject
        {
            ["patient_id"] = (string?)p["id"],
            ["name"] = $"{given} {(string?)name?["family"]}".Trim(),
            ["birth_date"] = (string?)p["birthDate"],
            ["gender"] = (string?)p["gender"],
        };
    }

    public static IEnumerable<JsonObject> Conditions(IEnumerable<JsonObject> conditions, bool includeResolved) =>
        conditions
            .Where(c => !NeverReturn.Contains(Code(c["verificationStatus"])))
            .Where(c => includeResolved || ActiveClinical.Contains(Code(c["clinicalStatus"])))
            .Select(c =>
            {
                var o = new JsonObject
                {
                    ["condition"] = Display(c["code"]),
                    ["snomed"] = Coding(c["code"], "http://snomed.info/sct"),
                    ["clinical_status"] = Code(c["clinicalStatus"]),
                    ["onset_date"] = (string?)c["onsetDateTime"],
                };
                if ((string?)c["abatementDateTime"] is { } resolved) o["resolved_date"] = resolved;
                return o;
            });

    public static IEnumerable<JsonObject> Medications(IEnumerable<JsonObject> requests, bool includeInactive) =>
        requests
            .Where(m => (string?)m["status"] != "entered-in-error")
            .Where(m => includeInactive || (string?)m["status"] == "active")
            .Select(m => new JsonObject
            {
                ["medication"] = Display(m["medicationCodeableConcept"]),
                ["rxnorm"] = Coding(m["medicationCodeableConcept"], "http://www.nlm.nih.gov/research/umls/rxnorm"),
                ["dosage"] = string.Join("; ", m["dosageInstruction"]?.AsArray().Select(d => (string?)d?["text"]) ?? []),
                ["status"] = (string?)m["status"],
                ["prescribed_on"] = (string?)m["authoredOn"],
            });

    private static string? Code(JsonNode? concept) => (string?)concept?["coding"]?.AsArray().FirstOrDefault()?["code"];

    private static string? Display(JsonNode? concept) =>
        (string?)concept?["text"] ?? (string?)concept?["coding"]?.AsArray().FirstOrDefault()?["display"];

    private static string? Coding(JsonNode? concept, string system) =>
        (string?)concept?["coding"]?.AsArray().FirstOrDefault(c => (string?)c?["system"] == system)?["code"];
}
