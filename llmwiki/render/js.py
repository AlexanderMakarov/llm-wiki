"""Inline JavaScript for the static site viewer (v1.1 · #217).

Extracted from ``llmwiki/build.py`` in the #217 refactor. Byte-identical
to the pre-refactor constant — verified by ``llmwiki build`` hash.

Vanilla JS, no framework. Handles:
  - Theme toggle (light/dark/system) with localStorage persistence
  - Cmd+K command palette + fuzzy search against search-index.json
  - Keyboard shortcuts (/, g h/p/s, j/k, ?)
  - Copy-as-markdown + copy-code buttons
  - Reading progress bar on long pages
  - Sticky table headers on the sessions index
  - Filter bar on sessions table (project/model/date/text)
  - Mobile bottom nav
  - Hover-to-preview wikilinks
  - Deep-link anchors on headings
  - Related pages panel
"""

from __future__ import annotations

JS = r"""// llmwiki viewer — theme + copy + search palette + keyboard shortcuts + progress bar + filter bar
// Vanilla JS, no framework.

// ─── Theme toggle ─────────────────────────────────────────────────────────
(function () {
  function parseIsoTs(ts) {
    if (!ts || typeof ts !== "string") return null;
    var trimmed = ts.trim();
    if (!trimmed) return null;
    var ms = Date.parse(trimmed);
    if (isNaN(ms)) return null;
    return new Date(ms);
  }
  function formatAbsoluteLocal(d) {
    if (!d) return "unknown";
    try {
      var parts = new Intl.DateTimeFormat(undefined, {
        year: "numeric",
        month: "2-digit",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
        timeZoneName: "short",
      }).formatToParts(d);
      var bag = {};
      parts.forEach(function (p) {
        if (p.type !== "literal") bag[p.type] = p.value;
      });
      return (
        bag.year + "-" + bag.month + "-" + bag.day + " " +
        bag.hour + ":" + bag.minute + " " + (bag.timeZoneName || "")
      );
    } catch (e) {
      var y = d.getFullYear();
      var mo = String(d.getMonth() + 1).padStart(2, "0");
      var da = String(d.getDate()).padStart(2, "0");
      var h = String(d.getHours()).padStart(2, "0");
      var mi = String(d.getMinutes()).padStart(2, "0");
      return y + "-" + mo + "-" + da + " " + h + ":" + mi;
    }
  }
  function formatDuration(sec) {
    sec = Math.max(0, Math.floor(sec));
    var mins = Math.floor(sec / 60);
    if (mins < 60) return mins + (mins === 1 ? " minute" : " minutes");
    var hrs = Math.floor(mins / 60);
    if (hrs < 48) return hrs + (hrs === 1 ? " hour" : " hours");
    var days = Math.floor(hrs / 24);
    return days + (days === 1 ? " day" : " days");
  }
  function formatRelativeAge(d, nowMs) {
    if (!d) return "unknown";
    var now = nowMs == null ? Date.now() : nowMs;
    var sec = Math.floor((now - d.getTime()) / 1000);
    if (sec < 60) return "just now";
    return formatDuration(sec) + " ago";
  }
  // #422: import freshness under an agent's Pipeline state badge, from the
  // sync.adapters records whose label matches the row (Cursor IDE and CLI
  // are separate rows). Ages use the viewer's clock.
  // Short units for the narrow first column ("5 min", "3 hrs").
  function compactUnits(text) {
    return text.replace(/ minutes?\b/g, " min").replace(/ hours\b/g, " hrs").replace(/ hour\b/g, " hr");
  }
  function agentImportLines(snapshot, label, nowMs) {
    var records = (snapshot && snapshot.sync && snapshot.sync.adapters) || {};
    var all = Object.keys(records).map(function (k) { return records[k] || {}; });
    var matching = all.filter(function (rec) { return String(rec.label || "") === label; });
    // A family row ("Cursor": pages whose surface is unknown) uses its
    // members' records ("Cursor IDE", "Cursor CLI").
    if (!matching.length) {
      matching = all.filter(function (rec) { return String(rec.label || "").indexOf(label + " ") === 0; });
    }
    // A row has imported sessions, so "never imported" cannot be true for it.
    // No record while others exist: no full sync with this version has seen it.
    if (!matching.length) {
      return Object.keys(records).length ? [{ bad: false, text: "no sync record yet" }] : [];
    }
    var lines = [];
    var latest = null;
    var lagSec = 0;
    var stale = false;
    var storeError = false;
    matching.forEach(function (rec) {
      var imported = parseIsoTs(rec.last_import);
      var newest = parseIsoTs(rec.newest_source);
      if (imported && (!latest || imported > latest)) latest = imported;
      if (rec.error) storeError = true;
      if (Number(rec.failed || 0) > 0) {
        stale = true;
        if (newest) {
          var lag = imported ? (newest - imported) / 1000 : (nowMs - newest) / 1000;
          if (lag > lagSec) lagSec = lag;
        }
      }
    });
    // Skipped by a full sync: say why, so a frozen age is not mistaken for a fault.
    var skipNote = "";
    if (!matching.some(function (rec) { return !rec.skipped; })) {
      skipNote = matching.some(function (rec) { return rec.skipped === "disabled"; }) ? "disabled" : "no store";
    }
    if (latest) {
      var importedText = "imported " + compactUnits(formatRelativeAge(latest, nowMs));
      lines.push({ bad: false, text: skipNote ? importedText + "; " + skipNote : importedText });
    } else if (skipNote) {
      lines.push({ bad: false, text: skipNote });
    }
    if (storeError) lines.push({ bad: true, text: "error: can't read store" });
    else if (stale) lines.push({ bad: true, text: lagSec >= 60 ? "stale · lag " + compactUnits(formatDuration(lagSec)) : "stale" });
    return lines;
  }
  function agentImportHtml(snapshot, label) {
    var lines;
    try {
      lines = agentImportLines(snapshot, label, Date.now());
    } catch (e) {
      window.__llmwikiReportError("Agent import freshness unavailable", e);
      return "";
    }
    return lines.map(function (line) {
      return '<div class="state-row-import' + (line.bad ? " state-row-import-bad" : "") + '">' +
        escapeHtml(line.text) + "</div>";
    }).join("");
  }
  function formatTs(ts) {
    if (!ts) return "never";
    var d = parseIsoTs(ts);
    if (!d) return "unknown";
    return formatAbsoluteLocal(d) + " (" + formatRelativeAge(d) + ")";
  }
  function hintBodyFor(btn) {
    var inline = btn.getAttribute("data-hint-html");
    if (inline) return inline;
    var key = btn.getAttribute("data-hint-key");
    if (!key) return "";
    var reg = window.LLMWIKI_UI_HINTS;
    if (reg && reg[key]) return reg[key];
    return "";
  }
  var _floatingHintActiveBtn = null;
  function pipelineHintBtn(key, aria) {
    return (
      ' <button type="button" class="token-coverage-btn llmwiki-hint-trigger state-table-hint-btn" data-hint-key="' +
      escapeHtml(key) + '" aria-label="' + escapeHtml(aria) +
      '" aria-expanded="false" aria-describedby="llmwiki-floating-hint-panel">i</button>'
    );
  }
  function closeFloatingHint() {
    var host = document.getElementById("llmwiki-floating-hint");
    var panel = document.getElementById("llmwiki-floating-hint-panel");
    if (_floatingHintActiveBtn) {
      _floatingHintActiveBtn.setAttribute("aria-expanded", "false");
      _floatingHintActiveBtn = null;
    }
    if (host) host.setAttribute("hidden", "");
    if (panel) {
      panel.innerHTML = "";
      panel.style.visibility = "";
    }
  }
  function positionFloatingHint(btn, panel, host) {
    host.removeAttribute("hidden");
    panel.style.visibility = "hidden";
    panel.style.display = "block";
    var btnRect = btn.getBoundingClientRect();
    var panelRect = panel.getBoundingClientRect();
    var margin = 8;
    var vw = document.documentElement.clientWidth;
    var vh = document.documentElement.clientHeight;
    var top = btnRect.bottom + margin;
    var left = btnRect.left + btnRect.width / 2 - panelRect.width / 2;
    if (left + panelRect.width > vw - margin) left = vw - margin - panelRect.width;
    if (left < margin) left = margin;
    if (top + panelRect.height > vh - margin) {
      top = btnRect.top - margin - panelRect.height;
    }
    if (top < margin) top = margin;
    panel.style.top = Math.round(top) + "px";
    panel.style.left = Math.round(left) + "px";
    panel.style.visibility = "visible";
    panel.style.opacity = "1";
  }
  function openFloatingHint(btn) {
    var body = hintBodyFor(btn);
    if (!body) return;
    var host = document.getElementById("llmwiki-floating-hint");
    var panel = document.getElementById("llmwiki-floating-hint-panel");
    if (!host || !panel) return;
    if (_floatingHintActiveBtn && _floatingHintActiveBtn !== btn) {
      _floatingHintActiveBtn.setAttribute("aria-expanded", "false");
    }
    _floatingHintActiveBtn = btn;
    btn.setAttribute("aria-expanded", "true");
    panel.innerHTML = body;
    positionFloatingHint(btn, panel, host);
  }
  var _floatingHintDocWired = false;
  function wireGlobalFloatingHints(root) {
    var scope = root || document;
    scope.querySelectorAll(".llmwiki-hint-trigger").forEach(function (btn) {
      if (btn.getAttribute("data-llmwiki-hint-wired") === "1") return;
      btn.setAttribute("data-llmwiki-hint-wired", "1");
      btn.addEventListener("click", function (e) {
        e.stopPropagation();
        if (btn.getAttribute("aria-expanded") === "true") closeFloatingHint();
        else openFloatingHint(btn);
      });
      btn.addEventListener("mouseenter", function () { openFloatingHint(btn); });
      btn.addEventListener("mouseleave", function () {
        if (btn !== _floatingHintActiveBtn) return;
        if (document.activeElement === btn) return;
        closeFloatingHint();
      });
      btn.addEventListener("focus", function () { openFloatingHint(btn); });
      btn.addEventListener("blur", function () {
        window.setTimeout(function () {
          var panel = document.getElementById("llmwiki-floating-hint-panel");
          if (panel && panel.contains(document.activeElement)) return;
          if (btn === _floatingHintActiveBtn) closeFloatingHint();
        }, 0);
      });
    });
    if (!_floatingHintDocWired) {
      _floatingHintDocWired = true;
      document.addEventListener("keydown", function (e) {
        if (e.key !== "Escape") return;
        var host = document.getElementById("llmwiki-floating-hint");
        if (!host || host.hasAttribute("hidden")) return;
        closeFloatingHint();
      });
      document.addEventListener("click", function (e) {
        var host = document.getElementById("llmwiki-floating-hint");
        if (!host || host.hasAttribute("hidden")) return;
        if (e.target.closest(".llmwiki-hint-trigger") || e.target.closest("#llmwiki-floating-hint-panel")) return;
        closeFloatingHint();
      });
      window.addEventListener("resize", function () {
        if (!_floatingHintActiveBtn) return;
        var panel = document.getElementById("llmwiki-floating-hint-panel");
        var host = document.getElementById("llmwiki-floating-hint");
        if (panel && host) positionFloatingHint(_floatingHintActiveBtn, panel, host);
      });
      window.addEventListener("scroll", function () {
        if (!_floatingHintActiveBtn) return;
        var panel = document.getElementById("llmwiki-floating-hint-panel");
        var host = document.getElementById("llmwiki-floating-hint");
        if (panel && host) positionFloatingHint(_floatingHintActiveBtn, panel, host);
      }, true);
    }
  }
  function pipelineTableHeadHtml() {
    return (
      "<thead><tr>" +
      "<th>Source" + pipelineHintBtn("state-table-overview", "What this table measures") + "</th>" +
      '<th class="state-col-numeric">Raw' + pipelineHintBtn("state-col-raw", "Raw column") + "</th>" +
      "<th>To synthesize" + pipelineHintBtn("state-col-pending", "To synthesize column") + "</th>" +
      "<th>Synthesized" + pipelineHintBtn("state-col-synth", "Synthesized column") + "</th>" +
      "<th>Queryable" + pipelineHintBtn("state-col-queryable", "Queryable column") + "</th>" +
      "<th>In site" + pipelineHintBtn("state-col-insite", "In site column") + "</th>" +
      "</tr></thead>"
    );
  }
  function footCountCell(count, cost, tsLabel, ts) {
    var main = stageCell(count, cost);
    var tsHtml = tsLabel
      ? ('<div class="state-foot-ts muted"><span class="state-ts-label">' +
        escapeHtml(tsLabel) + "</span> " + escapeHtml(formatTs(ts)) + "</div>")
      : "";
    return main + tsHtml;
  }
  function formatStageFreshnessLi(label, ts) {
    return "<li><strong>" + escapeHtml(label) + ":</strong> " + escapeHtml(formatTs(ts)) + "</li>";
  }
  function getQueueWidgetEl() {
    return document.querySelector(".queue-widget");
  }
  function candidatesReviewLineHtml(pipeline) {
    var pending = Number(pipeline && pipeline.to_review || 0);
    var stale = Number(pipeline && pipeline.to_review_stale || 0);
    var staleDays = Number(pipeline && pipeline.stale_days || 30);
    var main =
      '<a href="candidates.html"><strong>Candidates to review:</strong> ' +
      pending +
      "</a>";
    if (stale > 0) {
      main +=
        ' <span class="muted">· ' +
        stale +
        " stale (≥" +
        staleDays +
        "d)</span>";
    }
    return '<li class="home-candidates-line">' + main + "</li>";
  }
  function homeOpsListHtml(snapshot, queueEl) {
    if (!snapshot) {
      return (
        '<ul class="queue-type-list home-ops-timeline" aria-label="Pipeline operations">' +
        candidatesReviewLineHtml({}) +
        "<li><strong>Oldest pending:</strong> none</li>" +
        formatStageFreshnessLi("Last queue run", "") +
        "</ul>"
      );
    }
    var ops = snapshot.ops || {};
    var synthState = snapshot.synth || {};
    var pipeline = synthState.pipeline || {};
    var pendingList = Array.isArray(synthState.pending) ? synthState.pending : [];
    var estimate = (synthState && synthState.estimate) ? synthState.estimate : {};
    var items = Array.isArray((snapshot.queue || {}).items) ? snapshot.queue.items : [];
    var oldest = "";
    items.forEach(function (it) {
      var st = (it && it.status) ? String(it.status) : "pending";
      if (st === "pending" && it.created_at && (!oldest || it.created_at < oldest)) oldest = it.created_at;
    });
    pendingList.forEach(function (it) {
      if (it && it.mtime && (!oldest || it.mtime < oldest)) oldest = it.mtime;
    });
    var lines = [
      candidatesReviewLineHtml(pipeline),
      "<li><strong>Oldest pending:</strong> " + escapeHtml(oldest ? formatTs(oldest) : "none") + "</li>",
      formatStageFreshnessLi("Last queue run", ops.last_queue_run_at || ""),
    ];
    if (estimate && estimate.updated_at) {
      lines.push(
        "<li><strong>Synth estimate updated:</strong> " +
        escapeHtml(formatTs(estimate.updated_at)) +
        "</li>"
      );
    }
    return (
      '<ul class="queue-type-list home-ops-timeline" aria-label="Pipeline operations">' +
      lines.join("") +
      "</ul>"
    );
  }
  var _homeOpsTimer = null;
  function wireHomeOpsTimer() {
    if (_homeOpsTimer || !document.getElementById("llmwiki-home-ops-list")) return;
    _homeOpsTimer = setInterval(function () {
      var el = document.getElementById("llmwiki-home-ops-list");
      if (!el) return;
      el.innerHTML = homeOpsListHtml(window.LLMWIKI_STATE_SNAPSHOT, getQueueWidgetEl());
    }, 60000);
  }
  function escapeHtml(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }
  function formatUsd(n) {
    var v = Number(n || 0);
    if (!isFinite(v) || v <= 0) return "";
    return "$" + v.toFixed(4);
  }
  /** One-line cell: ``42`` or ``42 ($1.2345)``. */
  function stageCell(count, nextCost) {
    var cost = formatUsd(nextCost);
    var html = '<span class="state-cell-count">' + Number(count || 0) + "</span>";
    if (cost) {
      html += ' <span class="state-cell-cost">(' + cost + ")</span>";
    }
    return html;
  }
  function pendingListHtml(items) {
    if (!items.length) return '<p class="muted">None.</p>';
    return "<ul class=\"queue-type-list\">" + items.map(function (it) {
      var rel = it && it.rel ? String(it.rel) : "";
      var project = it && it.project ? String(it.project) : "unknown";
      var agent = it && it.agent ? String(it.agent) : "";
      var usd = formatUsd(it && it.usd);
      var meta = project + (agent ? " · " + agent : "") + (usd ? " · " + usd : "");
      return "<li><code>" + escapeHtml(rel) + "</code> <span class=\"muted\">(" + escapeHtml(meta) + ")</span></li>";
    }).join("") + "</ul>";
  }
  function detailsSection(title, count, bodyHtml) {
    return (
      '<details class="collapse-section">' +
      "<summary>" + escapeHtml(title) +
      '<span class="collapse-section-count">' + Number(count || 0) + "</span></summary>" +
      '<div class="collapse-section-body">' + bodyHtml + "</div></details>"
    );
  }
  function commandsBody(repoRoot) {
    function copyBtn(cmd) {
      // Escape so quoted agent launchers (… claude "/wiki-candidates") do not
      // break the attribute. Click handler prefers the Command cell text.
      var safe = escapeHtml(cmd);
      return (
        '<button type="button" class="btn queue-copy-btn" data-copy="' + safe +
        '" aria-label="Copy command: ' + safe + '" title="Copy command">Copy</button>'
      );
    }
    var repo = repoRoot ? String(repoRoot) : "<llm-wiki-checkout>";
    var reviewPurpose = "Review/edit pending candidates (promote, merge, or discard).";
    function commandRow(cmd, purposeHtml) {
      return (
        "<tr><td><code>" + escapeHtml(cmd) + "</code></td><td>" + purposeHtml +
        "</td><td>" + copyBtn(cmd) + "</td></tr>"
      );
    }
    function agentReview(bin) {
      // Prompt arg starts the review slash in one shot — cwd is the checkout
      // (where .claude/commands/ lives), not the vault.
      return commandRow(
        "cd " + repo + " && " + bin + ' "/wiki-candidates"',
        escapeHtml(reviewPurpose)
      );
    }
    return (
      '<p class="muted">CLI rows are copy-paste runnable. Agent rows start <code>/wiki-candidates</code> from the <strong>llmwiki checkout</strong> (slash commands load from <code>.claude/commands/</code>; vault path comes from <code>config.json</code>). <code>agy</code> reads skills instead: run <code>llmwiki install-agent-kit --dest ~/.gemini/config --commands-as-skills</code> once. Harvest stubs with <code>llmwiki synth</code> (or <code>synth --candidates-only</code>) before review — estimate&apos;s <code>Candidates (pre-run state):</code> is current <code>wiki/sources/</code> shape, not the Home <strong>Candidates</strong> count of pending stubs.</p>' +
      '<table class="queue-commands-table">' +
      "<thead><tr><th>Command</th><th>Purpose</th><th></th></tr></thead><tbody>" +
      commandRow("llmwiki install-automation", "Set up the daily job that runs this loop for you &mdash; then the rows below are only for one-off runs.") +
      commandRow("llmwiki all", "Run every stage once (sync &rarr; synth &rarr; build &rarr; graph &rarr; lint) &mdash; the manual equivalent of the daily job. Sends session text to your AI provider, so it can spend tokens.") +
      commandRow("llmwiki sync", "Convert new agent sessions into <code>raw/sessions/</code>.") +
      commandRow("llmwiki sync --project <slug>", "Sync only one project&apos;s sessions.") +
      commandRow("llmwiki synth", "Synthesize pending sources, then harvest entity/concept candidates.") +
      commandRow("llmwiki synth --sources-only", "Drain unsynthesized backlog into <code>wiki/sources/</code> only.") +
      commandRow("llmwiki synth --candidates-only", "Harvest entity/concept candidates into <code>wiki/candidates/</code>.") +
      commandRow("llmwiki synth --estimate", "Preview what synthesis costs &mdash; run it before the daily job first fires. Refreshes the cost estimate + pipeline table (sources cost + Candidates as pre-run state).") +
      commandRow("llmwiki candidates list", "Show pending review stubs (runnable output).") +
      commandRow("llmwiki candidates list --stale", "Show candidates older than the stale threshold (default 30d).") +
      commandRow("llmwiki candidates promote --slug <Name>", "Promote one stub into trusted <code>wiki/entities/</code> or <code>concepts/</code>.") +
      agentReview("claude") +
      agentReview("agent") +
      agentReview("codex") +
      agentReview("agy -i") +
      commandRow("llmwiki build", "Rebuild the static site (refreshes Candidates / Entities / Concepts counts).") +
      "</tbody></table>"
    );
  }
  function reviewBreakdownHtml(pipeline) {
    var byKind = (pipeline && pipeline.to_review_by_kind) ? pipeline.to_review_by_kind : {};
    var keys = Object.keys(byKind).sort();
    if (!keys.length) {
      return '<p class="muted">No pending candidates under <code>wiki/candidates/</code>. Harvest with <code>llmwiki synth</code> (or <code>synth --candidates-only</code>).</p>';
    }
    var stale = Number(pipeline && pipeline.to_review_stale || 0);
    var staleDays = Number(pipeline && pipeline.stale_days || 30);
    var items = keys.map(function (k) {
      return "<li><strong>" + escapeHtml(k) + ":</strong> " + Number(byKind[k] || 0) + "</li>";
    });
    items.push("<li><strong>Stale (≥" + staleDays + "d):</strong> " + stale + "</li>");
    return "<ul class=\"queue-type-list\">" + items.join("") + "</ul>" +
      '<p class="muted">Review focus: identity / naming / kind / duplicates — not primarily <code>## Contradictions</code>. Approve via the Candidates page, agent <code>/wiki-candidates</code>, or <code>llmwiki candidates apply|promote|merge|discard</code>.</p>';
  }
  function buildCollapsiblesHtml(snapshot, repoRoot) {
    var synthState = snapshot.synth || {};
    var pendingList = Array.isArray(synthState.pending) ? synthState.pending : [];
    var estimate = (synthState && synthState.estimate) ? synthState.estimate : {};
    var ops = snapshot.ops || {};
    var pendingSessions = pendingList.filter(function (it) { return !(it && it.is_doc); });
    var pendingDocs = pendingList.filter(function (it) { return !!(it && it.is_doc); });
    var warnings = Array.isArray(estimate.warnings) ? estimate.warnings : [];
    var lintReport = ops.last_lint_report ? String(ops.last_lint_report) : "";
    var lintReportCount = lintReport ? (lintReport.split("\n").length || 1) : 0;
    var lintReportBody = lintReport
      ? '<pre class="state-lint-report">' + escapeHtml(lintReport) + "</pre>"
      : '<p class="muted">No linter output.</p>';
    var automationTpl = document.getElementById("llmwiki-automation-details");
    var automationBody = automationTpl
      ? automationTpl.innerHTML
      : '<p class="muted">No automation configured. Run <code>llmwiki install-automation</code>.</p>';
    var automationSection = automationTpl
      ? detailsSection("Automation", 0, automationBody)
      : "";
    var warningsBody = warnings.length
      ? ("<ul class=\"queue-type-list\">" + warnings.map(function (w) {
          return "<li>" + escapeHtml(w) + "</li>";
        }).join("") + "</ul>")
      : '<p class="muted">No estimate warnings.</p>';
    return (
      automationSection +
      detailsSection("Not synthesized sessions", pendingSessions.length, pendingListHtml(pendingSessions)) +
      detailsSection("Not synthesized docs", pendingDocs.length, pendingListHtml(pendingDocs)) +
      detailsSection("Commands", 15, commandsBody(repoRoot)) +
      detailsSection("Estimate warnings", warnings.length, warningsBody) +
      detailsSection("Linter output", lintReportCount, lintReportBody)
    );
  }
  function renderStateWidget(root, snapshot) {
    if (!root) return;
    if (!snapshot) {
      root.innerHTML = '<p class="muted">No state snapshot available.</p>';
      return;
    }
    var synthState = snapshot.synth || {};
    var pipeline = synthState.pipeline || {};
    var rows = Array.isArray(pipeline.rows) ? pipeline.rows : [];
    var ops = snapshot.ops || {};
    var lastSync = ((snapshot.sync || {}).meta || {}).last_sync || "";
    var lastSynth = ops.last_synth_at || "";
    var lastBuild = ops.last_build_at || "";
    var queueEl = getQueueWidgetEl();
    var siteHtmlCount = queueEl ? Number(queueEl.getAttribute("data-site-html-count") || 0) : 0;
    var items = Array.isArray((snapshot.queue || {}).items) ? snapshot.queue.items : [];
    var queuePending = 0;
    var queueRunning = 0;
    items.forEach(function (it) {
      var st = (it && it.status) ? String(it.status) : "pending";
      if (st === "pending") queuePending += 1;
      if (st === "running") queueRunning += 1;
    });
    var repoRoot = root.getAttribute("data-repo-root") || "";
    var isHomeSplit =
      root.id === "llmwiki-state-widget" && !!document.getElementById("llmwiki-home-ops-list");

    var totalRaw = 0;
    var totalSynth = 0;
    var totalPending = 0;
    var totalNext = 0;
    var totalOnDisk = 0;
    var sumInSiteRows = 0;
    rows.forEach(function (row) {
      var kind = row && row.kind ? String(row.kind) : "";
      if (kind === "stubs" || kind === "other") return;
      sumInSiteRows += Number(row && row.on_disk || 0);
    });
    var bodyRows = rows.map(function (row) {
      var label = row && row.label ? String(row.label) : "Unknown";
      var css = row && row.css ? String(row.css) : "agent-unknown";
      var kind = row && row.kind ? String(row.kind) : "";
      var raw = Number(row && row.raw || 0);
      var synthesized = Number(row && row.synthesized || 0);
      var pending = Number(row && row.pending || 0);
      var nextUsd = Number(row && row.next_usd || 0);
      var onDisk = Number(row && row.on_disk || 0);
      var diskOnly = kind === "stubs" || kind === "other";
      if (!diskOnly) {
        totalRaw += raw;
        totalSynth += synthesized;
        totalPending += pending;
        totalNext += nextUsd;
      }
      totalOnDisk += onDisk;
      var isDocs = kind === "docs" || label === "Documents";
      var sourceLabel;
      if (kind === "stubs") {
        sourceLabel =
          '<span class="muted">' + escapeHtml(label) + "</span>" +
          pipelineHintBtn("state-row-stubs", "What the Stubs row counts");
      } else if (kind === "other") {
        sourceLabel =
          '<span class="muted">' + escapeHtml(label) + "</span>" +
          pipelineHintBtn("state-row-other", "What the Other row counts");
      } else if (isDocs) {
        sourceLabel = '<span class="state-source-docs">' + escapeHtml(label) + "</span>";
      } else {
        sourceLabel = '<span class="agent-badge ' + escapeHtml(css) + '">' + escapeHtml(label) +
           "</span> sessions";
        if (kind === "session") sourceLabel += agentImportHtml(snapshot, label);
      }
      var dash = '<td class="muted">—</td>';
      var inSiteNaCell =
        '<td class="muted">—' +
        pipelineHintBtn("state-insite-na", "Why In site is blank for this row") +
        "</td>";
      var inSiteCell;
      if (kind === "other") {
        var otherSite = siteHtmlCount - sumInSiteRows;
        if (otherSite < 0) otherSite = 0;
        inSiteCell = "<td>" + stageCell(otherSite, 0) + "</td>";
      } else if (kind === "stubs") {
        inSiteCell = inSiteNaCell;
      } else {
        inSiteCell = "<td>" + stageCell(onDisk, 0) + "</td>";
      }
      return (
        "<tr>" +
        '<td class="state-row-label">' + sourceLabel + "</td>" +
        (diskOnly ? dash : ("<td>" + stageCell(raw, 0) + "</td>")) +
        (diskOnly ? dash : ("<td>" + stageCell(pending, nextUsd) + "</td>")) +
        (diskOnly ? dash : ("<td>" + stageCell(synthesized, 0) + "</td>")) +
        "<td>" + stageCell(onDisk, 0) + "</td>" +
        inSiteCell +
        "</tr>"
      );
    }).join("");

    var footHtml = "";
    if (!bodyRows) {
      bodyRows =
        '<tr><td colspan="6" class="muted">No pipeline rows yet — run <code>llmwiki sync</code> then ' +
        "<code>llmwiki synth --estimate</code>. Rows appear per agent that has contributed at least one session.</td></tr>";
    } else {
      footHtml =
        "<tfoot><tr>" +
        "<td>Total" +
        ' <span class="muted state-queue-meta">(queued ' + queuePending +
        " · in progress " + queueRunning + ")</span></td>" +
        "<td>" + footCountCell(totalRaw, 0, "Last sync", lastSync) + "</td>" +
        "<td>" + footCountCell(totalPending, totalNext, "", "") + "</td>" +
        "<td>" + footCountCell(totalSynth, 0, "Last synth", lastSynth) + "</td>" +
        "<td>" + footCountCell(totalOnDisk, 0, "", "") + "</td>" +
        "<td>" + footCountCell(siteHtmlCount, 0, "Last build", lastBuild) + "</td>" +
        "</tr></tfoot>";
    }

    var tableHtml =
      '<div class="state-table-wrap" tabindex="0" role="region" aria-label="Eligible sources">' +
      '<table class="state-pipeline-table">' +
      pipelineTableHeadHtml() +
      "<tbody>" + bodyRows + "</tbody>" + footHtml + "</table></div>";

    if (isHomeSplit) {
      root.innerHTML = tableHtml;
      var opsMount = document.getElementById("llmwiki-home-ops-list");
      if (opsMount) opsMount.innerHTML = homeOpsListHtml(snapshot, queueEl);
      var collMount = document.getElementById("llmwiki-home-collapsibles");
      if (collMount) {
        collMount.innerHTML =
          '<div class="collapse-sections">' + buildCollapsiblesHtml(snapshot, repoRoot) + "</div>";
      }
      wireGlobalFloatingHints(root);
      return;
    }

    root.innerHTML =
      tableHtml +
      '<div class="collapse-sections">' +
      buildCollapsiblesHtml(snapshot, repoRoot) +
      "</div>";
    wireGlobalFloatingHints(root);
  }

  // #374: one red banner at the top of Home for every current problem.
  // problemEntries is pure (snapshot + clock in, entries out) so tests can run it.
  var PROBLEM_DETAIL_MAX_LINES = 10;
  function clipLines(text, max) {
    var lines = String(text || "").split("\n");
    if (lines.length > max) lines = lines.slice(0, max).concat(["…"]);
    return lines.join("\n");
  }
  var PROBLEM_PARTS = [["sync", "Sync"], ["synth", "Synth"], ["build", "Build"], ["run", "Run"]];
  function isoSeconds(ms) {
    return new Date(ms).toISOString().replace(/\.\d+Z$/, "Z");
  }
  // Overdue once the last scheduled run (or the install, before any run) is
  // older than one schedule interval plus the grace; judged by the browser's
  // clock, so a job that never runs again still turns red.
  function scheduleOverdue(scheduled, nowMs) {
    if (!scheduled || !scheduled.marker || !scheduled.interval_s) return null;
    var since = scheduled.last_run_at || scheduled.installed_at;
    var sinceMs = Date.parse(since || "");
    if (isNaN(sinceMs)) return null;
    var dueMs = sinceMs + (Number(scheduled.interval_s) + Number(scheduled.grace_s || 0)) * 1000;
    if (nowMs <= dueMs) return null;
    var lead = scheduled.last_run_at
      ? "Last scheduled run: " + scheduled.last_run_at
      : "No scheduled run since setup at " + scheduled.installed_at;
    return {
      part: "Schedule",
      summary: "overdue",
      at: "",
      detail: lead + "\nExpected by: " + isoSeconds(dueMs) +
        "\nCheck that the computer was on and the job is enabled (llmwiki doctor).",
      log: scheduled.log_path || ""
    };
  }
  function problemEntries(snapshot, nowMs) {
    var out = [];
    if (!snapshot) return out;
    var outcomes = snapshot.outcomes || {};
    var overdue = scheduleOverdue(outcomes.scheduled, nowMs);
    if (overdue) out.push(overdue);
    if (outcomes.setup_outdated) {
      out.push({
        part: "Schedule",
        summary: "setup outdated: re-run llmwiki install-automation",
        at: outcomes.setup_outdated.at || "",
        detail: outcomes.setup_outdated.detail || "",
        log: ""
      });
    }
    var parts = outcomes.parts || {};
    PROBLEM_PARTS.forEach(function (pair) {
      var entry = parts[pair[0]];
      if (!entry) return;
      out.push({
        part: pair[1],
        summary: String(entry.summary),
        at: entry.at || "",
        detail: entry.detail || "",
        log: entry.log_path || ""
      });
    });
    var ops = snapshot.ops || {};
    // #256: the lint entry shows only when the note lists [error] findings.
    var lintError = ops.last_lint_error ? String(ops.last_lint_error) : "";
    if (lintError && /^\s*\[error\]/m.test(lintError)) {
      out.push({
        part: "Lint",
        summary: "wiki checks found errors",
        at: ops.last_lint_run_at || "",
        detail: lintError,
        log: ""
      });
    }
    return out;
  }
  function renderProblemsBanner(root, snapshot, nowMs) {
    if (!root) return;
    var entries;
    try {
      entries = problemEntries(snapshot, nowMs);
    } catch (e) {
      entries = [];
      window.__llmwikiReportError("Home problems banner unavailable", e);
    }
    while (root.firstChild) root.removeChild(root.firstChild);
    if (!entries.length) {
      root.hidden = true;
      return;
    }
    var title = document.createElement("strong");
    title.className = "problems-title";
    title.textContent = entries.length === 1 ? "1 problem needs attention" : entries.length + " problems need attention";
    root.appendChild(title);
    var list = document.createElement("ul");
    list.className = "problems-list";
    entries.forEach(function (entry) {
      var item = document.createElement("li");
      item.className = "problems-entry";
      item.setAttribute("data-part", entry.part.toLowerCase());
      var head = document.createElement("div");
      head.className = "problems-head";
      head.textContent = entry.part + " — " + entry.summary;
      item.appendChild(head);
      var meta = [];
      if (entry.at) meta.push(formatTs(entry.at));
      if (entry.log) meta.push("log: " + entry.log);
      if (meta.length) {
        var metaEl = document.createElement("div");
        metaEl.className = "problems-meta";
        metaEl.textContent = meta.join(" · ");
        item.appendChild(metaEl);
      }
      if (entry.detail) {
        var pre = document.createElement("pre");
        pre.className = "problems-detail";
        pre.textContent = clipLines(entry.detail, PROBLEM_DETAIL_MAX_LINES);
        item.appendChild(pre);
      }
      list.appendChild(item);
    });
    root.appendChild(list);
    root.hidden = false;
  }

  function renderQueueTrace() {
    var snapshot = window.LLMWIKI_STATE_SNAPSHOT;
    renderProblemsBanner(document.getElementById("llmwiki-problems"), snapshot, Date.now());
    wireHomeOpsTimer();
    var mounts = document.querySelectorAll("[data-llmwiki-state-widget], #llmwiki-state-widget, #queue-home-content, #queue-raw-content");
    if (!mounts.length) return;
    mounts.forEach(function (el) {
      renderStateWidget(el, snapshot);
      wireQueueCopyButtons(el);
      wireGlobalFloatingHints(el);
    });
    var coll = document.getElementById("llmwiki-home-collapsibles");
    if (coll) wireQueueCopyButtons(coll);
  }

  function wireQueueCopyButtons(root) {
    var scope = root || document;
    scope.querySelectorAll(".queue-copy-btn").forEach(function (btn) {
      if (btn.getAttribute("data-wired") === "1") return;
      btn.setAttribute("data-wired", "1");
      btn.addEventListener("click", function () {
        // Prefer the Command cell text so Copy matches what the user sees
        // (avoids broken data-copy when the command contains quotes).
        var row = btn.closest("tr");
        var code = row && row.querySelector("td code");
        var txt = (code && code.textContent ? code.textContent.trim() : "") ||
          btn.getAttribute("data-copy") || "";
        if (!txt) return;
        navigator.clipboard.writeText(txt).then(function () {
          btn.textContent = "Copied";
          setTimeout(function () { btn.textContent = "Copy"; }, 1200);
        }).catch(function () {});
      });
    });
  }
  document.addEventListener("DOMContentLoaded", function () {
    renderQueueTrace();
    wireQueueCopyButtons();
    wireGlobalFloatingHints(document);
    // #374: an open Home tab turns overdue on its own; clock check only, no reads.
    var problemsMount = document.getElementById("llmwiki-problems");
    if (problemsMount) {
      setInterval(function () {
        renderProblemsBanner(problemsMount, window.LLMWIKI_STATE_SNAPSHOT, Date.now());
      }, 60000);
    }
  });
  window.__llmwikiWireFloatingHints = wireGlobalFloatingHints;
})();

(function () {
  const root = document.documentElement;
  // v0.5: Keep the highlight.js theme in sync with the page theme by
  // swapping which stylesheet is "disabled". Runs on page load and on every
  // toggle. Falls back silently if the tags are absent.
  function syncHljsTheme() {
    const light = document.getElementById("hljs-light");
    const dark = document.getElementById("hljs-dark");
    if (!light || !dark) return;
    let active = root.getAttribute("data-theme");
    if (!active) {
      active = (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) ? "dark" : "light";
    }
    const isDark = active === "dark";
    light.disabled = isDark;
    dark.disabled = !isDark;
  }
  // #ui-h4 (#566): localStorage access can throw in Safari Private Mode,
  // sandboxed iframes, and some embedded browsers. Wrap reads + writes
  // in try/catch so a thrown SecurityError doesn't kill the whole
  // theme + hljs-sync wiring.
  let saved = null;
  try { saved = localStorage.getItem("llmwiki-theme"); } catch (e) { /* private mode */ }
  if (saved === "dark" || saved === "light") root.setAttribute("data-theme", saved);
  // `system` and the missing-key case both mean "follow OS preference"
  // — leave data-theme unset so the @media (prefers-color-scheme)
  // rules in css.py drive the palette.
  syncHljsTheme();
  // #ui-h6 (#567): keep the page palette in sync if the OS theme
  // changes WHILE we're on `system` mode. Without this listener, a
  // user who toggles their OS dark mode mid-session sees the page
  // stay on whatever it was rendered with.
  if (window.matchMedia) {
    try {
      window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", function () {
        let s = null;
        try { s = localStorage.getItem("llmwiki-theme"); } catch (e) {}
        if (s !== "dark" && s !== "light") syncHljsTheme();
      });
    } catch (e) { /* old Safari uses addListener */ }
  }
  // What the OS is asking for, independent of anything we pinned.
  function systemTheme() {
    return (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches)
      ? "dark" : "light";
  }
  // What the user is actually looking at right now.
  function effectiveTheme() {
    const pinned = root.getAttribute("data-theme");
    return (pinned === "dark" || pinned === "light") ? pinned : systemTheme();
  }
  function storedTheme() {
    let stored = null;
    try { stored = localStorage.getItem("llmwiki-theme"); } catch (e) { /* private mode */ }
    return (stored === "dark" || stored === "light") ? stored : null;
  }
  // Next position in the tri-state cycle: system → pinned → pinned → system.
  // `null` means "follow the OS".
  //
  // The first step pins the OPPOSITE of what is on screen. The pre-paint
  // script in the page head always resolves data-theme to a concrete
  // value, so a cycle that started by pinning "dark" unconditionally was
  // a no-op whenever the resolved theme was already dark — the click
  // registered, localStorage changed, but nothing moved on screen, and
  // the theme only appeared to work from the second click onward.
  function nextTheme() {
    const stored = storedTheme();
    if (stored === null) return effectiveTheme() === "dark" ? "light" : "dark";
    // Pinned to the non-OS value → pin the OS value; from there → back to system.
    return stored !== systemTheme() ? systemTheme() : null;
  }
  // Advance one step and tell every mounted toggle to re-label itself.
  function cycleTheme() {
    const next = nextTheme();
    if (next === null) {
      root.removeAttribute("data-theme");
      try { localStorage.removeItem("llmwiki-theme"); } catch (e) { /* private mode */ }
      // The pre-paint script re-pins on the next page load; keep this
      // page showing the OS value in the meantime.
      root.setAttribute("data-theme", systemTheme());
    } else {
      root.setAttribute("data-theme", next);
      try { localStorage.setItem("llmwiki-theme", next); } catch (e) { /* private mode */ }
    }
    syncHljsTheme();
    document.dispatchEvent(new CustomEvent("llmwiki:themechange"));
  }
  // Label describing where the cycle stands and what the next press does,
  // shared by the desktop and mobile buttons (#568: aria-pressed alone
  // collapses the three states into a binary signal).
  function themeLabel(verb) {
    const stored = storedTheme();
    const upcoming = nextTheme();
    const state = stored === null ? "follows system" : stored;
    return "Theme: " + state + " — " + verb + " for " +
      (upcoming === null ? "system default" : upcoming);
  }
  window.__llmwikiCycleTheme = cycleTheme;
  window.__llmwikiThemeLabel = themeLabel;
  window.__llmwikiEffectiveTheme = effectiveTheme;

  document.addEventListener("DOMContentLoaded", function () {
    syncHljsTheme();
    const btn = document.getElementById("theme-toggle");
    if (!btn) return;
    // aria-pressed is kept for anything reading the binary signal; the
    // label carries the full tri-state.
    function syncAriaState() {
      btn.setAttribute("aria-pressed", effectiveTheme() === "dark" ? "true" : "false");
      btn.setAttribute("aria-label", themeLabel("click"));
    }
    const syncAriaPressed = syncAriaState; // alias kept for older call sites
    syncAriaPressed();
    document.addEventListener("llmwiki:themechange", syncAriaState);
    btn.addEventListener("click", cycleTheme);
  });
  // Also respond to the mobile bottom nav theme button (bound later in script.js).
  window.__llmwikiSyncHljsTheme = syncHljsTheme;
})();

// ─── #460: Mobile/tablet hamburger nav drawer ─────────────────────────────
// Wires the hamburger button to toggle the drawer with proper aria state.
// ESC closes and returns focus to the hamburger. Click-outside closes.
// Drawer items are real <a>; tabbing flows naturally. No focus trap needed
// because the drawer is non-modal — the rest of the page is still
// interactive when it's open.
(function () {
  document.addEventListener("DOMContentLoaded", function () {
    const btn = document.getElementById("nav-hamburger");
    const drawer = document.getElementById("nav-drawer");
    if (!btn || !drawer) return;
    function setOpen(open) {
      btn.setAttribute("aria-expanded", open ? "true" : "false");
      // #v1378-review: aria-label was static "Open navigation menu"
      // even when the drawer was already open; screen readers
      // announced the wrong action. Toggle it alongside aria-expanded.
      btn.setAttribute(
        "aria-label",
        open ? "Close navigation menu" : "Open navigation menu",
      );
      if (open) drawer.removeAttribute("hidden");
      else drawer.setAttribute("hidden", "");
    }
    btn.addEventListener("click", function () {
      setOpen(btn.getAttribute("aria-expanded") !== "true");
    });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && btn.getAttribute("aria-expanded") === "true") {
        setOpen(false);
        btn.focus();
      }
    });
    // Click outside the drawer closes it.
    document.addEventListener("click", function (e) {
      if (btn.getAttribute("aria-expanded") !== "true") return;
      if (drawer.contains(e.target) || btn.contains(e.target)) return;
      setOpen(false);
    });
    // Close after navigating to one of the drawer items so the next page
    // doesn't briefly render with the drawer still open above the fold.
    drawer.querySelectorAll("a").forEach(function (a) {
      a.addEventListener("click", function () { setOpen(false); });
    });
  });
})();

// ─── #323 / #321: metric + pipeline hints use the global floating panel ──
// Wired from the state-widget block (`wireGlobalFloatingHints`) on every page.

// ─── #325: Analytics Tokens from site/session-tokens.js (no rebuild) ─────
// Sync / migrate rewrite the slim sidecar (aggregates only). When Analytics
// already has a Tokens card, refresh headline + coverage from
// window.LLMWIKI_SESSION_TOKENS without regenerating HTML.
(function () {
  var OTHER_LINE =
    "Other sessions and agents are filtered out or do not support Tokens metrics.";
  var THROUGHPUT_LINE =
    "Cumulative billed throughput (token categories including cache_read), " +
    "not context-window occupancy.";
  var AGENT_LABELS = {
    claude_code: "Claude Code",
    cursor_cli: "Cursor CLI",
    codex_cli: "Codex CLI",
    copilot_chat: "Copilot CLI / Chat",
    gemini_cli: "Gemini",
    openclaw: "OpenClaw",
    opencode: "OpenCode"
  };

  function formatTokens(n) {
    n = Math.trunc(Number(n) || 0);
    if (n === 0) return "0";
    var a = Math.abs(n);
    if (a < 1000) return String(n);
    if (a < 1000000) return (n / 1000).toFixed(1) + "K";
    if (a < 1000000000) return (n / 1000000).toFixed(1) + "M";
    return (n / 1000000000).toFixed(1) + "B";
  }

  function agentLabel(agent) {
    if (AGENT_LABELS[agent]) return AGENT_LABELS[agent];
    return String(agent || "").replace(/[_-]/g, " ").replace(/\b\w/g, function (c) {
      return c.toUpperCase();
    });
  }

  function formatSince(raw) {
    if (typeof raw !== "string") return "";
    var text = raw.trim();
    if (!text) return "";
    var day = text.slice(0, 10);
    if (day.length === 10 && day[4] === "-" && day[7] === "-") {
      return day.slice(0, 4) + "/" + day.slice(5, 7) + "/" + day.slice(8, 10);
    }
    return text.replace(/-/g, "/");
  }

  function agentTokenSum(row) {
    if (!row || typeof row !== "object") return 0;
    var totals = row.totals;
    if (!totals || typeof totals !== "object") return 0;
    return Math.trunc(Number(totals.sum) || 0);
  }

  function sharePercent(amount, headlineSum) {
    if (!(headlineSum > 0)) return null;
    return Math.floor(amount * 100 / headlineSum + 0.5);
  }

  function coverageLines(byAgent, headlineSum) {
    var keys = Object.keys(byAgent || {});
    var rows = [];
    var denominator = Math.trunc(Number(headlineSum) || 0);
    for (var i = 0; i < keys.length; i++) {
      var row = byAgent[keys[i]];
      if (!row || typeof row !== "object") continue;
      var measured = Math.trunc(Number(row.measured) || 0);
      if (measured <= 0) continue;
      var known = Math.trunc(Number(row.known) || 0);
      if (known < measured) known = measured;
      var amount = agentTokenSum(row);
      var share = sharePercent(amount, denominator);
      var line = "- " + agentLabel(keys[i]) + ": " + formatTokens(amount) + " tokens";
      if (share === null) {
        line += ", " + measured + "/" + known + " sessions";
      } else {
        line += " (" + share + "%), " + measured + "/" + known + " sessions";
      }
      if (known > measured) {
        var since = formatSince(row.since);
        if (since) line += " (since " + since + ")";
      }
      rows.push({ amount: amount, agent: keys[i], line: line });
    }
    rows.sort(function (a, b) {
      if (b.amount !== a.amount) return b.amount - a.amount;
      if (a.agent < b.agent) return -1;
      if (a.agent > b.agent) return 1;
      return 0;
    });
    var lines = [];
    for (var j = 0; j < rows.length; j++) lines.push(rows[j].line);
    return lines;
  }

  function sumKnown(byAgent) {
    var total = 0;
    var keys = Object.keys(byAgent || {});
    for (var i = 0; i < keys.length; i++) {
      var row = byAgent[keys[i]];
      if (!row || typeof row !== "object") continue;
      var measured = Math.trunc(Number(row.measured) || 0);
      var known = Math.trunc(Number(row.known) || 0);
      total += Math.max(known, measured);
    }
    return total;
  }

  function sumMeasured(byAgent) {
    var total = 0;
    var keys = Object.keys(byAgent || {});
    for (var i = 0; i < keys.length; i++) {
      var row = byAgent[keys[i]];
      if (!row || typeof row !== "object") continue;
      total += Math.trunc(Number(row.measured) || 0);
    }
    return total;
  }

  function setPanelLines(panel, lines) {
    if (!panel) return;
    panel.textContent = "";
    for (var i = 0; i < lines.length; i++) {
      var span = document.createElement("span");
      span.className = "token-coverage-line";
      span.textContent = lines[i];
      panel.appendChild(span);
    }
  }

  function coverageHintHtml(lines) {
    var out = "";
    for (var i = 0; i < lines.length; i++) {
      var line = String(lines[i] == null ? "" : lines[i]);
      out += '<span class="token-coverage-line">' +
        line.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;") +
        "</span>";
    }
    return out;
  }

  function refreshTokensFromSidecar() {
    var data = window.LLMWIKI_SESSION_TOKENS;
    if (!data || typeof data !== "object") return;
    var card = document.querySelector("[data-llmwiki-tokens-card]");
    if (!card) return;
    var totals = data.totals && typeof data.totals === "object" ? data.totals : {};
    var byAgent = data.by_agent && typeof data.by_agent === "object" ? data.by_agent : {};
    var sum = Math.trunc(Number(totals.sum) || 0);
    var measured = sumMeasured(byAgent);
    if (measured <= 0 && sum <= 0) return;
    var known = sumKnown(byAgent);
    var totalSessions = known > 0 ? known : measured;
    var avg = measured > 0 ? Math.trunc(sum / measured) : 0;
    var valueEl = card.querySelector(".token-stat-value");
    var subEl = card.querySelector(".token-stat-sub");
    if (valueEl) valueEl.textContent = formatTokens(sum);
    if (subEl) {
      subEl.textContent =
        "by " + measured + "/" + Math.max(totalSessions, measured) +
        " sessions (" + formatTokens(avg) + "/s)";
    }
    var measuredLines = coverageLines(byAgent, sum);
    var hintBtn = card.querySelector(
      '.llmwiki-hint-trigger[data-hint-key="metric-tokens-coverage"]'
    );
    if (hintBtn && measuredLines.length) {
      hintBtn.setAttribute(
        "data-hint-html",
        coverageHintHtml(
          ["Measured on sessions"].concat(measuredLines, [OTHER_LINE, THROUGHPUT_LINE])
        )
      );
    }
  }

  document.addEventListener("DOMContentLoaded", refreshTokensFromSidecar);
})();

// ─── Reading progress bar ────────────────────────────────────────────────
(function () {
  const bar = document.getElementById("progress-bar");
  if (!bar) return;
  function update() {
    const h = document.documentElement;
    const scrolled = h.scrollTop || document.body.scrollTop;
    const height = (h.scrollHeight || document.body.scrollHeight) - h.clientHeight;
    const pct = height > 0 ? (scrolled / height) * 100 : 0;
    bar.style.width = Math.min(100, Math.max(0, pct)) + "%";
  }
  window.addEventListener("scroll", update, { passive: true });
  update();
})();

// ─── Reading position persistence (session pages only, localStorage) ─────
(function () {
  const CAP_KEY = "llmwiki-scroll-log";
  const MAX_ENTRIES = 30;
  const article = document.querySelector(".content[itemscope]");
  if (!article) return;
  const key = location.pathname;
  let log = {};
  try { log = JSON.parse(localStorage.getItem(CAP_KEY) || "{}") || {}; } catch (e) { log = {}; }

  function restore() {
    // Restore only if deep into page (5%-95%) and no URL hash override
    if (location.hash || !log[key] || typeof log[key].pct !== "number") return;
    const pct = log[key].pct;
    if (pct <= 0.05 || pct >= 0.95) return;
    const h = document.documentElement;
    const height = h.scrollHeight - h.clientHeight;
    window.scrollTo(0, Math.max(0, height * pct));
  }
  // Restore after `load` so images/fonts are in and scrollHeight is accurate.
  // If the document is already loaded (e.g. script injected late), run now.
  if (document.readyState === "complete") restore();
  else window.addEventListener("load", restore);

  let timer = null;
  function save() {
    const h = document.documentElement;
    const height = h.scrollHeight - h.clientHeight;
    const pct = height > 0 ? h.scrollTop / height : 0;
    log[key] = { pct: Math.round(pct * 10000) / 10000, t: Date.now() };
    const entries = Object.entries(log);
    if (entries.length > MAX_ENTRIES) {
      entries.sort(function (a, b) { return (b[1].t || 0) - (a[1].t || 0); });
      log = {};
      entries.slice(0, MAX_ENTRIES).forEach(function (e) { log[e[0]] = e[1]; });
    }
    try { localStorage.setItem(CAP_KEY, JSON.stringify(log)); } catch (e) { /* quota exceeded */ }
  }
  window.addEventListener("scroll", function () {
    if (timer) return;
    timer = setTimeout(function () { timer = null; save(); }, 400);
  }, { passive: true });
})();

// ─── TOC sidebar + scroll-spy (session pages only, desktop only) ─────────
// #229: mount into the session doctree-layout aside (below hero), not body.
(function () {
  document.addEventListener("DOMContentLoaded", function () {
    const mount = document.querySelector("[data-toc-mount]");
    const article = document.querySelector(".content[itemscope]");
    if (!mount || !article) return;
    const headings = article.querySelectorAll("h2[id], h3[id], h4[id]");
    // Threshold 2: Conversation + one Turn (short sessions) still get a TOC.
    if (headings.length < 2) {
      mount.remove();
      return;
    }
    mount.classList.add("toc-ready");
    const title = document.createElement("div");
    title.className = "toc-title";
    title.textContent = "On this page";
    mount.appendChild(title);
    const ul = document.createElement("ul");
    const linkMap = new Map();
    headings.forEach(function (h) {
      const li = document.createElement("li");
      li.className = "toc-" + h.tagName.toLowerCase();
      const a = document.createElement("a");
      a.href = "#" + h.id;
      a.className = "toc-link";
      // The `toc` markdown extension appends a permalink anchor; strip its text.
      const clean = (h.textContent || "").replace(/\u00b6\s*$/, "").trim();
      a.textContent = clean;
      a.title = clean;
      li.appendChild(a);
      ul.appendChild(li);
      linkMap.set(h.id, a);
    });
    mount.appendChild(ul);
    // Scroll-spy via IntersectionObserver
    if (!("IntersectionObserver" in window)) return;
    const visible = new Set();
    function clearActive() { linkMap.forEach(function (a) { a.classList.remove("active"); }); }
    function setActive(id) {
      const link = linkMap.get(id);
      if (link) link.classList.add("active");
    }
    function applySpy() {
      clearActive();
      // Near-bottom fallback: the rootMargin creates a dead zone at the bottom
      // of the page, so the last heading would otherwise never activate.
      const doc = document.documentElement;
      const atBottom = (window.innerHeight + window.scrollY) >= (doc.scrollHeight - 24);
      if (atBottom) {
        setActive(headings[headings.length - 1].id);
        return;
      }
      if (visible.size > 0) {
        for (const h of headings) {
          if (visible.has(h.id)) { setActive(h.id); return; }
        }
      }
    }
    const obs = new IntersectionObserver(function (entries) {
      entries.forEach(function (e) {
        if (e.isIntersecting) visible.add(e.target.id);
        else visible.delete(e.target.id);
      });
      applySpy();
    }, { rootMargin: "-80px 0px -70% 0px", threshold: 0 });
    headings.forEach(function (h) { obs.observe(h); });
    // Scroll listener handles the bottom-of-page edge case.
    window.addEventListener("scroll", applySpy, { passive: true });
  });
})();

// ─── Mobile bottom nav active-state + button wiring ──────────────────────
(function () {
  document.addEventListener("DOMContentLoaded", function () {
    // Mark the active link based on current path
    const path = location.pathname;
    document.querySelectorAll(".mobile-bottom-nav .mbn-link[data-page]").forEach(function (a) {
      const page = a.getAttribute("data-page");
      if (page === "home" && (path.endsWith("/") || path.endsWith("/index.html"))) a.classList.add("active");
      else if (page === "projects" && path.indexOf("/projects/") !== -1) a.classList.add("active");
      else if (page === "sessions" && path.indexOf("/sessions/") !== -1) a.classList.add("active");
    });
    // Wire the search button — delegate to the header palette trigger so that
    // the existing openPalette() runs (clears input, loads index, renders).
    const searchBtn = document.getElementById("mbn-search");
    if (searchBtn) {
      searchBtn.addEventListener("click", function () {
        const trigger = document.getElementById("open-palette");
        if (trigger) trigger.click();
      });
    }
    // Wire the theme button to toggle
    const themeBtn = document.getElementById("mbn-theme");
    if (themeBtn) {
      // Desktop and mobile share one cycle implementation (see the theme
      // IIFE above) so the two buttons can never drift apart in either
      // the state machine or the announced label.
      function _mbnSyncPressed() {
        if (!window.__llmwikiThemeLabel) return;
        themeBtn.setAttribute(
          "aria-pressed",
          window.__llmwikiEffectiveTheme() === "dark" ? "true" : "false",
        );
        themeBtn.setAttribute("aria-label", window.__llmwikiThemeLabel("tap"));
      }
      _mbnSyncPressed();
      document.addEventListener("llmwiki:themechange", _mbnSyncPressed);
      themeBtn.addEventListener("click", function () {
        if (window.__llmwikiCycleTheme) window.__llmwikiCycleTheme();
      });
    }
  });
})();

// ─── Copy-as-markdown (inline handler) ───────────────────────────────────
function copyMarkdown(btn) {
  const ta = btn.parentElement.querySelector(".md-source");
  if (!ta) return;
  const text = ta.value.replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&amp;/g, "&").replace(/&quot;/g, '"').replace(/&#39;/g, "'");
  const finish = function (ok) {
    btn.textContent = ok ? "Copied!" : "Failed";
    btn.classList.add("copied");
    setTimeout(function () { btn.textContent = "Copy as markdown"; btn.classList.remove("copied"); }, 1800);
  };
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(text).then(function () { finish(true); }, function () { finish(false); });
  } else {
    const tmp = document.createElement("textarea");
    tmp.value = text; tmp.style.position = "fixed"; tmp.style.left = "-9999px";
    document.body.appendChild(tmp); tmp.select();
    try { document.execCommand("copy"); finish(true); } catch (e) { finish(false); }
    document.body.removeChild(tmp);
  }
}

// #36: copy the `cd … && claude --resume …` one-liner from a session page.
function copyResume(btn) {
  const wrap = btn.closest(".resume-command");
  if (!wrap) return;
  const code = wrap.querySelector(".resume-cmd-text");
  if (!code) return;
  const text = code.textContent || "";
  const finish = function (ok) {
    btn.textContent = ok ? "Copied!" : "Failed";
    btn.classList.add("copied");
    setTimeout(function () { btn.textContent = "Copy"; btn.classList.remove("copied"); }, 1800);
  };
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(text).then(function () { finish(true); }, function () { finish(false); });
  } else {
    const tmp = document.createElement("textarea");
    tmp.value = text; tmp.style.position = "fixed"; tmp.style.left = "-9999px";
    document.body.appendChild(tmp); tmp.select();
    try { document.execCommand("copy"); finish(true); } catch (e) { finish(false); }
    document.body.removeChild(tmp);
  }
}

// ─── Download .md links to vault files ───────────────────────────────────
// A web server cannot reach the vault, so the links work only from disk.
function hideVaultFileLinks(protocol, rows) {
  if (protocol === "file:") return;
  // Inline display: `.session-actions` sets one that beats the hidden attribute.
  rows.forEach(function (row) { row.style.display = "none"; });
}
document.addEventListener("DOMContentLoaded", function () {
  hideVaultFileLinks(location.protocol, document.querySelectorAll("[data-vault-file]"));
});

// ─── Copy-code buttons on every <pre> ────────────────────────────────────
document.addEventListener("DOMContentLoaded", function () {
  document.querySelectorAll(".content pre").forEach(function (pre) {
    if (pre.parentElement && pre.parentElement.classList.contains("code-wrap")) return;
    const wrap = document.createElement("div"); wrap.className = "code-wrap";
    pre.parentNode.insertBefore(wrap, pre);
    wrap.appendChild(pre);
    const btn = document.createElement("button");
    btn.className = "copy-code-btn"; btn.type = "button"; btn.textContent = "Copy";
    btn.addEventListener("click", function () {
      const code = pre.querySelector("code");
      const text = code ? code.innerText : pre.innerText;
      const finish = function (ok) {
        btn.textContent = ok ? "Copied!" : "Failed"; btn.classList.add("copied");
        setTimeout(function () { btn.textContent = "Copy"; btn.classList.remove("copied"); }, 1500);
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(function () { finish(true); }, function () { finish(false); });
      } else {
        const tmp = document.createElement("textarea");
        tmp.value = text; tmp.style.position = "fixed"; tmp.style.left = "-9999px";
        document.body.appendChild(tmp); tmp.select();
        try { document.execCommand("copy"); finish(true); } catch (e) { finish(false); }
        document.body.removeChild(tmp);
      }
    });
    wrap.appendChild(btn);
  });
});

// ─── Auto-collapse long tool results into <details> ──────────────────────
// #476: the summary used to read "Tool results (544 chars) — click to
// expand" — pure char-count, no signal. Now extracts the first non-
// blank line as a preview, detects ok/error from a leading `(ok)` or
// `(ERROR)` marker the markdown emit puts in, and counts result lines.
// Renders as a richer card: `[ok] preview text · 412 lines · click to
// expand`. Keeps the same <details>/<summary> structure so existing CSS
// + a11y plumbing continues to work.
document.addEventListener("DOMContentLoaded", function () {
  const markers = document.querySelectorAll(".content p strong");
  markers.forEach(function (s) {
    const text = (s.textContent || "").trim();
    if (text !== "Tool results:") return;
    const p = s.closest("p");
    if (!p) return;
    let next = p.nextElementSibling;
    if (!next) return;
    const combinedText = (next.innerText || "").trim();
    if (combinedText.length < 500) return;

    // Outcome detection: the markdown emit prepends "→ result (ok):" or
    // "→ result (ERROR):" to each block. First match wins.
    const outcome = /\(ERROR\)/.test(combinedText) ? "error" : "ok";
    // Preview: first non-blank line, stripped of "→ result (ok):" prefix
    // and arrow indent. Truncate at 80 chars on a word boundary.
    const lines = combinedText.split(/\r?\n/);
    let preview = "";
    for (const raw of lines) {
      const line = raw.replace(/^\s*→\s*result\s*\((?:ok|ERROR)\):\s*/, "").trim();
      if (line) { preview = line; break; }
    }
    if (preview.length > 80) {
      const cut = preview.lastIndexOf(" ", 77);
      preview = (cut > 40 ? preview.slice(0, cut) : preview.slice(0, 77)) + "...";
    }
    const lineCount = lines.length;

    // Wrap next element in a <details>.
    const det = document.createElement("details");
    det.className = "collapsible-result outcome-" + outcome;
    const sum = document.createElement("summary");
    // Build the summary as DOM nodes (not innerHTML) so a malicious
    // preview can't inject markup.
    const badge = document.createElement("span");
    badge.className = "tool-result-badge tool-result-" + outcome;
    badge.textContent = outcome === "error" ? "ERROR" : "ok";
    sum.appendChild(badge);
    if (preview) {
      const previewEl = document.createElement("span");
      previewEl.className = "tool-result-preview";
      previewEl.textContent = " " + preview;
      sum.appendChild(previewEl);
    }
    const meta = document.createElement("span");
    meta.className = "tool-result-meta muted";
    meta.textContent = " · " + lineCount + (lineCount === 1 ? " line" : " lines") +
                       " · " + combinedText.length + " chars";
    sum.appendChild(meta);
    det.appendChild(sum);
    next.parentNode.insertBefore(det, next);
    det.appendChild(next);
  });
});

// ─── Visible error reporting (#20) ─────────────────────────────────────
// Runtime failures used to be swallowed by bare `.catch()` handlers, so a
// broken search index looked exactly like a corpus with no matches. Anything
// that fails at runtime now says so on the page, not just in the console.
(function () {
  var seen = {};
  var listEl = null;

  function bar() {
    if (listEl) return listEl;
    var wrap = document.createElement("div");
    wrap.id = "llmwiki-errors";
    wrap.setAttribute("role", "alert");
    // Styled inline on purpose: an error surface must not depend on the
    // stylesheet it might itself be reporting the failure of.
    wrap.style.cssText = "position:fixed;left:0;right:0;bottom:0;z-index:9999;" +
      "background:#7f1d1d;color:#fff;font:13px/1.5 ui-monospace,monospace;" +
      "padding:10px 40px 10px 14px;max-height:40vh;overflow:auto;" +
      "box-shadow:0 -2px 12px rgba(0,0,0,.4)";
    listEl = document.createElement("div");
    wrap.appendChild(listEl);
    var close = document.createElement("button");
    close.textContent = "×";
    close.setAttribute("aria-label", "Dismiss errors");
    close.style.cssText = "position:absolute;top:6px;right:10px;background:none;" +
      "border:0;color:#fff;font-size:20px;cursor:pointer;line-height:1";
    close.addEventListener("click", function () { wrap.remove(); listEl = null; seen = {}; });
    wrap.appendChild(close);
    (document.body || document.documentElement).appendChild(wrap);
    return listEl;
  }

  window.__llmwikiReportError = function (context, err) {
    var detail = err && err.message ? err.message : String(err || "unknown error");
    var msg = context + " — " + detail;
    if (seen[msg]) return;          // don't stack duplicates from retries
    seen[msg] = true;
    if (window.console && console.error) console.error("[llmwiki] " + msg);
    try {
      var row = document.createElement("div");
      row.textContent = "⚠ " + msg;
      bar().appendChild(row);
    } catch (e) {
      // DOM not ready (or unavailable) — the console line above still stands.
    }
  };
})();

// ─── Runtime data loader (#20) ─────────────────────────────────────────
// Data is loaded by injecting <script src>, never by fetch(). Browsers block
// fetch/XHR against file:// URLs, so a site opened straight from disk would
// otherwise get an empty search index with no visible symptom. Script
// execution *is* allowed on file://, so one code path covers served + local.
(function () {
  var pending = {};
  window.llmwikiData = window.llmwikiData || {};

  window.__llmwikiLoadData = function (url, key) {
    if (window.llmwikiData[key] !== undefined) {
      return Promise.resolve(window.llmwikiData[key]);
    }
    if (pending[key]) return pending[key];
    pending[key] = new Promise(function (resolve, reject) {
      var s = document.createElement("script");
      s.src = url;
      s.async = true;
      s.onload = function () {
        if (window.llmwikiData[key] === undefined) {
          reject(new Error(url + " loaded but did not define " + key));
        } else {
          resolve(window.llmwikiData[key]);
        }
      };
      s.onerror = function () { reject(new Error("could not load " + url)); };
      (document.head || document.documentElement).appendChild(s);
    });
    return pending[key];
  };

  // Where the search payloads live. Prefer the explicit global the build
  // emits; fall back to rewriting the .json URL so a page built before #20
  // still resolves a sensible path.
  window.__llmwikiIndexJsUrl = function () {
    if (window.LLMWIKI_INDEX_JS_URL) return window.LLMWIKI_INDEX_JS_URL;
    var json = window.LLMWIKI_INDEX_URL || "search-index.json";
    return json.replace(/\.json$/, ".js");
  };
})();

// ─── Wiki match mode (#248) ── BEGIN ──────────────────────────────────────
// The palette's WIKI group runs the same algorithm as `wiki_search`
// mode=match: literal case-insensitive substring, no tokenising and no
// scoring; pages matching by title or path first, then pages matching only
// in the body, each group sorted by path; caps of 200 pages and 200 lines
// with a note when they drop matches. Mirrors
// `llmwiki/search/scoring.py::match_page` and
// `llmwiki/search/engine.py::search_match`, which stay the originals.
//
// Everything between the BEGIN and END markers is DOM-free and
// self-contained so `tests/render/test_palette_match.py` can lift it out and
// run it under node against those originals. Keep it that way: no
// `document`, and no call out to a helper defined elsewhere.
var LLMWIKI_MATCH = (function () {
  var PAGE_CAP = 200;       // search/engine.py DEFAULT_PAGE_CAP
  var HIT_CAP = 200;        // search/engine.py DEFAULT_HIT_CAP
  var SITE_BROWSE_CAP = 10; // empty-query preview only
  var SNIPPET_CHARS = 400;  // search/scoring.py extract_snippet max_chars
  var LINES_SHOWN = 2;      // matching lines a row shows before folding
  var LINE_CONTEXT_BEFORE = 24; // keep the first mark inside the visible row
  var LINE_DISPLAY_CHARS = 160; // presentation only; matcher data stays intact

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  // Escape-then-wrap: every slice of the RAW text is escaped on its own and
  // joined with literal <mark> tags, so page content can never inject markup
  // and the tags can never be escaped away. Marks every occurrence, not just
  // the first, and slices from the original string so the reader keeps the
  // casing the page actually uses.
  function markTerm(text, termLower) {
    var s = String(text == null ? "" : text);
    if (!termLower) return esc(s);
    var lower = s.toLowerCase();
    // A few characters change length when lowercased (Turkish İ, ẞ, …),
    // which would misalign every index below. Highlighting is presentation:
    // fall back to plain escaped text rather than mark the wrong span.
    if (lower.length !== s.length) return esc(s);
    var out = "";
    var from = 0;
    var at = lower.indexOf(termLower);
    while (at !== -1) {
      out += esc(s.slice(from, at)) +
        "<mark>" + esc(s.slice(at, at + termLower.length)) + "</mark>";
      from = at + termLower.length;
      at = lower.indexOf(termLower, from);
    }
    return out + esc(s.slice(from));
  }

  // scoring.py::extract_snippet — a ~400-char window centred on the hit.
  function snippet(content, termLower) {
    var half = Math.floor(SNIPPET_CHARS / 2);
    var at = content.toLowerCase().indexOf(termLower);
    if (at >= 0) {
      var start = Math.max(0, at - half);
      var end = Math.min(content.length, at + half);
      return (start > 0 ? "…" : "") + content.slice(start, end) +
             (end < content.length ? "…" : "");
    }
    return content.slice(0, SNIPPET_CHARS) +
           (content.length > SNIPPET_CHARS ? "…" : "");
  }

  // A 400-character matcher snippet is wider than the palette. Its mark can
  // therefore exist in the DOM but be clipped off the right edge. Keep the
  // matcher result untouched and take a second, presentation-only window
  // whose first occurrence sits near the start of the rendered line.
  function visibleLine(content, termLower) {
    var s = String(content == null ? "" : content);
    if (!termLower) return s;
    var lower = s.toLowerCase();
    if (lower.length !== s.length) return s;
    var at = lower.indexOf(termLower);
    if (at < 0) return s;
    var start = Math.max(0, at - LINE_CONTEXT_BEFORE);
    var end = Math.min(s.length, start + LINE_DISPLAY_CHARS);
    return (start > 0 ? "…" : "") + s.slice(start, end) +
           (end < s.length ? "…" : "");
  }

  // scoring.py::match_page. `page` carries {path, title, kind, text}.
  function matchPage(page, termLower, kindLower) {
    if (kindLower && String(page.kind || "").trim().toLowerCase() !== kindLower) return null;
    var title = String(page.title || "");
    var path = String(page.path || "");
    var nameMatch = title.toLowerCase().indexOf(termLower) !== -1 ||
                    path.toLowerCase().indexOf(termLower) !== -1;
    var lines = [];
    var raw = String(page.text || "").split("\n");
    for (var i = 0; i < raw.length; i++) {
      var stripped = raw[i].trim();
      if (stripped.toLowerCase().indexOf(termLower) !== -1) {
        lines.push([i + 1, snippet(stripped, termLower)]);
      }
    }
    if (!lines.length && !nameMatch) return null;
    return { page: page, path: path, title: title, nameMatch: nameMatch, lines: lines };
  }

  function byPath(a, b) { return a.path < b.path ? -1 : (a.path > b.path ? 1 : 0); }

  // engine.py::search_match for one term — the N=1 case of the engine.
  function searchMatch(pages, term, kind, pageCap, hitCap) {
    pageCap = pageCap == null ? PAGE_CAP : pageCap;
    hitCap = hitCap == null ? HIT_CAP : hitCap;
    var termLower = String(term || "").toLowerCase();
    var kindLower = String(kind || "").trim().toLowerCase();
    if (!termLower) return { pages: [], truncated: false };
    var namePages = [], bodyPages = [];
    var hitCount = 0, lineCapReached = false, droppedPages = false;
    for (var i = 0; i < pages.length; i++) {
      // The engine stops walking once its only query is saturated.
      if (lineCapReached && namePages.length >= pageCap) break;
      var m = matchPage(pages[i], termLower, kindLower);
      if (!m) continue;
      if (lineCapReached) {
        // Past the line cap only a name match can still add a page, and it
        // carries the lines it collected: engine.py builds an empty tuple
        // here but never rebuilds the match from it.
        if (!m.nameMatch) continue;
      } else {
        var kept = [];
        for (var l = 0; l < m.lines.length; l++) {
          if (hitCount >= hitCap) { lineCapReached = true; break; }
          kept.push(m.lines[l]);
          hitCount++;
        }
        m.lines = kept;
        if (!kept.length && !m.nameMatch) continue;
      }
      var bucket = m.nameMatch ? namePages : bodyPages;
      if (bucket.length >= pageCap) { droppedPages = true; continue; }
      bucket.push(m);
    }
    namePages.sort(byPath);
    bodyPages.sort(byPath);
    var out = namePages.concat(bodyPages);
    var dropped = droppedPages;
    if (out.length > pageCap) { out = out.slice(0, pageCap); dropped = true; }
    return { pages: out, truncated: lineCapReached || dropped };
  }

  // The SITE group runs the same matcher over palette index entries. `url`
  // stands in for the wiki corpus's `path`: it is what addresses the entry
  // and what makes the sort stable. Slash commands carry no url and fall
  // back to their title.
  function searchMatchEntries(entries, term, kind) {
    var pages = [];
    for (var i = 0; i < entries.length; i++) {
      var e = entries[i];
      pages.push({
        path: String(e.url || e.title || ""),
        title: String(e.title || ""),
        kind: String(e.kind || e.type || ""),
        text: String(e.body || ""),
        entry: e
      });
    }
    return searchMatch(pages, term, kind);
  }

  // v0.8 (#97): Dataview-style structured queries. Kept in this DOM-free
  // block so the exact shipped selection logic can run under node tests.
  function parseStructuredQuery(raw) {
    var filters = {};
    var freeText = [];
    var tokens = String(raw || "").split(/\s+/).filter(Boolean);
    tokens.forEach(function (t) {
      var m = t.match(/^(type|project|model|date|tags|sort|kind):(.+)$/i);
      if (m) { filters[m[1].toLowerCase()] = m[2]; }
      else { freeText.push(t); }
    });
    return { filters: filters, freeText: freeText.join(" ") };
  }

  function matchesFilters(entry, filters) {
    if (filters.type && (entry.type || "").toLowerCase() !== filters.type.toLowerCase()) return false;
    if (filters.kind &&
        (entry.kind || entry.type || "").toLowerCase() !== filters.kind.toLowerCase()) return false;
    if (filters.project && (entry.project || "").toLowerCase().indexOf(filters.project.toLowerCase()) === -1) return false;
    if (filters.model && (entry.model || "").toLowerCase().indexOf(filters.model.toLowerCase()) === -1) return false;
    if (filters.tags) {
      var want = filters.tags.toLowerCase();
      var entryBody = ((entry.body || "") + " " + (entry.title || "")).toLowerCase();
      if (entryBody.indexOf(want) === -1) return false;
    }
    if (filters.date) {
      var d = entry.date || "";
      var op = filters.date.charAt(0);
      if (op === ">" && d <= filters.date.substring(1)) return false;
      if (op === "<" && d >= filters.date.substring(1)) return false;
      if (op !== ">" && op !== "<" && d.indexOf(filters.date) === -1) return false;
    }
    return true;
  }

  function withMatchLines(entry, lines) {
    var copy = {};
    for (var k in entry) {
      if (Object.prototype.hasOwnProperty.call(entry, k)) copy[k] = entry[k];
    }
    copy.matchLines = lines || [];
    return copy;
  }

  // Empty input is a compact browse preview. Any explicit query — text,
  // filters, or sort — may return the normal 200-result search cap. Filter-
  // only queries know their exact population, so their truncation note can
  // say how many matches exist rather than only that some were dropped.
  function siteResults(entries, parsed) {
    var filters = parsed.filters || {};
    var term = parsed.freeText || "";
    var hasFilters = Object.keys(filters).length > 0;
    var filtered = hasFilters
      ? entries.filter(function (e) { return matchesFilters(e, filters); })
      : entries;
    if (filters.sort === "date") {
      filtered = filtered.slice().sort(function (a, b) {
        return String(b.date || "").localeCompare(String(a.date || ""));
      });
      var sortTruncated = filtered.length > PAGE_CAP;
      return {
        rows: filtered.slice(0, PAGE_CAP),
        truncated: sortTruncated,
        total: filtered.length,
        truncationMessage: sortTruncated
          ? "Showing " + PAGE_CAP + " of " + filtered.length + " matching results."
          : null
      };
    }
    if (!term) {
      if (!hasFilters) {
        return {
          rows: filtered.slice(0, SITE_BROWSE_CAP),
          truncated: false,
          total: filtered.length,
          truncationMessage: null
        };
      }
      var cap = PAGE_CAP;
      var truncated = filtered.length > cap;
      return {
        rows: filtered.slice(0, cap),
        truncated: truncated,
        total: filtered.length,
        truncationMessage: truncated
          ? "Showing " + cap + " of " + filtered.length + " matching results."
          : null
      };
    }
    var matched = searchMatchEntries(filtered, term, "");
    return {
      // Each row is the entry itself plus the matching lines the matcher
      // found in its body (`matchLines`), so the row can show why it matched.
      // A shallow copy: the shared index entry is never mutated.
      rows: matched.pages.map(function (m) { return withMatchLines(m.page.entry, m.lines); }),
      truncated: matched.truncated,
      total: null,
      truncationMessage: null
    };
  }

  function corpusIncompleteMessage(status) {
    status = status || {};
    var reasons = [];
    if (status.budget_exhausted) reasons.push("the 50 MiB corpus limit was reached");
    var skipped = Number(status.skipped_oversize_files) || 0;
    if (skipped) {
      reasons.push(skipped + " page" + (skipped === 1 ? "" : "s") +
        " over 4 MiB were skipped");
    }
    return reasons.length
      ? "Wiki results may be incomplete: " + reasons.join("; ") + "."
      : null;
  }

  function linesHtml(lines, termLower) {
    if (!lines || !lines.length) return "";
    var html = lines.map(function (ln) {
      return '<span class="result-line"><span class="result-line-no">' +
        esc(ln[0]) + '</span>' + markTerm(visibleLine(ln[1], termLower), termLower) + '</span>';
    });
    var extra = html.slice(LINES_SHOWN).join("");
    return '<span class="result-lines">' + html.slice(0, LINES_SHOWN).join("") +
      (extra ? '<span class="result-lines-extra" hidden>' + extra + '</span>' : '') +
      '</span>';
  }

  // Wording of the control that shows and hides a row's extra lines: the
  // visible text, and the accessible name that says what using it does.
  function moreLabel(count, expanded) {
    var noun = count === 1 ? "line" : "lines";
    return expanded
      ? { text: "Show less", name: "Show less, hide " + count + " matching " + noun }
      : { text: "+" + count + " " + noun,
          name: "Show " + count + " more matching " + noun };
  }

  // The row's second line: where the result lives, then the control when
  // lines are folded. The control keeps its line even with no details text.
  function detailsHtml(text, lines, termLower) {
    var more = Math.max(0, (lines || []).length - LINES_SHOWN);
    if (!text && !more) return "";
    var label = moreLabel(more, false);
    return '<span class="result-details">' +
      (text ? '<span class="result-meta">' + markTerm(text, termLower) + '</span>' : '') +
      (more ? '<button type="button" class="result-more" aria-expanded="false" data-count="' +
        more + '" aria-label="' + esc(label.name) + '">' + esc(label.text) + '</button>' : '') +
      '</span>';
  }

  // A wiki page with no reader page is still listed — that is how the group
  // keeps MCP's full coverage — but it is inert: no `data-i`, so a click
  // and the arrow keys both pass it by, and nothing in it is a link. Its
  // folded lines still expand, so the row is not marked disabled.
  // Title and path are both highlighted because a name match is
  // `term in title` OR `term in path` — marking only the body would leave a
  // path-only match looking unexplained.
  function wikiRowHtml(m, index, termLower) {
    var clickable = index >= 0;
    var kind = String((m.page && m.page.kind) || "") || "wiki";
    // #393: a `source` page is the long tail of any query (one per session);
    // it keeps its place in the match order but reads quieter than the
    // curated rows around it. Presentation only.
    var muted = kind.toLowerCase() === "source" ? ' palette-row-source' : '';
    return '<li class="palette-row' + muted + (clickable ? '' : ' palette-row-static') + '"' +
      (clickable ? ' data-i="' + index + '"' : '') + '>' +
      '<span class="result-head">' +
      '<span class="result-type">' + esc(kind) + '</span>' +
      '<span class="result-title">' + markTerm(m.title || m.path, termLower) + '</span>' +
      (clickable ? '' : '<span class="result-nolink">no page on this site</span>') +
      '</span>' +
      detailsHtml(m.path, m.lines, termLower) +
      linesHtml(m.lines, termLower) +
      '</li>';
  }

  function siteRowHtml(entry, index, termLower) {
    var meta = [entry.project, entry.date, entry.model].filter(Boolean).join(" · ");
    return '<li class="palette-row" data-i="' + index + '">' +
      // #108: a topic entry carries the kind the map and its page name
      // (Entity, Concept, …); everything else badges its type.
      '<span class="result-head">' +
      '<span class="result-type">' + esc(entry.kind || entry.type || 'page') + '</span>' +
      '<span class="result-title">' + markTerm(entry.title, termLower) + '</span>' +
      '</span>' +
      detailsHtml(meta, entry.matchLines, termLower) +
      // #393: body-only hits show the matching lines, like Wiki rows do.
      linesHtml(entry.matchLines, termLower) +
      '</li>';
  }

  // Both groups always render, WIKI first: a heading plus either rows or a
  // one-line explanation. A group never disappears, so "nothing in the
  // wiki" stays distinguishable from "search is broken".
  function buildHtml(view) {
    var openable = [];
    var html = "";
    // `view.term` is the free text both groups matched on; with no term
    // nothing is marked and every row renders exactly as it did before.
    var termLower = String((view && view.term) || "").toLowerCase();
    // A wiki summary and its raw session/document are different searchable
    // records, but often open the same reader page. Keep both corpora intact
    // and collapse only the rendered duplicate, with the Wiki row winning.
    var wikiDestinations = Object.create(null);
    (view.wiki.rows || []).forEach(function (m) {
      var url = m.page && m.page.url ? String(m.page.url) : "";
      if (url) wikiDestinations[url] = true;
    });
    [view.wiki, view.site].forEach(function (g) {
      var rows = g.rows || [];
      var message = g.message;
      if (g.id === "site") {
        rows = rows.filter(function (entry) {
          var url = entry && entry.url ? String(entry.url) : "";
          return !url || !wikiDestinations[url];
        });
        if (!rows.length && (g.rows || []).length && !message) {
          message = "Matching site page already shown in Wiki.";
        }
      }
      html += '<li class="palette-group" data-group="' + esc(g.id) + '">' +
        '<span class="palette-group-label">' + esc(g.label) + '</span>' +
        '<span class="palette-group-count">' + rows.length +
        (rows.length === 1 ? ' result' : ' results') + '</span></li>';
      for (var i = 0; i < rows.length; i++) {
        if (g.id === "wiki") {
          var m = rows[i];
          var url = m.page && m.page.url ? String(m.page.url) : "";
          html += wikiRowHtml(m, url ? openable.length : -1, termLower);
          if (url) openable.push({ type: "wiki", url: url, title: m.title || m.path });
        } else {
          html += siteRowHtml(rows[i], openable.length, termLower);
          openable.push(rows[i]);
        }
      }
      if (message) {
        html += '<li class="' +
          (g.messageKind === "error" || g.messageKind === "warning"
            ? "palette-note" : "palette-empty") +
          '" data-group-message="' + esc(g.id) + '">' + esc(message) + '</li>';
      }
      if (g.truncated) {
        html += '<li class="palette-empty palette-truncated" data-group-truncated="' +
          esc(g.id) + '">' + esc(g.truncationMessage ||
          ('Capped at ' + PAGE_CAP + ' pages and ' + HIT_CAP +
           ' lines — more matched than are shown.')) + '</li>';
      }
    });
    return { html: html, openable: openable };
  }

  var api = {
    PAGE_CAP: PAGE_CAP,
    HIT_CAP: HIT_CAP,
    searchMatch: searchMatch,
    searchMatchEntries: searchMatchEntries,
    parseStructuredQuery: parseStructuredQuery,
    matchesFilters: matchesFilters,
    siteResults: siteResults,
    corpusIncompleteMessage: corpusIncompleteMessage,
    moreLabel: moreLabel,
    buildHtml: buildHtml
  };
  if (typeof window !== "undefined") window.__llmwikiMatch = api;
  return api;
})();
// ─── Wiki match mode (#248) ── END ────────────────────────────────────────

// ─── Command palette (Cmd+K) + search index loader ─────────────────────
(function () {
  let idx = null;
  let idxPromise = null;
  let metaEntries = null;  // project + page entries (loaded first, fast)
  let activeIdx = 0;
  let currentResults = [];
  let idxFailed = false;   // index unreachable — every search is meaningless
  let idxPartial = false;  // some chunks missing — results are incomplete
  // #248: the wiki corpus is its own lazy payload. `null` means "not loaded
  // yet"; `[]` with the failed flag means the WIKI group has nothing to
  // search and the reader has already been told why.
  let wikiCorpus = null;
  let wikiCorpusFailed = false;
  let wikiCorpusStatus = { budget_exhausted: false, skipped_oversize_files: 0 };
  const WIKI_CORPUS_KEY = "_wiki_corpus";
  const WIKI_CORPUS_STATUS_KEY = "_wiki_corpus_status";

  // Lazy-chunked loader (#47): loads the small meta index first (projects +
  // static pages), then pulls per-project session chunks in parallel on first
  // demand. Backwards-compatible with the old flat-array format. Data arrives
  // via script injection rather than fetch so file:// works too (#20).
  function loadIndex() {
    if (idx) return Promise.resolve(idx);
    if (idxPromise) return idxPromise;
    const jsUrl = window.__llmwikiIndexJsUrl();
    const base = jsUrl.substring(0, jsUrl.lastIndexOf("/") + 1);
    idxPromise = window.__llmwikiLoadData(jsUrl, "search-index")
      .then(function (data) {
        // Old format: flat array → return as-is. It predates #248, so it
        // names no wiki corpus and the WIKI group says so out loud.
        if (Array.isArray(data)) { idx = data; noteMissingWikiCorpus(); return idx; }
        // New format: {entries: [...], _chunks: ["search-chunks/foo.json", ...],
        // _wiki_corpus: "search-wiki-corpus.json", _wiki_corpus_status: {...}}
        metaEntries = data.entries || [];
        var status = data[WIKI_CORPUS_STATUS_KEY];
        if (status && typeof status === "object") {
          wikiCorpusStatus = {
            budget_exhausted: status.budget_exhausted === true,
            skipped_oversize_files: Number(status.skipped_oversize_files) || 0
          };
        }
        var chunkUrls = data._chunks || [];
        var corpusLoad = loadWikiCorpus(base, data[WIKI_CORPUS_KEY]);
        var chunkLoads = Promise.all(chunkUrls.map(function (cu) {
          // The manifest lists .json paths; the executable twin sits beside
          // it and is keyed by that same manifest path.
          return window.__llmwikiLoadData(base + cu.replace(/\.json$/, ".js"), cu)
            .catch(function (e) {
              // One bad chunk degrades search rather than killing it — but
              // the user is told the results are incomplete.
              idxPartial = true;
              window.__llmwikiReportError("Search chunk " + cu + " failed to load", e);
              return [];
            });
        }));
        return Promise.all([chunkLoads, corpusLoad]).then(function (loaded) {
          idx = metaEntries.slice();
          loaded[0].forEach(function (c) {
            if (Array.isArray(c)) { for (var i = 0; i < c.length; i++) idx.push(c[i]); }
          });
          return idx;
        });
      })
      .catch(function (e) {
        idxFailed = true;
        window.__llmwikiReportError("Search index failed to load", e);
        idx = [];
        // The manifest that names the corpus never arrived either.
        wikiCorpus = [];
        wikiCorpusFailed = true;
        return idx;
      });
    return idxPromise;
  }
  // Expose the shared loader so wikilink-preview + related-pages can reuse it
  window.__llmwikiLoadIndex = loadIndex;

  // A site built before #248 carries no corpus key. That is a real gap in
  // what the reader can search, so it is reported on the page rather than
  // swallowed into an empty WIKI group (CONTRIBUTING rule 9).
  function noteMissingWikiCorpus() {
    wikiCorpus = [];
    wikiCorpusFailed = true;
    window.__llmwikiReportError(
      "Wiki search corpus is missing from this site's search index",
      new Error("no " + WIKI_CORPUS_KEY + " entry — rebuild the site")
    );
  }

  function loadWikiCorpus(base, rel) {
    if (!rel) { noteMissingWikiCorpus(); return Promise.resolve([]); }
    return window.__llmwikiLoadData(base + rel.replace(/\.json$/, ".js"), rel)
      .then(function (c) {
        wikiCorpus = Array.isArray(c) ? c : [];
        if (!Array.isArray(c)) {
          wikiCorpusFailed = true;
          window.__llmwikiReportError(
            "Wiki search corpus " + rel + " is not a list",
            new Error("unexpected payload shape")
          );
        }
        return wikiCorpus;
      })
      .catch(function (e) {
        wikiCorpus = [];
        wikiCorpusFailed = true;
        window.__llmwikiReportError("Wiki search corpus " + rel + " failed to load", e);
        return wikiCorpus;
      });
  }

  // v0.8 (#97): Dataview-style structured queries. Users can type
  // key:value pairs alongside free text to filter by metadata:
  //   type:session project:llm-wiki model:claude date:>2026-03-01 sort:date rust
  // Supported keys: type, project, model, date (range with > / <), tags, sort,
  // kind. Anything that doesn't match key:value is the literal search term.
  // #248: every key but `kind` filters the SITE group only — match mode has
  // no equivalent, so honouring them in the WIKI group would diverge from
  // `wiki_search`. `kind` is MCP's own frontmatter-`type` filter.
  // #305: when a Site-only filter is present (`type:`, `project:`, …), do
  // **not** still run free-text Wiki match — otherwise `type:document eureka`
  // floods Wiki with `source` part pages above the one Site document hit.
  // Both groups stay visible (#248); Wiki explains why it is empty.
  // #248 FR7: one query, two always-present groups. WIKI runs match mode
  // over the lazy wiki corpus; SITE runs the same matcher over the palette
  // index. Neither group is allowed to vanish — a heading with a
  // zero-results line is how the reader tells an empty wiki from a broken
  // search.
  var SITE_ONLY_FILTER_KEYS = ["type", "project", "model", "date", "tags", "sort"];

  function siteOnlyFilterKeys(filters) {
    var keys = [];
    var f = filters || {};
    for (var i = 0; i < SITE_ONLY_FILTER_KEYS.length; i++) {
      var k = SITE_ONLY_FILTER_KEYS[i];
      if (f[k]) keys.push(k);
    }
    return keys;
  }

  function buildView(query) {
    var parsed = LLMWIKI_MATCH.parseStructuredQuery(query || "");
    return {
      // The free text both groups matched on, carried through so the
      // renderer can mark it in the rows it draws.
      term: parsed.freeText,
      wiki: wikiGroup(parsed.freeText, parsed.filters.kind || "", parsed.filters),
      site: siteGroup(parsed, parsed.freeText)
    };
  }

  function wikiGroup(term, kind, filters) {
    var g = { id: "wiki", label: "Wiki", rows: [], truncated: false,
              message: null, messageKind: "info" };
    if (wikiCorpusFailed) {
      g.message = "Wiki search data could not be loaded — this group is broken, not empty.";
      g.messageKind = "error";
      return g;
    }
    if (wikiCorpus === null) { g.message = "Loading wiki pages…"; return g; }
    var siteOnly = siteOnlyFilterKeys(filters);
    if (siteOnly.length) {
      // Keep the Wiki heading (#248) but do not mix Site-typed queries with
      // wiki/sources part pages — `type:document` must mean documents only.
      g.message = "Wiki results are hidden while Site filters are active ("
        + siteOnly.map(function (k) { return k + ":" + filters[k]; }).join(" ")
        + "). Clear those filters to search wiki pages, or use kind: for wiki kinds.";
      return g;
    }
    if (!term) { g.message = "Type a term to search wiki pages."; return g; }
    var r = LLMWIKI_MATCH.searchMatch(wikiCorpus, term, kind);
    g.rows = r.pages;
    g.truncated = r.truncated;
    var incomplete = LLMWIKI_MATCH.corpusIncompleteMessage(wikiCorpusStatus);
    if (incomplete) {
      g.message = incomplete;
      g.messageKind = "warning";
    } else if (!r.pages.length) {
      g.message = 'No wiki page contains "' + term + '".';
    }
    return g;
  }

  function siteGroup(parsed, term) {
    var g = { id: "site", label: "Site", rows: [], truncated: false,
              message: null, messageKind: "info" };
    if (idxFailed) {
      g.message = "Search data could not be loaded — this page is broken, not empty.";
      g.messageKind = "error";
      return g;
    }
    var entries = idx || metaEntries || [];
    var r = LLMWIKI_MATCH.siteResults(entries, parsed);
    g.rows = r.rows;
    g.truncated = r.truncated;
    g.truncationMessage = r.truncationMessage;
    if (!g.rows.length) {
      if (term) g.message = 'No site page contains "' + term + '".';
      else if (Object.keys(parsed.filters).length) g.message = "No site page matches these filters.";
      else g.message = "Nothing indexed yet.";
      // #20: an unreachable chunk produces zero matches for a query that
      // should have had some. Say which one it is.
      if (idxPartial) g.message += " Part of the search data failed to load.";
    }
    return g;
  }

  function render(view) {
    const ul = document.getElementById("palette-results");
    if (!ul) return;
    const built = LLMWIKI_MATCH.buildHtml(view);
    // Replacing the rows destroys a focused control; keep focus in the dialog.
    const input = document.getElementById("palette-input");
    const refocus = input && ul.contains(document.activeElement);
    ul.innerHTML = built.html;
    if (refocus) input.focus();
    currentResults = built.openable;
    activeIdx = 0;
    ul.querySelectorAll("li[data-i]").forEach(function (li) {
      li.addEventListener("click", function () {
        openResult(parseInt(li.getAttribute("data-i"), 10));
      });
    });
    ul.querySelectorAll(".result-more").forEach(function (btn) {
      // A mouse click leaves focus in the search box, so typing and the arrow
      // keys go on working. Tab still reaches the control.
      btn.addEventListener("mousedown", function (e) { e.preventDefault(); });
      btn.addEventListener("click", function (e) {
        e.stopPropagation(); // the row's own click opens the page
        toggleLines(btn);
      });
    });
    updateActive();
  }

  function toggleLines(btn) {
    const expanded = btn.getAttribute("aria-expanded") !== "true";
    const label = LLMWIKI_MATCH.moreLabel(Number(btn.getAttribute("data-count")), expanded);
    btn.closest("li").querySelector(".result-lines-extra").hidden = !expanded;
    btn.setAttribute("aria-expanded", String(expanded));
    btn.setAttribute("aria-label", label.name);
    btn.textContent = label.text;
  }

  function openResult(i) {
    if (!currentResults[i]) return;
    const r = currentResults[i];
    // #277: slash commands don't have URLs — copy the command text
    // to the clipboard + flash a hint instead of navigating.
    if (r.type === "slash" || !r.url) {
      try { navigator.clipboard && navigator.clipboard.writeText(r.title); } catch (e) {}
      const input = document.getElementById("palette-input");
      if (input) { input.value = r.title; input.placeholder = "copied — paste inside Claude Code"; }
      return;
    }
    const pageUrl = window.LLMWIKI_INDEX_URL || "";
    // Compute base dir from current page URL
    const pathPrefix = pageUrl.substring(0, pageUrl.lastIndexOf("/") + 1) || "";
    window.location.href = pathPrefix + r.url;
  }

  // #478, #479: dialog focus + inert helpers shared by palette + help.
  // Stash who opened the dialog so we can restore focus on close.
  // Apply `inert` to every direct child of <body> EXCEPT the dialog
  // itself so AT users can't tab into the page chrome behind the
  // backdrop (the previous aria-hidden gate left siblings reachable).
  //
  // Post-review: stash is a Map keyed by dialog.id so opening a second
  // dialog while the first is still open doesn't clobber the first
  // dialog's restoration target. Equally, inert is only removed from
  // siblings that are NOT themselves currently-open dialogs, so closing
  // help while palette is still open doesn't strip the palette's inert
  // wrapping of the rest of the chrome.
  var __dialogLastFocus = new Map();
  function __getInertSiblings(dialog) {
    return Array.prototype.filter.call(
      document.body.children,
      function (el) { return el !== dialog; }
    );
  }
  function __isOpenDialog(el) {
    return el && el.classList && el.classList.contains("open") &&
           (el.id === "palette" || el.id === "help-dialog");
  }
  function __isDialogOpen(dialog) {
    return dialog && dialog.classList.contains("open");
  }
  function __getFocusable(container) {
    return Array.prototype.filter.call(
      container.querySelectorAll(
        'a[href], button:not([disabled]), input:not([disabled]), ' +
        'select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
      ),
      function (el) { return !el.hasAttribute("disabled") && el.offsetParent !== null; }
    );
  }
  function __syncTriggerAriaExpanded(dialog, value) {
    // #ui-h8 (#568): trigger button's aria-expanded must mirror the
    // dialog's open/closed state so AT users hear the right thing
    // when they re-focus the trigger.
    if (!dialog || !dialog.id) return;
    const trigger = document.querySelector('[aria-controls="' + dialog.id + '"]');
    if (trigger) trigger.setAttribute("aria-expanded", value ? "true" : "false");
  }
  function __openDialog(dialog, firstFocus) {
    if (!dialog || dialog.classList.contains("open")) return;
    if (dialog.id) __dialogLastFocus.set(dialog.id, document.activeElement);
    dialog.classList.add("open");
    __syncTriggerAriaExpanded(dialog, true);
    __getInertSiblings(dialog).forEach(function (s) { s.setAttribute("inert", ""); });
    if (firstFocus && firstFocus.focus) firstFocus.focus();
  }
  function __closeDialog(dialog) {
    if (!dialog || !dialog.classList.contains("open")) return;
    dialog.classList.remove("open");
    __syncTriggerAriaExpanded(dialog, false);
    // Only strip inert from siblings that are NOT themselves an open
    // dialog — otherwise closing the help-dialog while palette is open
    // re-exposes the palette's inert chrome guard.
    __getInertSiblings(dialog).forEach(function (s) {
      if (!__isOpenDialog(s)) s.removeAttribute("inert");
    });
    var lf = dialog.id ? __dialogLastFocus.get(dialog.id) : null;
    if (lf && lf.focus) {
      try { lf.focus(); } catch (e) { /* trigger gone */ }
    }
    if (dialog.id) __dialogLastFocus.delete(dialog.id);
  }
  // Trap Tab + Shift+Tab inside `dialog` so focus can't escape into
  // the inert page chrome and become visually invisible.
  function __trapTab(dialog) {
    return function (e) {
      if (e.key !== "Tab" || !__isDialogOpen(dialog)) return;
      const focusable = __getFocusable(dialog);
      if (focusable.length === 0) { e.preventDefault(); return; }
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault(); last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault(); first.focus();
      }
    };
  }

  function openPalette() {
    const p = document.getElementById("palette");
    if (!p) return;
    const input = document.getElementById("palette-input");
    if (input) { input.value = ""; }
    __openDialog(p, input);
    // Render immediately off whatever is already in hand (meta entries, and
    // a "loading" WIKI group) so the palette is never blank while the lazy
    // payloads arrive.
    render(buildView(input ? input.value : ""));
    loadIndex().then(function () { render(buildView(input ? input.value : "")); });
  }

  function closePalette() {
    const p = document.getElementById("palette");
    __closeDialog(p);
  }

  function openHelp() {
    const d = document.getElementById("help-dialog");
    if (!d) return;
    const closeBtn = document.getElementById("help-close");
    __openDialog(d, closeBtn);
  }
  function closeHelp() {
    const d = document.getElementById("help-dialog");
    __closeDialog(d);
  }

  document.addEventListener("DOMContentLoaded", function () {
    // Wire up buttons
    const openBtn = document.getElementById("open-palette");
    if (openBtn) openBtn.addEventListener("click", openPalette);

    const backdrop = document.getElementById("palette-backdrop");
    if (backdrop) backdrop.addEventListener("click", closePalette);

    const input = document.getElementById("palette-input");
    if (input) {
      input.addEventListener("input", function () { render(buildView(input.value)); });
      input.addEventListener("keydown", function (e) {
        const items = document.querySelectorAll("#palette-results li[data-i]");
        if (e.key === "ArrowDown") { e.preventDefault(); activeIdx = Math.min(items.length - 1, activeIdx + 1); updateActive(); }
        else if (e.key === "ArrowUp") { e.preventDefault(); activeIdx = Math.max(0, activeIdx - 1); updateActive(); }
        else if (e.key === "Enter") { e.preventDefault(); openResult(activeIdx); }
      });
    }

    const helpBackdrop = document.getElementById("help-backdrop");
    if (helpBackdrop) helpBackdrop.addEventListener("click", closeHelp);
    const helpClose = document.getElementById("help-close");
    if (helpClose) helpClose.addEventListener("click", closeHelp);

    // #479: Tab focus traps. Listening on document so the handler fires
    // even when the focused element is a backdrop / non-focusable.
    const paletteEl = document.getElementById("palette");
    if (paletteEl) document.addEventListener("keydown", __trapTab(paletteEl));
    const helpEl = document.getElementById("help-dialog");
    if (helpEl) document.addEventListener("keydown", __trapTab(helpEl));
  });

  function updateActive() {
    // Only openable rows carry `data-i`. Group headings, zero-results lines
    // and wiki rows with no reader page are stepped over rather than
    // highlighted into a dead end.
    const items = document.querySelectorAll("#palette-results li[data-i]");
    items.forEach(function (li, i) { li.classList.toggle("active", i === activeIdx); });
    const active = items[activeIdx];
    if (active) active.scrollIntoView({ block: "nearest" });
  }

  // ─── Keyboard shortcuts ─────────────────────────────────────────────────
  let gPressed = false;
  let gPressedTimer = null;
  document.addEventListener("keydown", function (e) {
    const inInput = e.target && (e.target.tagName === "INPUT" || e.target.tagName === "TEXTAREA" || e.target.tagName === "SELECT");

    // Cmd/Ctrl+K opens palette everywhere
    if ((e.metaKey || e.ctrlKey) && e.key === "k") {
      e.preventDefault();
      openPalette();
      return;
    }
    // Esc closes palette / help / clears focus
    if (e.key === "Escape") {
      const p = document.getElementById("palette");
      const h = document.getElementById("help-dialog");
      // #478: state check now reads the .open class (was aria-hidden).
      if (p && p.classList.contains("open")) { closePalette(); return; }
      if (h && h.classList.contains("open")) { closeHelp(); return; }
      if (inInput) { e.target.blur(); return; }
    }

    // Shortcuts only work when not typing in an input
    if (inInput) return;
    // …nor while the palette is open: its row controls take focus, and keys
    // pressed there must not act on the page behind it.
    if (__isDialogOpen(document.getElementById("palette"))) return;

    if (e.key === "/") { e.preventDefault(); openPalette(); return; }
    if (e.key === "?") { e.preventDefault(); openHelp(); return; }

    // g-prefix shortcuts
    if (e.key === "g" && !gPressed) {
      gPressed = true;
      gPressedTimer = setTimeout(function () { gPressed = false; }, 1000);
      return;
    }
    if (gPressed) {
      gPressed = false;
      if (gPressedTimer) clearTimeout(gPressedTimer);
      const rel = window.LLMWIKI_INDEX_URL || "";
      const base = rel.substring(0, rel.lastIndexOf("/") + 1);
      if (e.key === "h") { window.location.href = base + "index.html"; return; }
      if (e.key === "p") { window.location.href = base + "projects/index.html"; return; }
      if (e.key === "s") { window.location.href = base + "sessions/index.html"; return; }
    }

    // j/k on sessions table
    const tbody = document.getElementById("sessions-tbody");
    if (tbody && (e.key === "j" || e.key === "k")) {
      e.preventDefault();
      const visibleRows = Array.from(tbody.querySelectorAll("tr")).filter(function (r) { return !r.hidden; });
      if (!visibleRows.length) return;
      let cur = visibleRows.findIndex(function (r) { return r.classList.contains("selected"); });
      if (cur === -1) cur = 0;
      else cur = e.key === "j" ? Math.min(visibleRows.length - 1, cur + 1) : Math.max(0, cur - 1);
      visibleRows.forEach(function (r) { r.classList.remove("selected"); });
      visibleRows[cur].classList.add("selected");
      visibleRows[cur].scrollIntoView({ block: "nearest" });
      // Enter on selected row navigates
    }
    if (e.key === "Enter" && tbody) {
      const sel = tbody.querySelector("tr.selected a");
      if (sel) { window.location.href = sel.href; }
    }
  });
})();

// ─── Sessions table filter bar ────────────────────────────────────────────
document.addEventListener("DOMContentLoaded", function () {
  const tbody = document.getElementById("sessions-tbody");
  if (!tbody) return;
  const fProject = document.getElementById("filter-project");
  const fAgent = document.getElementById("filter-agent");
  const fModel = document.getElementById("filter-model");
  const fFrom = document.getElementById("filter-date-from");
  const fTo = document.getElementById("filter-date-to");
  const fText = document.getElementById("filter-text");
  const fClear = document.getElementById("filter-clear");
  const fCount = document.getElementById("filter-count");

  // #ui-m1 (#572): persist filter selections to sessionStorage so a
  // navigation away + back doesn't lose the user's filter state.
  // sessionStorage (not localStorage) is the right scope: it survives
  // back/forward but clears on tab close, matching user expectations
  // for a transient filter view.
  const STORAGE_KEY = "llmwiki-sessions-filters";
  function _readSaved() {
    try {
      const raw = sessionStorage.getItem(STORAGE_KEY);
      return raw ? JSON.parse(raw) : null;
    } catch (e) { return null; }
  }
  function _writeSaved() {
    try {
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify({
        p: fProject ? fProject.value : "",
        a: fAgent ? fAgent.value : "",
        m: fModel ? fModel.value : "",
        from: fFrom ? fFrom.value : "",
        to: fTo ? fTo.value : "",
        txt: fText ? fText.value : "",
      }));
    } catch (e) { /* private mode */ }
  }
  // Restore on page load.
  const saved = _readSaved();
  if (saved) {
    if (fProject && saved.p) fProject.value = saved.p;
    if (fAgent && saved.a) fAgent.value = saved.a;
    if (fModel && saved.m) fModel.value = saved.m;
    if (fFrom && saved.from) fFrom.value = saved.from;
    if (fTo && saved.to) fTo.value = saved.to;
    if (fText && saved.txt) fText.value = saved.txt;
  }

  function apply() {
    const p = fProject ? fProject.value : "";
    const a = fAgent ? fAgent.value : "";
    const m = fModel ? fModel.value : "";
    const from = fFrom ? fFrom.value : "";
    const to = fTo ? fTo.value : "";
    const txt = fText ? fText.value.toLowerCase() : "";
    let shown = 0;
    Array.from(tbody.querySelectorAll("tr")).forEach(function (r) {
      const rp = r.getAttribute("data-project") || "";
      const ra = r.getAttribute("data-agent") || "";
      const rm = r.getAttribute("data-model") || "";
      const rd = r.getAttribute("data-date") || "";
      const rs = (r.getAttribute("data-slug") || "").toLowerCase();
      let show = true;
      if (p && rp !== p) show = false;
      if (a && ra !== a) show = false;
      if (m && rm !== m) show = false;
      if (from && rd < from) show = false;
      if (to && rd > to) show = false;
      if (txt && rs.indexOf(txt) === -1) show = false;
      r.hidden = !show;
      if (show) shown++;
    });
    if (fCount) fCount.textContent = shown + " shown";
    _writeSaved();
  }

  [fProject, fAgent, fModel, fFrom, fTo, fText].forEach(function (el) {
    if (el) el.addEventListener("input", apply);
  });
  if (fClear) fClear.addEventListener("click", function () {
    if (fProject) fProject.value = "";
    if (fAgent) fAgent.value = "";
    if (fModel) fModel.value = "";
    if (fFrom) fFrom.value = "";
    if (fTo) fTo.value = "";
    if (fText) fText.value = "";
    try { sessionStorage.removeItem(STORAGE_KEY); } catch (e) {}
    apply();
  });
  apply();
});

// ─── Hover-to-preview wikilinks ───────────────────────────────────────────
// When the user hovers over a wikilink (an <a> whose text starts with "[["
// or whose href is a wiki page), fetch the target's first ~300 chars and
// show a floating preview card. Uses the client-side search index.
(function () {
  let idx = null;
  let previewEl = null;
  let hideTimer = null;

  function getPreviewEl() {
    if (previewEl) return previewEl;
    previewEl = document.createElement("div");
    previewEl.className = "wikilink-preview";
    previewEl.setAttribute("hidden", "");
    previewEl.innerHTML = '<div class="wl-title"></div><div class="wl-body"></div>';
    document.body.appendChild(previewEl);
    previewEl.addEventListener("mouseenter", function () {
      if (hideTimer) { clearTimeout(hideTimer); hideTimer = null; }
    });
    previewEl.addEventListener("mouseleave", function () {
      hidePreview();
    });
    return previewEl;
  }

  function loadIndex() {
    if (idx) return Promise.resolve(idx);
    // Reuse the shared chunked loader from the palette IIFE (#47)
    if (window.__llmwikiLoadIndex) {
      return window.__llmwikiLoadIndex().then(function (data) { idx = data; return idx; });
    }
    return window.__llmwikiLoadData(window.__llmwikiIndexJsUrl(), "search-index")
      .then(function (data) {
        idx = Array.isArray(data) ? data : (data.entries || []);
        return idx;
      })
      .catch(function (e) {
        window.__llmwikiReportError("Wikilink previews unavailable", e);
        idx = [];
        return idx;
      });
  }

  function findEntry(keyOrText) {
    if (!idx) return null;
    const needle = (keyOrText || "").toLowerCase().trim();
    if (!needle) return null;
    // Try exact title match first
    for (const e of idx) {
      if ((e.title || "").toLowerCase() === needle) return e;
    }
    // Fall back to prefix
    for (const e of idx) {
      if ((e.title || "").toLowerCase().startsWith(needle)) return e;
    }
    // Fall back to substring
    for (const e of idx) {
      if ((e.title || "").toLowerCase().indexOf(needle) !== -1) return e;
    }
    return null;
  }

  function showPreview(target, entry) {
    const el = getPreviewEl();
    el.querySelector(".wl-title").textContent = entry.title || entry.id || "";
    el.querySelector(".wl-body").textContent = (entry.body || "").slice(0, 300);
    // Position below the target
    const rect = target.getBoundingClientRect();
    el.style.position = "fixed";
    el.style.top = (rect.bottom + 8) + "px";
    el.style.left = Math.min(window.innerWidth - 380, Math.max(16, rect.left)) + "px";
    el.removeAttribute("hidden");
  }

  function hidePreview() {
    if (previewEl) previewEl.setAttribute("hidden", "");
  }

  function attach(a) {
    const text = (a.textContent || "").trim();
    // Only target links that look like wikilinks (starting with [[) or that
    // point to another page in site/sessions, site/projects, or site/.
    const isWiki = text.startsWith("[[") || /sessions\/|projects\//.test(a.getAttribute("href") || "");
    if (!isWiki) return;
    let key = text.replace(/^\[\[|\]\]$/g, "").trim();
    if (!key) {
      // Derive from href
      const href = a.getAttribute("href") || "";
      const m = href.match(/([^/]+)\.html$/);
      if (m) key = m[1];
    }
    if (!key) return;

    function _show() {
      if (hideTimer) { clearTimeout(hideTimer); hideTimer = null; }
      loadIndex().then(function () {
        const entry = findEntry(key);
        if (entry) showPreview(a, entry);
      });
    }
    function _hide() {
      hideTimer = setTimeout(hidePreview, 200);
    }
    // #ui-h13 (#570): keyboard parity for the hover preview. Show on
    // focus + hide on blur so a Tab-only user gets the same affordance
    // a mouse user gets. ESC dismisses immediately and returns nothing
    // to do (focus is already on the link).
    a.addEventListener("mouseenter", _show);
    a.addEventListener("mouseleave", _hide);
    a.addEventListener("focus", _show);
    a.addEventListener("blur", _hide);
    a.addEventListener("keydown", function (e) {
      if (e.key === "Escape") {
        if (hideTimer) { clearTimeout(hideTimer); hideTimer = null; }
        hidePreview();
      }
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll(".content a").forEach(attach);
  });
})();

// ─── Timeline view on sessions index ──────────────────────────────────────
// Render a compact sparkline above the sessions table showing session count
// per day over the last 60 days.
(function () {
  // Post-final-review: local attribute escaper. The timeline SVG below
  // string-concatenates `data-date` and `data-count` into HTML; while
  // the values come from controlled `data-date` row attributes (built
  // in build.py from frontmatter dates), defense-in-depth escapes them
  // anyway. Every IIFE that writes HTML keeps its own escaper rather than
  // reaching across scopes, hence the local copy.
  function escAttr(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  document.addEventListener("DOMContentLoaded", function () {
    const tbody = document.getElementById("sessions-tbody");
    if (!tbody) return;
    // Only run on the sessions index page
    const container = document.querySelector(".section .container");
    if (!container || !container.querySelector(".filter-bar")) return;

    // Collect dates
    const rows = Array.from(tbody.querySelectorAll("tr"));
    const counts = new Map();
    rows.forEach(function (r) {
      const d = r.getAttribute("data-date");
      if (!d) return;
      counts.set(d, (counts.get(d) || 0) + 1);
    });
    if (!counts.size) return;

    // Sort dates ascending
    const dates = Array.from(counts.keys()).sort();
    const maxCount = Math.max(...counts.values());

    // #453: position bars by calendar date so gaps between active days are
    // visible. The previous behaviour stretched dates.length bars across
    // the full width with equal spacing, which hid 6-month gaps. We now
    // compute calendar span (minDate→maxDate) in days and lay bars out
    // proportional to their date offset. Single-day collections fall back
    // to a single centred bar.
    const minDate = new Date(dates[0] + "T00:00:00Z");
    const maxDate = new Date(dates[dates.length - 1] + "T00:00:00Z");
    const dayMs = 86400000;
    const spanDays = Math.round((maxDate - minDate) / dayMs) + 1;

    // Build an SVG sparkline
    const w = 800;
    const h = 60;
    const padX = 4;
    const innerW = w - 2 * padX;
    const slotW = spanDays > 1 ? innerW / spanDays : innerW;
    const bars = dates.map(function (d) {
      const count = counts.get(d);
      const offset = spanDays > 1
        ? Math.round((new Date(d + "T00:00:00Z") - minDate) / dayMs)
        : 0;
      const x = spanDays > 1 ? padX + offset * slotW : padX + innerW / 2 - 2;
      const barW = Math.max(2, slotW - 1);
      const barH = (count / maxCount) * (h - 16);
      const y = h - barH - 4;
      return '<rect x="' + x + '" y="' + y + '" width="' + barW + '" height="' + barH +
             '" fill="var(--accent)" opacity="0.7" data-date="' + escAttr(d) +
             '" data-count="' + escAttr(count) + '">' +
             '<title>' + escAttr(d) + ' — ' + escAttr(count) +
             (count === 1 ? ' session' : ' sessions') + '</title></rect>';
    }).join("");

    const svg =
      '<svg viewBox="0 0 ' + w + ' ' + h + '" preserveAspectRatio="none" ' +
      'style="width:100%;height:' + h + 'px;display:block" aria-label="Session activity timeline">' +
      bars + '</svg>';

    // #453: label now shows calendar span (matches the geometry above) plus
    // active-day count and peak so users can read both stories from one line.
    const labelText = spanDays === 1
      ? 'Activity timeline · 1 day · peak ' + maxCount + (maxCount === 1 ? ' session' : ' sessions')
      : 'Activity timeline · ' + spanDays + ' days · ' + dates.length +
        ' active · peak ' + maxCount + (maxCount === 1 ? ' session/day' : ' sessions/day');

    // Create the timeline block. #v1378-review: previously assigned
    // the label + svg via innerHTML, which interpolated `labelText`
    // (currently number-only — safe today) into HTML without escaping.
    // Defense-in-depth: build the label as a real element with
    // textContent so a future change feeding a user-derived string
    // into the label can't introduce XSS. The svg string itself is
    // already escaped via escAttr() at every data-* interpolation
    // and uses only static structural markup elsewhere.
    const tl = document.createElement("div");
    tl.className = "timeline-block";
    const labelEl = document.createElement("div");
    labelEl.className = "timeline-label muted";
    labelEl.textContent = labelText;
    tl.appendChild(labelEl);
    tl.insertAdjacentHTML("beforeend", svg);

    // Show the day count in the label on hover/focus/click (native
    // <title> covers the browser tooltip; the label is the persistent cue).
    const svgEl = tl.querySelector("svg");
    function showBarValue(rect) {
      const d = rect.getAttribute("data-date") || "";
      const c = rect.getAttribute("data-count") || "0";
      labelEl.textContent = d + " · " + c + (c === "1" ? " session" : " sessions");
    }
    function resetLabel() {
      labelEl.textContent = labelText;
    }
    if (svgEl) {
      svgEl.addEventListener("mouseover", function (ev) {
        const r = ev.target.closest("rect");
        if (r) showBarValue(r);
      });
      svgEl.addEventListener("mouseout", function (ev) {
        const to = ev.relatedTarget && ev.relatedTarget.closest
          ? ev.relatedTarget.closest("rect") : null;
        if (!to) resetLabel();
      });
      svgEl.addEventListener("focusin", function (ev) {
        const r = ev.target.closest("rect");
        if (r) showBarValue(r);
      });
      svgEl.addEventListener("focusout", resetLabel);
      svgEl.addEventListener("click", function (ev) {
        const r = ev.target.closest("rect");
        if (r) showBarValue(r);
      });
      // Keyboard: make bars focusable so focusin works.
      svgEl.querySelectorAll("rect").forEach(function (r) {
        r.setAttribute("tabindex", "0");
        r.setAttribute("role", "img");
        const d = r.getAttribute("data-date") || "";
        const c = r.getAttribute("data-count") || "0";
        r.setAttribute("aria-label", d + ": " + c + (c === "1" ? " session" : " sessions"));
      });
    }

    // Insert above the filter bar
    const filter = container.querySelector(".filter-bar");
    if (filter) container.insertBefore(tl, filter);
  });
})();

// ─── v0.4: Related pages panel ────────────────────────────────────────────
// On a session page, find 3-5 other sessions that share wikilink targets
// or project, and display them at the bottom under a "Related pages" heading.
(function () {
  document.addEventListener("DOMContentLoaded", function () {
    const article = document.querySelector("article.content");
    if (!article) return;
    // Only on session pages (have a breadcrumb + back-to-project link)
    const backBtn = document.querySelector(".session-actions a.btn");
    if (!backBtn) return;

    // Extract current page metadata from the llmwiki:metadata comment
    const html = document.documentElement.outerHTML;
    const m = html.match(/llmwiki:metadata\n([\s\S]*?)-->/);
    if (!m) return;
    const meta = {};
    m[1].split("\n").forEach(function (line) {
      const idx = line.indexOf(":");
      if (idx > 0) {
        const k = line.slice(0, idx).trim();
        const v = line.slice(idx + 1).trim();
        if (k && v) meta[k] = v;
      }
    });
    const currentProject = meta.project || "";
    const currentSlug = meta.slug || "";
    if (!currentProject) return;

    // Reuse the shared chunked loader (#47) — includes session entries
    var loader = window.__llmwikiLoadIndex
      ? window.__llmwikiLoadIndex()
      : window.__llmwikiLoadData(window.__llmwikiIndexJsUrl(), "search-index")
          .then(function (d) { return Array.isArray(d) ? d : (d.entries || []); });
    loader
      .catch(function (e) {
        window.__llmwikiReportError("Related pages unavailable", e);
        return [];
      })
      .then(function (entries) {
        if (!entries || !entries.length) return;
        // Score each other session: same project = 2 pts, shared wikilink targets = +1 per token
        const scored = entries
          .filter(function (e) {
            return e.type === "session" && e.url && !e.url.endsWith(currentSlug + ".html");
          })
          .map(function (e) {
            let score = 0;
            if (e.project === currentProject) score += 2;
            return { entry: e, score: score };
          })
          .filter(function (s) { return s.score > 0; })
          .sort(function (a, b) { return b.score - a.score; })
          .slice(0, 5);
        if (!scored.length) return;

        // Post-review remediation: title + url + date used to be
        // interpolated into innerHTML without escaping. Build the DOM
        // tree explicitly with createElement / textContent so a malicious
        // session frontmatter title (e.g. "<img src=x onerror=...>") or
        // a `javascript:` URL can't execute in the visitor's browser.
        function _safeHref(raw) {
          // Reject anything that isn't a relative path or http(s).
          // Same-origin checks happen at the browser; we just gate the
          // protocol prefix here to stop `javascript:` / `data:` etc.
          var s = String(raw || "");
          if (/^(javascript|data|vbscript):/i.test(s)) return "#";
          return s;
        }
        const section = document.createElement("div");
        section.className = "related-pages";
        const heading = document.createElement("h3");
        heading.textContent = "Related pages";
        section.appendChild(heading);
        const ul = document.createElement("ul");
        scored.forEach(function (s) {
          const li = document.createElement("li");
          const a = document.createElement("a");
          a.href = _safeHref("../../" + (s.entry.url || ""));
          a.textContent = String(s.entry.title || "");
          li.appendChild(a);
          if (s.entry.date) {
            const span = document.createElement("span");
            span.className = "muted";
            span.textContent = " \u00b7 " + String(s.entry.date);
            li.appendChild(span);
          }
          ul.appendChild(li);
        });
        section.appendChild(ul);
        article.appendChild(section);
      })
      .catch(function () {});
  });
})();

// v0.8 (#64, #72): the v0.4 JS-based tiny-strip heatmap is gone. The 365-day
// GitLab/GitHub-style grid is now rendered at build time as pure SVG by
// llmwiki/viz_heatmap.py and inlined into index.html + each project page.
// The page CSS (--heatmap-0..4) picks up the current theme automatically —
// no JS wiring needed.

// ─── Documents tree filter (#305) ── BEGIN ────────────────────────────────
// Quick filter for the Raw Documents sidebar. DOM-free so
// `tests/render/test_documents_tree_filter.py` can lift this block and run it under
// node. Matching is case-insensitive starts-with-then-contains on leaf
// `label`; ancestor folders of matches stay; non-matching siblings drop.
var LLMWIKI_DOCTREE_FILTER = (function () {
  var EMPTY_COPY = "No documents match";

  function escapeHtml(s) {
    return String(s || "").replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  // "starts" | "contains" | null — null means no match.
  function matchKind(label, queryLower) {
    if (!queryLower) return null;
    var lower = String(label == null ? "" : label).toLowerCase();
    var at = lower.indexOf(queryLower);
    if (at === -1) return null;
    return at === 0 ? "starts" : "contains";
  }

  // Escape-then-wrap every case-insensitive occurrence; class is for CSS.
  function highlightLabel(label, queryLower) {
    var s = String(label == null ? "" : label);
    if (!queryLower) return escapeHtml(s);
    var lower = s.toLowerCase();
    if (lower.length !== s.length) return escapeHtml(s);
    var out = "";
    var from = 0;
    var at = lower.indexOf(queryLower);
    while (at !== -1) {
      out += escapeHtml(s.slice(from, at))
        + '<mark class="doctree-filter-hit">'
        + escapeHtml(s.slice(at, at + queryLower.length))
        + "</mark>";
      from = at + queryLower.length;
      at = lower.indexOf(queryLower, from);
    }
    return out + escapeHtml(s.slice(from));
  }

  // Keep folders that still have a matching descendant; sort leaf files
  // starts-with first, then contains-only (stable within each bucket).
  function filterNode(node, queryLower) {
    if (!queryLower) {
      return {
        folders: (node && node.folders) ? node.folders.slice() : [],
        files: (node && node.files) ? node.files.slice() : [],
      };
    }
    var foldersOut = [];
    var folders = (node && node.folders) || [];
    for (var i = 0; i < folders.length; i++) {
      var folder = folders[i];
      var child = filterNode(folder, queryLower);
      if ((child.folders && child.folders.length) || (child.files && child.files.length)) {
        foldersOut.push({
          name: folder.name,
          folders: child.folders,
          files: child.files,
        });
      }
    }
    var starts = [];
    var contains = [];
    var files = (node && node.files) || [];
    for (var j = 0; j < files.length; j++) {
      var kind = matchKind(files[j].label, queryLower);
      if (kind === "starts") starts.push(files[j]);
      else if (kind === "contains") contains.push(files[j]);
    }
    return { folders: foldersOut, files: starts.concat(contains) };
  }

  function isEmptyTree(node) {
    return !(node && ((node.folders && node.folders.length) || (node.files && node.files.length)));
  }

  function renderNode(node, prefix, activeRel, pathParts, queryLower, forceOpen) {
    var html = "<ul>";
    var folders = node.folders || [];
    for (var i = 0; i < folders.length; i++) {
      var folder = folders[i];
      var nextParts = pathParts.concat([folder.name]);
      var isOpen = !!forceOpen;
      if (!isOpen && activeRel) {
        var activeParts = activeRel.split("/");
        isOpen = activeParts.slice(0, nextParts.length).join("/") === nextParts.join("/");
      }
      html += "<li><details" + (isOpen ? " open" : "") + ">"
        + "<summary>" + escapeHtml(folder.name) + "</summary>"
        + renderNode(folder, prefix, activeRel, nextParts, queryLower, forceOpen)
        + "</details></li>";
    }
    var files = node.files || [];
    for (var j = 0; j < files.length; j++) {
      var f = files[j];
      var cls = (activeRel && f.rel === activeRel)
        ? ' class="active" aria-current="page"' : "";
      var labelHtml = queryLower
        ? highlightLabel(f.label, queryLower)
        : escapeHtml(f.label);
      html += '<li><a href="' + escapeHtml(prefix + f.href) + '"' + cls + ">"
        + labelHtml + "</a></li>";
    }
    html += "</ul>";
    return html;
  }

  // Apply filter + render. Empty query → full tree; no matches → null.
  function renderFiltered(tree, prefix, activeRel, query) {
    var q = String(query || "").trim().toLowerCase();
    var view = filterNode(tree, q);
    if (isEmptyTree(view)) return null;
    return renderNode(view, prefix, activeRel, [], q, !!q);
  }

  return {
    EMPTY_COPY: EMPTY_COPY,
    escapeHtml: escapeHtml,
    matchKind: matchKind,
    highlightLabel: highlightLabel,
    filterNode: filterNode,
    isEmptyTree: isEmptyTree,
    renderNode: renderNode,
    renderFiltered: renderFiltered,
  };
})();
// ─── Documents tree filter (#305) ── END ──────────────────────────────────

// ─── Documents tree (lazy load — one payload for all document pages) ───────
(function () {
  var F = LLMWIKI_DOCTREE_FILTER;

  function mountAside(aside) {
    var prefix = aside.getAttribute("data-link-prefix") || "";
    var activeRel = aside.getAttribute("data-active-rel") || "";
    var jsUrl = aside.getAttribute("data-doctree-js") || (prefix + "documents-tree.js");
    var loading = aside.querySelector(".doctree-loading");
    var title = aside.querySelector(".doctree-title");

    function showError(err) {
      window.__llmwikiReportError("Documents tree unavailable", err);
      if (loading) {
        loading.textContent = "Documents tree could not be loaded — this page is broken, not empty.";
        loading.classList.add("doctree-error");
      }
    }

    if (typeof window.__llmwikiLoadData !== "function") {
      showError(new Error("__llmwikiLoadData missing"));
      return;
    }

    window.__llmwikiLoadData(jsUrl, "documents-tree")
      .then(function (tree) {
        if (!tree || (typeof tree !== "object")) {
          throw new Error("documents-tree payload missing or invalid");
        }
        // Replace loading / noscript; keep the title, then filter + body.
        var keep = title ? [title] : [];
        aside.innerHTML = "";
        keep.forEach(function (el) { aside.appendChild(el); });

        var filter = document.createElement("input");
        filter.type = "search";
        filter.className = "doctree-filter";
        filter.setAttribute("placeholder", "Filter documents…");
        filter.setAttribute("aria-label", "Filter documents");
        filter.setAttribute("autocomplete", "off");
        aside.appendChild(filter);

        var bodyHost = document.createElement("div");
        bodyHost.className = "doctree-body";
        aside.appendChild(bodyHost);

        function paint() {
          var q = filter.value;
          bodyHost.innerHTML = "";
          if (!tree.folders || !tree.folders.length) {
            if (!tree.files || !tree.files.length) {
              var virgin = document.createElement("p");
              virgin.className = "muted";
              virgin.textContent = "No documents yet.";
              bodyHost.appendChild(virgin);
              return;
            }
          }
          var body = F.renderFiltered(tree, prefix, activeRel, q);
          if (body === null) {
            var empty = document.createElement("p");
            empty.className = "muted doctree-filter-empty";
            empty.textContent = F.EMPTY_COPY;
            bodyHost.appendChild(empty);
            return;
          }
          var wrap = document.createElement("div");
          wrap.innerHTML = body;
          while (wrap.firstChild) bodyHost.appendChild(wrap.firstChild);
        }

        filter.addEventListener("input", paint);
        paint();
      })
      .catch(showError);
  }

  function init() {
    document.querySelectorAll("[data-doctree-mount]").forEach(mountAside);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();

// ─── v0.4: Deep-link icon next to headings ────────────────────────────────
(function () {
  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll(".content h2[id], .content h3[id], .content h4[id]").forEach(function (h) {
      if (h.querySelector(".deep-link")) return;
      const icon = document.createElement("a");
      icon.className = "deep-link";
      icon.href = "#" + h.id;
      icon.innerHTML = "🔗";
      icon.title = "Copy link to this section";
      icon.addEventListener("click", function (ev) {
        ev.preventDefault();
        const url = window.location.origin + window.location.pathname + "#" + h.id;
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(url).then(function () {
            icon.textContent = "✓";
            setTimeout(function () { icon.textContent = "🔗"; }, 1200);
          });
        }
      });
      h.appendChild(icon);
    });
  });
})();
"""
