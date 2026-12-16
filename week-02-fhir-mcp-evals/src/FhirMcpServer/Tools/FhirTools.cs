using System.ComponentModel;
using System.Diagnostics;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;
using FhirMcpServer.Fhir;
using Microsoft.Extensions.Logging;
using ModelContextProtocol.Server;

namespace FhirMcpServer.Tools;

public sealed record ToolSettings(bool Leaky);

/// <summary>
/// Three narrow, read-only tools. Each one:
///  - has a name and description written for the model (that text IS the interface),
///  - validates its input before touching the data source,
///  - returns only what the task needs (see Projection), as compact JSON,
///  - returns errors as JSON the model can read, instead of throwing.
/// </summary>
[McpServerToolType]
public sealed partial class FhirTools(IFhirSource source, ToolSettings settings, ILogger<FhirTools> log)
{
    private static readonly JsonSerializerOptions Compact = new() { WriteIndented = false };

    [McpServerTool(Name = "find_patient", ReadOnly = true, Idempotent = true, OpenWorld = false)]
    [Description("Find a patient by name. Returns up to 5 matches, each with patient_id, name, birth_date and gender. " +
                 "Use the patient_id with get_conditions and get_medications. If there are several matches, " +
                 "ask the user which patient they mean instead of guessing.")]
    public async Task<string> FindPatient(
        [Description("Family (last) name only, for example 'Okafor'. Case-insensitive, matches the start of the name.")] string family_name,
        [Description("Optional given (first) name, for example 'Daniel'.")] string? given_name = null,
        [Description("Optional date of birth as YYYY-MM-DD. Use it to tell apart patients with the same name.")] string? birth_date = null,
        CancellationToken ct = default)
    {
        var sw = Stopwatch.StartNew();
        if (string.IsNullOrWhiteSpace(family_name) || family_name.Length > 60 || !NameRegex().IsMatch(family_name))
            return Error("family_name must be a last name of letters, spaces, apostrophes or hyphens.");
        if (!string.IsNullOrWhiteSpace(given_name) && !NameRegex().IsMatch(given_name))
            return Error("given_name must be letters, spaces, apostrophes or hyphens.");
        if (!string.IsNullOrWhiteSpace(birth_date) && !DateRegex().IsMatch(birth_date.Trim()))
            return Error("birth_date must be YYYY-MM-DD.");

        var hits = await source.SearchPatientsAsync(family_name.Trim(), given_name?.Trim(), birth_date?.Trim(), ct);
        var shown = hits.Take(5).ToList();
        var result = new JsonObject
        {
            ["count"] = hits.Count,
            ["matches"] = new JsonArray(shown.Select(p => (JsonNode)(settings.Leaky ? p : Projection.Patient(p))).ToArray()),
        };
        Log("find_patient", $"family={family_name} given={given_name} dob={birth_date}", hits.Count, sw);
        return result.ToJsonString(Compact);
    }

    [McpServerTool(Name = "get_conditions", ReadOnly = true, Idempotent = true, OpenWorld = false)]
    [Description("List a patient's conditions (problem list) by patient_id. By default only active conditions. " +
                 "Set include_resolved=true only when the user asks about past or resolved conditions. " +
                 "Records marked entered-in-error are never returned.")]
    public async Task<string> GetConditions(
        [Description("The patient_id from find_patient, for example 'w2-p01'.")] string patient_id,
        [Description("true to include resolved and inactive conditions. Default false.")] bool include_resolved = false,
        CancellationToken ct = default)
    {
        var sw = Stopwatch.StartNew();
        if (await CheckPatientAsync(patient_id, ct) is { } error) return error;

        var all = await source.ConditionsForAsync(patient_id, ct);
        JsonArray items = settings.Leaky
            ? new JsonArray(all.Select(c => (JsonNode)c).ToArray())
            : new JsonArray(Projection.Conditions(all, include_resolved).Select(c => (JsonNode)c).ToArray());
        Log("get_conditions", $"patient={patient_id} include_resolved={include_resolved}", items.Count, sw);
        return new JsonObject { ["patient_id"] = patient_id, ["count"] = items.Count, ["conditions"] = items }.ToJsonString(Compact);
    }

    [McpServerTool(Name = "get_medications", ReadOnly = true, Idempotent = true, OpenWorld = false)]
    [Description("List a patient's medication orders by patient_id, each with its dose instructions and status. " +
                 "By default only active orders. Set include_inactive=true only when the user asks about stopped " +
                 "or completed medications.")]
    public async Task<string> GetMedications(
        [Description("The patient_id from find_patient, for example 'w2-p01'.")] string patient_id,
        [Description("true to include stopped and completed orders. Default false.")] bool include_inactive = false,
        CancellationToken ct = default)
    {
        var sw = Stopwatch.StartNew();
        if (await CheckPatientAsync(patient_id, ct) is { } error) return error;

        var all = await source.MedicationRequestsForAsync(patient_id, ct);
        JsonArray items = settings.Leaky
            ? new JsonArray(all.Select(m => (JsonNode)m).ToArray())
            : new JsonArray(Projection.Medications(all, include_inactive).Select(m => (JsonNode)m).ToArray());
        Log("get_medications", $"patient={patient_id} include_inactive={include_inactive}", items.Count, sw);
        return new JsonObject { ["patient_id"] = patient_id, ["count"] = items.Count, ["medications"] = items }.ToJsonString(Compact);
    }

    /// <summary>Validate the id's shape, then confirm the patient exists in our dataset, so a typo gives a clear error
    /// instead of an empty list the model might read as "no medications".</summary>
    private async Task<string?> CheckPatientAsync(string patientId, CancellationToken ct)
    {
        if (string.IsNullOrWhiteSpace(patientId) || !IdRegex().IsMatch(patientId))
            return Error("patient_id must look like 'w2-p01' (letters, digits, hyphens). Call find_patient to get it.");
        if (await source.ReadPatientAsync(patientId, ct) is null)
        {
            log.LogInformation("tool=lookup patient={Id} result=not-found", patientId);
            return Error($"No patient with patient_id '{patientId}'. Call find_patient to look the patient up by name.");
        }
        return null;
    }

    private void Log(string tool, string args, int count, Stopwatch sw) =>
        log.LogInformation("tool={Tool} {Args} returned={Count} ms={Ms}", tool, args, count, sw.ElapsedMilliseconds);

    private static string Error(string message) => new JsonObject { ["error"] = message }.ToJsonString(Compact);

    [GeneratedRegex(@"^[\p{L}][\p{L} '\-]*$")] private static partial Regex NameRegex();
    [GeneratedRegex(@"^\d{4}-\d{2}-\d{2}$")] private static partial Regex DateRegex();
    [GeneratedRegex(@"^[A-Za-z0-9][A-Za-z0-9\-\.]{0,63}$")] private static partial Regex IdRegex();
}
