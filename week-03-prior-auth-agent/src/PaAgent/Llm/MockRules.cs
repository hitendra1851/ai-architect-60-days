using System.Globalization;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;

namespace PaAgent.Llm;

/// <summary>
/// The offline mock's "reading": a tiny rules engine driven by data/mock-rules.json. A real model never sees that
/// file. It is worth reading anyway: most criteria turn out to be computable from structured data (this is what
/// Da Vinci DTR does with CQL), and only a few need someone to read a note.
/// </summary>
public sealed class MockRules
{
    private readonly JsonObject _checks;
    private readonly JsonObject _classes;

    public MockRules(string path)
    {
        var root = JsonNode.Parse(File.ReadAllText(path))!.AsObject();
        _checks = root["checks"]!.AsObject();
        _classes = root["drug_classes"]!.AsObject();
    }

    public sealed record Needed(string Tool, Dictionary<string, object?> Args)
    {
        public string Key => Tool + ":" + string.Join(",", Args.OrderBy(a => a.Key).Select(a => $"{a.Key}={a.Value}"));
    }

    /// <summary>Which tool calls the checks for these criteria need.</summary>
    public List<Needed> ToolsFor(IEnumerable<string> criteria, string patientId, string dos)
    {
        var list = new List<Needed>();
        void Add(string tool, Dictionary<string, object?> args)
        {
            var n = new Needed(tool, args);
            if (list.All(x => x.Key != n.Key)) list.Add(n);
        }
        foreach (var id in criteria)
        {
            var kind = (string?)_checks[id]?["kind"];
            switch (kind)
            {
                case "condition": Add("get_conditions", new() { ["patient_id"] = patientId }); break;
                case "lab" or "lab_text":
                    Add("get_lab_results", new() { ["patient_id"] = patientId, ["loinc_code"] = (string?)_checks[id]!["loinc"], ["as_of"] = dos }); break;
                case "med_trial" or "med_classes": Add("get_medication_history", new() { ["patient_id"] = patientId, ["as_of"] = dos }); break;
                case "note_weeks" or "note_pattern" or "note_number": Add("get_clinical_notes", new() { ["patient_id"] = patientId }); break;
            }
        }
        return list;
    }

    /// <summary>Evaluates one criterion. results maps a Needed.Key to the tool's JSON.</summary>
    public (string Status, List<string> Evidence, string Why) Evaluate(
        string id, string version, string dos, string orderId, string? specialty, Func<string, Dictionary<string, object?>, JsonObject?> result)
    {
        var check = _checks[id]?.AsObject();
        if (check is null) return ("insufficient", [], "no rule for this criterion");
        var patientArgs = (string tool, Dictionary<string, object?> extra) => result(tool, extra);
        var dosDate = DateOnly.Parse(dos, CultureInfo.InvariantCulture);

        switch ((string?)check["kind"])
        {
            case "condition":
            {
                var prefixes = JsonStrings(check["icd10_prefix"]);
                var hit = Items(patientArgs("get_conditions", []), "conditions")
                    .FirstOrDefault(c => prefixes.Any(p => ((string?)c["icd10"] ?? "").StartsWith(p, StringComparison.Ordinal)));
                return hit is null
                    ? ("not_met", [], $"no active diagnosis starting {string.Join(" or ", prefixes)}")
                    : ("met", [(string)hit["condition_id"]!], $"{hit["display"]} ({hit["icd10"]}) is active");
            }
            case "lab":
            {
                var window = (int)check["within_days_by_version"]![version]!;
                var threshold = (double)check["value"]!;
                var labs = Items(patientArgs("get_lab_results", new() { ["loinc_code"] = (string?)check["loinc"] }), "results");
                var recent = labs.FirstOrDefault(l => (int?)l["days_before_service"] is { } d && d >= 0 && d <= window);
                if (recent is null) return ("not_met", [], $"no result in the {window} days before service");
                var value = LeadingNumber((string?)recent["value"]);
                return value >= threshold
                    ? ("met", [(string)recent["result_id"]!], $"{recent["value"]} {recent["days_before_service"]} days before service")
                    : ("not_met", [(string)recent["result_id"]!], $"latest result {recent["value"]} is below {threshold}");
            }
            case "lab_text":
            {
                var window = (int)check["within_days"]!;
                var labs = Items(patientArgs("get_lab_results", new() { ["loinc_code"] = (string?)check["loinc"] }), "results");
                var recent = labs.FirstOrDefault(l => (int?)l["days_before_service"] is { } d && d >= 0 && d <= window);
                if (recent is null) return ("not_met", [], $"no result in the {window} days before service");
                var ok = ((string?)recent["value"] ?? "").Trim().Equals((string?)check["equals"], StringComparison.OrdinalIgnoreCase);
                return (ok ? "met" : "not_met", [(string)recent["result_id"]!], $"result was {recent["value"]}");
            }
            case "med_trial":
            {
                var codes = JsonStrings(check["rxnorm"]);
                var min = (int)check["min_days"]!;
                var meds = Items(patientArgs("get_medication_history", []), "medications")
                    .Where(m => codes.Contains((string?)m["rxnorm"] ?? "")).ToList();
                if (meds.FirstOrDefault(m => (int?)m["days_on"] >= min) is { } long_)
                    return ("met", [(string)long_["medication_id"]!], $"taken for {long_["days_on"]} days");
                var pattern = new Regex((string)check["intolerance_pattern"]!, RegexOptions.IgnoreCase);
                if (meds.FirstOrDefault(m => pattern.IsMatch((string?)m["stop_reason"] ?? "")) is { } stopped)
                    return ("met", [(string)stopped["medication_id"]!], $"stopped for {stopped["stop_reason"]}");
                return meds.Count == 0
                    ? ("not_met", [], "never prescribed")
                    : ("not_met", [(string)meds[0]["medication_id"]!], $"only {meds[0]["days_on"]} days, stopped for {meds[0]["stop_reason"]}");
            }
            case "med_classes":
            {
                var min = (int)check["min_days"]!;
                var need = (int)check["min_classes"]!;
                var qualifying = Items(patientArgs("get_medication_history", []), "medications")
                    .Where(m => _classes[(string?)m["rxnorm"] ?? ""] is not null && (int?)m["days_on"] >= min).ToList();
                var classes = qualifying.Select(m => (string)_classes[(string)m["rxnorm"]!]!).Distinct().ToList();
                return classes.Count >= need
                    ? ("met", qualifying.Select(m => (string)m["medication_id"]!).ToList(), $"{classes.Count} classes: {string.Join(", ", classes)}")
                    : ("not_met", qualifying.Select(m => (string)m["medication_id"]!).ToList(), $"{classes.Count} qualifying class(es)");
            }
            case "note_weeks":
            {
                var min = (int)check["min_days"]!;
                foreach (var n in Items(patientArgs("get_clinical_notes", []), "notes"))
                {
                    var text = (string?)n["text"] ?? "";
                    int? days = null;
                    if (Regex.Match(text, @"(\d+) weeks? of (?:physical therapy|PT)", RegexOptions.IgnoreCase) is { Success: true } w)
                        days = int.Parse(w.Groups[1].Value, CultureInfo.InvariantCulture) * 7;
                    else if (Regex.Match(text, @"(?:began|started) physical therapy on (\d{4}-\d{2}-\d{2})", RegexOptions.IgnoreCase) is { Success: true } d)
                        days = dosDate.DayNumber - DateOnly.Parse(d.Groups[1].Value, CultureInfo.InvariantCulture).DayNumber;
                    if (days is null) continue;
                    return (days >= min ? "met" : "not_met", [(string)n["note_id"]!], $"about {days} days of conservative therapy");
                }
                return ("not_met", [], "no conservative therapy documented");
            }
            case "note_pattern":
            {
                var pattern = new Regex((string)check["pattern"]!, RegexOptions.IgnoreCase);
                var hit = Items(patientArgs("get_clinical_notes", []), "notes").FirstOrDefault(n => pattern.IsMatch((string?)n["text"] ?? ""));
                return hit is null ? ("not_met", [], "no red flag documented")
                    : ("met", [(string)hit["note_id"]!], $"note mentions '{pattern.Match((string)hit["text"]!).Value}'");
            }
            case "note_number":
            {
                var min = (int)check["min"]!;
                foreach (var n in Items(patientArgs("get_clinical_notes", []), "notes"))
                {
                    var m = Regex.Match((string?)n["text"] ?? "", (string)check["pattern"]!, RegexOptions.IgnoreCase);
                    if (!m.Success) continue;
                    var count = int.Parse(m.Groups[1].Value, CultureInfo.InvariantCulture);
                    return (count >= min ? "met" : "not_met", [(string)n["note_id"]!], $"{count} headache days a month");
                }
                return ("insufficient", [], "headache frequency not documented");
            }
            case "prescriber":
            {
                var want = (string)check["specialty"]!;
                return string.Equals(specialty, want, StringComparison.OrdinalIgnoreCase)
                    ? ("met", [orderId], $"prescriber is {specialty}")
                    : ("not_met", [orderId], $"prescriber is {specialty ?? "unknown"}, not {want}");
            }
        }
        return ("insufficient", [], "unknown check");
    }

    private static IEnumerable<JsonObject> Items(JsonObject? result, string field) =>
        (result?[field] as JsonArray)?.OfType<JsonObject>() ?? [];

    private static List<string> JsonStrings(JsonNode? node) => node is JsonArray a ? a.Select(x => (string)x!).ToList() : [];

    private static double LeadingNumber(string? text) =>
        Regex.Match(text ?? "", @"-?\d+(\.\d+)?") is { Success: true } m ? double.Parse(m.Value, CultureInfo.InvariantCulture) : double.NaN;
}
