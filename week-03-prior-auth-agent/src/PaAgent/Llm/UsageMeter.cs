using System.Diagnostics;
using System.Runtime.CompilerServices;
using Microsoft.Extensions.AI;

namespace PaAgent.Llm;

/// <summary>Price per 1 million tokens, in US dollars. You supply these; they are not looked up.</summary>
public sealed record Pricing(decimal InputPerMillion, decimal OutputPerMillion)
{
    public decimal Cost(long input, long output) =>
        input * InputPerMillion / 1_000_000m + output * OutputPerMillion / 1_000_000m;
}

/// <summary>
/// Middleware around any IChatClient that counts calls, tokens and time.
/// It sits under the tool-calling loop, so every model round trip in a case is counted (a review that reads 4 tools in one turn is usually 2 calls).
/// </summary>
public sealed class UsageMeter(IChatClient inner, string label, Pricing pricing) : DelegatingChatClient(inner)
{
    private long _calls, _input, _output, _elapsedMs;

    public string Label { get; } = label;
    public Pricing Pricing { get; } = pricing;
    public long Calls => Interlocked.Read(ref _calls);
    public long InputTokens => Interlocked.Read(ref _input);
    public long OutputTokens => Interlocked.Read(ref _output);
    public long ElapsedMs => Interlocked.Read(ref _elapsedMs);
    public decimal Cost => Pricing.Cost(InputTokens, OutputTokens);

    public override async Task<ChatResponse> GetResponseAsync(
        IEnumerable<ChatMessage> messages, ChatOptions? options = null, CancellationToken cancellationToken = default)
    {
        var sw = Stopwatch.StartNew();
        var response = await base.GetResponseAsync(messages, options, cancellationToken);
        Record(response.Usage, sw.ElapsedMilliseconds);
        return response;
    }

    public override async IAsyncEnumerable<ChatResponseUpdate> GetStreamingResponseAsync(
        IEnumerable<ChatMessage> messages, ChatOptions? options = null,
        [EnumeratorCancellation] CancellationToken cancellationToken = default)
    {
        var sw = Stopwatch.StartNew();
        UsageDetails? usage = null;
        await foreach (var update in base.GetStreamingResponseAsync(messages, options, cancellationToken))
        {
            foreach (var content in update.Contents)
            {
                if (content is UsageContent u) usage = u.Details;
            }
            yield return update;
        }
        Record(usage, sw.ElapsedMilliseconds);
    }

    private void Record(UsageDetails? usage, long ms)
    {
        Interlocked.Increment(ref _calls);
        Interlocked.Add(ref _input, usage?.InputTokenCount ?? 0);
        Interlocked.Add(ref _output, usage?.OutputTokenCount ?? 0);
        Interlocked.Add(ref _elapsedMs, ms);
    }
}
