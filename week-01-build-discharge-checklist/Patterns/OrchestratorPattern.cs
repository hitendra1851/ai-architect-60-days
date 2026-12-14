using DischargeChecklist.Domain;
using Microsoft.Agents.AI.Workflows;

namespace DischargeChecklist.Patterns;

/// <summary>
/// Pattern 3: orchestrator-workers.
///   orchestrator (LLM reads the note, writes a brief for each worker)
///     -> fan out -> medication worker (LLM) + follow-up worker (LLM), in parallel
///     -> fan in  -> merge (plain C#: combine, de-duplicate, put STOP/HOLD first)
/// The orchestrator decides at run time what each worker must watch for in THIS note.
/// </summary>
public sealed class OrchestratorPattern : IPattern
{
    public string Name => "orchestrator";

    public Task<PatternResult> RunAsync(DischargeNote note, RunModels models, CancellationToken ct)
    {
        var lead = models.Main.Agent("orchestrator", Prompts.Orchestrator);
        var medWorker = models.Small.Agent("medication-worker", Prompts.MedicationWorker);
        var followWorker = models.Small.Agent("follow-up-worker", Prompts.FollowUpWorker);

        var plan = new StepExecutor<DischargeNote, WorkPlan>("plan", async (n, token) =>
        {
            var raw = await lead.AskAsync(Prompts.WrapNote(n), token);
            // If the lead's JSON is unusable, the workers still run with a generic brief rather than failing.
            var parsed = Json.TryParse<WorkPlan>(raw, out var p, out _) && p is not null ? p : new WorkPlan();
            parsed.Note = n;
            return parsed;
        });

        StepExecutor<WorkPlan, WorkerResult> Worker(string id, Microsoft.Agents.AI.AIAgent agent, Func<WorkPlan, string> brief) =>
            new(id, async (p, token) =>
            {
                var prompt = $"Brief from your lead: {brief(p)}\nRisk flags: {string.Join("; ", p.RiskFlags)}\n\n{Prompts.WrapNote(p.Note)}";
                var text = await agent.AskAsync(prompt, token);
                return new WorkerResult(id, ChecklistText.ParseLines(text));
            });

        var meds = Worker("medications", medWorker, p => p.MedicationBrief);
        var followUp = Worker("follow-up", followWorker, p => p.FollowUpBrief);

        // The fan-in barrier waits for both workers, then delivers their results one at a time.
        var collected = new List<WorkerResult>();
        var merge = new OutputExecutor<WorkerResult>("merge", (result, _) =>
        {
            collected.Add(result);
            if (collected.Count < 2) return ValueTask.FromResult<PatternResult?>(null);

            var lines = collected.OrderBy(r => r.Worker == "medications" ? 0 : 1)
                .SelectMany(r => r.Lines)
                .Distinct(StringComparer.OrdinalIgnoreCase)
                .OrderBy(l => l.StartsWith("STOP", StringComparison.OrdinalIgnoreCase) || l.StartsWith("HOLD", StringComparison.OrdinalIgnoreCase) ? 0 : 1)
                .ToList();
            var text = string.Join("\n", lines.Select(l => "- [ ] " + l));
            return ValueTask.FromResult<PatternResult?>(new PatternResult(new Checklist(note.Id, lines, text)));
        });

        var workflow = new WorkflowBuilder(plan)
            .AddFanOutEdge(plan, [meds, followUp])
            .AddFanInBarrierEdge([meds, followUp], merge)
            .WithOutputFrom(merge)
            .Build();

        return WorkflowRunner.RunAsync(workflow, note, ct);
    }
}
