// Content Script for Perplexity AI (perplexity.ai / www.perplexity.ai)
// Supports REST API Thread Fetching, Live Activity Interception, DOM Scraping Fallback,
// SPA Navigation Tracking, Differential Sync, and Full Historical Backfill.

(function () {
  const ext = globalThis.browser || globalThis.chrome;
  const VERSION = (ext?.runtime?.getManifest && ext.runtime.getManifest()?.version) || "1.0.23";
  const API_VERSION = "2.18";

  function logDiagnostic(level, message, details = null) {
    const tag = `[Brain Perplexity v${VERSION} ${level.toUpperCase()}]`;
    const logFn = console[level === "error" ? "error" : level === "warn" ? "warn" : "log"];
    if (details !== null && details !== undefined) {
      logFn(`${tag} ${message}`, details);
    } else {
      logFn(`${tag} ${message}`);
    }

    const record = {
      source: `perplexity.js (v${VERSION})`,
      level,
      message,
      details,
      timestamp: new Date().toISOString()
    };

    try {
      const p = ext.runtime.sendMessage({
        type: "DIAGNOSTIC_LOG",
        ...record
      });
      if (p && typeof p.catch === "function") {
        p.catch((err) => {
          if (!err?.message?.includes("Extension context invalidated")) {
            console.debug("[Brain Log Relay]", err?.message || err);
          }
        });
      }
    } catch (err) {
      if (!err?.message?.includes("Extension context invalidated")) {
        console.debug("[Brain Log Relay]", err?.message || err);
      }
    }
  }

  logDiagnostic("info", `Perplexity content script loaded on ${window.location.hostname}${window.location.pathname}`);

  let isSyncing = false;
  let activeSyncLock = false;
  let lastActiveSyncedId = null;
  let lastActiveEntryCount = 0;
  let livePerplexityDebounce = null;
  let lastUrl = window.location.href;

  // 1. Extract active thread slug or UUID from URL pathname (/search/:slug or /thread/:slug)
  function getActiveConversationId() {
    const match = window.location.pathname.match(/\/(?:search|thread)\/([a-zA-Z0-9_-]+)/);
    if (!match) return null;
    const id = match[1];
    if (["new", "library", "discover", "spaces", "finance", "settings"].includes(id.toLowerCase())) {
      return null;
    }
    return id;
  }

  // 2. SPA Navigation Detection
  function checkUrlChange() {
    const currentUrl = window.location.href;
    if (currentUrl !== lastUrl) {
      lastUrl = currentUrl;
      logDiagnostic("info", `Perplexity URL changed to ${window.location.pathname}`);
      const activeId = getActiveConversationId();
      if (activeId) {
        setTimeout(() => syncActiveChat("spa_navigation"), 1500);
      }
    }
  }

  const origPushState = history.pushState;
  if (origPushState) {
    history.pushState = function (...args) {
      const res = origPushState.apply(this, args);
      setTimeout(checkUrlChange, 100);
      return res;
    };
  }
  const origReplaceState = history.replaceState;
  if (origReplaceState) {
    history.replaceState = function (...args) {
      const res = origReplaceState.apply(this, args);
      setTimeout(checkUrlChange, 100);
      return res;
    };
  }
  window.addEventListener("popstate", () => setTimeout(checkUrlChange, 100));
  setInterval(checkUrlChange, 2000);

  // 3. Intercept live query completions via fetch hook in page context
  function injectPerplexityInterceptor() {
    try {
      const script = document.createElement("script");
      script.textContent = `
        (function() {
          const origFetch = window.fetch;
          window.fetch = async function(...args) {
            const response = await origFetch.apply(this, args);
            try {
              const url = (args[0] && args[0].url) || args[0] || "";
              if (typeof url === "string" && (
                url.includes("/rest/sse/perplexity_ask") ||
                url.includes("/rest/thread/") ||
                url.includes("perplexity_ask")
              )) {
                window.postMessage({ type: "PERPLEXITY_ACTIVITY_COMPLETED" }, "*");
              }
            } catch (err) {
              console.debug("[Brain Perplexity Hook]", err);
            }
            return response;
          };
        })();
      `;
      (document.head || document.documentElement).appendChild(script);
      script.remove();
    } catch (e) {
      logDiagnostic("warn", "Perplexity interceptor injection error", { error: e.message });
    }
  }

  window.addEventListener("message", (event) => {
    if (event.data && event.data.type === "PERPLEXITY_ACTIVITY_COMPLETED") {
      clearTimeout(livePerplexityDebounce);
      livePerplexityDebounce = setTimeout(async () => {
        logDiagnostic("debug", "Perplexity live activity completed, checking active chat...");
        await syncActiveChat("live_activity");
      }, 3000);
    }
  });

  injectPerplexityInterceptor();

  // Also listen for DOM mutations on search results (in case fetch is bypassed or SSE streams)
  const domObserver = new MutationObserver(() => {
    const activeId = getActiveConversationId();
    if (!activeId) return;
    clearTimeout(livePerplexityDebounce);
    livePerplexityDebounce = setTimeout(() => {
      syncActiveChat("dom_mutation");
    }, 4000);
  });

  domObserver.observe(document.body, { childList: true, subtree: true });

  // 4. Listen for background & popup triggers
  ext.runtime.onMessage.addListener((msg, sender, sendResponse) => {
    if (msg.type === "TRIGGER_DELTA_SYNC") {
      logDiagnostic("info", "Received TRIGGER_DELTA_SYNC for Perplexity");
      syncActiveChat("manual_trigger").then(() => runDeltaSync());
    } else if (msg.type === "TRIGGER_FULL_BACKFILL") {
      logDiagnostic("info", "Received TRIGGER_FULL_BACKFILL for Perplexity");
      runFullBackfill((progress) => {
        ext.runtime.sendMessage({ type: "BACKFILL_PROGRESS", progress });
      });
    }
  });

  // 5. Fetch full thread payload via Perplexity internal REST API
  async function fetchThreadFromApi(slugOrUuid) {
    const url = `/rest/thread/${slugOrUuid}?with_schematized_response=true&version=${API_VERSION}&source=default&limit=100&offset=0&from_first=true&supported_block_use_cases=answer_modes&supported_block_use_cases=preserve_latex`;
    const resp = await fetch(url, {
      method: "GET",
      credentials: "include",
      headers: {
        "Accept": "application/json",
        "X-App-ApiClient": "default",
        "X-App-ApiVersion": API_VERSION
      }
    });

    if (!resp.ok) {
      throw new Error(`HTTP ${resp.status} fetching thread details for ${slugOrUuid}`);
    }

    return await resp.json();
  }

  // 6. Extract conversation from active page DOM (robust fallback)
  function extractConversationFromDom(slugOrUuid) {
    try {
      const titleEl = document.querySelector("h1") || document.querySelector("[class*='query']");
      let title = (titleEl && titleEl.textContent && titleEl.textContent.trim()) ||
                  document.title.replace(/ - Perplexity$/i, "").trim() ||
                  "Rozmowa Perplexity";

      // Query elements
      const queryNodes = Array.from(document.querySelectorAll(
        "h1[class*='group/query'], .group\\/query span.select-text, h1.group\\/query span, .whitespace-pre-line.text-pretty"
      ));

      // Prose answer containers
      const answerNodes = Array.from(document.querySelectorAll(
        ".prose.text-pretty, [class*='prose'][class*='prose-invert'], [class*='prose']"
      ));

      if (queryNodes.length === 0 && answerNodes.length === 0) {
        return null;
      }

      const entries = [];
      const messages = [];
      const count = Math.max(queryNodes.length, answerNodes.length);

      for (let i = 0; i < count; i++) {
        const qText = queryNodes[i]?.textContent?.trim() || "";
        const aNode = answerNodes[i];
        let aText = "";

        if (aNode) {
          // Extract sources from citations inside the answer node
          const citations = Array.from(aNode.querySelectorAll("a.citation, [data-pplx-citation-url]"));
          const sources = [];
          for (const cit of citations) {
            const href = cit.getAttribute("data-pplx-citation-url") || cit.getAttribute("href");
            const name = cit.textContent?.trim() || href;
            if (href && !sources.some((s) => s.href === href)) {
              sources.push({ name, href });
            }
          }

          aText = aNode.innerText?.trim() || aNode.textContent?.trim() || "";
          if (sources.length > 0 && !aText.includes("Źródła:") && !aText.includes("References")) {
            aText += "\n\n### Źródła:\n" + sources.map((s) => `- [${s.name}](${s.href})`).join("\n");
          }
        }

        if (qText) {
          messages.push({
            role: "user",
            content: qText,
            created_at: new Date().toISOString()
          });
        }
        if (aText) {
          messages.push({
            role: "assistant",
            content: aText,
            created_at: new Date().toISOString()
          });
        }

        if (qText || aText) {
          entries.push({
            entry_uuid: `${slugOrUuid}_${i}`,
            query: qText,
            answer: aText,
            created_at: new Date().toISOString()
          });
        }
      }

      if (messages.length === 0) return null;

      return {
        context_uuid: slugOrUuid,
        id: slugOrUuid,
        slug: slugOrUuid,
        title: title,
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
        entries: entries,
        messages: messages
      };
    } catch (err) {
      logDiagnostic("warn", "DOM extraction error", { error: err.message });
      return null;
    }
  }

  // 7. Sync active conversation
  async function syncActiveChat(reason = "realtime") {
    const slug = getActiveConversationId();
    if (!slug) return;

    if (activeSyncLock) return;
    activeSyncLock = true;

    try {
      logDiagnostic("debug", `Checking active Perplexity thread ${slug} (trigger: ${reason})...`);
      let payload = null;
      let syncMethod = "rest_api";

      try {
        const apiData = await fetchThreadFromApi(slug);
        if (apiData && (apiData.entries?.length > 0 || apiData.thread_metadata)) {
          payload = apiData;
          syncMethod = "rest_api";
        }
      } catch (apiErr) {
        logDiagnostic("debug", `REST API fetch failed (${apiErr.message}), falling back to DOM extraction...`);
      }

      if (!payload) {
        payload = extractConversationFromDom(slug);
        syncMethod = "dom_scrape";
      }

      if (!payload) {
        logDiagnostic("debug", `Could not extract conversation for active thread ${slug}`);
        return;
      }

      const entriesCount = (payload.entries && payload.entries.length) || (payload.messages && payload.messages.length) || 0;
      if (entriesCount === 0) return;

      if (lastActiveSyncedId === slug && lastActiveEntryCount === entriesCount && reason !== "manual_trigger") {
        return; // No new turns
      }

      const title = payload.thread_metadata?.title || payload.title || payload.context_title || "Rozmowa Perplexity";
      logDiagnostic("info", `Syncing Perplexity thread: '${title}' (${slug}, ${entriesCount} entries, method: ${syncMethod})`);

      const ingestRes = await new Promise((resolve) => {
        ext.runtime.sendMessage(
          {
            type: "INGEST_PAYLOAD",
            platform: "perplexity",
            payload: payload,
            metadata: {
              conversation_id: slug,
              title: title,
              device: "browser-extension",
              sync_method: syncMethod
            }
          },
          (res) => resolve(res)
        );
      });

      if (ingestRes && ingestRes.status === "success") {
        lastActiveSyncedId = slug;
        lastActiveEntryCount = entriesCount;
        logDiagnostic("success", `✅ Synced Perplexity thread: '${title}' (${slug})`);
      }
    } catch (e) {
      logDiagnostic("error", `Error syncing active Perplexity thread ${slug}`, { error: e.message });
    } finally {
      activeSyncLock = false;
    }
  }

  // 8. Differential Sync (recent threads)
  async function runDeltaSync() {
    if (isSyncing) {
      logDiagnostic("debug", "Delta sync already running, skipping parallel execution.");
      return;
    }
    isSyncing = true;

    try {
      logDiagnostic("info", "Querying recent conversations from Perplexity API...");
      const listResp = await fetch(`/rest/thread/list_ask_threads?version=${API_VERSION}&source=default`, {
        method: "POST",
        credentials: "include",
        headers: {
          "Content-Type": "application/json",
          "X-App-ApiClient": "default",
          "X-App-ApiVersion": API_VERSION
        },
        body: JSON.stringify({
          limit: 50,
          offset: 0,
          ascending: false,
          search_term: "",
          exclude_asi: false,
          include_assets: true
        })
      });

      if (!listResp.ok) {
        logDiagnostic("warn", `Failed to list Perplexity threads: HTTP ${listResp.status}`);
        return;
      }

      const threads = await listResp.json();
      if (!Array.isArray(threads) || threads.length === 0) {
        logDiagnostic("debug", "No Perplexity threads returned from list endpoint.");
        return;
      }

      // Query Brain DB sync status map
      let dbStatus = {};
      try {
        const statusRes = await new Promise((resolve) => {
          ext.runtime.sendMessage(
            { type: "GET_SYNC_STATUS", platform: "perplexity", limit: 60 },
            (res) => resolve(res)
          );
        });
        dbStatus = (statusRes && (statusRes.result?.conversations || statusRes.conversations)) || {};
      } catch (err) {
        logDiagnostic("warn", "Could not fetch DB sync status, falling back to local cache", { error: err.message });
      }

      // Read persistent local cache
      const cacheData = await ext.storage.local.get(["synced_cache_perplexity"]);
      const localCache = cacheData.synced_cache_perplexity || {};

      let syncedCount = 0;
      let consecutiveErrors = 0;
      const MAX_CONSECUTIVE_ERRORS = 3;

      for (const t of threads) {
        const slug = t.slug || t.uuid || t.context_uuid;
        if (!slug) continue;

        const title = t.title || t.query_str || "Rozmowa Perplexity";
        const modifyTimeStr = t.last_query_datetime || t.updated_at || t.created_at || new Date().toISOString();
        const itemModifyTs = new Date(modifyTimeStr).getTime();

        // 1. Check local persistent cache
        const localRecord = localCache[slug];
        if (localRecord && localRecord.updated_at) {
          const localTs = new Date(localRecord.updated_at).getTime();
          if (itemModifyTs <= localTs + 2000) {
            continue; // Already processed locally
          }
        }

        // 2. Check remote DB status
        const dbRecord = dbStatus[slug];
        if (dbRecord && dbRecord.updated_at) {
          const dbUpdateTs = new Date(dbRecord.updated_at).getTime();
          if (itemModifyTs <= dbUpdateTs + 2000) {
            localCache[slug] = {
              message_count: dbRecord.message_count || 0,
              updated_at: dbRecord.updated_at,
              synced_at: Date.now()
            };
            continue; // Already in DB
          }
        }

        logDiagnostic("info", `Syncing Perplexity thread: '${title}' (${slug})`);

        try {
          const fullData = await fetchThreadFromApi(slug);
          const entries = fullData.entries || [];
          if (entries.length === 0) {
            logDiagnostic("debug", `No entries in Perplexity thread '${title}' (${slug}), skipping.`);
            continue;
          }

          await new Promise((resolve) => {
            ext.runtime.sendMessage(
              {
                type: "INGEST_PAYLOAD",
                platform: "perplexity",
                payload: fullData,
                metadata: {
                  conversation_id: slug,
                  title: title,
                  device: "browser-extension",
                  sync_method: "delta_sync"
                }
              },
              (res) => resolve(res)
            );
          });

          localCache[slug] = {
            message_count: entries.length * 2,
            updated_at: modifyTimeStr,
            synced_at: Date.now()
          };

          syncedCount++;
          consecutiveErrors = 0;
          await new Promise((r) => setTimeout(r, 600));
        } catch (e) {
          consecutiveErrors++;
          logDiagnostic("warn", `Failed to sync Perplexity thread ${slug}: ${e.message}`);
          if (consecutiveErrors >= MAX_CONSECUTIVE_ERRORS) {
            logDiagnostic("error", `Aborting delta sync due to ${consecutiveErrors} consecutive errors.`);
            break;
          }
        }
      }

      await ext.storage.local.set({ synced_cache_perplexity: localCache });

      if (syncedCount > 0) {
        logDiagnostic("success", `Perplexity delta sync completed: ${syncedCount} threads ingested.`);
      } else {
        logDiagnostic("debug", "Perplexity delta sync completed: All threads already up-to-date.");
      }
    } catch (e) {
      logDiagnostic("error", "Perplexity delta sync error", { error: e.message });
    } finally {
      isSyncing = false;
    }
  }

  // 9. Full Historical Backfill
  async function runFullBackfill(onProgress) {
    if (isSyncing) return;
    isSyncing = true;

    try {
      logDiagnostic("info", "Starting full Perplexity historical backfill...");
      const PAGE_SIZE = 50;
      let offset = 0;
      let totalSynced = 0;
      const seen = new Set();

      while (true) {
        const listResp = await fetch(`/rest/thread/list_ask_threads?version=${API_VERSION}&source=default`, {
          method: "POST",
          credentials: "include",
          headers: {
            "Content-Type": "application/json",
            "X-App-ApiClient": "default",
            "X-App-ApiVersion": API_VERSION
          },
          body: JSON.stringify({
            limit: PAGE_SIZE,
            offset: offset,
            ascending: false,
            search_term: "",
            exclude_asi: false,
            include_assets: true
          })
        });

        if (!listResp.ok) {
          logDiagnostic("error", `Backfill listing failed HTTP ${listResp.status}`);
          break;
        }

        const pageThreads = await listResp.json();
        if (!Array.isArray(pageThreads) || pageThreads.length === 0) {
          break;
        }

        let newInBatch = 0;
        for (const t of pageThreads) {
          const slug = t.slug || t.uuid || t.context_uuid;
          if (!slug || seen.has(slug)) continue;
          seen.add(slug);
          newInBatch++;

          const title = t.title || t.query_str || "Rozmowa Perplexity";
          try {
            const fullData = await fetchThreadFromApi(slug);
            if (fullData && (fullData.entries?.length > 0 || fullData.thread_metadata)) {
              ext.runtime.sendMessage({
                type: "INGEST_PAYLOAD",
                platform: "perplexity",
                payload: fullData,
                metadata: {
                  conversation_id: slug,
                  title: title,
                  device: "browser-extension",
                  sync_method: "backfill"
                }
              });
              totalSynced++;
              if (typeof onProgress === "function") {
                onProgress({ current: totalSynced, title });
              }
            }
            await new Promise((r) => setTimeout(r, 600));
          } catch (e) {
            logDiagnostic("warn", `Backfill failed for ${slug}`, { error: e.message });
          }
        }

        if (newInBatch === 0 || pageThreads.length < PAGE_SIZE) {
          break;
        }

        offset += pageThreads.length;
        await new Promise((r) => setTimeout(r, 800));
      }

      logDiagnostic("success", `Full Perplexity backfill completed. Synced ${totalSynced} threads.`);
    } catch (e) {
      logDiagnostic("error", "Full Perplexity backfill failed", { error: e.message });
    } finally {
      isSyncing = false;
    }
  }

  // Initial trigger for active conversation
  setTimeout(() => {
    syncActiveChat("initial_load");
  }, 1200);
})();
