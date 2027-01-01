/** The companies whose keys OmniChat accepts. */

/** The ids match the backend's registry. */
export type ProviderId =
  | "anthropic"
  | "openai"
  | "gemini"
  | "groq"
  | "mistral"
  | "deepseek"
  | "grok"
  | "openrouter";

export type Provider = {
  id: ProviderId;
  /** The name people know, which is not always the name of the company. */
  name: string;
  about: string;
  keysUrl: string;
  /** Where its website shows the limits of a key, or the money spent with it. */
  limitsUrl: string;
  /** How its keys begin. Left out when another company's keys begin the same way. */
  keyStart?: RegExp;
  /** The model a new key starts with. */
  firstModel: { id: string; name: string };
  /** Where the company is based, for the globe. */
  home?: { city: string; latitude: number; longitude: number };
};

export const PROVIDERS: Provider[] = [
  {
    id: "anthropic",
    name: "Claude",
    about: "Anthropic's models, from Haiku up to Opus and Fable.",
    keysUrl: "https://platform.claude.com/settings/keys",
    limitsUrl: "https://platform.claude.com/spending/rate-limits",
    keyStart: /^sk-ant-/,
    firstModel: { id: "claude-opus-5-6", name: "Claude Opus 5.6" },
    home: { city: "San Francisco", latitude: 37.8, longitude: -122.4 },
  },
  {
    id: "openai",
    name: "OpenAI",
    about: "The GPT models behind ChatGPT.",
    keysUrl: "https://platform.openai.com/api-keys",
    limitsUrl: "https://platform.openai.com/settings/organization/limits",
    keyStart: /^sk-(proj|svcacct)-/,
    firstModel: { id: "gpt-6-luna", name: "gpt-6-luna" },
    home: { city: "San Francisco", latitude: 37.8, longitude: -122.4 },
  },
  {
    id: "gemini",
    name: "Gemini",
    about: "Google's models. Google also has a free tier.",
    keysUrl: "https://aistudio.google.com/apikeys",
    limitsUrl: "https://aistudio.google.com/rate-limit",
    keyStart: /^AIza/,
    firstModel: { id: "gemini-4-helium", name: "Gemini 4 Helium" },
    home: { city: "Mountain View", latitude: 37.4, longitude: -122.1 },
  },
  {
    id: "groq",
    name: "Groq",
    about: "Open models that answer very fast. Groq also has a free tier.",
    keysUrl: "https://console.groq.com/keys",
    limitsUrl: "https://console.groq.com/settings/limits",
    keyStart: /^gsk_/,
    firstModel: { id: "openai/gpt-oss-20b", name: "gpt-oss-20b" },
    home: { city: "Mountain View", latitude: 37.4, longitude: -122.1 },
  },
  {
    id: "mistral",
    name: "Mistral",
    about: "The models of Mistral AI.",
    keysUrl: "https://console.mistral.ai/api-keys",
    limitsUrl: "https://admin.mistral.ai/plateforme/limits",
    firstModel: { id: "mistral-small-latest", name: "mistral-small-latest" },
    home: { city: "Paris", latitude: 48.9, longitude: 2.4 },
  },
  {
    id: "deepseek",
    name: "DeepSeek",
    about: "The models of DeepSeek.",
    keysUrl: "https://platform.deepseek.com/api_keys",
    limitsUrl: "https://platform.deepseek.com/usage",
    firstModel: { id: "deepseek-flash", name: "deepseek-flash" },
    home: { city: "Hangzhou", latitude: 30.3, longitude: 120.2 },
  },
  {
    id: "grok",
    name: "Grok",
    about: "The Grok models. Not the same as Groq, in spite of the name.",
    keysUrl: "https://console.x.ai/team/default/api-keys",
    limitsUrl: "https://console.x.ai/team/default/models",
    keyStart: /^xai-/,
    firstModel: { id: "grok-4.7", name: "grok-4.7" },
    home: { city: "Austin", latitude: 30.3, longitude: -97.7 },
  },
  {
    id: "openrouter",
    name: "OpenRouter",
    about: "One key for models from many companies, some of them free.",
    keysUrl: "https://openrouter.ai/settings/keys",
    limitsUrl: "https://openrouter.ai/settings/keys",
    keyStart: /^sk-or-/,
    firstModel: { id: "openrouter/free", name: "Free Models Router" },
    // No home: its models come from companies all over the world.
  },
];

export function getProvider(id: ProviderId): Provider {
  return PROVIDERS.find((provider) => provider.id === id)!;
}

/** Tell which company a key belongs to, if the way it begins gives that away. */
export function recognizeKey(key: string): Provider | undefined {
  return PROVIDERS.find(({ keyStart }) => keyStart?.test(key));
}
