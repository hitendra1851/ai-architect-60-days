// Week 1 build: summarize a discharge note into a checklist three ways, then compare cost and accuracy.
// Run `dotnet run -- --help` for options. Default is the offline mock, which needs no API key.

using System.Diagnostics;
using System.Globalization;
using DischargeChecklist.Domain;
using DischargeChecklist.Eval;
using DischargeChecklist.Llm;
using DischargeChecklist.Patterns;

CultureInfo.DefaultThreadCurrentCulture = CultureInfo.CurrentCulture = CultureInfo.InvariantCulture;

// ---- Debug arguments ----
// When you press F5 with no command-line arguments, these are used instead. Edit them to pick what to step through.
// Patterns: "chain", "router", "orchestrator", or any comma list such as "chain,router,orchestrator".
// They are ignored when real arguments are passed (dotnet run -- ..., or a launch profile with arguments).
if (args.Length == 0 && Debugger.IsAttached)
{
    args =
    [
        "--provider", "mock",                         // mock | openai | azure | anthropic
        // "--model", "claude-sonnet-5-5",            // required for a real provider
        // "--small-model", "claude-haiku-5-5",       // used by the router's classifier and orchestrator's workers
        "--patterns", "chain,router,orchestrator",    // debug all three methods
        "--notes", "note-09",                         // one note keeps breakpoints manageable
        "--out", "results-debug",                     // keeps results/ and run-tight/ untouched
    ];
    Console.WriteLine("Debugger attached, no arguments given: using debug args from Program.cs");
    Console.WriteLine("  " + string.Join(' ', args) + "\n");
}

Options opts;
try
{
    opts = Options.Parse(args);
}
catch (Exception ex) when (ex is ArgumentException or FormatException)
{
    Console.Error.WriteLine(ex.Message);
    return 2;
}
if (opts.Help)
{
    Console.WriteLine(Options.HelpText);
    return 0;
}

var dataDir = Path.Combine(AppContext.BaseDirectory, "data");
var expected = ExpectedFile.Load(Path.Combine(dataDir, "expected.json"));
var notes = Directory.GetFiles(Path.Combine(dataDir, "notes"), "*.txt")
    .Order()
    .Select(f => new DischargeNote(Path.GetFileNameWithoutExtension(f), File.ReadAllText(f)))
    .Where(n => opts.NoteFilter.Count == 0 || opts.NoteFilter.Contains(n.Id))
    .Take(opts.Limit)
    .ToList();

IPattern[] allPatterns = [new PromptChainPattern(), new RouterPattern(), new OrchestratorPattern()];
var patterns = allPatterns.Where(p => opts.Patterns.Contains(p.Name)).ToList();

// Build the raw clients once; each pattern run gets fresh meters around them so costs don't mix.
Microsoft.Extensions.AI.IChatClient mainClient, smallClient;
try
{
    mainClient = ClientFactory.Create(opts.Provider, opts.Model);
    smallClient = opts.SmallModel == opts.Model ? mainClient : ClientFactory.Create(opts.Provider, opts.SmallModel);
}
catch (Exception ex) when (ex is ArgumentException or InvalidOperationException)
{
    Console.Error.WriteLine(ex.Message);
    return 2;
}

Console.WriteLine($"Running {patterns.Count} pattern(s) on {notes.Count} note(s) with provider '{opts.Provider}'.");
if (opts.Provider == "mock")
    Console.WriteLine("Mock mode: this checks the wiring only. Its accuracy and cost numbers mean nothing.\n");

var outDir = Path.GetFullPath(opts.OutDir);
Directory.CreateDirectory(outDir);
var runs = new List<NoteRun>();

foreach (var note in notes)
{
    var exp = expected.Notes.FirstOrDefault(n => n.Id == note.Id)
              ?? throw new InvalidOperationException($"No expected items for {note.Id} in expected.json");

    foreach (var pattern in patterns)
    {
        var main = new UsageMeter(mainClient, opts.Model, opts.MainPrice);
        var small = ReferenceEquals(smallClient, mainClient) && opts.SmallPrice == opts.MainPrice
            ? main
            : new UsageMeter(smallClient, opts.SmallModel, opts.SmallPrice);
        var models = new RunModels(main, small);

        var sw = Stopwatch.StartNew();
        PatternResult? result = null;
        string? error = null;
        try
        {
            result = await pattern.RunAsync(note, models, CancellationToken.None);
        }
        catch (Exception ex)
        {
            error = ex.Message;
        }
        sw.Stop();

        var checklist = result?.Checklist ?? new Checklist(note.Id, [], "");
        var score = Scorer.Score(checklist, exp);
        var meters = models.Meters.ToList();
        var run = new NoteRun(
            pattern.Name, note.Id, score, result?.Route, exp.Category, result?.GateRetries ?? 0,
            meters.Sum(m => m.Calls), meters.Sum(m => m.InputTokens), meters.Sum(m => m.OutputTokens),
            meters.Sum(m => m.Cost), meters.Sum(m => m.ElapsedMs), sw.ElapsedMilliseconds, error);
        runs.Add(run);

        var dir = Path.Combine(outDir, "checklists", pattern.Name);
        Directory.CreateDirectory(dir);
        await File.WriteAllTextAsync(Path.Combine(dir, note.Id + ".md"),
            $"# {note.Id} / {pattern.Name}\n\nRecall {score.Found}/{score.Total}, critical misses {score.CriticalMissed}" +
            (result?.Route is { } r ? $", routed to {r}" : "") + "\n\n" + checklist.RawText + "\n");

        Console.WriteLine(
            $"{note.Id,-8} {pattern.Name,-13} recall {score.Found,2}/{score.Total,-2} critical-missed {score.CriticalMissed} " +
            $"calls {run.Calls} tokens {run.InputTokens}+{run.OutputTokens} ${run.CostUsd:0.0000}" +
            (error is null ? "" : $"  ERROR: {error}"));
    }
}

var summary = Report.Summary(runs, opts.Provider, opts.Model, opts.SmallModel);
await File.WriteAllTextAsync(Path.Combine(outDir, "summary.md"), summary);
await File.WriteAllTextAsync(Path.Combine(outDir, "results.csv"), Report.Csv(runs));
Console.WriteLine();
Console.WriteLine(summary);
Console.WriteLine($"Wrote {Path.Combine(outDir, "summary.md")}, results.csv and checklists/.");
return runs.Any(r => r.Error is not null) ? 1 : 0;

internal sealed class Options
{
    public string Provider { get; private set; } = Environment.GetEnvironmentVariable("LLM_PROVIDER") ?? "mock";
    public string Model { get; private set; } = Environment.GetEnvironmentVariable("LLM_MODEL") ?? "mock";
    public string SmallModel { get; private set; } = Environment.GetEnvironmentVariable("LLM_SMALL_MODEL") ?? "";
    public Pricing MainPrice { get; private set; } = new(0, 0);
    public Pricing SmallPrice { get; private set; } = new(0, 0);
    public HashSet<string> Patterns { get; private set; } = ["chain", "router", "orchestrator"];
    public HashSet<string> NoteFilter { get; } = [];
    public int Limit { get; private set; } = int.MaxValue;
    public string OutDir { get; private set; } = "results";
    public bool Help { get; private set; }

    public static Options Parse(string[] args)
    {
        var o = new Options();
        decimal? pin = null, pout = null, spin = null, spout = null;
        for (var i = 0; i < args.Length; i++)
        {
            string Next() => i + 1 < args.Length ? args[++i] : throw new ArgumentException($"{args[i]} needs a value");
            decimal Dec() => decimal.Parse(Next(), CultureInfo.InvariantCulture);
            switch (args[i])
            {
                case "--provider": o.Provider = Next().ToLowerInvariant(); break;
                case "--model": o.Model = Next(); break;
                case "--small-model": o.SmallModel = Next(); break;
                case "--price-in": pin = Dec(); break;
                case "--price-out": pout = Dec(); break;
                case "--small-price-in": spin = Dec(); break;
                case "--small-price-out": spout = Dec(); break;
                case "--patterns": o.Patterns = Next().Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries).ToHashSet(); break;
                case "--notes": foreach (var n in Next().Split(',', StringSplitOptions.TrimEntries)) o.NoteFilter.Add(n); break;
                case "--limit": o.Limit = int.Parse(Next(), CultureInfo.InvariantCulture); break;
                case "--out": o.OutDir = Next(); break;
                case "-h" or "--help": o.Help = true; break;
                default: throw new ArgumentException($"Unknown option {args[i]}. Try --help.");
            }
        }

        if (o.Provider != "mock" && o.Model == "mock")
            throw new ArgumentException("Pass --model (or set LLM_MODEL) when using a real provider.");
        if (string.IsNullOrEmpty(o.SmallModel)) o.SmallModel = o.Model;

        o.MainPrice = new Pricing(pin ?? 0, pout ?? 0);
        o.SmallPrice = o.SmallModel == o.Model && spin is null && spout is null
            ? o.MainPrice
            : new Pricing(spin ?? pin ?? 0, spout ?? pout ?? 0);
        return o;
    }

    public const string HelpText = """
        Usage: dotnet run -- [options]

          --provider mock|openai|azure|anthropic   default mock (offline, no key)
          --model NAME            main model (azure: your deployment name)
          --small-model NAME      cheap model for the router's classifier and the orchestrator's workers
                                  (default: same as --model)
          --price-in N            USD per 1M input tokens for the main model   (default 0)
          --price-out N           USD per 1M output tokens for the main model  (default 0)
          --small-price-in N      same, for the small model
          --small-price-out N
          --patterns LIST         comma list of chain,router,orchestrator (default all three)
          --notes LIST            comma list of note ids, e.g. note-01,note-10
          --limit N               only the first N notes
          --out DIR               output folder (default ./results)

        Keys come from environment variables:
          OPENAI_API_KEY | AZURE_OPENAI_ENDPOINT + AZURE_OPENAI_API_KEY | ANTHROPIC_API_KEY
        """;
}
