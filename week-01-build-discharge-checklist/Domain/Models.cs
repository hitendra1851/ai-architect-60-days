namespace DischargeChecklist.Domain;

/// <summary>One synthetic discharge note loaded from data/notes.</summary>
public sealed record DischargeNote(string Id, string Text);

/// <summary>The final output every pattern must produce: one action per line.</summary>
public sealed record Checklist(string NoteId, IReadOnlyList<string> Lines, string RawText)
{
    public static Checklist FromText(string noteId, string text) =>
        new(noteId, ChecklistText.ParseLines(text), text);
}

// ---- Prompt chain messages ----
public sealed record ExtractionDraft(DischargeNote Note, string RawJson);

public sealed record ValidatedExtraction(DischargeNote Note, Extraction Data, int GateRetries);

public sealed class Extraction
{
    public List<Medication> Medications { get; set; } = [];
    public List<string> FollowUp { get; set; } = [];
    public List<string> PendingResults { get; set; } = [];
    public List<string> ActivityDiet { get; set; } = [];
    public List<string> SelfCare { get; set; } = [];
    public List<string> WarningSigns { get; set; } = [];
}

public sealed class Medication
{
    public string Name { get; set; } = "";
    public string? Dose { get; set; }
    public string? Frequency { get; set; }
    /// <summary>new | changed | continue | stop | hold</summary>
    public string Status { get; set; } = "";
    public string? Notes { get; set; }
}

// ---- Router messages ----
public sealed record RoutedNote(DischargeNote Note, string Category);

// ---- Orchestrator messages ----
public sealed class WorkPlan
{
    public DischargeNote Note { get; set; } = new("", "");
    public string MedicationBrief { get; set; } = "";
    public string FollowUpBrief { get; set; } = "";
    public List<string> RiskFlags { get; set; } = [];
}

public sealed record WorkerResult(string Worker, IReadOnlyList<string> Lines);

public static class ChecklistText
{
    /// <summary>Keeps lines that look like checklist items and strips the bullet.</summary>
    public static IReadOnlyList<string> ParseLines(string text)
    {
        var lines = new List<string>();
        foreach (var raw in text.Split('\n'))
        {
            var line = raw.Trim();
            if (line.Length == 0) continue;
            string? item = null;
            foreach (var prefix in new[] { "- [ ]", "* [ ]", "[ ]", "- ", "* ", "• " })
            {
                if (line.StartsWith(prefix, StringComparison.Ordinal)) { item = line[prefix.Length..].Trim(); break; }
            }
            if (item is null && line.Length > 2 && char.IsDigit(line[0]))
            {
                var dot = line.IndexOfAny(['.', ')']);
                if (dot is > 0 and < 4) item = line[(dot + 1)..].Trim();
            }
            if (!string.IsNullOrWhiteSpace(item)) lines.Add(item!);
        }
        return lines;
    }
}
