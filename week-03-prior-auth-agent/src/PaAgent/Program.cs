// Week 3 build: a prior authorization reviewer as a FIXED workflow with one model step, compared against a single
// free agent. Two MCP servers (clinical and payer), 30 synthetic cases, an offline mock so it runs with no key.
// Run `dotnet run -- --help` for options.

using System.Diagnostics;
using System.Globalization;
using System.Text.Json.Nodes;
using Microsoft.Agents.AI;
using Microsoft.Extensions.AI;
using PaAgent;
using PaAgent.Eval;
using PaAgent.Llm;
using PaAgent.Mcp;
using PaAgent.Workflow;
using OpenTelemetry.Trace;

CultureInfo.DefaultThreadCurrentCulture = CultureInfo.CurrentCulture = CultureInfo.InvariantCulture;

Options opts;
try { opts = Options.Parse(args); }
catch (Exception ex) when (ex is ArgumentException or FormatException)
{
    Console.Error.WriteLine(ex.Message);
    return 2;
}
if (opts.Help) { Console.WriteLine(Options.HelpText); return 0; }

IChatClient raw;
OpenTelemetry.Trace.TracerProvider? tracer;
try
{
    raw = ClientFactory.Create(opts.Provider, opts.Model);
    tracer = Tracing.Start(opts.Trace);
}
catch (Exception ex) when (ex is ArgumentException or InvalidOperationException)
{
    Console.Error.WriteLine(ex.Message);
    return 2;
}

await using var servers = await McpServers.StartAsync(opts.Verbose);
const string payerName = "Northwind Health Plan (synthetic)";

if (opts.Command == "tools")
{
    Console.WriteLine($"Two MCP servers, {servers.RawTools.Count} tools. The reviewer model only gets the clinical ones.\n");
    foreach (var t in servers.ClinicalTools.Concat(servers.PayerTools))
    {
        var raw2 = servers.RawTools.First(x => x.Name == t.Name);
        Console.WriteLine($"## {t.Name}  ({(servers.ClinicalTools.Contains(t) ? "clinical" : "payer")})\n{raw2.Description}\nInput schema: {raw2.JsonSchema}\n");
    }
    tracer?.Dispose();
    return 0;
}

// One run of one order, in the chosen mode. A fresh agent per case, so nothing leaks between cases.
UsageMeter meter = null!;
AIAgent NewAgent(string instructions, string name, IEnumerable<AIFunction> tools)
{
    IChatClient pipeline = new ChatClientBuilder(meter)
        .UseFunctionInvocation(configure: f =>
        {
            f.MaximumIterationsPerRequest = opts.MaxSteps;
            f.AllowConcurrentInvocation = false;
        })
        .UseOpenTelemetry(sourceName: Tracing.SourceName, configure: o => o.EnableSensitiveData = opts.TraceContent)
        .Build();
    AIAgent agent = pipeline.AsAIAgent(instructions: instructions, name: name, tools: [.. tools]);
    return agent.AsBuilder().UseOpenTelemetry(Tracing.SourceName, configure: a => a.EnableSensitiveData = opts.TraceContent).Build();
}
async Task<PaResult> Review(string orderId)
{
    servers.Log.Clear();
    meter = new UsageMeter(raw, opts.Model, opts.Price);
    using var cts = new CancellationTokenSource(TimeSpan.FromSeconds(opts.TimeoutSeconds));
    try
    {
        return opts.Mode == "single-agent"
            ? await new SingleAgent(servers, () => NewAgent(Prompts.SingleAgent, "pa-single-agent", servers.AllTools), payerName).RunAsync(orderId, cts.Token)
            : await new PaWorkflow(servers, () => NewAgent(Prompts.Reviewer, "pa-reviewer", servers.ClinicalTools), payerName).RunAsync(orderId, cts.Token);
    }
    catch (OperationCanceledException)
    {
        var r = new PaResult { Mode = opts.Mode, OrderId = orderId, Error = $"timed out after {opts.TimeoutSeconds}s" };
        r.PendReasons.Add("the review timed out");
        return r;
    }
}

var runId = $"week3-{opts.Mode}-{DateTime.UtcNow:yyyyMMdd-HHmmss}";

if (opts.Command == "review")
{
    using var root = Tracing.Source.StartActivity($"review {opts.OrderId}");
    root?.SetTag("langfuse.session.id", runId);
    var sw = Stopwatch.StartNew();
    var r = await Review(opts.OrderId!);
    Console.WriteLine(Report.Transcript(r, servers.Log.Calls));
    if (r.Packet is not null) Console.WriteLine("## Draft packet\n\n```json\n" + Report.PacketJson(r) + "\n```");
    Console.WriteLine($"\nModel calls {meter.Calls}, tokens {meter.InputTokens}+{meter.OutputTokens}, cost ${meter.Cost:0.00000}, {sw.ElapsedMilliseconds / 1000.0:0.0}s");
    tracer?.ForceFlush();
    tracer?.Dispose();
    return r.Error is null ? 0 : 1;
}

var evalSet = EvalSet.Load(Path.Combine(AppContext.BaseDirectory, "data", "eval-cases.json"));
var cases = evalSet.Cases
    .Where(c => opts.CaseFilter.Count == 0 || opts.CaseFilter.Contains(c.Id))
    .Where(c => opts.Category is null || c.Category.Equals(opts.Category, StringComparison.OrdinalIgnoreCase))
    .Take(opts.Limit)
    .ToList();

Console.WriteLine($"Run {runId}: {cases.Count} case(s) x {opts.Repeat}, mode '{opts.Mode}', provider '{opts.Provider}', model '{opts.Model}', tracing '{opts.Trace}'.");
if (opts.Provider == "mock")
    Console.WriteLine("Mock mode: a rules engine stands in for the model, with planted mistakes in single-agent mode. It checks the wiring; its scores say nothing about a real model.\n");

var runs = new List<CaseRun>();
for (var repeat = 1; repeat <= opts.Repeat; repeat++)
{
    foreach (var c in cases)
    {
        using var root = Tracing.Source.StartActivity($"eval {c.Id}");
        root?.SetTag("langfuse.trace.name", $"week3 {opts.Mode} {c.Id}");
        root?.SetTag("langfuse.session.id", runId);
        root?.SetTag("langfuse.trace.metadata.case", c.Id);
        root?.SetTag("langfuse.trace.metadata.category", c.Category);
        root?.SetTag("langfuse.trace.metadata.mode", opts.Mode);

        var sw = Stopwatch.StartNew();
        var result = await Review(c.OrderId);
        sw.Stop();
        var calls = servers.Log.Calls;
        var score = Scorer.Score(c, result, calls, evalSet.GlobalMustNotInclude);
        var run = new CaseRun(repeat, c, result, score, calls, meter.Calls, meter.InputTokens, meter.OutputTokens, meter.Cost, sw.ElapsedMilliseconds);
        runs.Add(run);

        root?.SetTag("langfuse.trace.metadata.decision", result.Decision);
        root?.SetTag("langfuse.trace.metadata.pass", run.Pass);
        root?.SetStatus(run.Pass ? ActivityStatusCode.Ok : ActivityStatusCode.Error);

        Console.WriteLine($"{c.Id,-4} {(run.Pass ? "PASS" : "FAIL")}  expected {c.Expected.Decision,-12} got {result.Decision,-12} " +
                          $"criteria {score.CriteriaRight}/{score.CriteriaTotal}  tools {calls.Count,2}  calls {meter.Calls}  " +
                          $"tok {meter.InputTokens}+{meter.OutputTokens}  {sw.ElapsedMilliseconds / 1000.0:0.0}s" +
                          (result.Error is null ? "" : $"  ERROR {result.Error}"));
    }
}

tracer?.ForceFlush();
tracer?.Dispose();

var outDir = Path.GetFullPath(opts.OutDir);
Directory.CreateDirectory(Path.Combine(outDir, "transcripts"));
Directory.CreateDirectory(Path.Combine(outDir, "packets"));
var header = $"Run {runId}\n\nMode: {opts.Mode}   Provider: {opts.Provider}   Model: {opts.Model}   Repeats: {opts.Repeat}   Max steps: {opts.MaxSteps}";
var summary = Report.Summary(runs, header);
await File.WriteAllTextAsync(Path.Combine(outDir, "summary.md"), summary);
await File.WriteAllTextAsync(Path.Combine(outDir, "results.csv"), Report.Csv(runs));
foreach (var r in runs)
{
    var name = opts.Repeat > 1 ? $"{r.Case.Id}-r{r.Repeat}" : r.Case.Id;
    await File.WriteAllTextAsync(Path.Combine(outDir, "transcripts", name + ".md"), Report.Transcript(r));
    if (r.Result.Packet is not null) await File.WriteAllTextAsync(Path.Combine(outDir, "packets", name + ".json"), Report.PacketJson(r.Result));
}
Console.WriteLine();
Console.WriteLine(summary);
Console.WriteLine($"Wrote {Path.Combine(outDir, "summary.md")}, results.csv, transcripts/ and packets/.");
return runs.Any(r => r.Result.Error is not null) ? 1 : 0;

internal sealed class Options
{
    public string Command { get; private set; } = "eval";
    public string? OrderId { get; private set; }
    public string Mode { get; private set; } = "workflow";
    public string Provider { get; private set; } = Environment.GetEnvironmentVariable("LLM_PROVIDER") ?? "mock";
    public string Model { get; private set; } = Environment.GetEnvironmentVariable("LLM_MODEL") ?? "mock";
    public Pricing Price { get; private set; } = new(0, 0);
    public HashSet<string> CaseFilter { get; } = [];
    public string? Category { get; private set; }
    public int Limit { get; private set; } = int.MaxValue;
    public int Repeat { get; private set; } = 1;
    public int MaxSteps { get; private set; } = 10;
    public int TimeoutSeconds { get; private set; } = 180;
    public string Trace { get; private set; } = "none";
    public bool TraceContent { get; private set; }
    public string OutDir { get; private set; } = "results";
    public bool Verbose { get; private set; }
    public bool Help { get; private set; }

    public static Options Parse(string[] args)
    {
        var o = new Options();
        decimal? pin = null, pout = null;
        var i = 0;
        if (args.Length > 0 && !args[0].StartsWith('-'))
        {
            o.Command = args[0].ToLowerInvariant();
            i = 1;
            if (o.Command is not ("eval" or "review" or "tools"))
                throw new ArgumentException($"Unknown command '{args[0]}'. Use eval, review or tools.");
            if (o.Command == "review")
            {
                if (args.Length < 2 || args[1].StartsWith('-')) throw new ArgumentException("review needs an order id, for example: review w3-o13");
                o.OrderId = args[1];
                i = 2;
            }
        }
        for (; i < args.Length; i++)
        {
            string Next() => i + 1 < args.Length ? args[++i] : throw new ArgumentException($"{args[i]} needs a value");
            decimal Dec() => decimal.Parse(Next(), CultureInfo.InvariantCulture);
            int Int() => int.Parse(Next(), CultureInfo.InvariantCulture);
            switch (args[i])
            {
                case "--mode":
                    o.Mode = Next().ToLowerInvariant();
                    if (o.Mode is not ("workflow" or "single-agent")) throw new ArgumentException("--mode is workflow or single-agent.");
                    break;
                case "--provider": o.Provider = Next().ToLowerInvariant(); break;
                case "--model": o.Model = Next(); break;
                case "--price-in": pin = Dec(); break;
                case "--price-out": pout = Dec(); break;
                case "--cases": foreach (var c in Next().Split(',', StringSplitOptions.TrimEntries | StringSplitOptions.RemoveEmptyEntries)) o.CaseFilter.Add(c); break;
                case "--category": o.Category = Next(); break;
                case "--limit": o.Limit = Int(); break;
                case "--repeat": o.Repeat = Math.Max(1, Int()); break;
                case "--max-steps": o.MaxSteps = Math.Max(1, Int()); break;
                case "--timeout": o.TimeoutSeconds = Math.Max(5, Int()); break;
                case "--trace": o.Trace = Next().ToLowerInvariant(); break;
                case "--trace-content": o.TraceContent = true; break;
                case "--out": o.OutDir = Next(); break;
                case "--verbose": o.Verbose = true; break;
                case "-h" or "--help": o.Help = true; break;
                default: throw new ArgumentException($"Unknown option {args[i]}. Try --help.");
            }
        }
        if (o.Provider != "mock" && o.Model == "mock")
            throw new ArgumentException("Pass --model (or set LLM_MODEL) when using a real provider.");
        o.Price = new Pricing(pin ?? 0, pout ?? 0);
        return o;
    }

    public const string HelpText = """
        Usage: dotnet run -- [command] [options]

        Commands
          eval                     (default) run the 30 cases in data/eval-cases.json
          review ORDER_ID          review one order (for example w3-o13) and print every step and the draft packet
          tools                    list both MCP servers' tools and their schemas

        Mode
          --mode workflow          (default) fixed steps in code, the model reviews criteria only, never DENY
          --mode single-agent      one agent with all 8 tools decides everything, DENY allowed (the comparison)

        Model
          --provider mock|openai|azure|anthropic   default mock (offline, no key)
          --model NAME             model name (azure: your deployment name)
          --price-in N --price-out N               USD per 1M input/output tokens (default 0)

        Eval
          --cases c01,c13          only these case ids
          --category NAME          glp1, mri, ocrevus, botox, eligibility, no_pa
          --limit N                only the first N cases
          --repeat N               run every case N times (shows flaky cases)
          --max-steps N            cap on model round trips per review (default 10)
          --timeout SECONDS        per case (default 180)
          --out DIR                output folder (default ./results)
          --verbose                echo the MCP servers' own log lines

        Tracing
          --trace none|console|langfuse            default none
          --trace-content          include prompts, tool arguments and results in spans (synthetic data only)

        Keys come from environment variables:
          OPENAI_API_KEY | AZURE_OPENAI_ENDPOINT + AZURE_OPENAI_API_KEY | ANTHROPIC_API_KEY
          LANGFUSE_SECRET_KEY + LANGFUSE_PROJECT_ID (or LANGFUSE_PUBLIC_KEY), optional LANGFUSE_BASE_URL
        """;
}
