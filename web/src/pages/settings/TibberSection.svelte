<!-- Tibber connection: a status chip from checking the stored token, and a
     password field to replace it. The server checks a new token with Tibber
     before storing it; the token is never returned or shown, and the field is
     cleared after a save. -->
<script lang="ts">
  import { onMount } from "svelte";
  import { ApiError, type ApiClient, type Schemas } from "../../api/client";
  import { strings } from "../../strings";
  import { errorText } from "./autosave.svelte";
  import SettingsCard from "./SettingsCard.svelte";

  let {
    client,
    value = $bindable(),
  }: { client: ApiClient; value: Schemas["TibberTokenStatus"] } = $props();

  const t = strings.settings.tibber;
  const inputId = `tibber-token-${Math.random().toString(36).slice(2)}`;

  type Chip = "checking" | "connected" | "rejected" | "missing" | "unknown";
  let chip: Chip = $state("checking");
  let token = $state("");
  let busy = $state(false);
  let result: { ok: boolean; text: string } | null = $state(null);

  async function checkStored() {
    if (!value.token_configured) {
      chip = "missing";
      return;
    }
    chip = "checking";
    try {
      const { valid } = await client.post("/api/ui/settings/tibber-token/check", { body: {} });
      chip = valid ? "connected" : "rejected";
    } catch {
      chip = "unknown";
    }
  }

  onMount(() => {
    void checkStored();
  });

  async function replace(event: SubmitEvent) {
    event.preventDefault();
    const candidate = token.trim();
    if (!candidate) {
      result = { ok: false, text: t.required };
      return;
    }
    busy = true;
    result = null;
    try {
      await client.put("/api/ui/settings/tibber-token", { body: { token: candidate } });
      value.token_configured = true;
      chip = "connected";
      result = { ok: true, text: t.replaced };
    } catch (e) {
      result = {
        ok: false,
        text:
          e instanceof ApiError && e.status === 422
            ? t.rejectedNew
            : `${t.failed} ${errorText(e)}`,
      };
    } finally {
      token = "";
      busy = false;
    }
  }
</script>

<SettingsCard title={t.title}>
  <p class="chip {chip}" role="status">
    {#if chip === "checking"}{t.checking}{:else}{t[chip]}{/if}
  </p>

  <form onsubmit={replace}>
    <label for={inputId}>{t.newToken}</label>
    <p class="mut">{t.tokenHint}</p>
    <input
      id={inputId}
      type="password"
      autocomplete="off"
      spellcheck="false"
      bind:value={token}
    />
    <button type="submit" disabled={busy}>{busy ? t.replacing : t.replace}</button>
  </form>

  <div role="status" aria-live="polite" class="feedback">
    {#if result}<span class:ok={result.ok} class:err={!result.ok}>{result.text}</span>{/if}
  </div>
</SettingsCard>

<style>
  .chip {
    align-self: flex-start;
    margin: 0;
    padding: 2px 10px;
    font-size: 0.8125rem;
    font-weight: 600;
    border: 2px solid var(--offl);
    border-radius: var(--radius-pill);
  }

  .chip.connected {
    background: var(--on);
    border-color: var(--on);
    color: var(--onink);
  }

  .chip.rejected,
  .chip.missing {
    border-style: dashed;
    border-color: var(--warn);
    color: var(--warn);
  }

  form {
    display: flex;
    flex-direction: column;
    gap: 6px;
  }

  label {
    font-size: 0.875rem;
  }

  .mut {
    margin: 0;
    font-size: 0.8125rem;
    color: var(--mut);
  }

  input {
    min-height: var(--hit);
    padding: 0 12px;
    font: inherit;
    color: var(--ink);
    background: var(--card);
    border: 1px solid var(--offl);
    border-radius: var(--radius-control);
  }

  button {
    align-self: flex-start;
    min-height: var(--hit);
    padding: 0 14px;
    font: inherit;
    font-weight: 600;
    color: var(--ink);
    background: var(--card);
    border: 1px solid var(--offl);
    border-radius: var(--radius-control);
    cursor: pointer;
  }

  button:disabled {
    cursor: default;
    border-style: dashed;
  }

  .feedback {
    min-height: 1.25em;
    font-size: 0.875rem;
  }

  .ok {
    color: var(--on);
  }

  .err {
    color: var(--warn);
  }
</style>
