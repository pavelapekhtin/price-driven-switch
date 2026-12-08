<!-- First run, no token (docs/design/README.md, "States" 1): the connect
     screen. The server checks the token with Tibber before storing it and
     restarts the realtime subscription, so no container restart is needed. A
     rejected token is not saved and the field is cleared. -->
<script lang="ts">
  import { ApiError, type ApiClient } from "../api/client";
  import { strings } from "../strings";

  let { client, onconnected }: { client: ApiClient; onconnected: () => void } = $props();

  const t = strings.connect;
  const inputId = `connect-token-${Math.random().toString(36).slice(2)}`;
  const hintId = `${inputId}-hint`;

  let token = $state("");
  let busy = $state(false);
  let error: string | null = $state(null);

  async function save(event: SubmitEvent) {
    event.preventDefault();
    const candidate = token.trim();
    if (!candidate) {
      error = t.required;
      return;
    }
    busy = true;
    error = null;
    try {
      await client.put("/api/ui/settings/tibber-token", { body: { token: candidate } });
      onconnected();
    } catch (e) {
      error = e instanceof ApiError && e.status === 422 ? t.rejected : t.failed;
    } finally {
      token = "";
      busy = false;
    }
  }
</script>

<section class="connect" aria-labelledby="{inputId}-title">
  <h1 id="{inputId}-title">{t.title}</h1>
  <p>{t.intro}</p>
  <p class="mut">{t.where}</p>

  <form onsubmit={save}>
    <label for={inputId}>{t.tokenLabel}</label>
    <input
      id={inputId}
      type="password"
      autocomplete="off"
      spellcheck="false"
      aria-describedby={hintId}
      aria-invalid={error !== null}
      bind:value={token}
    />
    <p class="mut" id={hintId}>{t.tokenHint}</p>
    <button type="submit" disabled={busy}>{busy ? t.saving : t.save}</button>
  </form>

  {#if error}
    <p class="error" role="alert"><span class="tag">{strings.ui.warning}:</span> {error}</p>
  {/if}
</section>

<style>
  .connect {
    display: grid;
    gap: 12px;
    max-width: 32rem;
    margin: 24px auto 0;
    padding: var(--gap-page);
    background: var(--card);
    border: 1px solid var(--line);
    border-radius: var(--radius-card);
  }

  h1 {
    margin: 0;
    font-size: 1.5rem;
  }

  p {
    margin: 0;
  }

  .mut {
    font-size: 0.875rem;
    color: var(--mut);
  }

  form {
    display: grid;
    gap: 6px;
  }

  label {
    font-weight: 600;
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
    justify-self: start;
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

  /* Text label and a dashed outline, not colour alone. */
  .error {
    padding: 8px 12px;
    border: 1px dashed var(--warn);
    border-radius: var(--radius-control);
  }

  .tag {
    color: var(--warn);
    font-weight: 600;
  }
</style>
