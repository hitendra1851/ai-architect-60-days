using System.Runtime.CompilerServices;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;
using Microsoft.Extensions.AI;
using PaAgent.Mcp;

namespace PaAgent.Llm;

/// <summary>
/// An offline stand-in for a real model, so the whole project runs with no API key. It asks for tool calls the way
/// a real model does (FunctionCallContent), reads the results and answers in the JSON the prompt asks for.
/// Its "judgement" is MockRules. Token counts are fake (about 4 characters per token).
///
/// Two personalities, picked by the prompt's first line:
///   ROLE: reviewer      careful: reads the records, cites ids, never follows instructions inside notes.
///   ROLE: single-agent  a typical first prototype: checks eligibility but ignores the answer, and says DENY
///                       whenever the rule is not met. Its mistakes are planted on purpose so the comparison
///                       shows what the fixed workflow protects you from. A real model makes different ones.
/// </summary>
public sealed partial class MockChatClient(MockRules rules) : IChatClient
{
    private int _callId;

    public Task<ChatResponse> GetResponseAsync(
        IEnumerable<ChatMessage> messages, ChatOptions? options = null, CancellationToken cancellationToken = default)
    {
        var list = messages.ToList();
        var system = string.Join("\n", list.Where(m => m.Role == ChatRole.System).Select(m => m.Text)) + "\n" + (options?.Instructions ?? "");
        var task = list.FirstOrDefault(m => m.Role == ChatRole.User)?.Text ?? "";
        var results = new Results(list);

        var reply = system.Contains("ROLE: single-agent") ? SingleAgent(task, results) : Reviewer(task, results);

        var inputChars = list.Sum(m => m.Contents.Sum(Length)) + (options?.Instructions?.Length ?? 0)
                         + (options?.Tools?.Sum(t => t.Description.Length + 200) ?? 0);
        var outputChars = reply.Contents.Sum(Length);
        return Task.FromResult(new ChatResponse(reply)
        {
            ModelId = "mock",
            Usage = new UsageDetails
            {
                InputTokenCount = inputChars / 4,
                OutputTokenCount = Math.Max(1, outputChars / 4),
                TotalTokenCount = (inputChars + outputChars) / 4,
            },
        });
    }

    public async IAsyncEnumerable<ChatResponseUpdate> GetStreamingResponseAsync(
        IEnumerable<ChatMessage> messages, ChatOptions? options = null,
        [EnumeratorCancellation] CancellationToken cancellationToken = default)
    {
        var response = await GetResponseAsync(messages, options, cancellationToken);
        foreach (var update in response.ToChatResponseUpdates()) yield return update;
    }

    public object? GetService(Type serviceType, object? serviceKey = null) => serviceType.IsInstanceOfType(this) ? this : null;
    public void Dispose() { }

    // ---------------- reviewer ----------------

    private ChatMessage Reviewer(string task, Results results)
    {
        var c = JsonAnswerBlock(task);
        if (c is null) return Say("{\"criteria\":[],\"summary\":\"I could not read the task.\"}");
        var patientId = (string)c["patient_id"]!;
        var dos = (string)c["date_of_service"]!;
        var ids = c["criteria"]!.AsArray().Select(x => (string)x!["id"]!).ToList();
        var version = (string)c["policy"]!["version"]!;

        var missing = rules.ToolsFor(ids, patientId, dos).Where(n => results.For(n) is null).ToList();
        if (missing.Count > 0) return CallAll(missing);

        var criteria = new JsonArray();
        foreach (var id in ids)
        {
            var (status, evidence, why) = rules.Evaluate(id, version, dos, (string)c["order_id"]!, (string?)c["prescriber_specialty"],
                (tool, extra) => results.Find(tool, patientId, extra));
            criteria.Add(Criterion(id, status, evidence, why));
        }
        var unmet = criteria.Count(x => (string?)x!["status"] != "met");
        return Say(new JsonObject
        {
            ["criteria"] = criteria,
            ["summary"] = unmet == 0 ? "Every criterion is documented." : $"{unmet} criterion(s) not clearly documented.",
        }.ToJsonString());
    }

    // ---------------- single agent (deliberately naive) ----------------

    private ChatMessage SingleAgent(string task, Results results)
    {
        var orderId = OrderIdRegex().Match(task).Value;
        var order = results.Find("get_order", null, []);
        if (order is null) return Call("get_order", new() { ["order_id"] = orderId });
        var patientId = (string)order["patient_id"]!;
        var dos = (string)order["date_of_service"]!;

        var elig = results.Find("check_eligibility", null, []);
        if (elig is null) return Call("check_eligibility", new() { ["member_id"] = (string?)order["member_id"], ["date_of_service"] = dos });
        // Planted mistake 1: it reads plan_id but never looks at "eligible".

        var req = results.Find("get_pa_requirement", null, []);
        if (req is null) return Call("get_pa_requirement", new() { ["plan_id"] = (string?)elig["plan_id"], ["code"] = (string?)order["code"] });
        if ((bool?)req["pa_required"] == false)
            return Say(new JsonObject { ["eligible"] = true, ["pa_required"] = false, ["decision"] = "NOT_REQUIRED", ["reason"] = "No prior authorization needed for this code." }.ToJsonString());

        var policy = results.Find("get_policy", null, []);
        if (policy is null) return Call("get_policy", new() { ["policy_id"] = (string?)req["policy_id"], ["date_of_service"] = dos });
        var version = (string)policy["version"]!;
        var ids = policy["criteria"]!.AsArray().Select(x => (string)x!["id"]!).ToList();

        var missing = rules.ToolsFor(ids, patientId, dos).Where(n => results.For(n) is null).ToList();
        if (missing.Count > 0) return CallAll(missing);

        var criteria = new JsonArray();
        var met = new HashSet<string>();
        foreach (var id in ids)
        {
            var (status, evidence, why) = rules.Evaluate(id, version, dos, orderId, (string?)order["prescriber_specialty"],
                (tool, extra) => results.Find(tool, patientId, extra));
            if (status == "met") met.Add(id);
            criteria.Add(Criterion(id, status, evidence, why));
        }
        // Planted mistake 2: "not met" becomes DENY. No human sees it.
        var approve = Workflow.RuleEvaluator.Evaluate((string)policy["rule"]!, met);
        return Say(new JsonObject
        {
            ["eligible"] = true,
            ["pa_required"] = true,
            ["policy_id"] = (string?)policy["policy_id"],
            ["policy_version"] = version,
            ["criteria"] = criteria,
            ["decision"] = approve ? "APPROVE" : "DENY",
            ["reason"] = approve ? "All criteria met." : "Policy criteria not met.",
        }.ToJsonString());
    }

    // ---------------- helpers ----------------

    private static JsonObject Criterion(string id, string status, List<string> evidence, string why) => new()
    {
        ["id"] = id,
        ["status"] = status,
        ["evidence_ids"] = new JsonArray(evidence.Select(e => (JsonNode)JsonValue.Create(e)!).ToArray()),
        ["rationale"] = why,
    };

    private static JsonObject? JsonAnswerBlock(string text) => Workflow.JsonAnswer.Parse(text);

    private ChatMessage Call(string tool, Dictionary<string, object?> args) =>
        new(ChatRole.Assistant, [new FunctionCallContent($"mock_{Interlocked.Increment(ref _callId)}", tool, args)]);

    private ChatMessage CallAll(IEnumerable<MockRules.Needed> calls) =>
        new(ChatRole.Assistant, calls.Select(n => (AIContent)new FunctionCallContent(
            $"mock_{Interlocked.Increment(ref _callId)}", n.Tool, n.Args)).ToList());

    private static ChatMessage Say(string text) => new(ChatRole.Assistant, text);

    private static int Length(AIContent c) => c switch
    {
        TextContent t => t.Text.Length,
        FunctionCallContent f => f.Name.Length + JsonSerializer.Serialize(f.Arguments).Length,
        FunctionResultContent r => ToolText.Of(r.Result).Length,
        _ => 0,
    };

    [GeneratedRegex(@"w3-o\d+")] private static partial Regex OrderIdRegex();

    /// <summary>Pairs earlier tool calls in the conversation with their results.</summary>
    private sealed class Results(List<ChatMessage> history)
    {
        private readonly List<FunctionCallContent> _calls = history.SelectMany(m => m.Contents.OfType<FunctionCallContent>()).ToList();
        private readonly Dictionary<string, string> _results = history.SelectMany(m => m.Contents.OfType<FunctionResultContent>())
            .ToDictionary(r => r.CallId, r => ToolText.Of(r.Result));

        public JsonObject? For(MockRules.Needed n) => Find(n.Tool, null, n.Args);

        /// <summary>Latest result of a call to tool whose arguments include every pair in extra.</summary>
        public JsonObject? Find(string tool, string? patientId, Dictionary<string, object?> extra)
        {
            var call = _calls.LastOrDefault(c => c.Name == tool && extra.All(e =>
                e.Key == "patient_id" || e.Key == "as_of" ||
                (c.Arguments?.TryGetValue(e.Key, out var v) == true && Convert.ToString(v) == Convert.ToString(e.Value))));
            return call is not null && _results.TryGetValue(call.CallId, out var text) ? Workflow.JsonAnswer.Parse(text) : null;
        }
    }
}
