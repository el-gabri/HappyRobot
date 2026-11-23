import { describe, expect, it } from "vitest";

import { withEnvs } from "@/lib/desk/envs";

// Plan 3 review: the environment toggle was lost when navigating through the sidebar.
describe("withEnvs", () => {
  it("carries the page's environments to another page, and nothing else", () => {
    expect(withEnvs("/calls", "env=production&env=development&outcome=x")).toBe("/calls?env=production&env=development");
  });

  it("leaves the link alone when the page shows the default", () => {
    expect(withEnvs("/calls", "")).toBe("/calls");
    expect(withEnvs("/", "outcome=x")).toBe("/");
  });
});
