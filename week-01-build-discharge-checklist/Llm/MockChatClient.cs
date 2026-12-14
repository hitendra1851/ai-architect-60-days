using System.Runtime.CompilerServices;
using System.Text.Json;
using System.Text.RegularExpressions;
using DischargeChecklist.Domain;
using Microsoft.Extensions.AI;

namespace DischargeChecklist.Llm;

/// <summary>
/// An offline stand-in for a real model so the whole project runs with no API key.
/// It answers each ROLE with simple text rules and reports fake token counts (about 4 characters per token).
/// Use it to check the wiring. Its accuracy and cost numbers say NOTHING about the patterns.
/// </summary>
public sealed partial class MockChatClient : IChatClient
{
    public Task<ChatResponse> GetResponseAsync(
        IEnumerable<ChatMessage> messages, ChatOptions? options = null, CancellationToken cancellationToken = default)
    {
        var list = messages.ToList();
        var system = string.Join("\n", list.Where(m => m.Role == ChatRole.System).Select(m => m.Text));
        var user = list.LastOrDefault(m => m.Role == ChatRole.User)?.Text ?? "";
        // ChatClientAgent may pass instructions through ChatOptions rather than a system message.
        system += "\n" + (options?.Instructions ?? "");

        var role = RoleRegex().Match(system) is { Success: true } m ? m.Groups[1].Value : "unknown";
        var answer = Answer(role, user);

        var inputChars = list.Sum(x => x.Text?.Length ?? 0) + (options?.Instructions?.Length ?? 0);
        var response = new ChatResponse(new ChatMessage(ChatRole.Assistant, answer))
        {
            Usage = new UsageDetails
            {
                InputTokenCount = inputChars / 4,
                OutputTokenCount = answer.Length / 4,
                TotalTokenCount = (inputChars + answer.Length) / 4,
            },
            ModelId = "mock",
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

    // ---------------- fake "model" behaviour ----------------

    private static string Answer(string role, string user)
    {
        var note = NoteRegex().Match(user) is { Success: true } n ? n.Groups[1].Value : user;
        var sections = ParseSections(note);

        IEnumerable<string> Meds() => sections.Where(s => s.Key.Contains("MEDICATION")).SelectMany(s => s.Value);
        IEnumerable<string> NonMeds() => sections
            .Where(s => !s.Key.Contains("MEDICATION") && !s.Key.Contains("COURSE"))
            .SelectMany(s => s.Value.Select(v => s.Key.StartsWith("RETURN") ? "Go to the ER if: " + v : v));

        static string AsChecklist(IEnumerable<string> lines) =>
            string.Join("\n", lines.Select(l => "- [ ] " + l));

        switch (role)
        {
            case "extractor":
                var extraction = new Extraction
                {
                    Medications = Meds().Select(ToMedication).ToList(),
                    FollowUp = Pick(sections, "FOLLOW", "PLAN"),
                    PendingResults = Pick(sections, "PENDING"),
                    ActivityDiet = Pick(sections, "ACTIVITY", "DIET"),
                    SelfCare = Pick(sections, "SELF", "WOUND", "CARE", "SAFETY", "OXYGEN", "PRECAUTION"),
                    WarningSigns = Pick(sections, "RETURN"),
                };
                return "```json\n" + JsonSerializer.Serialize(extraction, Json.Options) + "\n```";

            case "chain-writer":
                if (!Json.TryParse<Extraction>(user, out var data, out _) || data is null) return "- [ ] (could not read JSON)";
                var lines = data.Medications.Select(m => m.Status is "stop" or "hold" ? $"{m.Status.ToUpperInvariant()} {m.Name}" : m.Name)
                    .Concat(data.FollowUp).Concat(data.PendingResults).Concat(data.ActivityDiet).Concat(data.SelfCare)
                    .Concat(data.WarningSigns.Select(w => "Go to the ER if: " + w));
                return AsChecklist(lines);

            case "classifier":
                var lower = note.ToLowerInvariant();
                if (Regex.IsMatch(lower, "heart failure|atrial fibrillation|stent|nstemi")) return "cardiac";
                if (Regex.IsMatch(lower, "ectomy|arthroplasty|procedure:|incision")) return "surgical";
                return "general";

            case "specialist-cardiac" or "specialist-surgical" or "specialist-general":
                return AsChecklist(Meds().Concat(NonMeds()));

            case "orchestrator":
                var plan = new { medication_brief = "Cover every medicine with its status.", follow_up_brief = "Cover every non-medicine instruction.", risk_flags = new[] { "mock" } };
                return JsonSerializer.Serialize(plan);

            case "worker-medications":
                return AsChecklist(Meds());

            case "worker-followup":
                return AsChecklist(NonMeds());

            default:
                return "- [ ] (mock does not know this role)";
        }
    }

    private static Medication ToMedication(string line)
    {
        var status = StatusRegex().Match(line) is { Success: true } s ? s.Groups[1].Value.ToLowerInvariant() : "continue";
        return new Medication { Name = StatusRegex().Replace(line, "").Trim(), Status = status };
    }

    private static List<string> Pick(Dictionary<string, List<string>> sections, params string[] keys) =>
        sections.Where(s => keys.Any(k => s.Key.Contains(k))).SelectMany(s => s.Value).ToList();

    /// <summary>Sections are UPPERCASE headings ending in ':' with "- " bullets under them.
    /// A note with no bullets (free-text dictation) becomes one PLAN section of sentences.</summary>
    private static Dictionary<string, List<string>> ParseSections(string note)
    {
        var sections = new Dictionary<string, List<string>>();
        string current = "OTHER";
        foreach (var raw in note.Split('\n'))
        {
            var line = raw.Trim();
            if (line.EndsWith(':') && line == line.ToUpperInvariant() && line.Length > 3)
            {
                current = line.TrimEnd(':');
                sections.TryAdd(current, []);
            }
            else if (line.StartsWith("- "))
            {
                if (!sections.TryGetValue(current, out var bucket)) sections[current] = bucket = [];
                bucket.Add(line[2..].Trim());
            }
        }

        if (sections.Values.All(v => v.Count == 0))
        {
            var sentences = SentenceRegex().Split(note).Select(x => x.Trim()).Where(x => x.Length > 20).ToList();
            sections["PLAN"] = sentences;
        }
        return sections;
    }

    [GeneratedRegex(@"ROLE:\s*([a-z\-]+)")] private static partial Regex RoleRegex();
    [GeneratedRegex(@"<note[^>]*>(.*?)</note>", RegexOptions.Singleline)] private static partial Regex NoteRegex();
    [GeneratedRegex(@"^(NEW|CHANGED|CONTINUE|STOP|HOLD):\s*", RegexOptions.IgnoreCase)] private static partial Regex StatusRegex();
    [GeneratedRegex(@"(?<=[.;])\s+")] private static partial Regex SentenceRegex();
}
