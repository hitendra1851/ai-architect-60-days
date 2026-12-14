using System.Text.Json;

namespace DischargeChecklist.Domain;

public static class Json
{
    public static readonly JsonSerializerOptions Options = new()
    {
        PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower,
        PropertyNameCaseInsensitive = true,
        WriteIndented = true,
        ReadCommentHandling = JsonCommentHandling.Skip,
        AllowTrailingCommas = true,
    };

    /// <summary>Models often wrap JSON in ```json fences or add a sentence first. Pull out the outer object.</summary>
    public static string ExtractObject(string text)
    {
        var start = text.IndexOf('{');
        var end = text.LastIndexOf('}');
        return start >= 0 && end > start ? text[start..(end + 1)] : text;
    }

    public static bool TryParse<T>(string text, out T? value, out string error)
    {
        try
        {
            value = JsonSerializer.Deserialize<T>(ExtractObject(text), Options);
            error = value is null ? "JSON was null" : "";
            return value is not null;
        }
        catch (JsonException ex)
        {
            value = default;
            error = ex.Message;
            return false;
        }
    }
}
