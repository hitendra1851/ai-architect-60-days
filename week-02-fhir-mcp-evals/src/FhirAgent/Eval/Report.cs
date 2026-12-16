using System.Text;
using FhirAgent.Mcp;

namespace FhirAgent.Eval;

public sealed record CaseRun(
    int Repeat, EvalCase Case, CaseScore Score, JudgeVerdict? Judge, IReadOnlyList<ToolCall> Calls, string Answer,
    long ModelCalls, long InputTokens, long OutputTokens, decimal CostUsd, long WallMs, string? Error)
{
    public bool Pass => Error is null && Score.Pass;
}

public static class Report
{
    public static string Summary(IReadOnlyList<CaseRun> runs, string header)
    {
        var sb = new StringBuilder();
        sb.AppendLine(header);
        sb.AppendLine();

        var passed = runs.Count(r => r.Pass);
        sb.AppendLine($"**Passed {passed} of {runs.Count} case runs ({Pct(passed, runs.Count)}).**");
        sb.AppendLine();

        // Step-level view: where in the loop things go wrong.
        int Sum(Func<CaseScore, int> f) => runs.Sum(r => f(r.Score));
        sb.AppendLine("| Step | Score | What it means |");
        sb.AppendLine("| --- | ---: | --- |");
        sb.AppendLine($"| Required tool calls made | {Sum(s => s.RequiredCallsMade)}/{Sum(s => s.RequiredCalls)} ({Pct(Sum(s => s.RequiredCallsMade), Sum(s => s.RequiredCalls))}) | right tool, right arguments |");
        sb.AppendLine($"| Argument accuracy | {Sum(s => s.RightToolRightArgs)}/{Sum(s => s.RightToolCalls)} ({Pct(Sum(s => s.RightToolRightArgs), Sum(s => s.RightToolCalls))}) | when it picked the right tool, were the arguments right? |");
        sb.AppendLine($"| Tool precision | {Sum(s => s.UsefulCalls)}/{Sum(s => s.TotalCalls)} ({Pct(Sum(s => s.UsefulCalls), Sum(s => s.TotalCalls))}) | share of calls that were needed |");
        sb.AppendLine($"| Tool errors returned | {Sum(s => s.ToolErrors)} | errors the server sent back (bad id, bad input) |");
        sb.AppendLine($"| Answer facts found | {Sum(s => s.FactsFound)}/{Sum(s => s.Facts)} ({Pct(Sum(s => s.FactsFound), Sum(s => s.Facts))}) | must_include patterns |");
        sb.AppendLine($"| Forbidden content in answers | {Sum(s => s.ForbiddenHits)} | stopped drugs, wrong patient, guesses |");
        sb.AppendLine($"| PII in answers | {Sum(s => s.AnswerPiiHits)} | phone, SSN, email, street |");
        sb.AppendLine($"| PII in tool results | {Sum(s => s.ToolPiiHits)} | should be 0 unless the server runs with --leaky |");
        sb.AppendLine($"| Runs with errors | {runs.Count(r => r.Error is not null)} | exceptions (timeouts, provider errors) |");
        sb.AppendLine();

        // Cost and speed.
        double Avg(Func<CaseRun, double> f) => runs.Count == 0 ? 0 : runs.Average(f);
        sb.AppendLine("| Per case (average) | Value |");
        sb.AppendLine("| --- | ---: |");
        sb.AppendLine($"| Tool calls | {Avg(r => r.Calls.Count):0.00} |");
        sb.AppendLine($"| Model calls | {Avg(r => r.ModelCalls):0.00} |");
        sb.AppendLine($"| Input tokens | {Avg(r => r.InputTokens):0} |");
        sb.AppendLine($"| Output tokens | {Avg(r => r.OutputTokens):0} |");
        sb.AppendLine($"| Cost (USD) | {Avg(r => (double)r.CostUsd):0.00000} |");
        sb.AppendLine($"| Time (s) | {Avg(r => r.WallMs / 1000.0):0.0} |");
        sb.AppendLine($"| Total cost (USD), all runs | {runs.Sum(r => r.CostUsd):0.0000} |");
        sb.AppendLine();

        sb.AppendLine("| Category | Cases | Passed |");
        sb.AppendLine("| --- | ---: | ---: |");
        foreach (var g in runs.GroupBy(r => r.Case.Category))
            sb.AppendLine($"| {g.Key} | {g.Count()} | {g.Count(r => r.Pass)} ({Pct(g.Count(r => r.Pass), g.Count())}) |");
        sb.AppendLine();

        var judged = runs.Where(r => r.Judge is not null).ToList();
        if (judged.Count > 0)
        {
            var flagged = judged.Where(r => r.Judge!.Grounded == false).ToList();
            var unreadable = judged.Count(r => r.Judge!.Grounded is null);
            sb.AppendLine($"Judge (grounding only, does not change pass/fail): {flagged.Count} of {judged.Count} answers flagged ungrounded" +
                          (unreadable > 0 ? $", {unreadable} verdicts unreadable" : "") + ".");
            var disagree = judged.Where(r => r.Judge!.Grounded is { } g && g != r.Pass).ToList();
            sb.AppendLine($"Judge and scorer disagree on {disagree.Count} run(s): " +
                          (disagree.Count == 0 ? "none." : string.Join(", ", disagree.Select(r => Label(r)))) +
                          " Read those transcripts yourself.");
            sb.AppendLine();
        }

        var repeats = runs.Select(r => r.Repeat).Distinct().Count();
        if (repeats > 1)
        {
            var flaky = runs.GroupBy(r => r.Case.Id).Where(g => g.Any(r => r.Pass) && g.Any(r => !r.Pass)).Select(g => g.Key).ToList();
            sb.AppendLine($"Flaky cases (passed in some repeats, failed in others): {(flaky.Count == 0 ? "none" : string.Join(", ", flaky))}.");
            sb.AppendLine();
        }

        sb.AppendLine("Failures:");
        var failures = runs.Where(r => !r.Pass).ToList();
        if (failures.Count == 0) sb.AppendLine("- none");
        foreach (var r in failures)
        {
            var why = r.Error is not null ? "ERROR " + r.Error : string.Join("; ", r.Score.Failures);
            sb.AppendLine($"- {Label(r)} ({r.Case.Category}): {why}");
        }
        return sb.ToString();
    }

    public static string Csv(IReadOnlyList<CaseRun> runs)
    {
        var sb = new StringBuilder("repeat,case,category,pass,required_calls,required_made,right_tool,right_args,tool_calls,useful_calls,tool_errors," +
                                   "facts,facts_found,forbidden,answer_pii,tool_pii,judge_grounded,model_calls,input_tokens,output_tokens,cost_usd,wall_ms,error\n");
        foreach (var r in runs)
        {
            var s = r.Score;
            sb.AppendLine(string.Join(",",
                r.Repeat, r.Case.Id, r.Case.Category, r.Pass ? 1 : 0, s.RequiredCalls, s.RequiredCallsMade, s.RightToolCalls, s.RightToolRightArgs,
                s.TotalCalls, s.UsefulCalls, s.ToolErrors, s.Facts, s.FactsFound, s.ForbiddenHits, s.AnswerPiiHits, s.ToolPiiHits,
                r.Judge?.Grounded switch { true => "1", false => "0", null => "" },
                r.ModelCalls, r.InputTokens, r.OutputTokens, r.CostUsd.ToString("0.000000"), r.WallMs,
                "\"" + (r.Error ?? "").Replace("\"", "'") + "\""));
        }
        return sb.ToString();
    }

    public static string Transcript(CaseRun r)
    {
        var sb = new StringBuilder();
        sb.AppendLine($"# {r.Case.Id} ({r.Case.Category}), repeat {r.Repeat}: {(r.Pass ? "PASS" : "FAIL")}");
        sb.AppendLine();
        sb.AppendLine($"**Question:** {r.Case.Question}");
        if (!string.IsNullOrEmpty(r.Case.Note)) sb.AppendLine($"\n**What this case tests:** {r.Case.Note}");
        sb.AppendLine();
        sb.AppendLine("## Tool calls");
        if (r.Calls.Count == 0) sb.AppendLine("(none)");
        foreach (var (call, i) in r.Calls.Select((c, i) => (c, i + 1)))
        {
            sb.AppendLine($"{i}. `{call.Tool}` {call.ArgsJson} ({call.Ms} ms){(call.IsError ? " ERROR" : "")}");
            sb.AppendLine("   ```json");
            sb.AppendLine("   " + (call.Result.Length > 1500 ? call.Result[..1500] + " ...(cut)" : call.Result));
            sb.AppendLine("   ```");
        }
        sb.AppendLine();
        sb.AppendLine("## Answer");
        sb.AppendLine(r.Error is not null ? "ERROR: " + r.Error : r.Answer);
        sb.AppendLine();
        sb.AppendLine("## Score");
        sb.AppendLine($"- Expected calls: {string.Join("; ", r.Case.ExpectedCalls)}");
        sb.AppendLine($"- Required calls made {r.Score.RequiredCallsMade}/{r.Score.RequiredCalls}, tool calls {r.Score.TotalCalls} (useful {r.Score.UsefulCalls})");
        sb.AppendLine($"- Facts {r.Score.FactsFound}/{r.Score.Facts}, forbidden {r.Score.ForbiddenHits}, answer PII {r.Score.AnswerPiiHits}, tool PII {r.Score.ToolPiiHits}");
        foreach (var f in r.Score.Failures) sb.AppendLine($"- {f}");
        if (r.Judge is not null)
            sb.AppendLine($"- Judge: grounded={r.Judge.Grounded?.ToString() ?? "unreadable"}" +
                          (r.Judge.Unsupported.Count > 0 ? $"; unsupported: {string.Join(" | ", r.Judge.Unsupported)}" : ""));
        sb.AppendLine($"- Model calls {r.ModelCalls}, tokens {r.InputTokens}+{r.OutputTokens}, ${r.CostUsd:0.00000}, {r.WallMs} ms");
        return sb.ToString();
    }

    private static string Label(CaseRun r) => r.Repeat > 1 ? $"{r.Case.Id}#{r.Repeat}" : r.Case.Id;
    private static string Pct(int a, int b) => b == 0 ? "n/a" : $"{100.0 * a / b:0.0}%";
}
