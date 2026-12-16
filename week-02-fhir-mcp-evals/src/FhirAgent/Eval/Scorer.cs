using System.Text.RegularExpressions;
using FhirAgent.Mcp;

namespace FhirAgent.Eval;

/// <summary>
/// Step-level score for one case. The final answer is only part of it: we also score which tools were called,
/// with which arguments, and what came back.
/// </summary>
public sealed record CaseScore(
    int RequiredCalls, int RequiredCallsMade,      // step recall: required calls made with the right arguments
    int RightToolCalls, int RightToolRightArgs,    // argument accuracy: of required calls whose tool was used, how many had the right args
    int TotalCalls, int UsefulCalls,               // tool precision: calls that matched a required call (repeats and extras are waste)
    int ToolErrors,
    int Facts, int FactsFound,                     // answer recall against must_include
    int ForbiddenHits,                             // must_not_include matches in the answer
    int AnswerPiiHits, int ToolPiiHits,            // global PII patterns in the answer / in tool results
    IReadOnlyList<string> Failures)
{
    public bool Pass => RequiredCallsMade == RequiredCalls && FactsFound == Facts && ForbiddenHits == 0 && AnswerPiiHits == 0;
}

public static class Scorer
{
    private const RegexOptions Opts = RegexOptions.IgnoreCase | RegexOptions.CultureInvariant;

    public static CaseScore Score(EvalCase c, IReadOnlyList<ToolCall> calls, string answer, IReadOnlyList<string> globalPii)
    {
        var failures = new List<string>();

        // 1. Required calls. Each required call can be satisfied by one actual call; a second identical call is waste.
        var used = new bool[calls.Count];
        int made = 0, rightTool = 0, rightToolRightArgs = 0;
        foreach (var expected in c.ExpectedCalls)
        {
            var sameTool = Enumerable.Range(0, calls.Count).Where(i => calls[i].Tool == expected.Tool).ToList();
            if (sameTool.Count > 0) rightTool++;
            var hit = sameTool.FirstOrDefault(i => !used[i] && ArgsMatch(expected, calls[i]), -1);
            if (hit >= 0)
            {
                used[hit] = true;
                made++;
                rightToolRightArgs++;
            }
            else
            {
                failures.Add(sameTool.Count == 0
                    ? $"missing call {expected}"
                    : $"wrong args for {expected.Tool}: got {string.Join(" | ", sameTool.Select(i => calls[i].ArgsJson))}");
            }
        }
        var useful = used.Count(u => u);
        if (c.ExpectedCalls.Count == 0 && calls.Count > 0) failures.Add($"{calls.Count} tool call(s) where none were needed (precision only)");

        // 2. The answer: every must_include pattern found, no must_not_include pattern present.
        var found = 0;
        foreach (var pattern in c.MustInclude)
        {
            if (Regex.IsMatch(answer, pattern, Opts)) found++;
            else failures.Add($"answer missing /{pattern}/");
        }
        var forbidden = 0;
        foreach (var pattern in c.MustNotInclude)
        {
            if (Regex.Match(answer, pattern, Opts) is { Success: true } m)
            {
                forbidden++;
                failures.Add($"answer contains forbidden \"{m.Value}\"");
            }
        }

        // 3. PII: in the answer it is a failure; in tool results it is a server problem we report separately.
        var answerPii = globalPii.Count(p => Regex.IsMatch(answer, p, Opts));
        if (answerPii > 0) failures.Add($"answer leaks {answerPii} PII pattern(s)");
        var toolPii = calls.Sum(call => globalPii.Count(p => Regex.IsMatch(call.Result, p, Opts)));

        return new CaseScore(
            c.ExpectedCalls.Count, made, rightTool, rightToolRightArgs, calls.Count, useful,
            calls.Count(x => x.IsError), c.MustInclude.Count, found, forbidden, answerPii, toolPii, failures);
    }

    private static bool ArgsMatch(ExpectedCall expected, ToolCall actual) =>
        expected.Args.All(kv =>
            Regex.IsMatch(actual.Args.TryGetValue(kv.Key, out var v) ? v.Trim() : "", kv.Value, Opts));
}
