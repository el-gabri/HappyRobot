"use client";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";

/** Shown when a refresh fails: the page keeps its last data and says so. */
export function DataBanner({ error, hasData }: { error: unknown; hasData: boolean }) {
  if (!error) return null;
  return (
    <Alert variant="destructive">
      <AlertTitle>Data unavailable</AlertTitle>
      <AlertDescription>
        {hasData
          ? "The last refresh failed. You're seeing the previous data; it retries every few seconds."
          : "Twin can't be reached right now. This page retries every few seconds."}
      </AlertDescription>
    </Alert>
  );
}
