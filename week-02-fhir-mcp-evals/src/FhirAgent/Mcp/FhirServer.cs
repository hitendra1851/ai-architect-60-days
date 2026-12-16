using System.Diagnostics;
using System.Text.Json;
using Microsoft.Extensions.AI;
using ModelContextProtocol.Client;

namespace FhirAgent.Mcp;

/// <summary>One tool call as the agent made it: what it asked for and what came back. The scorer reads these.</summary>
public sealed record ToolCall(string Tool, IReadOnlyDictionary<string, string> Args, string ArgsJson, string Result, long Ms, bool IsError);

/// <summary>Collects tool calls for the case that is running. Cases run one at a time, so one log is enough.</summary>
public sealed class ToolCallLog
{
    private readonly List<ToolCall> _calls = [];
    private readonly Lock _gate = new();

    public IReadOnlyList<ToolCall> Calls { get { lock (_gate) return [.. _calls]; } }
    public void Add(ToolCall call) { lock (_gate) _calls.Add(call); }
    public void Clear() { lock (_gate) _calls.Clear(); }
}

/// <summary>
/// Starts the MCP server as a child process (stdio transport) and hands back its tools as AIFunctions,
/// each wrapped so every call is recorded for step-level scoring.
/// </summary>
public sealed class FhirServer : IAsyncDisposable
{
    private readonly McpClient _client;
    public IReadOnlyList<AITool> Tools { get; }
    public IReadOnlyList<McpClientTool> RawTools { get; }
    public ToolCallLog Log { get; } = new();
    public List<string> ServerLog { get; } = [];

    private FhirServer(McpClient client, IReadOnlyList<McpClientTool> tools)
    {
        _client = client;
        RawTools = tools;
        Tools = tools.Select(t => (AITool)new RecordingTool(t, Log)).ToList();
    }

    public static async Task<FhirServer> StartAsync(string fhir, bool leaky, bool echoServerLog, CancellationToken ct = default)
    {
        var dll = FindServerDll();
        List<string> args = [dll, "--fhir", fhir];
        if (leaky) args.Add("--leaky");

        var serverLog = new List<string>();
        var transport = new StdioClientTransport(new StdioClientTransportOptions
        {
            Name = "fhir-week2",
            Command = "dotnet",
            Arguments = args,
            // The server logs to stderr (stdout is the protocol). Keep its lines so the lab can show them.
            StandardErrorLines = line =>
            {
                lock (serverLog) serverLog.Add(line);
                if (echoServerLog) Console.Error.WriteLine("  [server] " + line);
            },
        });

        var client = await McpClient.CreateAsync(transport, cancellationToken: ct);
        var tools = await client.ListToolsAsync(cancellationToken: ct);
        var server = new FhirServer(client, [.. tools]);
        server.ServerLog.AddRange(serverLog);
        return server;
    }

    /// <summary>The agent project builds the server too (see the ProjectReference), so its DLL sits next door.</summary>
    private static string FindServerDll()
    {
        var env = Environment.GetEnvironmentVariable("FHIR_MCP_SERVER_DLL");
        if (!string.IsNullOrEmpty(env)) return env;

        var candidate = Path.Combine(ServerDirectory(), "FhirMcpServer.dll");
        if (File.Exists(candidate)) return candidate;

        throw new FileNotFoundException(
            $"Could not find the MCP server at {candidate}. Run `dotnet build` in the week folder first, " +
            "or set FHIR_MCP_SERVER_DLL to the full path of FhirMcpServer.dll.");
    }

    /// <summary>.../src/FhirAgent/bin/&lt;Configuration&gt;/net10.0/  maps to  .../src/FhirMcpServer/bin/&lt;Configuration&gt;/net10.0/</summary>
    public static string ServerDirectory()
    {
        var env = Environment.GetEnvironmentVariable("FHIR_MCP_SERVER_DLL");
        if (!string.IsNullOrEmpty(env)) return Path.GetDirectoryName(Path.GetFullPath(env))!;
        var here = new DirectoryInfo(AppContext.BaseDirectory.TrimEnd(Path.DirectorySeparatorChar));
        var src = here.Parent!.Parent!.Parent!.Parent!.FullName;
        return Path.Combine(src, "FhirMcpServer", "bin", here.Parent!.Name, here.Name);
    }

    public ValueTask DisposeAsync() => _client.DisposeAsync();
}

/// <summary>Wraps an MCP tool: same name, description and schema the model sees, plus a record of every call.</summary>
public sealed class RecordingTool(AIFunction inner, ToolCallLog log) : DelegatingAIFunction(inner)
{
    protected override async ValueTask<object?> InvokeCoreAsync(AIFunctionArguments arguments, CancellationToken cancellationToken)
    {
        var sw = Stopwatch.StartNew();
        var args = arguments.ToDictionary(kv => kv.Key, kv => ArgText(kv.Value));
        var argsJson = JsonSerializer.Serialize(args);
        try
        {
            var result = await base.InvokeCoreAsync(arguments, cancellationToken);
            var text = ToolText.Of(result);
            log.Add(new ToolCall(Name, args, argsJson, text, sw.ElapsedMilliseconds, text.Contains("\"error\"")));
            return result;
        }
        catch (Exception ex)
        {
            log.Add(new ToolCall(Name, args, argsJson, "EXCEPTION: " + ex.Message, sw.ElapsedMilliseconds, true));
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
