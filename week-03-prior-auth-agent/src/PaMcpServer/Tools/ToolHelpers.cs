using System.Globalization;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;

namespace PaMcpServer.Tools;

internal static partial class ToolHelpers
{
    public static readonly JsonSerializerOptions Compact = new() { WriteIndented = false };

    public static string Error(string message) => new JsonObject { ["error"] = message }.ToJsonString(Compact);

    public static bool TryDate(string? text, out DateOnly date) =>
        DateOnly.TryParseExact((text ?? "").Trim().Length >= 10 ? text!.Trim()[..10] : text?.Trim(), "yyyy-MM-dd",
            CultureInfo.InvariantCulture, DateTimeStyles.None, out date);

    public static bool ValidId(string? id) => !string.IsNullOrWhiteSpace(id) && IdRegex().IsMatch(id);

    [GeneratedRegex(@"^[A-Za-z0-9][A-Za-z0-9\-\.]{0,63}$")] private static partial Regex IdRegex();
}
