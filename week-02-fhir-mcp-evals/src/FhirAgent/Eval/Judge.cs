using System.Text.Json;
using System.Text.Json.Serialization;
using FhirAgent.Mcp;
using Microsoft.Extensions.AI;

namespace FhirAgent.Eval;

public sealed record JudgeVerdict(bool? Grounded, IReadOnlyList<string> Unsupported, string Raw);

/// <summary>
/// LLM-as-judge, used with care: it answers ONE narrow question (is every claim backed by the tool results?),
/// its verdict never changes pass/fail, and the report shows where it disagrees with the regex scorer so you
/// can read those cases yourself. A judge is a second opinion, not ground truth.
/// </summary>
public static class Judge
{
    public static async Task<JudgeVerdict> CheckAsync(IChatClient client, string question, IReadOnlyList<ToolCall> calls, string answer, CancellationToken ct)
    {
        var toolText = calls.Count == 0
            ? "(no tools were called)"
            : string.Join("\n", calls.Select(c => $"{c.Tool} {c.ArgsJson} -> {c.Result}"));
        var messages = new List<ChatMessage>
        {
            new(ChatRole.System, Prompts.Judge),
            new(ChatRole.User, Prompts.JudgeInput(question, toolText, answer)),
        };
        var response = await client.GetResponseAsync(messages, new ChatOptions(), ct);
        var raw = response.Text.Trim();
        var json = raw;
        var start = raw.IndexOf('{');
        var end = raw.LastIndexOf('}');
        if (start >= 0 && end > start) json = raw[start..(end + 1)];
        try
        {
            var parsed = JsonSerializer.Deserialize<Shape>(json);
            return new JudgeVerdict(parsed?.Grounded, parsed?.Unsupported ?? [], raw);
        }
        catch (JsonException)
        {
            return new JudgeVerdict(null, [], raw);
        }
    }

    private sealed class Shape
    {
        [JsonPropertyName("grounded")] public bool? Grounded { get; set; }
        [JsonPropertyName("unsupported_claims")] public List<string>? Unsupported { get; set; }
    }
}
