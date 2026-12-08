import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/svelte";
import { createClient } from "../api/client";
import { strings } from "../strings";
import Connect from "./Connect.svelte";
import { axeViolations } from "../axe";

const t = strings.connect;

function fakeApi(reply: () => Response) {
  const fetch = vi.fn(async () => reply());
  return { client: createClient({ fetch: fetch as typeof globalThis.fetch }), fetch };
}

const ok = () =>
  new Response(
    JSON.stringify({ token_configured: true, valid: true, restart_required: false }),
    { status: 200 },
  );

async function submit(token: string) {
  await fireEvent.input(screen.getByLabelText(t.tokenLabel), { target: { value: token } });
  await fireEvent.click(screen.getByRole("button", { name: t.save }));
}

describe("Connect", () => {
  afterEach(cleanup);

  it("has no axe violations, also with a rejected token", async () => {
    const { client } = fakeApi(() => new Response(JSON.stringify({ detail: "rejected" }), { status: 422 }));
    const { container } = render(Connect, { props: { client, onconnected: () => {} } });
    expect(await axeViolations(container)).toEqual([]);
    await submit("bad-token");
    await screen.findByRole("alert");
    expect(await axeViolations(container)).toEqual([]);
  });

  it("explains that a Tibber token is needed and offers a password field", () => {
    const { client } = fakeApi(ok);
    render(Connect, { props: { client, onconnected: () => {} } });
    expect(screen.getByRole("heading", { name: t.title })).toBeTruthy();
    expect(screen.getByLabelText(t.tokenLabel).getAttribute("type")).toBe("password");
  });

  it("asks for a token before checking", async () => {
    const { client, fetch } = fakeApi(ok);
    render(Connect, { props: { client, onconnected: () => {} } });
    await submit("  ");
    expect(await screen.findByText(t.required)).toBeTruthy();
    expect(fetch).not.toHaveBeenCalled();
  });

  it("checks and saves the token, then reports it is connected", async () => {
    const onconnected = vi.fn();
    const { client, fetch } = fakeApi(ok);
    render(Connect, { props: { client, onconnected } });
    await submit(" abc123 ");
    await waitFor(() => expect(onconnected).toHaveBeenCalledOnce());
    const [url, init] = fetch.mock.calls[0] as unknown as [string, RequestInit];
    expect(String(url)).toContain("api/ui/settings/tibber-token");
    expect(init.method).toBe("PUT");
    expect(JSON.parse(String(init.body))).toEqual({ token: "abc123" });
  });

  it("shows a clear message when Tibber rejects the token", async () => {
    const onconnected = vi.fn();
    const { client } = fakeApi(
      () => new Response(JSON.stringify({ detail: "Tibber rejected the token" }), { status: 422 }),
    );
    render(Connect, { props: { client, onconnected } });
    await submit("bad");
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain(t.rejected);
    expect(onconnected).not.toHaveBeenCalled();
    expect((screen.getByLabelText(t.tokenLabel) as HTMLInputElement).value).toBe("");
  });

  it("says the service could not be reached on other failures", async () => {
    const { client } = fakeApi(() => new Response("boom", { status: 500 }));
    render(Connect, { props: { client, onconnected: () => {} } });
    await submit("abc");
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain(t.failed);
  });
});
