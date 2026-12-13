<script lang="ts">
  import Nav from "./components/Nav.svelte";
  import Page from "./components/Page.svelte";
  import Status from "./pages/Status.svelte";
  import Settings from "./pages/Settings.svelte";
  import Appliance from "./pages/Appliance.svelte";
  import Dashboard from "./pages/Dashboard.svelte";
  import Usage from "./pages/Usage.svelte";
  import { parseHash, section, type Route } from "./router";
  import { strings } from "./strings";
  import {
    applyTheme,
    loadTheme,
    nextTheme,
    saveTheme,
    type ThemeChoice,
  } from "./theme";

  let route: Route = $state(parseHash(window.location.hash));
  let theme: ThemeChoice = $state(loadTheme(window.localStorage));

  $effect(() => {
    const onHashChange = () => {
      route = parseHash(window.location.hash);
    };
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  });

  // A framed dev gallery (#/dev/components/dark) shows its own theme.
  const framedTheme = $derived(route.name === "dev" ? route.theme : null);

  $effect(() => {
    applyTheme(document.documentElement, framedTheme ?? theme);
  });

  function cycleTheme() {
    theme = nextTheme(theme);
    saveTheme(window.localStorage, theme);
  }

  const title = $derived(
    route.name === "appliance"
      ? route.params.name
      : route.name === "dev" && import.meta.env.DEV
        ? strings.dev.gallery
        : route.name === "not-found" || route.name === "dev"
          ? strings.pages.notFound
        : strings.pages[route.name],
  );
</script>

{#if import.meta.env.DEV && route.name === "dev" && route.theme}
  {#await import("./dev/Gallery.svelte") then gallery}
    <gallery.default theme={route.theme} />
  {/await}
{:else}
<div class="shell">
  <Nav current={section(route)} isHome={route.name === "dashboard"} {theme} onThemeToggle={cycleTheme} />
  <main>
    {#if route.name === "dashboard"}
      <Dashboard />
    {:else}
    <Page {title}>
      {#if import.meta.env.DEV && route.name === "dev"}
        {#await import("./dev/Gallery.svelte") then gallery}
          <gallery.default theme={null} />
        {/await}
      {:else if route.name === "not-found" || route.name === "dev"}
        <p>{strings.notFoundBody}</p>
      {:else if route.name === "status"}
        <Status />
      {:else if route.name === "usage"}
        <Usage />
      {:else if route.name === "settings"}
        <Settings />
      {:else if route.name === "appliance"}
        {#key route.params.name}
          <Appliance name={route.params.name} />
        {/key}
      {:else}
        <p>{strings.placeholder}</p>
      {/if}
    </Page>
    {/if}
  </main>
</div>
{/if}

<style>
  .shell {
    max-width: 1120px;
    margin: 0 auto;
    padding: 0 var(--gap-page) var(--gap-page);
  }
</style>
