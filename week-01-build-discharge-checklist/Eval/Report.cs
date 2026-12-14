using System.Text;

namespace DischargeChecklist.Eval;

public sealed record NoteRun(
    string Pattern, string NoteId, Score Score, string? Route, string? ExpectedRoute, int GateRetries,
    long Calls, long InputTokens, long OutputTokens, decimal CostUsd, long ModelMs, long WallMs, string? Error);

public static class Report
{

    public static string Summary(IReadOnlyList<NoteRun> runs, string provider, string model, string smallModel)
    {
        var sb = new StringBuilder();
        sb.AppendLine($"Provider: {provider}   Main model: {model}   Small model: {smallModel}");
        sb.AppendLine();
        sb.AppendLine("| Pattern | Notes | Recall | Critical misses | Avg lines | Avg calls | Avg input tok | Avg output tok | Cost (USD) total | Avg time (s) | Errors |");
        sb.AppendLine("| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |");
        foreach (var g in runs.GroupBy(r => r.Pattern))
        {
            var ok = g.Where(r => r.Error is null).ToList();
            double Avg(Func<NoteRun, double> f) => ok.Count == 0 ? 0 : ok.Average(f);
            var found = ok.Sum(r => r.Score.Found);
            var total = ok.Sum(r => r.Score.Total);
            sb.AppendLine((
                $"| {g.Key} | {ok.Count} | {(total == 0 ? 0 : 100.0 * found / total):0.0}% | {ok.Sum(r => r.Score.CriticalMissed)} | " +
                $"{Avg(r => r.Score.Lines):0.0} | {Avg(r => r.Calls):0.0} | {Avg(r => r.InputTokens):0} | {Avg(r => r.OutputTokens):0} | " +
                $"{g.Sum(r => r.CostUsd):0.0000} | {Avg(r => r.WallMs / 1000.0):0.0} | {g.Count(r => r.Error is not null)} |"));
        }

        var routed = runs.Where(r => r.Pattern == "router" && r.Route is not null).ToList();
        if (routed.Count > 0)
        {
            var right = routed.Count(r => r.Route == r.ExpectedRoute);
            sb.AppendLine();
            sb.AppendLine($"Router picked the expected category for {right} of {routed.Count} notes.");
        }

        sb.AppendLine();
        sb.AppendLine("Missed items by note:");
        foreach (var r in runs.OrderBy(r => r.NoteId).ThenBy(r => r.Pattern))
        {
            if (r.Error is not null) { sb.AppendLine($"- {r.NoteId} / {r.Pattern}: ERROR {r.Error}"); continue; }
            if (r.Score.Missed.Count == 0) continue;
            sb.AppendLine($"- {r.NoteId} / {r.Pattern}: {string.Join("; ", r.Score.Missed)}");
        }
        return sb.ToString();
    }

    public static string Csv(IReadOnlyList<NoteRun> runs)
    {
        var sb = new StringBuilder("pattern,note,found,total,recall,critical_missed,lines,route,expected_route,gate_retries,calls,input_tokens,output_tokens,cost_usd,model_ms,wall_ms,error\n");
        foreach (var r in runs)
        {
            sb.AppendLine((
                $"{r.Pattern},{r.NoteId},{r.Score.Found},{r.Score.Total},{r.Score.Recall:0.000},{r.Score.CriticalMissed},{r.Score.Lines}," +
                $"{r.Route},{r.ExpectedRoute},{r.GateRetries},{r.Calls},{r.InputTokens},{r.OutputTokens},{r.CostUsd:0.000000},{r.ModelMs},{r.WallMs}," +
                $"\"{(r.Error ?? "").Replace("\"", "'")}\""));
        }
        return sb.ToString();
    }
}
