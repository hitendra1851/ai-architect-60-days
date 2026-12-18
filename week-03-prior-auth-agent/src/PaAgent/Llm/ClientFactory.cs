using System.ClientModel;
using Anthropic;
using Microsoft.Extensions.AI;
using OpenAI;

namespace PaAgent.Llm;

/// <summary>Builds the raw IChatClient for the chosen provider. The workflow reviewer and the single agent are built on top of it.</summary>
public static class ClientFactory
{
    public static IChatClient Create(string provider, string model)
    {
        switch (provider.ToLowerInvariant())
        {
            case "mock":
                return new MockChatClient(new MockRules(Path.Combine(AppContext.BaseDirectory, "data", "mock-rules.json")));

            case "openai":
                return new OpenAIClient(Env("OPENAI_API_KEY"))
                    .GetChatClient(model)
                    .AsIChatClient();

            case "azure":
                // Azure OpenAI "v1" endpoint, which accepts the standard OpenAI client.
                // AZURE_OPENAI_ENDPOINT looks like https://your-resource.openai.azure.com
                // and the model argument is your DEPLOYMENT name.
                var endpoint = Env("AZURE_OPENAI_ENDPOINT").TrimEnd('/') + "/openai/v1/";
                return new OpenAIClient(
                        new ApiKeyCredential(Env("AZURE_OPENAI_API_KEY")),
                        new OpenAIClientOptions { Endpoint = new Uri(endpoint) })
                    .GetChatClient(model)
                    .AsIChatClient();

            case "anthropic":
                var anthropic = new AnthropicClient { ApiKey = Env("ANTHROPIC_API_KEY") };
                return anthropic.AsIChatClient(model, 2048);

            default:
                throw new ArgumentException($"Unknown provider '{provider}'. Use mock, openai, azure or anthropic.");
        }
    }

    private static string Env(string name) =>
        Environment.GetEnvironmentVariable(name) is { Length: > 0 } value
            ? value
            : throw new InvalidOperationException($"Set the {name} environment variable first.");
}
