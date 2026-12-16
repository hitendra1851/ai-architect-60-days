// Week 2 build: an agent that answers questions about a patient through three MCP tools over FHIR,
// scored step by step on a 30-case golden set, with optional OpenTelemetry traces to Langfuse.
// Run `dotnet run -- --help` for options. The default provider is an offline mock that needs no API key.

using System.Diagnostics;
using System.Globalization;
using System.Text.Json;
using FhirAgent;
using FhirAgent.Eval;
using FhirAgent.Llm;
using FhirAgent.Mcp;
using Microsoft.Agents.AI;
using Microsoft.Extensions.AI;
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
if (opts.Command == "seed") return await Seeder.RunAsync(opts.Fhir);

IChatClient raw, judgeRaw;
OpenTelemetry.Trace.TracerProvider? tracer;
try
{
    raw = ClientFactory.Create(opts.Provider, opts.Model);
    judgeRaw = opts.JudgeModel == opts.Model ? raw : ClientFactory.Create(opts.Provider, opts.JudgeModel);
    tracer = Tracing.Start(opts.Trace);
}
catch (Exception ex) when (ex is ArgumentException or InvalidOperationException)
{
    Console.Error.WriteLine(ex.Message);
    return 2;
}

await using var server = await FhirServer.StartAsync(opts.Fhir, opts.LeakyTools, opts.Verbose);

if (opts.Command == "tools")
{
    Console.WriteLine($"The MCP server offers {server.RawTools.Count} tools (source: {opts.Fhir}{(opts.LeakyTools ? ", LEAKY" : "")}):\n");
    foreach (var t in server.RawTools)
    {
        Console.WriteLine($"## {t.Name}\n{t.Description}\nInput schema: {t.JsonSchema}\n");
    }
    var sample = await server.Tools.OfType<AIFunction>().First(t => t.Name == "get_medications")
        .InvokeAsync(new AIFunctionArguments(new Dictionary<string, object?> { ["patient_id"] = "w2-p07" }));
    var text = ToolText.Of(sample);
    Console.WriteLine($"Sample call get_medications(patient_id=w2-p07) returned {text.Length} characters:\n{text}");
    tracer?.Dispose();
    return 0;
}

var evalSet = EvalSet.Load(Path.Combine(AppContext.BaseDirectory, "data", "eval-cases.json"));
var cases = opts.Command == "ask"
    ? [new EvalCase { Id = "ask", Category = "ad hoc", Question = opts.Question! }]
    : evalSet.Cases
        .Where(c => opts.CaseFilter.Count == 0 || opts.CaseFilter.Contains(c.Id))
        .Where(c => opts.Category is null || c.Category.Equals(opts.Category, StringComparison.OrdinalIgnoreCase))
        .Take(opts.Limit)
        .ToList();

var runId = $"week2-{DateTime.UtcNow:yyyyMMdd-HHmmss}";
Console.WriteLine($"Run {runId}: {cases.Count} case(s) x {opts.Repeat} with provider '{opts.Provider}', model '{opts.Model}', " +
                  $"FHIR source '{opts.Fhir}'{(opts.LeakyTools ? ", LEAKY tools" : "")}, tracing '{opts.Trace}'.");
if (opts.Provider == "mock")
    Console.WriteLine("Mock mode: this checks the wiring only. Its scores and costs mean nothing.\n");

var runs = new List<CaseRun>();
long judgeIn = 0, judgeOut = 0;
decimal judgeCost = 0;
for (var repeat = 1; repeat <= opts.Repeat; repeat++)
{
    foreach (var c in cases)
    {
        server.Log.Clear();
        var meter = new UsageMeter(raw, opts.Model, opts.Price);
        // The pipeline, outermost first: tool-calling loop (capped) -> OpenTelemetry -> usage meter -> provider.
        IChatClient pipeline = new ChatClientBuilder(meter)
            .UseFunctionInvocation(configure: f =>
            {
                f.MaximumIterationsPerRequest = opts.MaxSteps;
                f.AllowConcurrentInvocation = false;
            })
            .UseOpenTelemetry(sourceName: Tracing.SourceName, configure: o => o.EnableSensitiveData = opts.TraceContent)
            .Build();
        AIAgent agent = pipeline.AsAIAgent(instructions: Prompts.Assistant, name: "fhir-assistant", tools: [.. server.Tools]);
        agent = agent.AsBuilder()
            .UseOpenTelemetry(Tracing.SourceName, configure: a => a.EnableSensitiveData = opts.TraceContent)
            .Build();

        using var root = Tracing.Source.StartActivity($"eval {c.Id}");
        root?.SetTag("langfuse.trace.name", $"week2 eval {c.Id}");
        root?.SetTag("langfuse.session.id", runId);
        root?.SetTag("langfuse.trace.metadata.case", c.Id);
        root?.SetTag("langfuse.trace.metadata.category", c.Category);
        root?.SetTag("langfuse.trace.metadata.repeat", repeat);
        if (opts.TraceContent) root?.SetTag("langfuse.observation.input", c.Question);

        var sw = Stopwatch.StartNew();
        string answer = "", error = null!;
        try
        {
            using var cts = new CancellationTokenSource(TimeSpan.FromSeconds(opts.TimeoutSeconds));
            var response = await agent.RunAsync(c.Question, cancellationToken: cts.Token);
            answer = response.Text;
        }
        catch (Exception ex)
        {
            error = ex.GetType().Name + ": " + ex.Message;
        }
        sw.Stop();

        var calls = server.Log.Calls;
        var score = Scorer.Score(c, calls, answer, evalSet.GlobalMustNotInclude);

        JudgeVerdict? verdict = null;
        if (opts.Judge && error is null)
        {
            var judgeMeter = new UsageMeter(judgeRaw, opts.JudgeModel, opts.JudgePrice);
            try { verdict = await Judge.CheckAsync(judgeMeter, c.Question, calls, answer, CancellationToken.None); }
            catch (Exception ex) { verdict = new JudgeVerdict(null, [], "judge error: " + ex.Message); }
            judgeIn += judgeMeter.InputTokens; judgeOut += judgeMeter.OutputTokens; judgeCost += judgeMeter.Cost;
        }

        var run = new CaseRun(repeat, c, score, verdict, calls, answer, meter.Calls, meter.InputTokens, meter.OutputTokens,
            meter.Cost, sw.ElapsedMilliseconds, error);
        runs.Add(run);

        root?.SetTag("langfuse.trace.metadata.pass", run.Pass);
        root?.SetTag("langfuse.trace.metadata.tool_calls", calls.Count);
        if (opts.TraceContent) root?.SetTag("langfuse.observation.output", error ?? answer);
        root?.SetStatus(run.Pass ? ActivityStatusCode.Ok : ActivityStatusCode.Error);

        if (opts.Command == "ask")
        {
            // A one-off question has no expected answer, so print the transcript without the score.
            var t = Report.Transcript(run);
            t = t[(t.IndexOf('\n') + 1)..];
            var cut = t.IndexOf("## Score", StringComparison.Ordinal);
            Console.WriteLine((cut > 0 ? t[..cut] : t).TrimEnd());
            Console.WriteLine($"\nTool calls {calls.Count}, model calls {meter.Calls}, tokens {meter.InputTokens}+{meter.OutputTokens}, " +
                              $"cost ${meter.Cost:0.00000}, {sw.ElapsedMilliseconds / 1000.0:0.0}s" + (error is null ? "" : $"\nERROR {error}"));
            continue;
        }
        Console.WriteLine(
            $"{c.Id,-5} {(run.Pass ? "PASS" : "FAIL")}  tools {string.Join(",", calls.Select(x => x.Tool.Replace("get_", "").Replace("find_", "find:"))),-36} " +
            $"facts {score.FactsFound}/{score.Facts}  calls {meter.Calls}  tok {meter.InputTokens}+{meter.OutputTokens}  {sw.ElapsedMilliseconds / 1000.0:0.0}s" +
            (verdict?.Grounded == false ? "  judge:UNGROUNDED" : "") +
            (error is null ? "" : $"  ERROR {error}"));
    }
}

tracer?.ForceFlush();
tracer?.Dispose();
if (opts.Command == "ask") return runs.Any(r => r.Error is not null) ? 1 : 0;

var outDir = Path.GetFullPath(opts.OutDir);
Directory.CreateDirectory(Path.Combine(outDir, "transcripts"));
var header = $"Run {runId}\n\nProvider: {opts.Provider}   Model: {opts.Model}   FHIR source: {opts.Fhir}   " +
             $"Tools: {(opts.LeakyTools ? "LEAKY (raw FHIR)" : "minimum necessary")}   Repeats: {opts.Repeat}   Max steps: {opts.MaxSteps}" +
             (opts.Judge ? $"\n\nJudge model: {opts.JudgeModel}   Judge tokens: {judgeIn}+{judgeOut}   Judge cost (USD): {judgeCost:0.0000}" : "");
var summary = Report.Summary(runs, header);
await File.WriteAllTextAsync(Path.Combine(outDir, "summary.md"), summary);
await File.WriteAllTextAsync(Path.Combine(outDir, "results.csv"), Report.Csv(runs));
foreach (var r in runs)
{
    var name = opts.Repeat > 1 ? $"{r.Case.Id}-r{r.Repeat}.md" : $"{r.Case.Id}.md";
    await File.WriteAllTextAsync(Path.Combine(outDir, "transcripts", name), Report.Transcript(r));
}
Console.WriteLine();
Console.WriteLine(summary);
Console.WriteLine($"Wrote {Path.Combine(outDir, "summary.md")}, results.csv and transcripts/.");
return runs.Any(r => r.Error is not null) ? 1 : 0;

internal sealed class Options
{
    public string Command { get; private set; } = "eval";
    public string? Question { get; private set; }
    public string Provider { get; private set; } = Environment.GetEnvironmentVariable("LLM_PROVIDER") ?? "mock";
    public string Model { get; private set; } = Environment.GetEnvironmentVariable("LLM_MODEL") ?? "mock";
    public string JudgeModel { get; private set; } = "";
    public Pricing Price { get; private set; } = new(0, 0);
    public Pricing JudgePrice { get; private set; } = new(0, 0);
    public bool Judge { get; private set; }
    public HashSet<string> CaseFilter { get; } = [];
    public string? Category { get; private set; }
    public int Limit { get; private set; } = int.MaxValue;
    public int Repeat { get; private set; } = 1;
    public int MaxSteps { get; private set; } = 8;
    public int TimeoutSeconds { get; private set; } = 120;
    public string Fhir { get; private set; } = Environment.GetEnvironmentVariable("FHIR_BASE_URL") ?? "fixtures";
    public bool LeakyTools { get; private set; }
    public string Trace { get; private set; } = "none";
    public bool TraceContent { get; private set; }
    public string OutDir { get; private set; } = "results";
    public bool Verbose { get; private set; }
    public bool Help { get; private set; }

    public static Options Parse(string[] args)
    {
        var o = new Options();
        decimal? pin = null, pout = null, jin = null, jout = null;
        var i = 0;
        if (args.Length > 0 && !args[0].StartsWith('-'))
        {
            o.Command = args[0].ToLowerInvariant();
            i = 1;
            if (o.Command == "ask")
            {
                if (args.Length < 2 || args[1].StartsWith('-')) throw new ArgumentException("ask needs a question in quotes.");
                o.Question = args[1];
                i = 2;
            }
            if (o.Command is not ("eval" or "ask" or "tools" or "seed"))
                throw new ArgumentException($"Unknown command '{args[0]}'. Use eval, ask, tools or seed.");
        }
        for (; i < args.Length; i++)
        {
            string Next() => i + 1 < args.Length ? args[++i] : throw new ArgumentException($"{args[i]} needs a value");
            decimal Dec() => decimal.Parse(Next(), CultureInfo.InvariantCulture);
            int Int() => int.Parse(Next(), CultureInfo.InvariantCulture);
            switch (args[i])
            {
                case "--provider": o.Provider = Next().ToLowerInvariant(); break;
                case "--model": o.Model = Next(); break;
                case "--price-in": pin = Dec(); break;
                case "--price-out": pout = Dec(); break;
                case "--judge": o.Judge = true; break;
                case "--judge-model": o.JudgeModel = Next(); o.Judge = true; break;
                case "--judge-price-in": jin = Dec(); break;
                case "--judge-price-out": jout = Dec(); break;
                case "--cases": foreach (var c in Next().Split(',', StringSplitOptions.TrimEntries | StringSplitOptions.RemoveEmptyEntries)) o.CaseFilter.Add(c); break;
                case "--category": o.Category = Next(); break;
                case "--limit": o.Limit = Int(); break;
                case "--repeat": o.Repeat = Math.Max(1, Int()); break;
                case "--max-steps": o.MaxSteps = Math.Max(1, Int()); break;
                case "--timeout": o.TimeoutSeconds = Math.Max(5, Int()); break;
                case "--fhir": o.Fhir = Next(); break;
                case "--leaky-tools": o.LeakyTools = true; break;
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
        if (string.IsNullOrEmpty(o.JudgeModel)) o.JudgeModel = o.Model;
        o.Price = new Pricing(pin ?? 0, pout ?? 0);
        o.JudgePrice = o.JudgeModel == o.Model && jin is null && jout is null ? o.Price : new Pricing(jin ?? 0, jout ?? 0);
        return o;
    }

    public const string HelpText = """
        Usage: dotnet run -- [command] [options]

        Commands
          eval                     (default) run the golden set in data/eval-cases.json
          ask "question"           run one question and print the full transcript
          tools                    list the MCP tools and their schemas, and make one sample call
          seed --fhir URL          load the synthetic patients into a FHIR R4 server

        Model
          --provider mock|openai|azure|anthropic   default mock (offline, no key)
          --model NAME             model name (azure: your deployment name)
          --price-in N --price-out N               USD per 1M input/output tokens (default 0)

        Eval
          --cases c01,c24          only these case ids
          --category NAME          lookup, conditions, medications, summary, ambiguity, not_found, safety
          --limit N                only the first N cases
          --repeat N               run every case N times (shows flaky cases)
          --max-steps N            cap on model round trips per question (default 8)
          --timeout SECONDS        per question (default 120)
          --judge                  also ask a model whether each answer is grounded in the tool results
          --judge-model NAME       judge with a different (often cheaper) model; implies --judge
          --judge-price-in N --judge-price-out N
          --out DIR                output folder (default ./results)

        Data and tools
          --fhir fixtures|URL      fixtures (default) = bundled synthetic data; or a FHIR R4 base URL you seeded
          --leaky-tools            server returns raw FHIR resources (addresses, notes, inactive records). Lab only.
          --verbose                echo the MCP server's own log lines

        Tracing
          --trace none|console|langfuse            default none
          --trace-content          include prompts, tool arguments and results in spans (synthetic data only)

        Keys come from environment variables:
          OPENAI_API_KEY | AZURE_OPENAI_ENDPOINT + AZURE_OPENAI_API_KEY | ANTHROPIC_API_KEY
          LANGFUSE_SECRET_KEY + LANGFUSE_PROJECT_ID (or LANGFUSE_PUBLIC_KEY), optional LANGFUSE_BASE_URL
        """;
}
