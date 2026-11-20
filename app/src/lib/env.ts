export function getPublicEnv() {
  return {
    orgId: process.env.NEXT_PUBLIC_ORG_ID?.trim() ?? "",
    appSlug: process.env.NEXT_PUBLIC_APP_SLUG?.trim() ?? "",
    appName: process.env.NEXT_PUBLIC_APP_NAME?.trim() ?? "",
    appDescription: process.env.NEXT_PUBLIC_APP_DESCRIPTION?.trim() ?? "",
    twinGateway: process.env.NEXT_PUBLIC_TWIN_GATEWAY?.trim() ?? "",
  };
}

export type TwinEnvironment = "production" | "staging";

// Vercel previews default to staging so preview traffic never writes production data.
export function getTwinEnvironment(): TwinEnvironment {
  const environment =
    process.env.HR_TWIN_ENVIRONMENT?.trim() ||
    (process.env.VERCEL_ENV === "preview" ? "staging" : "production");
  if (environment !== "production" && environment !== "staging") {
    throw new Error("HR_TWIN_ENVIRONMENT must be production or staging.");
  }
  return environment;
}

export function getServerEnv() {
  return {
    platformUrl: process.env.HR_PLATFORM_URL?.trim() ?? "",
  };
}
