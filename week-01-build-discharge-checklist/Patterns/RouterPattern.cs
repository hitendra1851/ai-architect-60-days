using DischargeChecklist.Domain;
using Microsoft.Agents.AI.Workflows;

namespace DischargeChecklist.Patterns;

/// <summary>
/// Pattern 2: routing.
///   classify (small LLM: cardiac | surgical | general) -> switch -> one specialist prompt writes the checklist
/// The classifier is a cheap call; the specialist prompt is tuned for that kind of discharge.
/// </summary>
public sealed class RouterPattern : IPattern
{
    public string Name => "router";

    public Task<PatternResult> RunAsync(DischargeNote note, RunModels models, CancellationToken ct)
    {
        var classifier = models.Small.Agent("classifier", Prompts.Classifier);
        var cardiac = models.Main.Agent("cardiac", Prompts.CardiacSpecialist);
        var surgical = models.Main.Agent("surgical", Prompts.SurgicalSpecialist);
        var general = models.Main.Agent("general", Prompts.GeneralSpecialist);

        var classify = new StepExecutor<DischargeNote, RoutedNote>("classify", async (n, token) =>
        {
            var answer = (await classifier.AskAsync(Prompts.WrapNote(n), token)).Trim().ToLowerInvariant();
            // Never trust a free-text label blindly: anything unexpected falls through to "general".
            var category = new[] { "cardiac", "surgical", "general" }.FirstOrDefault(answer.Contains) ?? "general";
            return new RoutedNote(n, category);
        });

        OutputExecutor<RoutedNote> Specialist(string id, Microsoft.Agents.AI.AIAgent agent) =>
            new(id, async (routed, token) =>
            {
                var text = await agent.AskAsync(Prompts.WrapNote(routed.Note), token);
                return new PatternResult(Checklist.FromText(routed.Note.Id, text), Route: routed.Category);
            });

        var cardiacStep = Specialist("cardiac-specialist", cardiac);
        var surgicalStep = Specialist("surgical-specialist", surgical);
        var generalStep = Specialist("general-specialist", general);

        var builder = new WorkflowBuilder(classify);
        builder.AddSwitch(classify, sw => sw
            .AddCase<RoutedNote>(r => r!.Category == "cardiac", [cardiacStep])
            .AddCase<RoutedNote>(r => r!.Category == "surgical", [surgicalStep])
            .WithDefault([generalStep]));
        var workflow = builder.WithOutputFrom(cardiacStep, surgicalStep, generalStep).Build();

        return WorkflowRunner.RunAsync(workflow, note, ct);
    }
}
