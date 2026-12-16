// Week 2 build: an MCP server (stdio) that exposes three narrow FHIR tools.
// The agent project starts this process itself; you rarely run it by hand.
//
//   --fhir fixtures            (default) read the bundled synthetic data in data/synthetic-bundle.json
//   --fhir https://host/fhir   read any FHIR R4 server, e.g. a local HAPI container or the public HAPI sandbox
//   --leaky                    return raw FHIR resources instead of the minimum-necessary view (for the lab only)
//
// IMPORTANT: stdout carries the MCP protocol. Every log line goes to stderr.

using FhirMcpServer.Fhir;
using FhirMcpServer.Tools;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;
using Microsoft.Extensions.Logging;

var fhir = Environment.GetEnvironmentVariable("FHIR_BASE_URL") ?? "fixtures";
var leaky = Environment.GetEnvironmentVariable("FHIR_TOOLS_LEAKY") == "1";
for (var i = 0; i < args.Length; i++)
{
    switch (args[i])
    {
        case "--fhir" when i + 1 < args.Length: fhir = args[++i]; break;
        case "--leaky": leaky = true; break;
        default:
            Console.Error.WriteLine($"Unknown option {args[i]}. Use --fhir fixtures|URL and --leaky.");
            return 2;
    }
}

var builder = Host.CreateEmptyApplicationBuilder(settings: null);
builder.Logging.AddConsole(o => o.LogToStandardErrorThreshold = LogLevel.Trace);
builder.Logging.SetMinimumLevel(LogLevel.Information);
builder.Logging.AddFilter("ModelContextProtocol", LogLevel.Warning);
builder.Logging.AddFilter("Microsoft.Hosting", LogLevel.Warning);

builder.Services.AddSingleton(new ToolSettings(leaky));
if (fhir.Equals("fixtures", StringComparison.OrdinalIgnoreCase))
{
    builder.Services.AddSingleton<IFhirSource>(
        FixtureFhirSource.Load(Path.Combine(AppContext.BaseDirectory, "data", "synthetic-bundle.json")));
}
else
{
    builder.Services.AddSingleton<IFhirSource>(new HttpFhirSource(new Uri(fhir.TrimEnd('/') + "/")));
}

builder.Services
    .AddMcpServer(o => o.ServerInfo = new() { Name = "fhir-week2", Version = "0.2.0" })
    .WithStdioServerTransport()
    .WithTools<FhirTools>();

var app = builder.Build();
app.Services.GetRequiredService<ILoggerFactory>().CreateLogger("startup")
    .LogInformation("fhir-week2 MCP server ready. Source: {Source}. Leaky tools: {Leaky}", fhir, leaky);
await app.RunAsync();
return 0;
