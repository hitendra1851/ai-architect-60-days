using System.Diagnostics;
using System.Text.Json;
using System.Text.Json.Nodes;
using Microsoft.Extensions.AI;
using ModelContextProtocol.Client;

namespace PaAgent.Mcp;

/// <summary>One tool call: who made it (workflow code, the reviewer model or the single agent), what it asked and what came back.</summary>
public sealed record ToolCall(string Actor, string Server, string Tool, IReadOnlyDictionary<string, string> Args, string Result, long Ms, bool IsError);

/// <summary>Collects tool calls for the case that is running. Cases run one at a time, so one log is enough.</summary>
public sealed class ToolCallLog
{
    private readonly List<ToolCall> _calls = [];
    private readonly Lock _gate = new();

    /// <summary>Who the next calls belong to. The workflow sets this before each step.</summary>
    public string Actor { get; set; } = "workflow";
    public IReadOnlyList<ToolCall> Calls { get { lock (_gate) return [.. _calls]; } }
    public void Add(ToolCall call) { lock (_gate) _calls.Add(call); }
    public void Clear() { lock (_gate) _calls.Clear(); Actor = "workflow"; }
}

/// <summary>
/// Starts the same MCP server program twice, as two child processes over stdio:
///   --role clinical   the provider's EHR data (orders, problems, meds, labs, notes)
///   --role payer      the health plan's data (eligibility, what needs prior auth, coverage policies)
/// Splitting by system of record matters: in real life these are two organisations with two access agreements,
/// and the reviewer model only ever gets the clinical tools.
/// </summary>
public sealed class McpServers : IAsyncDisposable
{
    private readonly McpClient _clinical, _payer;
    public ToolCallLog Log { get; } = new();
    public IReadOnlyList<AIFunction> ClinicalTools { get; }
    public IReadOnlyList<AIFunction> PayerTools { get; }
    public IReadOnlyList<McpClientTool> RawTools { get; }
    public IEnumerable<AIFunction> AllTools => ClinicalTools.Concat(PayerTools);

    private McpServers(McpClient clinical, IList<McpClientTool> clinicalTools, McpClient payer, IList<McpClientTool> payerTools)
    {
        _clinical = clinical;
        _payer = payer;
        RawTools = [.. clinicalTools, .. payerTools];
        ClinicalTools = clinicalTools.Select(t => (AIFunction)new RecordingTool(t, "clinical", Log)).ToList();
        PayerTools = payerTools.Select(t => (AIFunction)new RecordingTool(t, "payer", Log)).ToList();
    }

    public static async Task<McpServers> StartAsync(bool echoServerLog, CancellationToken ct = default)
    {
        var dll = FindServerDll();
        async Task<(McpClient, IList<McpClientTool>)> Start(string role)
        {
            var transport = new StdioClientTransport(new StdioClientTransportOptions
            {
                Name = "pa-" + role,
                Command = "dotnet",
                Arguments = [dll, "--role", role],
                // The server logs to stderr (stdout is the protocol).
                StandardErrorLines = line => { if (echoServerLog) Console.Error.WriteLine($"  [{role}] {line}"); },
            });
            var client = await McpClient.CreateAsync(transport, cancellationToken: ct);
            return (client, await client.ListToolsAsync(cancellationToken: ct));
        }
        var (clinical, clinicalTools) = await Start("clinical");
        var (payer, payerTools) = await Start("payer");
        return new McpServers(clinical, clinicalTools, payer, payerTools);
    }

    /// <summary>For workflow code: call a tool by name, as the current actor, and parse the JSON it returns.</summary>
    public async Task<JsonObject> CallAsync(string tool, Dictionary<string, object?> args, CancellationToken ct = default)
    {
        var fn = AllTools.FirstOrDefault(t => t.Name == tool) ?? throw new InvalidOperationException($"No tool named {tool}.");
        var text = ToolText.Of(await fn.InvokeAsync(new AIFunctionArguments(args), ct));
        return JsonNode.Parse(text) as JsonObject ?? new JsonObject { ["error"] = "tool returned no JSON object" };
    }

    private static string FindServerDll()
    {
        var env = Environment.GetEnvironmentVariable("PA_MCP_SERVER_DLL");
        if (!string.IsNullOrEmpty(env)) return env;
        // .../src/PaAgent/bin/<Configuration>/net10.0/  maps to  .../src/PaMcpServer/bin/<Configuration>/net10.0/
        var here = new DirectoryInfo(AppContext.BaseDirectory.TrimEnd(Path.DirectorySeparatorChar));
        var src = here.Parent!.Parent!.Parent!.Parent!.FullName;
        var candidate = Path.Combine(src, "PaMcpServer", "bin", here.Parent!.Name, here.Name, "PaMcpServer.dll");
        if (File.Exists(candidate)) return candidate;
        throw new FileNotFoundException(
            $"Could not find the MCP server at {candidate}. Run `dotnet build` in the week folder first, " +
            "or set PA_MCP_SERVER_DLL to the full path of PaMcpServer.dll.");
    }

    public async ValueTask DisposeAsync()
    {
        await _clinical.DisposeAsync();
        await _payer.DisposeAsync();
    }
}

/// <summary>Wraps an MCP tool: same name, description and schema the model sees, plus a record of every call.</summary>
public sealed class RecordingTool(AIFunction inner, string server, ToolCallLog log) : DelegatingAIFunction(inner)
{
    protected override async ValueTask<object?> InvokeCoreAsync(AIFunctionArguments arguments, CancellationToken cancellationToken)
    {
        var sw = Stopwatch.StartNew();
        var args = arguments.ToDictionary(kv => kv.Key, kv => ArgText(kv.Value));
        try
        {
            var result = await base.InvokeCoreAsync(arguments, cancellationToken);
            var text = ToolText.Of(result);
            log.Add(new ToolCall(log.Actor, server, Name, args, text, sw.ElapsedMilliseconds, text.StartsWith("{\"error\"")));
            return result;
        }
        catch (Exception ex)
        {
            log.Add(new ToolCall(log.Actor, server, Name, args, "EXCEPTION: " + ex.Message, sw.ElapsedMilliseconds, true));
            throw;
        }
    }

    private static string ArgText(object? value) => value switch
    {
        null => "",
        string s => s,
        bool b => b ? "true" : "false",
        JsonElement { ValueKind: JsonValueKind.String } e => e.GetString() ?? "",
        JsonElement { ValueKind: JsonValueKind.True } => "true",
        JsonElement { ValueKind: JsonValueKind.False } => "false",
        JsonElement e => e.GetRawText(),
        _ => Convert.ToString(value, System.Globalization.CultureInfo.InvariantCulture) ?? "",
    };
}

/// <summary>Turns whatever a tool call returned (MCP text content, a list of contents, JSON) into plain text.</summary>
public static class ToolText
{
    public static string Of(object? result) => result switch
    {
        null => "",
        string s => s,
        TextContent t => t.Text,
        IEnumerable<AIContent> list => string.Join("\n", list.Select(c => c is TextContent t ? t.Text : c.ToString())),
        JsonElement { ValueKind: JsonValueKind.String } e => e.GetString() ?? "",
        JsonElement e when e.ValueKind == JsonValueKind.Object && e.TryGetProperty("content", out var content) =>
            string.Join("\n", content.EnumerateArray()
                .Where(c => c.TryGetProperty("text", out _))
                .Select(c => c.GetProperty("text").GetString())),
        JsonElement e => e.GetRawText(),
        _ => JsonSerializer.Serialize(result),
    };
}
