using DischargeChecklist.Domain;
using Microsoft.Agents.AI.Workflows;

namespace DischargeChecklist.Patterns;

/// <summary>
/// Pattern 1: prompt chaining.
///   extract (LLM, JSON) -> gate (plain C#: is the JSON valid?) -> write checklist (LLM)
/// The path is fixed. The gate retries the extraction once if the JSON is broken.
/// </summary>
public sealed class PromptChainPattern : IPattern
{
    public string Name => "chain";

    public Task<PatternResult> RunAsync(DischargeNote note, RunModels models, CancellationToken ct)
    {
        var extractor = models.Main.Agent("extractor", Prompts.Extractor);
        var writer = models.Main.Agent("chain-writer", Prompts.ChainWriter);

        var extract = new StepExecutor<DischargeNote, ExtractionDraft>("extract", async (n, token) =>
            new ExtractionDraft(n, await extractor.AskAsync(Prompts.WrapNote(n), token)));

        var gate = new StepExecutor<ExtractionDraft, ValidatedExtraction>("gate", async (draft, token) =>
        {
            if (Valid(draft.RawJson, out var data, out var problem))
                return new ValidatedExtraction(draft.Note, data!, 0);

            // One retry, telling the model exactly what was wrong. This is the "gate" in a prompt chain.
            var retry = await extractor.AskAsync(
                $"{Prompts.WrapNote(draft.Note)}\n\nYour previous answer was rejected: {problem}\nReturn only the corrected JSON.", token);
            if (Valid(retry, out data, out problem))
                return new ValidatedExtraction(draft.Note, data!, 1);

            throw new InvalidOperationException($"Extraction failed the gate twice: {problem}");
        });

        var write = new OutputExecutor<ValidatedExtraction>("write", async (input, token) =>
        {
            var json = System.Text.Json.JsonSerializer.Serialize(input.Data, Json.Options);
            var text = await writer.AskAsync(json, token);
            return new PatternResult(Checklist.FromText(input.Note.Id, text), GateRetries: input.GateRetries);
        });

        var workflow = new WorkflowBuilder(extract)
            .AddEdge(extract, gate)
            .AddEdge(gate, write)
            .WithOutputFrom(write)
            .Build();

        return WorkflowRunner.RunAsync(workflow, note, ct);
    }

    /// <summary>Code checks between LLM steps: cheap, deterministic, and they catch most bad outputs.</summary>
    private static bool Valid(string raw, out Extraction? data, out string problem)
    {
        if (!Json.TryParse(raw, out data, out problem)) return false;
        if (data!.Medications.Count == 0 && data.FollowUp.Count == 0)
        {
            problem = "no medications and no follow-up found; a discharge note always has at least one";
            return false;
        }
        var allowed = new[] { "new", "changed", "continue", "stop", "hold" };
        var bad = data.Medications.FirstOrDefault(m => string.IsNullOrWhiteSpace(m.Name) || !allowed.Contains(m.Status.ToLowerInvariant()));
        if (bad is not null)
        {
            problem = $"medication '{bad.Name}' has status '{bad.Status}'; status must be one of {string.Join(", ", allowed)}";
            return false;
        }
        return true;
    }
}
