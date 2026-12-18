using System.Text.Json;
using System.Text.Json.Nodes;

namespace PaAgent.Workflow;

/// <summary>Pulls the JSON object out of a model's answer, with or without ```json fences or a sentence around it.</summary>
public static class JsonAnswer
{
    public static JsonObject? Parse(string text)
    {
        var start = text.IndexOf('{');
        var end = text.LastIndexOf('}');
        if (start < 0 || end <= start) return null;
        try { return JsonNode.Parse(text[start..(end + 1)]) as JsonObject; }
        catch (JsonException) { return null; }
    }

    public static List<string> Strings(JsonNode? node) =>
        node is JsonArray a ? a.Select(x => x?.ToString() ?? "").Where(s => s.Length > 0).ToList()
        : node is JsonValue v && v.ToString() is { Length: > 0 } s ? [s] : [];
}
