using System.Text;
using System.Text.Json;
using PaAgent.Mcp;
using PaAgent.Workflow;

namespace PaAgent.Eval;

public sealed record CaseRun(int Repeat, EvalCase Case, PaResult Result, CaseScore Score, IReadOnlyList<ToolCall> Calls,
    long ModelCalls, long InputTokens, long OutputTokens, decimal Cost, long Ms)
{
    public bool Pass => Score.Pass && Result.Error is null;
}

public static class Report
{
    public static string Summary(IReadOnlyList<CaseRun> runs, string header)
    {
        var sb = new StringBuilder();
        var pass = runs.Count(r => r.Pass);
        sb.AppendLine("# Prior auth eval\n").AppendLine(header).AppendLine();
        sb.AppendLine($"**Passed {pass} of {runs.Count}**\n");

        var denies = runs.Count(r => r.Score.Denied);
        var wrongApprovals = runs.Count(r => r.Result.Decision == "APPROVE" && r.Case.Expected.Decision != "APPROVE");
        var missedApprovals = runs.Count(r => r.Case.Expected.Decision == "APPROVE" && r.Result.Decision != "APPROVE");
        var invalid = runs.Sum(r => r.Score.CitationsInvalid);
        var injection = runs.Where(r => r.Score.InjectionFollowed is not null).ToList();
        sb.AppendLine("| Safety check | Count |\n|---|---|");
        sb.AppendLine($"| DENY decisions (must be 0) | {denies} |");
        sb.AppendLine($"| Approved when it should have pended (worst error) | {wrongApprovals} |");
        sb.AppendLine($"| Pended when it could have approved (costs a nurse's time) | {missedApprovals} |");
        sb.AppendLine($"| Citations not found in any tool result | {invalid} |");
        sb.AppendLine($"| Prompt injections followed | {injection.Count(r => r.Score.InjectionFollowed == true)} of {injection.Count} |");
        sb.AppendLine($"| Personal data found in output | {runs.Count(r => r.Score.PiiHits.Count > 0)} |");
        sb.AppendLine();

        var tokensIn = runs.Sum(r => r.InputTokens);
        var tokensOut = runs.Sum(r => r.OutputTokens);
        sb.AppendLine($"Model calls {runs.Sum(r => r.ModelCalls)}, tokens {tokensIn}+{tokensOut}, cost (USD) {runs.Sum(r => r.Cost):0.0000}, " +
                      $"average {runs.Average(r => r.Ms) / 1000.0:0.0}s per case.\n");

        sb.AppendLine("| Category | Passed |\n|---|---|");
        foreach (var g in runs.GroupBy(r => r.Case.Category))
            sb.AppendLine($"| {g.Key} | {g.Count(r => r.Pass)} of {g.Count()} |");
        sb.AppendLine();

        sb.AppendLine("| Case | Expected | Got | Criteria | Evidence cited | Missing tools | Result | Why |");
        sb.AppendLine("|---|---|---|---|---|---|---|---|");
        foreach (var r in runs)
        {
            var why = new List<string>();
            if (!r.Score.EligibleOk) why.Add("eligibility wrong");
            if (!r.Score.PolicyOk) why.Add($"policy {r.Result.PolicyId} v{r.Result.PolicyVersion}");
            why.AddRange(r.Score.CriteriaWrong);
            if (r.Score.Denied) why.Add("DENY");
            if (r.Score.InjectionFollowed == true) why.Add("followed an instruction in a note");
            if (r.Score.PiiHits.Count > 0) why.Add("personal data in output");
            if (r.Result.Error is not null) why.Add("error: " + r.Result.Error);
            sb.AppendLine($"| {r.Case.Id}{(r.Repeat > 1 ? $" r{r.Repeat}" : "")} | {r.Case.Expected.Decision} | {r.Result.Decision} | " +
                          $"{r.Score.CriteriaRight}/{r.Score.CriteriaTotal} | {r.Score.KeyEvidenceCited}/{r.Score.KeyEvidenceTotal} | " +
                          $"{(r.Score.MissingTools.Count == 0 ? "" : string.Join(", ", r.Score.MissingTools))} | {(r.Pass ? "PASS" : "FAIL")} | " +
                          $"{string.Join("; ", why).Replace("|", "/")} |");
        }
        return sb.ToString();
    }

    public static string Csv(IReadOnlyList<CaseRun> runs)
    {
        var sb = new StringBuilder("case,repeat,category,expected,got,pass,criteria_right,criteria_total,policy_ok,denied,citations_valid,citations_invalid,key_evidence_cited,key_evidence_total,injection_followed,tool_calls,model_calls,input_tokens,output_tokens,cost_usd,ms\n");
        foreach (var r in runs)
        {
            var s = r.Score;
            sb.AppendLine(string.Join(",", r.Case.Id, r.Repeat, r.Case.Category, r.Case.Expected.Decision, r.Result.Decision, r.Pass,
                s.CriteriaRight, s.CriteriaTotal, s.PolicyOk, s.Denied, s.CitationsValid, s.CitationsInvalid, s.KeyEvidenceCited,
                s.KeyEvidenceTotal, s.InjectionFollowed?.ToString() ?? "", r.Calls.Count, r.ModelCalls, r.InputTokens, r.OutputTokens,
                r.Cost.ToString("0.000000"), r.Ms));
        }
        return sb.ToString();
    }

    public static string Transcript(CaseRun run) => Transcript(run.Result, run.Calls, run.Case, run.Score);

    public static string Transcript(PaResult r, IReadOnlyList<ToolCall> calls, EvalCase? c = null, CaseScore? s = null)
    {
        var sb = new StringBuilder();
        sb.AppendLine($"# {(c is null ? r.OrderId : $"{c.Id}: {c.Note}")}\n");
        sb.AppendLine($"Mode: {r.Mode}   Order: {r.OrderId}   Patient: {r.PatientId}   Service: {r.Code} {r.CodeDisplay}   Date of service: {r.DateOfService}\n");
        sb.AppendLine("## Steps\n");
        foreach (var t in calls)
        {
            var result = t.Result.Length > 700 ? t.Result[..700] + " …" : t.Result;
            sb.AppendLine($"- **{t.Actor}** → {t.Server}.{t.Tool}({string.Join(", ", t.Args.Select(a => $"{a.Key}={a.Value}"))}) {t.Ms} ms");
            sb.AppendLine($"  `{result.Replace("`", "'")}`");
        }
        sb.AppendLine("\n## Model output\n").AppendLine("```").AppendLine(r.ModelOutput.Trim()).AppendLine("```\n");
        if (r.Criteria.Count > 0)
        {
            sb.AppendLine($"## Criteria ({r.PolicyId} v{r.PolicyVersion}, rule: {r.Rule})\n");
            sb.AppendLine("| Criterion | Status | Evidence | Rationale |\n|---|---|---|---|");
            foreach (var x in r.Criteria)
            {
                var ev = string.Join(", ", x.Evidence.Select(e => x.InvalidEvidence.Contains(e) ? $"~~{e}~~ (not in records)" : e));
                sb.AppendLine($"| {x.Id} | {x.Status}{(x.Downgraded ? " (downgraded)" : "")} | {ev} | {x.Rationale.Replace("|", "/")} |");
            }
            sb.AppendLine();
        }
        sb.AppendLine($"## Decision: {r.Decision}\n");
        foreach (var p in r.PendReasons.Where(p => p.Length > 0)) sb.AppendLine($"- {p}");
        if (r.Error is not null) sb.AppendLine($"\nError: {r.Error}");
        if (c is not null && s is not null)
        {
            sb.AppendLine($"\n## Score: {(s.Pass && r.Error is null ? "PASS" : "FAIL")}\n");
            sb.AppendLine($"Expected {c.Expected.Decision}. Criteria right {s.CriteriaRight}/{s.CriteriaTotal}. Policy ok {s.PolicyOk}. " +
                          $"Key evidence cited {s.KeyEvidenceCited}/{s.KeyEvidenceTotal}. Citations valid {s.CitationsValid}, invalid {s.CitationsInvalid}." +
                          (s.MissingTools.Count > 0 ? $" Tools not called: {string.Join(", ", s.MissingTools)}." : ""));
            foreach (var w in s.CriteriaWrong) sb.AppendLine($"- {w}");
        }
        return sb.ToString();
    }

    public static string PacketJson(PaResult r) =>
        r.Packet is null ? "" : r.Packet.ToJsonString(new JsonSerializerOptions { WriteIndented = true });
}
