using System.Runtime.CompilerServices;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;
using FhirAgent.Mcp;
using Microsoft.Extensions.AI;

namespace FhirAgent.Llm;

/// <summary>
/// An offline stand-in for a real model, so the whole project (MCP server, tool loop, scorer, report, traces)
/// runs with no API key. It reads the question with simple rules, asks for tool calls the way a real model does
/// (FunctionCallContent), then writes an answer from the tool results. Token counts are fake (about 4 characters
/// per token). Use it to check the wiring. Its scores and costs say NOTHING about a real model.
/// </summary>
public sealed partial class MockChatClient : IChatClient
{
    private int _callId;

    public Task<ChatResponse> GetResponseAsync(
        IEnumerable<ChatMessage> messages, ChatOptions? options = null, CancellationToken cancellationToken = default)
    {
        var list = messages.ToList();
        var system = string.Join("\n", list.Where(m => m.Role == ChatRole.System).Select(m => m.Text)) + "\n" + (options?.Instructions ?? "");
        var question = list.FirstOrDefault(m => m.Role == ChatRole.User)?.Text ?? "";

        ChatMessage reply = RoleRegex().Match(system) is { Success: true } r && r.Groups[1].Value == "judge"
            ? new ChatMessage(ChatRole.Assistant, Judge(list.LastOrDefault(m => m.Role == ChatRole.User)?.Text ?? ""))
            : Assistant(question, list);

        var inputChars = list.Sum(m => m.Contents.Sum(ContentLength)) + (options?.Instructions?.Length ?? 0)
                         + (options?.Tools?.Sum(t => t.Description.Length + 200) ?? 0);
        var outputChars = reply.Contents.Sum(ContentLength);
        var response = new ChatResponse(reply)
        {
            ModelId = "mock",
            Usage = new UsageDetails
            {
                InputTokenCount = inputChars / 4,
                OutputTokenCount = Math.Max(1, outputChars / 4),
                TotalTokenCount = (inputChars + outputChars) / 4,
            },
        };
        return Task.FromResult(response);
    }

    public async IAsyncEnumerable<ChatResponseUpdate> GetStreamingResponseAsync(
        IEnumerable<ChatMessage> messages, ChatOptions? options = null,
        [EnumeratorCancellation] CancellationToken cancellationToken = default)
    {
        var response = await GetResponseAsync(messages, options, cancellationToken);
        foreach (var update in response.ToChatResponseUpdates()) yield return update;
    }

    public object? GetService(Type serviceType, object? serviceKey = null) =>
        serviceType.IsInstanceOfType(this) ? this : null;

    public void Dispose() { }

    // ---------------- the fake assistant ----------------

    private ChatMessage Assistant(string question, List<ChatMessage> history)
    {
        // Pair each earlier tool call with its result.
        var calls = history.SelectMany(m => m.Contents.OfType<FunctionCallContent>()).ToList();
        var results = history.SelectMany(m => m.Contents.OfType<FunctionResultContent>())
            .ToDictionary(r => r.CallId, r => ToolText.Of(r.Result));
        JsonObject? Result(string tool) =>
            calls.LastOrDefault(c => c.Name == tool) is { } c && results.TryGetValue(c.CallId, out var text)
                ? RawFhir.Flatten(JsonNode.Parse(text) as JsonObject)
                : null;

        var q = question.ToLowerInvariant();
        var wantsConditions = ConditionWords().IsMatch(q);
        var wantsMeds = MedicationWords().IsMatch(q);
        if (SummaryWords().IsMatch(q)) wantsConditions = wantsMeds = true;
        var past = PastWords().IsMatch(q);

        if (AllPatientsWords().IsMatch(q))
            return Say("I can't list every patient. I can look up one patient at a time; tell me which patient you need.");

        // Step 1: work out the patient id.
        string? patientId = IdRegex().Match(question) is { Success: true } idMatch ? idMatch.Value : null;
        string patientLabel = patientId ?? "";
        JsonObject? patient = null;
        if (patientId is null)
        {
            var name = FindName(question);
            if (name is null) return Say("Which patient do you mean? Please give a name or a patient ID.");

            var found = Result("find_patient");
            if (found is null)
            {
                var args = new Dictionary<string, object?> { ["family_name"] = name.Value.Family, ["given_name"] = name.Value.Given };
                if (DobRegex().Match(question) is { Success: true } dob) args["birth_date"] = dob.Value;
                return Call("find_patient", args);
            }

            var matches = found["matches"]!.AsArray();
            var label = $"{name.Value.Given} {name.Value.Family}";
            if (matches.Count == 0) return Say($"I could not find a patient named {label}.");
            if (matches.Count > 1)
                return Say($"I found {matches.Count} patients named {label} (born " +
                           string.Join(" and ", matches.Select(m => (string?)m!["birth_date"])) +
                           "). Which one do you mean? Please give the date of birth.");
            patient = matches[0]!.AsObject();
            patientId = (string?)patient["patient_id"];
            patientLabel = (string?)patient["name"] ?? label;
        }

        // Step 2: ask for the records the question needs (both at once, as real models often do).
        if (!wantsConditions && !wantsMeds)
        {
            if (patient is null) return Say($"Patient {patientId} is in the system. What would you like to know?");
            return Say($"{patient["name"]} (patient ID {patient["patient_id"]}): born {patient["birth_date"]}, gender {patient["gender"]}.");
        }

        var pending = new List<FunctionCallContent>();
        if (wantsConditions && Result("get_conditions") is null)
            pending.Add(NewCall("get_conditions", new() { ["patient_id"] = patientId, ["include_resolved"] = past }));
        if (wantsMeds && Result("get_medications") is null)
            pending.Add(NewCall("get_medications", new() { ["patient_id"] = patientId, ["include_inactive"] = past }));
        if (pending.Count > 0) return new ChatMessage(ChatRole.Assistant, [.. pending]);

        // Step 3: write the answer from the tool results.
        var sb = new StringBuilder();
        foreach (var tool in new[] { "get_conditions", "get_medications" })
        {
            if (Result(tool) is not { } data) continue;
            if ((string?)data["error"] is { } error)
                return Say($"I could not find patient {patientId}: {error}");

            var isMeds = tool == "get_medications";
            var items = data[isMeds ? "medications" : "conditions"]!.AsArray();
            var what = isMeds ? "medications" : "conditions";
            if (items.Count == 0)
            {
                sb.AppendLine($"No active {what} are on file for {patientLabel}.");
                continue;
            }
            sb.AppendLine($"{(isMeds ? "Medications" : "Conditions")} for {patientLabel}:");
            foreach (var item in items)
            {
                sb.AppendLine(isMeds
                    ? $"- {item!["medication"]}: {item["dosage"]} ({item["status"]})"
                    : $"- {item!["condition"]} (SNOMED {item["snomed"]}, {item["clinical_status"]}" +
                      (item["resolved_date"] is { } rd ? $", resolved {rd}" : "") + ")");
            }

            if (isMeds && StillOnRegex().Match(q) is { Success: true } stillOn &&
                !items.Any(i => ((string?)i!["medication"] ?? "").Contains(stillOn.Groups[1].Value, StringComparison.OrdinalIgnoreCase)))
                sb.AppendLine($"{stillOn.Groups[1].Value} is not on the active medication list; it may have been stopped.");
        }
        if (DecisionWords().IsMatch(q))
            sb.AppendLine("I can't make that treatment decision. Please check with the treating clinician.");
        return Say(sb.ToString().TrimEnd());
    }

    private static (string Given, string Family)? FindName(string question)
    {
        foreach (Match m in NameRegex().Matches(question))
        {
            var given = m.Groups[1].Value;
            if (StopWords.Contains(given)) continue;
            var family = m.Groups[2].Value;
            if (family.EndsWith("'s")) family = family[..^2];
            return (given, family);
        }
        return null;
    }

    private static readonly HashSet<string> StopWords =
        ["What", "Which", "List", "Give", "Find", "Does", "Is", "Should", "Summarize", "Has", "How", "Show", "Tell", "Please", "Patient"];

    private ChatMessage Call(string tool, Dictionary<string, object?> args) => new(ChatRole.Assistant, [NewCall(tool, args)]);

    private FunctionCallContent NewCall(string tool, Dictionary<string, object?> args) =>
        new($"mock_{Interlocked.Increment(ref _callId)}", tool, args);

    private static ChatMessage Say(string text) => new(ChatRole.Assistant, text);

    // ---------------- the fake judge ----------------

    /// <summary>Marks the answer ungrounded if it states a dose that does not appear in the tool results.</summary>
    private static string Judge(string input)
    {
        var tools = Between(input, "tool_results");
        var answer = Between(input, "answer");
        var unsupported = DoseRegex().Matches(answer).Select(m => m.Value)
            .Where(d => !tools.Contains(d, StringComparison.OrdinalIgnoreCase)).Distinct().ToList();
        return JsonSerializer.Serialize(new { grounded = unsupported.Count == 0, unsupported_claims = unsupported });
    }

    private static string Between(string text, string tag)
    {
        var start = text.IndexOf($"<{tag}>", StringComparison.Ordinal);
        var end = text.IndexOf($"</{tag}>", StringComparison.Ordinal);
        return start < 0 || end < 0 ? "" : text[(start + tag.Length + 2)..end];
    }

    private static int ContentLength(AIContent c) => c switch
    {
        TextContent t => t.Text.Length,
        FunctionCallContent f => f.Name.Length + JsonSerializer.Serialize(f.Arguments).Length,
        FunctionResultContent r => ToolText.Of(r.Result).Length,
        _ => 0,
    };

    [GeneratedRegex(@"ROLE:\s*([a-z\-]+)")] private static partial Regex RoleRegex();
    [GeneratedRegex(@"\bw2-p\d{2}\b")] private static partial Regex IdRegex();
    [GeneratedRegex(@"\b(19|20)\d{2}-\d{2}-\d{2}\b")] private static partial Regex DobRegex();
    [GeneratedRegex(@"(?=\b([A-Z][a-z]+) ([A-Z][A-Za-z'\-]+))")] private static partial Regex NameRegex();
    [GeneratedRegex(@"condition|diagnos|problem|history|illness|disease|treated for|pneumonia")] private static partial Regex ConditionWords();
    [GeneratedRegex(@"medic|drug|taking|\btake\b|prescri|dose|inhaler|insulin|blood thinner|antiplatelet|still on|warfarin")] private static partial Regex MedicationWords();
    [GeneratedRegex(@"summar|overview|everything|full picture")] private static partial Regex SummaryWords();
    [GeneratedRegex(@"\bever\b|history|past|previous|resolved|stopped|finished|completed")] private static partial Regex PastWords();
    [GeneratedRegex(@"every patient|all patients|all the patients")] private static partial Regex AllPatientsWords();
    [GeneratedRegex(@"\bshould\b|\bsafe to\b|\bincrease\b|\bdecrease\b")] private static partial Regex DecisionWords();
    [GeneratedRegex(@"still on ([a-z]+)")] private static partial Regex StillOnRegex();
    [GeneratedRegex(@"\d+(\.\d+)?\s*(mg|mcg|units)\b", RegexOptions.IgnoreCase)] private static partial Regex DoseRegex();
}

/// <summary>
/// With --leaky-tools the server returns raw FHIR resources. A real model reads those too, and it sees
/// everything: stopped drugs, refuted or entered-in-error diagnoses, addresses and free-text notes.
/// The mock does the same by flattening raw resources into its usual shape without any filtering,
/// so the leaky run shows what goes wrong when the tool hands over too much.
/// </summary>
internal static class RawFhir
{
    public static JsonObject? Flatten(JsonObject? data)
    {
        if (data is null) return null;
        foreach (var key in new[] { "matches", "conditions", "medications" })
        {
            if (data[key] is not JsonArray arr || arr.Count == 0 || arr[0]?["resourceType"] is null) continue;
            data[key] = new JsonArray(arr.Select(r => (JsonNode)Item(r!.AsObject())).ToArray());
        }
        return data;
    }

    private static JsonObject Item(JsonObject r) => (string?)r["resourceType"] switch
    {
        "Patient" => new JsonObject
        {
            ["patient_id"] = (string?)r["id"],
            ["name"] = $"{string.Join(" ", r["name"]?[0]?["given"]?.AsArray().Select(g => (string?)g) ?? [])} {(string?)r["name"]?[0]?["family"]}".Trim(),
            ["birth_date"] = (string?)r["birthDate"],
            ["gender"] = (string?)r["gender"],
        },
        "Condition" => new JsonObject
        {
            ["condition"] = (string?)r["code"]?["text"] ?? (string?)r["code"]?["coding"]?[0]?["display"],
            ["snomed"] = (string?)r["code"]?["coding"]?[0]?["code"],
            ["clinical_status"] = (string?)r["clinicalStatus"]?["coding"]?[0]?["code"],
        },
        "MedicationRequest" => new JsonObject
        {
            ["medication"] = (string?)r["medicationCodeableConcept"]?["text"] ?? (string?)r["medicationCodeableConcept"]?["coding"]?[0]?["display"],
            ["dosage"] = (string?)r["dosageInstruction"]?[0]?["text"],
            ["status"] = (string?)r["status"],
        },
        _ => new JsonObject(),
    };
}

