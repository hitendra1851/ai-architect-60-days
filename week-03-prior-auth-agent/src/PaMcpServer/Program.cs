// Week 3 build: one MCP server program that runs in one of two roles, the way a real prior auth system splits by owner.
//
//   --role clinical   the provider's EHR side: order, conditions, medication history, labs, clinical notes (FHIR R4)
//   --role payer      the health plan's side: eligibility, which codes need prior auth, versioned coverage policies
//
// The agent starts each role as its own process, so a tool on one side can never read the other side's data.
// Microsoft's prior auth accelerator splits its MCP servers the same way: one per system of record.
//
// IMPORTANT: stdout carries the MCP protocol. Every log line goes to stderr.

using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;
using Microsoft.Extensions.Logging;
using PaMcpServer.Data;
using PaMcpServer.Tools;

string? role = null;
for (var i = 0; i < args.Length; i++)
{
    switch (args[i])
    {
        case "--role" when i + 1 < args.Length: role = args[++i].ToLowerInvariant(); break;
        default:
            Console.Error.WriteLine($"Unknown option {args[i]}. Use --role clinical|payer.");
            return 2;
    }
}
if (role is not ("clinical" or "payer"))
{
    Console.Error.WriteLine("Pass --role clinical or --role payer.");
    return 2;
}

var builder = Host.CreateEmptyApplicationBuilder(settings: null);
builder.Logging.AddConsole(o => o.LogToStandardErrorThreshold = LogLevel.Trace);
builder.Logging.SetMinimumLevel(LogLevel.Information);
builder.Logging.AddFilter("ModelContextProtocol", LogLevel.Warning);
builder.Logging.AddFilter("Microsoft.Hosting", LogLevel.Warning);

var dataDir = Path.Combine(AppContext.BaseDirectory, "data");
var mcp = builder.Services.AddMcpServer(o => o.ServerInfo = new() { Name = $"pa-{role}", Version = "0.3.0" })
    .WithStdioServerTransport();

if (role == "clinical")
{
    builder.Services.AddSingleton(EhrStore.Load(Path.Combine(dataDir, "ehr-bundle.json")));
    mcp.WithTools<ClinicalTools>();
}
else
{
    builder.Services.AddSingleton(PayerStore.Load(Path.Combine(dataDir, "payer.json")));
    mcp.WithTools<PayerTools>();
}

var app = builder.Build();
app.Services.GetRequiredService<ILoggerFactory>().CreateLogger("startup")
    .LogInformation("pa-{Role} MCP server ready", role);
await app.RunAsync();
return 0;
