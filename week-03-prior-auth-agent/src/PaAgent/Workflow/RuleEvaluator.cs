namespace PaAgent.Workflow;

/// <summary>
/// Evaluates a policy rule such as "mri-c1 AND (mri-c2 OR mri-c3)" against which criteria are met.
/// This is deliberately code, not a model: combining yes/no answers is exact work, and a model that gets the
/// OR wrong approves (or blocks) the wrong patients. Real payers express this in CQL (Da Vinci DTR).
/// Anything it can't parse counts as not met, so a broken rule sends cases to a person, never to an approval.
/// </summary>
public static class RuleEvaluator
{
    public static bool Evaluate(string rule, ISet<string> met)
    {
        try
        {
            var tokens = Tokenize(rule);
            var pos = 0;
            var value = Or(tokens, ref pos, met);
            return pos == tokens.Count && value;
        }
        catch (FormatException)
        {
            return false;
        }
    }

    private static List<string> Tokenize(string rule) =>
        rule.Replace("(", " ( ").Replace(")", " ) ").Split(' ', StringSplitOptions.RemoveEmptyEntries).ToList();

    private static bool Or(List<string> t, ref int pos, ISet<string> met)
    {
        var value = And(t, ref pos, met);
        while (pos < t.Count && t[pos].Equals("OR", StringComparison.OrdinalIgnoreCase))
        {
            pos++;
            value = And(t, ref pos, met) | value; // evaluate both sides, no short-circuit surprises
        }
        return value;
    }

    private static bool And(List<string> t, ref int pos, ISet<string> met)
    {
        var value = Term(t, ref pos, met);
        while (pos < t.Count && t[pos].Equals("AND", StringComparison.OrdinalIgnoreCase))
        {
            pos++;
            value = Term(t, ref pos, met) & value;
        }
        return value;
    }

    private static bool Term(List<string> t, ref int pos, ISet<string> met)
    {
        if (pos >= t.Count) throw new FormatException("rule ended early");
        var token = t[pos++];
        if (token == "(")
        {
            var value = Or(t, ref pos, met);
            if (pos >= t.Count || t[pos++] != ")") throw new FormatException("missing )");
            return value;
        }
        if (token is ")" || token.Equals("AND", StringComparison.OrdinalIgnoreCase) || token.Equals("OR", StringComparison.OrdinalIgnoreCase))
            throw new FormatException($"unexpected {token}");
        return met.Contains(token);
    }
}
