using DischargeChecklist.Domain;
using DischargeChecklist.Llm;
using Microsoft.Agents.AI;
using Microsoft.Agents.AI.Workflows;
using Microsoft.Extensions.AI;

namespace DischargeChecklist.Patterns;

/// <summary>The two models a run can use. "Small" is the cheap model for simple steps (falls back to the main model).</summary>
public sealed record RunModels(UsageMeter Main, UsageMeter Small)
{
    public IEnumerable<UsageMeter> Meters => ReferenceEquals(Main, Small) ? [Main] : [Main, Small];
}

/// <summary>What one pattern produced for one note, plus anything worth reporting about how it got there.</summary>
public sealed record PatternResult(Checklist Checklist, string? Route = null, int GateRetries = 0);

public interface IPattern
{
    string Name { get; }
    Task<PatternResult> RunAsync(DischargeNote note, RunModels models, CancellationToken ct);
}

/// <summary>A workflow step that turns TIn into TOut and passes TOut along the outgoing edges.</summary>
public sealed class StepExecutor<TIn, TOut>(string id, Func<TIn, CancellationToken, ValueTask<TOut>> handler)
    : Executor<TIn, TOut>(id)
{
    public override ValueTask<TOut> HandleAsync(TIn message, IWorkflowContext context, CancellationToken cancellationToken = default)
        => handler(message, cancellationToken);
}

/// <summary>A final workflow step that yields a Checklist as the workflow's output.</summary>
[YieldsOutput(typeof(PatternResult))]
public sealed class OutputExecutor<TIn>(string id, Func<TIn, CancellationToken, ValueTask<PatternResult?>> handler)
    : Executor<TIn>(id)
{
    public override async ValueTask HandleAsync(TIn message, IWorkflowContext context, CancellationToken cancellationToken = default)
    {
        var result = await handler(message, cancellationToken);
        if (result is not null) await context.YieldOutputAsync(result, cancellationToken);
    }
}

public static class WorkflowRunner
{
    /// <summary>Runs a workflow in-process and returns the PatternResult it yields, or throws on failure.</summary>
    public static async Task<PatternResult> RunAsync<TInput>(Workflow workflow, TInput input, CancellationToken ct)
        where TInput : notnull
    {
        await using Run run = await InProcessExecution.RunAsync(workflow, input, cancellationToken: ct);
        PatternResult? result = null;
        foreach (WorkflowEvent evt in run.OutgoingEvents)
        {
            switch (evt)
            {
                case WorkflowOutputEvent output when output.Is<PatternResult>(out var r):
                    result = r;
                    break;
                case ExecutorFailedEvent failed:
                    throw new InvalidOperationException($"Step '{failed.ExecutorId}' failed: {failed.Data?.Message}", failed.Data);
                case WorkflowErrorEvent error:
                    throw new InvalidOperationException("Workflow failed: " + error.Exception?.Message, error.Exception);
            }
        }
        return result ?? throw new InvalidOperationException("The workflow finished without producing a checklist.");
    }
}

public static class AgentExtensions
{
    /// <summary>Makes an Agent Framework agent on top of a metered chat client.</summary>
    public static AIAgent Agent(this IChatClient client, string name, string instructions) =>
        client.AsAIAgent(instructions: instructions, name: name);

    /// <summary>One stateless call: fresh session each time, returns the text.</summary>
    public static async Task<string> AskAsync(this AIAgent agent, string prompt, CancellationToken ct)
    {
        AgentResponse response = await agent.RunAsync(prompt, cancellationToken: ct);
        return response.Text;
    }
}
