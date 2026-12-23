import * as z from "zod";

const Environment = z.object({
  PORT: z.coerce.number().int().min(1).max(65_535).default(3000),
  DATABASE_PATH: z.string().min(1).default("salles.db"),
  MISTRAL_API_KEY: z.string().min(1),
  MAIL_API_URL: z.url({ protocol: /^https$/ }),
  MAIL_API_KEY: z.string().min(1),
  MAIL_FROM: z.email(),
  CALENDAR_ALLOWED_HOSTS: z
    .string()
    .default("")
    .transform((value) =>
      value
        .split(",")
        .map((host) => host.trim().toLowerCase())
        .filter((host) => host.length > 0),
    ),
});

export type Config = {
  readonly port: number;
  readonly databasePath: string;
  readonly mistralApiKey: string;
  readonly mail: { readonly endpoint: string; readonly apiKey: string; readonly from: string };
  readonly calendarAllowedHosts: readonly string[];
};

/** Reads the configuration from the environment; secrets never come from anywhere else. */
export function loadConfig(env: Record<string, string | undefined>): Config {
  const parsed = Environment.safeParse(env);
  if (!parsed.success) {
    const names = parsed.error.issues.map((issue) => issue.path.join(".")).join(", ");
    throw new Error(`invalid environment: ${names}`);
  }
  const values = parsed.data;
  return {
    port: values.PORT,
    databasePath: values.DATABASE_PATH,
    mistralApiKey: values.MISTRAL_API_KEY,
    mail: { endpoint: values.MAIL_API_URL, apiKey: values.MAIL_API_KEY, from: values.MAIL_FROM },
    calendarAllowedHosts: values.CALENDAR_ALLOWED_HOSTS,
  };
}
