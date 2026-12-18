using System.Diagnostics;
using System.Net.Http.Headers;
using System.Text;
using OpenTelemetry;
using OpenTelemetry.Exporter;
using OpenTelemetry.Resources;
using OpenTelemetry.Trace;

namespace PaAgent;

/// <summary>
/// OpenTelemetry setup. Agent Framework, Microsoft.Extensions.AI and the MCP client all emit spans that follow the
/// OpenTelemetry GenAI conventions (invoke_agent, chat, execute_tool). We add one root span per case and one span per workflow step (eligibility, requirement, policy, review, validate, decide).
///
///   --trace console    print spans to the terminal (no account needed)
///   --trace langfuse   send spans to Langfuse over OTLP/HTTP. Set, from your Langfuse project settings:
///                        LANGFUSE_SECRET_KEY and LANGFUSE_PROJECT_ID   (Bearer auth, current docs), or
///                        LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY   (Basic auth, older setups)
///                      and optionally LANGFUSE_BASE_URL (default https://cloud.langfuse.com; US: https://us.cloud.langfuse.com)
///
/// Prompts, tool arguments and tool results are NOT recorded unless you pass --trace-content. Leave it off for
/// anything that could hold real patient data. Week 4 is about exactly this.
/// </summary>
public static class Tracing
{
    public const string SourceName = "PaAgent";
    public static readonly ActivitySource Source = new(SourceName);

    public static TracerProvider? Start(string mode)
    {
        if (mode == "none") return null;

        var builder = Sdk.CreateTracerProviderBuilder()
            .SetResourceBuilder(ResourceBuilder.CreateDefault().AddService("prior-auth-agent-week3"))
            .AddSource(SourceName, "Experimental.ModelContextProtocol");

        switch (mode)
        {
            case "console":
                builder.AddConsoleExporter();
                break;
            case "langfuse":
                var baseUrl = (Environment.GetEnvironmentVariable("LANGFUSE_BASE_URL") ?? "https://cloud.langfuse.com").TrimEnd('/');
                var secret = Env("LANGFUSE_SECRET_KEY");
                var projectId = Environment.GetEnvironmentVariable("LANGFUSE_PROJECT_ID");
                var publicKey = Environment.GetEnvironmentVariable("LANGFUSE_PUBLIC_KEY");
                if (string.IsNullOrEmpty(projectId) && string.IsNullOrEmpty(publicKey))
                    throw new InvalidOperationException("Set LANGFUSE_PROJECT_ID (or LANGFUSE_PUBLIC_KEY for Basic auth) as well as LANGFUSE_SECRET_KEY.");

                builder.AddOtlpExporter(o =>
                {
                    o.Endpoint = new Uri(baseUrl + "/api/public/otel/v1/traces");
                    o.Protocol = OtlpExportProtocol.HttpProtobuf; // Langfuse does not accept gRPC
                    o.HttpClientFactory = () =>
                    {
                        var http = new HttpClient();
                        http.DefaultRequestHeaders.Authorization = string.IsNullOrEmpty(projectId)
                            ? new AuthenticationHeaderValue("Basic", Convert.ToBase64String(Encoding.UTF8.GetBytes($"{publicKey}:{secret}")))
                            : new AuthenticationHeaderValue("Bearer", secret);
                        if (!string.IsNullOrEmpty(projectId)) http.DefaultRequestHeaders.Add("langfuse-project-id", projectId);
                        // Without this header Langfuse may take up to 10 minutes to show OTLP spans.
                        http.DefaultRequestHeaders.Add("x-langfuse-ingestion-version", "4");
                        return http;
                    };
                });
                break;
            default:
                throw new ArgumentException($"Unknown --trace '{mode}'. Use none, console or langfuse.");
        }
        return builder.Build();
    }

    private static string Env(string name) =>
        Environment.GetEnvironmentVariable(name) is { Length: > 0 } v ? v : throw new InvalidOperationException($"Set {name} first.");
}
