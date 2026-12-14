using System.Text.Json;
using System.Text.RegularExpressions;
using DischargeChecklist.Domain;

namespace DischargeChecklist.Eval;

public sealed class ExpectedItem
{
    public string Label { get; set; } = "";
    /// <summary>Every group must match the same checklist line. Inside a group, '|' separates regex alternatives.</summary>
    public List<string> Match { get; set; } = [];
    public bool Critical { get; set; }
}

public sealed class ExpectedNote
{
    public string Id { get; set; } = "";
    public string Category { get; set; } = "";
    public List<ExpectedItem> Items { get; set; } = [];
}

public sealed class ExpectedFile
{
    public List<ExpectedNote> Notes { get; set; } = [];

    public static ExpectedFile Load(string path) =>
        JsonSerializer.Deserialize<ExpectedFile>(File.ReadAllText(path), Json.Options)
        ?? throw new InvalidOperationException($"Could not read {path}");
}

public sealed record Score(int Found, int Total, int CriticalMissed, IReadOnlyList<string> Missed, int Lines)
{
    public double Recall => Total == 0 ? 0 : (double)Found / Total;
}

/// <summary>
/// A deliberately simple accuracy check: did each expected instruction make it into some checklist line?
/// It measures recall (what was kept), not whether extra lines are wrong. Read the checklists too.
/// </summary>
public static class Scorer
{
    public static Score Score(Checklist checklist, ExpectedNote expected)
    {
        var lines = checklist.Lines.Select(l => l.ToLowerInvariant()).ToList();
        var missed = new List<string>();
        var criticalMissed = 0;

        foreach (var item in expected.Items)
        {
            var hit = lines.Any(line => item.Match.All(group => Regex.IsMatch(line, group, RegexOptions.IgnoreCase)));
            if (hit) continue;
            missed.Add((item.Critical ? "[CRITICAL] " : "") + item.Label);
            if (item.Critical) criticalMissed++;
        }

        return new Score(expected.Items.Count - missed.Count, expected.Items.Count, criticalMissed, missed, checklist.Lines.Count);
    }
}
