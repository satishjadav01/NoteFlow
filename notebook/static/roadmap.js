(function () {
  const $ = (s) => document.querySelector(s);

  function localToday() {
    const d = new Date();
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, "0");
    const day = String(d.getDate()).padStart(2, "0");
    return `${y}-${m}-${day}`;
  }

  function addDays(isoDate, delta) {
    const [y, m, d] = isoDate.split("-").map(Number);
    const dt = new Date(y, m - 1, d);
    dt.setDate(dt.getDate() + delta);
    return `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, "0")}-${String(dt.getDate()).padStart(2, "0")}`;
  }

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  async function api(url, method = "GET", body) {
    const opts = { method };
    if (body instanceof FormData) {
      opts.body = body;
    } else if (body !== undefined) {
      opts.headers = { "Content-Type": "application/json" };
      opts.body = JSON.stringify(body);
    }
    const r = await fetch(url, opts);
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.error || `HTTP ${r.status}`);
    return data;
  }

  const state = {
    view: "dashboard",
    roadmaps: [],
    activeId: Number(localStorage.getItem("noteflow_active_roadmap")) || null,
    activeRoadmap: null,
    selectedDate: localToday(),
    calMode: "monthly",
    calCursor: localToday(),
    draftSubjects: [],
    draftSyllabusFileId: null,
    draftRawText: "",
    draftExtractStatus: "",
    draftExtractError: "",
    topicFilter: { q: "", subject_id: "", status: "", sort: "order" },
    revFilter: "all",
    timer: {
      taskId: null,
      taskTitle: "",
      running: false,
      elapsedSec: 0,
      interval: null,
      startedIso: null,
    },
  };

  function getActiveRoadmap() {
    return state.roadmaps.find((r) => r.id === state.activeId) || state.roadmaps[0] || null;
  }

  async function loadRoadmaps() {
    state.roadmaps = await api("/api/roadmaps");
    if (!state.activeId || !state.roadmaps.some((r) => r.id === state.activeId)) {
      state.activeId = state.roadmaps[0]?.id || null;
    }
    if (state.activeId) {
      localStorage.setItem("noteflow_active_roadmap", String(state.activeId));
      state.activeRoadmap = await api(`/api/roadmaps/${state.activeId}`);
    } else {
      state.activeRoadmap = null;
    }
    renderRoadmapSelect();
  }

  function renderRoadmapSelect() {
    const sel = $("#rm-active-select");
    if (!sel) return;
    if (!state.roadmaps.length) {
      sel.innerHTML = `<option value="">No roadmaps yet</option>`;
      return;
    }
    sel.innerHTML = state.roadmaps
      .map(
        (r) =>
          `<option value="${r.id}" ${r.id === state.activeId ? "selected" : ""}>${esc(r.name)}</option>`,
      )
      .join("");
  }

  function setNavActive(view) {
    state.view = view;
    document.querySelectorAll(".rm-nav-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.view === view);
    });
  }

  function formatDuration(mins) {
    const m = Math.round(mins || 0);
    if (m < 60) return `${m}m`;
    const h = Math.floor(m / 60);
    const rem = m % 60;
    return rem ? `${h}h ${rem}m` : `${h}h`;
  }

  function formatTimer(sec) {
    const h = String(Math.floor(sec / 3600)).padStart(2, "0");
    const m = String(Math.floor((sec % 3600) / 60)).padStart(2, "0");
    const s = String(sec % 60).padStart(2, "0");
    return `${h}:${m}:${s}`;
  }

  function startTimerForTask(taskId, taskTitle) {
    if (state.timer.interval) clearInterval(state.timer.interval);
    state.timer.taskId = taskId;
    state.timer.taskTitle = taskTitle;
    state.timer.running = true;
    state.timer.elapsedSec = 0;
    state.timer.startedIso = new Date().toISOString();
    state.timer.interval = setInterval(() => {
      if (state.timer.running) {
        state.timer.elapsedSec += 1;
        const disp = $("#rm-timer-clock");
        if (disp) disp.textContent = formatTimer(state.timer.elapsedSec);
      }
    }, 1000);
    render();
  }

  async function stopAndSaveTimer() {
    if (!state.timer.taskId) return;
    if (state.timer.interval) clearInterval(state.timer.interval);
    const mins = Math.max(1, Math.round(state.timer.elapsedSec / 60));
    const taskId = state.timer.taskId;
    const started = state.timer.startedIso;
    state.timer = {
      taskId: null,
      taskTitle: "",
      running: false,
      elapsedSec: 0,
      interval: null,
      startedIso: null,
    };
    await api(`/api/tasks/${taskId}/sessions`, "POST", {
      start_time: started,
      end_time: new Date().toISOString(),
      duration_minutes: mins,
    });
    await render();
  }

  function renderTimerWidget() {
    const t = state.timer;
    return `
      <div class="rm-card">
        <div class="rm-card-header">
          <h3 class="rm-card-title">Study Focus Timer</h3>
          <span class="rm-badge ${t.running ? "rm-badge-in_progress" : "rm-badge-pending"}">${t.running ? "Focusing" : t.taskId ? "Paused" : "Idle"}</span>
        </div>
        <div class="rm-kpi-label">${t.taskTitle ? esc(t.taskTitle) : "Click 'Start Learning' on any task to track focus time"}</div>
        <div class="rm-timer-display" id="rm-timer-clock">${formatTimer(t.elapsedSec)}</div>
        <div class="rm-task-actions">
          ${
            t.taskId
              ? `<button class="rm-btn rm-btn-sm" id="rm-timer-toggle">${t.running ? "⏸ Pause" : "▶ Resume"}</button>
                 <button class="rm-btn rm-btn-sm rm-btn-primary" id="rm-timer-stop">⏹ Stop & Log</button>`
              : ""
          }
        </div>
      </div>
    `;
  }

  function wireTimerButtons() {
    const tog = $("#rm-timer-toggle");
    if (tog) {
      tog.onclick = () => {
        state.timer.running = !state.timer.running;
        render();
      };
    }
    const stop = $("#rm-timer-stop");
    if (stop) stop.onclick = stopAndSaveTimer;
  }

  function showModal(title, bodyHtml, onMount) {
    const wrap = document.createElement("div");
    wrap.className = "rm-modal-backdrop";
    wrap.innerHTML = `
      <div class="rm-modal">
        <div class="rm-card-header">
          <h3 class="rm-card-title">${esc(title)}</h3>
          <button class="rm-btn rm-btn-sm" id="rm-modal-close">✕</button>
        </div>
        <div id="rm-modal-body">${bodyHtml}</div>
      </div>
    `;
    document.body.appendChild(wrap);
    const close = () => wrap.remove();
    wrap.querySelector("#rm-modal-close").onclick = close;
    wrap.onclick = (e) => {
      if (e.target === wrap) close();
    };
    if (onMount) onMount(wrap, close);
  }

  async function openTopicNotesModal(topicId, topicName) {
    const linked = await api(`/api/topics/${topicId}/notes`);
    const allNotes = await api("/api/notes");
    const linkedIds = new Set(linked.map((n) => n.id));
    const attachable = allNotes.filter((n) => !linkedIds.has(n.id));

    showModal(
      `Notes for: ${topicName}`,
      `
        <div style="display:flex;flex-direction:column;gap:12px;">
          <button class="rm-btn rm-btn-primary" id="rm-create-topic-note">＋ Create New Note in Quill</button>
          <div>
            <div class="rm-kpi-label" style="margin-bottom:6px;">Linked Notes (${linked.length})</div>
            ${
              linked.length
                ? linked
                    .map(
                      (n) => `
                  <div class="rm-task-item" style="flex-direction:row;align-items:center;justify-content:space-between;margin-bottom:6px;">
                    <span>${esc(n.title || "Untitled note")}</span>
                    <div class="rm-task-actions">
                      <button class="rm-btn rm-btn-sm rm-btn-primary rm-open-linked" data-nid="${n.id}">Open</button>
                      <button class="rm-btn rm-btn-sm rm-btn-danger rm-unlink-note" data-nid="${n.id}">Unlink</button>
                    </div>
                  </div>`,
                    )
                    .join("")
                : `<div class="rm-kpi-label">No notes linked yet.</div>`
            }
          </div>
          ${
            attachable.length
              ? `
            <div class="rm-field">
              <label>Attach Existing NoteFlow Note</label>
              <div style="display:flex;gap:8px;">
                <select class="rm-select" id="rm-attach-select">
                  ${attachable.map((n) => `<option value="${n.id}">${esc(n.title || "Untitled")}</option>`).join("")}
                </select>
                <button class="rm-btn" id="rm-attach-btn">Attach</button>
              </div>
            </div>`
              : ""
          }
        </div>
      `,
      (wrap, close) => {
        wrap.querySelector("#rm-create-topic-note").onclick = async () => {
          const res = await api(`/api/topics/${topicId}/notes`, "POST", { title: topicName });
          close();
          window.NoteFlowApp.openNoteInEditor(res.note_id);
        };
        wrap.querySelectorAll(".rm-open-linked").forEach((b) => {
          b.onclick = () => {
            close();
            window.NoteFlowApp.openNoteInEditor(Number(b.dataset.nid));
          };
        });
        wrap.querySelectorAll(".rm-unlink-note").forEach((b) => {
          b.onclick = async () => {
            await api(`/api/topics/${topicId}/notes/${b.dataset.nid}`, "DELETE");
            close();
            openTopicNotesModal(topicId, topicName);
          };
        });
        const attachBtn = wrap.querySelector("#rm-attach-btn");
        if (attachBtn) {
          attachBtn.onclick = async () => {
            const nid = Number(wrap.querySelector("#rm-attach-select").value);
            await api(`/api/topics/${topicId}/notes`, "POST", { note_id: nid });
            close();
            openTopicNotesModal(topicId, topicName);
          };
        }
      },
    );
  }

  function renderTaskCard(t) {
    const today = localToday();
    const isOverdue = t.scheduled_date < today && (t.status === "pending" || t.status === "in_progress");
    const statusLabel = isOverdue ? "overdue" : t.status;
    return `
      <div class="rm-task-item">
        <div class="rm-task-top">
          <div>
            <div class="rm-task-title">${esc(t.title)}</div>
            <div class="rm-task-meta">
              ${t.subject_name ? `<span>📚 ${esc(t.subject_name)}</span>` : ""}
              <span>🏷 ${esc(t.task_type)}</span>
              <span>⏱ Plan: ${formatDuration(t.planned_minutes)}</span>
              <span>✅ Actual: ${formatDuration(t.actual_minutes)}</span>
              ${t.priority ? `<span>⚡ ${esc(t.priority)}</span>` : ""}
            </div>
            ${t.description ? `<div style="font-size:12px;color:var(--text-muted);margin-top:4px;">${esc(t.description)}</div>` : ""}
          </div>
          <span class="rm-badge rm-badge-${statusLabel}">${esc(statusLabel.replace("_", " "))}</span>
        </div>
        <div class="rm-task-actions">
          ${
            t.status !== "completed"
              ? `<button class="rm-btn rm-btn-sm rm-btn-primary rm-task-start" data-id="${t.id}" data-title="${esc(t.title)}">▶ Start Learning</button>
                 <button class="rm-btn rm-btn-sm rm-task-complete" data-id="${t.id}">✓ Complete</button>
                 <button class="rm-btn rm-btn-sm rm-task-skip" data-id="${t.id}">Skip</button>`
              : `<button class="rm-btn rm-btn-sm rm-task-reopen" data-id="${t.id}">↺ Reopen</button>`
          }
          <button class="rm-btn rm-btn-sm rm-task-resched" data-id="${t.id}" data-date="${t.scheduled_date}">📅 Reschedule</button>
          ${
            t.topic_id
              ? `<button class="rm-btn rm-btn-sm rm-topic-notes" data-tid="${t.topic_id}" data-tname="${esc(t.title)}">📝 Notes (${t.notes_count || 0})</button>`
              : ""
          }
        </div>
      </div>
    `;
  }

  function wireTaskActions(container) {
    container.querySelectorAll(".rm-task-start").forEach((b) => {
      b.onclick = async () => {
        await api(`/api/tasks/${b.dataset.id}/status`, "PATCH", { status: "in_progress" });
        startTimerForTask(Number(b.dataset.id), b.dataset.title);
      };
    });
    container.querySelectorAll(".rm-task-complete").forEach((b) => {
      b.onclick = async () => {
        await api(`/api/tasks/${b.dataset.id}/status`, "PATCH", {
          status: "completed",
          completed_date: localToday(),
        });
        await render();
      };
    });
    container.querySelectorAll(".rm-task-skip").forEach((b) => {
      b.onclick = async () => {
        await api(`/api/tasks/${b.dataset.id}/status`, "PATCH", { status: "skipped" });
        await render();
      };
    });
    container.querySelectorAll(".rm-task-reopen").forEach((b) => {
      b.onclick = async () => {
        await api(`/api/tasks/${b.dataset.id}/status`, "PATCH", { status: "pending" });
        await render();
      };
    });
    container.querySelectorAll(".rm-task-resched").forEach((b) => {
      b.onclick = () => {
        showModal(
          "Reschedule Study Task",
          `
            <div class="rm-field" style="margin-bottom:12px;">
              <label>New Scheduled Date</label>
              <input type="date" class="rm-input" id="rm-resched-input" value="${esc(b.dataset.date)}" />
            </div>
            <button class="rm-btn rm-btn-primary" id="rm-resched-save">Save Date</button>
          `,
          (wrap, close) => {
            wrap.querySelector("#rm-resched-save").onclick = async () => {
              const newDate = wrap.querySelector("#rm-resched-input").value;
              if (!newDate) return;
              await api(`/api/tasks/${b.dataset.id}/reschedule`, "POST", { scheduled_date: newDate });
              close();
              await render();
            };
          },
        );
      };
    });
    container.querySelectorAll(".rm-topic-notes").forEach((b) => {
      b.onclick = () => openTopicNotesModal(Number(b.dataset.tid), b.dataset.tname);
    });
  }

  // -------------------- Views --------------------

  async function renderDashboard(el) {
    const rm = getActiveRoadmap();
    if (!rm) {
      el.innerHTML = `
        <div class="rm-card" style="max-width:680px;margin:20px auto;text-align:center;padding:32px;">
          <h2 style="margin-top:0;">Welcome to NoteFlow Study Roadmap</h2>
          <p style="color:var(--text-muted);">Upload a syllabus PDF or create a study roadmap to generate your daily learning plan, calendar, spaced revisions, and mock test tracker.</p>
          <div style="display:flex;gap:10px;justify-content:center;flex-wrap:wrap;margin-top:16px;">
            <button class="rm-btn rm-btn-primary" id="rm-empty-upload">📄 Upload Syllabus PDF</button>
            <button class="rm-btn" id="rm-empty-create">🗓 Create Roadmap</button>
          </div>
        </div>
      `;
      $("#rm-empty-upload").onclick = () => {
        setNavActive("upload");
        render();
      };
      $("#rm-empty-create").onclick = () => {
        setNavActive("create");
        render();
      };
      return;
    }

    const today = localToday();
    const [daily, analytics, reminders] = await Promise.all([
      api(`/api/roadmaps/${rm.id}/daily?date=${today}`),
      api(`/api/roadmaps/${rm.id}/analytics`),
      api(`/api/roadmaps/${rm.id}/reminders?date=${today}`),
    ]);

    let dist = { core: 120, general: 45, revision: 15 };
    try {
      dist = JSON.parse(state.activeRoadmap?.time_distribution || "{}") || dist;
    } catch {}
    const totalDist = Math.max(1, (dist.core || 0) + (dist.general || 0) + (dist.revision || 0));

    el.innerHTML = `
      <div class="rm-grid rm-grid-4" style="margin-bottom:16px;">
        <div class="rm-card">
          <div class="rm-kpi-label">Active Roadmap</div>
          <div class="rm-kpi-value" style="font-size:18px;">${esc(rm.name)}</div>
          <div class="rm-kpi-label">${esc(today)} • ${reminders.days_left !== null ? `${reminders.days_left} days left` : ""}</div>
        </div>
        <div class="rm-card">
          <div class="rm-kpi-label">Today's Completion</div>
          <div class="rm-kpi-value">${daily.summary.completion_pct}%</div>
          <div class="rm-progress-track"><div class="rm-progress-fill" style="width:${daily.summary.completion_pct}%"></div></div>
        </div>
        <div class="rm-card">
          <div class="rm-kpi-label">Overall Syllabus</div>
          <div class="rm-kpi-value">${analytics.overall_percentage}%</div>
          <div class="rm-kpi-label">${analytics.completed_topics} / ${analytics.total_topics} topics</div>
        </div>
        <div class="rm-card">
          <div class="rm-kpi-label">Reminders</div>
          <div style="font-size:12.5px;margin-top:6px;display:flex;flex-direction:column;gap:3px;">
            <span>📌 Today pending: <b>${reminders.pending_today}</b></span>
            <span>⚠️ Overdue tasks: <b>${reminders.overdue_tasks}</b></span>
            <span>🔁 Revisions due: <b>${reminders.revisions_due}</b></span>
          </div>
        </div>
      </div>

      ${
        daily.tasks.length && daily.summary.completed === daily.summary.total
          ? `<div class="rm-alert rm-alert-ok">🎉 All today's study tasks are completed! Great consistency.</div>`
          : ""
      }

      <div class="rm-grid rm-grid-2" style="margin-bottom:16px;">
        <div class="rm-card">
          <div class="rm-card-header">
            <h3 class="rm-card-title">Today's Study Tasks (${today})</h3>
            <button class="rm-btn rm-btn-sm" id="rm-dash-open-daily">Full Plan →</button>
          </div>
          <div class="rm-task-list" id="rm-dash-tasks">
            ${daily.tasks.length ? daily.tasks.map(renderTaskCard).join("") : `<div class="rm-kpi-label">No tasks scheduled for today.</div>`}
          </div>
        </div>

        <div style="display:flex;flex-direction:column;gap:16px;">
          ${renderTimerWidget()}
          <div class="rm-card">
            <div class="rm-card-header">
              <h3 class="rm-card-title">Daily Time Distribution (${formatDuration(rm.daily_study_minutes)})</h3>
            </div>
            <div style="display:flex;height:14px;border-radius:999px;overflow:hidden;margin-bottom:10px;">
              <div style="width:${((dist.core || 0) / totalDist) * 100}%;background:#2563eb;" title="Technical / Core"></div>
              <div style="width:${((dist.general || 0) / totalDist) * 100}%;background:#d97706;" title="General"></div>
              <div style="width:${((dist.revision || 0) / totalDist) * 100}%;background:#16a34a;" title="Revision"></div>
            </div>
            <div class="rm-task-meta">
              <span>🔵 Core: <b>${dist.core || 0}m</b></span>
              <span>🟠 General: <b>${dist.general || 0}m</b></span>
              <span>🟢 Revision: <b>${dist.revision || 0}m</b></span>
            </div>
          </div>

          <div class="rm-card">
            <div class="rm-card-header">
              <h3 class="rm-card-title">Today's Revisions</h3>
              <button class="rm-btn rm-btn-sm" id="rm-dash-open-rev">All Revisions →</button>
            </div>
            ${
              daily.revisions.length
                ? daily.revisions
                    .map(
                      (r) => `
                  <div class="rm-task-item" style="flex-direction:row;align-items:center;justify-content:space-between;margin-bottom:6px;">
                    <div>
                      <div style="font-weight:700;font-size:13px;">${esc(r.topic_name)} (Rev #${r.revision_number})</div>
                      <div class="rm-kpi-label">${esc(r.subject_name)}</div>
                    </div>
                    <span class="rm-badge rm-badge-${r.status}">${r.status}</span>
                  </div>`,
                    )
                    .join("")
                : `<div class="rm-kpi-label">No revisions due today.</div>`
            }
          </div>
        </div>
      </div>

      <div class="rm-grid rm-grid-2">
        <div class="rm-card">
          <div class="rm-card-header">
            <h3 class="rm-card-title">Subject-wise Progress</h3>
            <span class="rm-kpi-label">Weekly: ${analytics.weekly_completion_pct}%</span>
          </div>
          ${
            analytics.subject_progress.length
              ? analytics.subject_progress
                  .map(
                    (s) => `
                <div style="margin-bottom:10px;">
                  <div style="display:flex;justify-content:space-between;font-size:12.5px;font-weight:600;margin-bottom:4px;">
                    <span>${esc(s.subject_name)}</span>
                    <span>${s.completed}/${s.total} (${s.percentage}%)</span>
                  </div>
                  <div class="rm-progress-track"><div class="rm-progress-fill" style="width:${s.percentage}%"></div></div>
                </div>`,
                  )
                  .join("")
              : `<div class="rm-kpi-label">No subjects added yet.</div>`
          }
        </div>

        <div class="rm-card">
          <div class="rm-card-header">
            <h3 class="rm-card-title">Upcoming Tests</h3>
            <button class="rm-btn rm-btn-sm" id="rm-dash-open-tests">Mock Tests →</button>
          </div>
          ${
            reminders.upcoming_tests.length
              ? reminders.upcoming_tests
                  .map(
                    (t) => `
                <div class="rm-task-item" style="flex-direction:row;justify-content:space-between;align-items:center;margin-bottom:6px;">
                  <b>${esc(t.test_name)}</b>
                  <span class="rm-kpi-label">${esc(t.test_date)}</span>
                </div>`,
                  )
                  .join("")
              : `<div class="rm-kpi-label">No pending tests scheduled.</div>`
          }
        </div>
      </div>
    `;

    wireTaskActions(el);
    wireTimerButtons();
    $("#rm-dash-open-daily").onclick = () => { setNavActive("daily"); render(); };
    $("#rm-dash-open-rev").onclick = () => { setNavActive("revisions"); render(); };
    $("#rm-dash-open-tests").onclick = () => { setNavActive("tests"); render(); };
  }

  function renderUploadSyllabus(el) {
    el.innerHTML = `
      <div class="rm-card" style="margin-bottom:16px;">
        <div class="rm-card-header">
          <h3 class="rm-card-title">Upload Syllabus PDF</h3>
        </div>
        <div class="rm-dropzone" id="rm-pdf-drop">
          <div style="font-size:28px;margin-bottom:6px;">📄</div>
          <div style="font-weight:700;margin-bottom:4px;">Drag & drop your Syllabus PDF here, or click to browse</div>
          <div class="rm-kpi-label">Max 20 MB • Extracts subjects, chapters, topics & subtopics offline</div>
          <input type="file" id="rm-pdf-input" accept=".pdf" hidden />
        </div>
        <div id="rm-upload-msg" style="margin-top:12px;"></div>
      </div>

      <div class="rm-card" id="rm-draft-card">
        <div class="rm-card-header">
          <h3 class="rm-card-title">Extracted Syllabus Hierarchy (Editable)</h3>
          <div class="rm-task-actions">
            <button class="rm-btn rm-btn-sm" id="rm-add-draft-subj">＋ Add Subject</button>
            <button class="rm-btn rm-btn-sm rm-btn-primary" id="rm-save-draft">Save Syllabus & Proceed →</button>
          </div>
        </div>
        <div id="rm-draft-list"></div>
      </div>
    `;

    const msgBox = $("#rm-upload-msg");
    if (state.draftExtractError) {
      msgBox.innerHTML = `<div class="rm-alert rm-alert-warn">${esc(state.draftExtractError)}</div>`;
    } else if (state.draftExtractStatus) {
      msgBox.innerHTML = `<div class="rm-alert rm-alert-ok">Extraction status: ${esc(state.draftExtractStatus)} (${state.draftSubjects.length} subjects found)</div>`;
    }

    function renderDraftList() {
      const box = $("#rm-draft-list");
      if (!state.draftSubjects.length) {
        box.innerHTML = `<div class="rm-kpi-label">Upload a PDF above or click "＋ Add Subject" to enter topics manually.</div>`;
        return;
      }
      box.innerHTML = state.draftSubjects
        .map(
          (s, sIdx) => `
          <div class="rm-task-item" style="margin-bottom:12px;">
            <div style="display:flex;gap:8px;align-items:center;">
              <input class="rm-input rm-draft-subj-name" data-s="${sIdx}" value="${esc(s.subject_name)}" style="font-weight:700;" />
              <button class="rm-btn rm-btn-sm rm-draft-subj-up" data-s="${sIdx}">↑</button>
              <button class="rm-btn rm-btn-sm rm-draft-subj-down" data-s="${sIdx}">↓</button>
              <button class="rm-btn rm-btn-sm rm-draft-add-topic" data-s="${sIdx}">＋ Topic</button>
              <button class="rm-btn rm-btn-sm rm-btn-danger rm-draft-del-subj" data-s="${sIdx}">Delete</button>
            </div>
            <div style="display:flex;flex-direction:column;gap:6px;margin-top:6px;">
              ${s.topics
                .map(
                  (t, tIdx) => `
                <div style="display:grid;grid-template-columns:1.2fr 1.6fr 1.2fr 80px 95px auto;gap:6px;align-items:center;">
                  <input class="rm-input rm-dt-chap" data-s="${sIdx}" data-t="${tIdx}" placeholder="Chapter" value="${esc(t.chapter_name || "")}" />
                  <input class="rm-input rm-dt-name" data-s="${sIdx}" data-t="${tIdx}" placeholder="Topic name" value="${esc(t.topic_name)}" />
                  <input class="rm-input rm-dt-sub" data-s="${sIdx}" data-t="${tIdx}" placeholder="Subtopics" value="${esc(t.subtopics || "")}" />
                  <input type="number" min="15" step="15" class="rm-input rm-dt-min" data-s="${sIdx}" data-t="${tIdx}" value="${t.estimated_minutes || 60}" title="Minutes" />
                  <select class="rm-select rm-dt-prio" data-s="${sIdx}" data-t="${tIdx}">
                    <option value="high" ${t.priority === "high" ? "selected" : ""}>High</option>
                    <option value="medium" ${t.priority === "medium" ? "selected" : ""}>Medium</option>
                    <option value="low" ${t.priority === "low" ? "selected" : ""}>Low</option>
                  </select>
                  <button class="rm-btn rm-btn-sm rm-btn-danger rm-dt-del" data-s="${sIdx}" data-t="${tIdx}">✕</button>
                </div>`,
                )
                .join("")}
            </div>
          </div>`,
        )
        .join("");

      box.querySelectorAll(".rm-draft-subj-name").forEach((inp) => {
        inp.oninput = () => (state.draftSubjects[inp.dataset.s].subject_name = inp.value);
      });
      box.querySelectorAll(".rm-draft-subj-up").forEach((b) => {
        b.onclick = () => {
          const i = Number(b.dataset.s);
          if (i > 0) {
            [state.draftSubjects[i - 1], state.draftSubjects[i]] = [state.draftSubjects[i], state.draftSubjects[i - 1]];
            renderDraftList();
          }
        };
      });
      box.querySelectorAll(".rm-draft-subj-down").forEach((b) => {
        b.onclick = () => {
          const i = Number(b.dataset.s);
          if (i < state.draftSubjects.length - 1) {
            [state.draftSubjects[i + 1], state.draftSubjects[i]] = [state.draftSubjects[i], state.draftSubjects[i + 1]];
            renderDraftList();
          }
        };
      });
      box.querySelectorAll(".rm-draft-del-subj").forEach((b) => {
        b.onclick = () => {
          state.draftSubjects.splice(Number(b.dataset.s), 1);
          renderDraftList();
        };
      });
      box.querySelectorAll(".rm-draft-add-topic").forEach((b) => {
        b.onclick = () => {
          state.draftSubjects[Number(b.dataset.s)].topics.push({
            chapter_name: "",
            topic_name: "New Topic",
            subtopics: "",
            estimated_minutes: 60,
            priority: "medium",
          });
          renderDraftList();
        };
      });
      box.querySelectorAll(".rm-dt-chap").forEach((i) => (i.oninput = () => (state.draftSubjects[i.dataset.s].topics[i.dataset.t].chapter_name = i.value)));
      box.querySelectorAll(".rm-dt-name").forEach((i) => (i.oninput = () => (state.draftSubjects[i.dataset.s].topics[i.dataset.t].topic_name = i.value)));
      box.querySelectorAll(".rm-dt-sub").forEach((i) => (i.oninput = () => (state.draftSubjects[i.dataset.s].topics[i.dataset.t].subtopics = i.value)));
      box.querySelectorAll(".rm-dt-min").forEach((i) => (i.oninput = () => (state.draftSubjects[i.dataset.s].topics[i.dataset.t].estimated_minutes = Number(i.value) || 45)));
      box.querySelectorAll(".rm-dt-prio").forEach((i) => (i.onchange = () => (state.draftSubjects[i.dataset.s].topics[i.dataset.t].priority = i.value)));
      box.querySelectorAll(".rm-dt-del").forEach((b) => {
        b.onclick = () => {
          state.draftSubjects[b.dataset.s].topics.splice(Number(b.dataset.t), 1);
          renderDraftList();
        };
      });
    }

    renderDraftList();

    async function handleFile(file) {
      if (!file) return;
      msgBox.innerHTML = `<div class="rm-alert rm-alert-warn">Uploading & extracting PDF...</div>`;
      const fd = new FormData();
      fd.append("file", file);
      if (state.activeId) fd.append("roadmap_id", String(state.activeId));
      try {
        const res = await api("/api/roadmaps/upload-syllabus", "POST", fd);
        state.draftSubjects = res.subjects || [];
        state.draftSyllabusFileId = res.syllabus_file_id;
        state.draftRawText = res.raw_text || "";
        state.draftExtractStatus = res.extraction_status;
        state.draftExtractError = res.error_message || "";
        render();
      } catch (err) {
        msgBox.innerHTML = `<div class="rm-alert rm-alert-err">${esc(err.message)}</div>`;
      }
    }

    const drop = $("#rm-pdf-drop");
    const inp = $("#rm-pdf-input");
    drop.onclick = () => inp.click();
    inp.onchange = () => handleFile(inp.files[0]);
    drop.ondragover = (e) => {
      e.preventDefault();
      drop.classList.add("dragover");
    };
    drop.ondragleave = () => drop.classList.remove("dragover");
    drop.ondrop = (e) => {
      e.preventDefault();
      drop.classList.remove("dragover");
      handleFile(e.dataTransfer.files[0]);
    };

    $("#rm-add-draft-subj").onclick = () => {
      state.draftSubjects.push({
        subject_name: "New Subject",
        description: "",
        topics: [{ chapter_name: "", topic_name: "Topic 1", subtopics: "", estimated_minutes: 60, priority: "medium" }],
      });
      renderDraftList();
    };

    $("#rm-save-draft").onclick = async () => {
      if (!state.draftSubjects.length) {
        alert("Please add at least one subject and topic first.");
        return;
      }
      if (!state.activeId) {
        const today = localToday();
        const rm = await api("/api/roadmaps", "POST", {
          name: "My Study Roadmap",
          start_date: today,
          end_date: addDays(today, 90),
          daily_study_minutes: 180,
        });
        state.activeId = rm.id;
        await loadRoadmaps();
      }
      await api(`/api/roadmaps/${state.activeId}/extract`, "POST", {
        syllabus_file_id: state.draftSyllabusFileId,
        subjects: state.draftSubjects,
        replace: true,
      });
      setNavActive("create");
      render();
    };
  }

  function renderCreateRoadmap(el) {
    const rm = getActiveRoadmap();
    const today = localToday();
    const defStart = rm?.start_date || today;
    const defEnd = rm?.end_date || addDays(today, 120);
    const defHours = rm ? (rm.daily_study_minutes / 60).toFixed(1) : "3.0";

    el.innerHTML = `
      <div class="rm-card" style="max-width:760px;">
        <div class="rm-card-header">
          <h3 class="rm-card-title">Create & Generate Date-Wise Roadmap</h3>
        </div>
        <div id="rm-gen-alert"></div>
        <div class="rm-grid rm-grid-2" style="gap:12px;">
          <div class="rm-field" style="grid-column:1 / -1;">
            <label>Roadmap Name</label>
            <input class="rm-input" id="rm-c-name" value="${esc(rm?.name || "GSSSB Technical Assistant Preparation")}" />
          </div>
          <div class="rm-field">
            <label>Start Date</label>
            <input type="date" class="rm-input" id="rm-c-start" value="${esc(defStart)}" />
          </div>
          <div class="rm-field">
            <label>End Date</label>
            <input type="date" class="rm-input" id="rm-c-end" value="${esc(defEnd)}" />
          </div>
          <div class="rm-field">
            <label>Daily Study Hours</label>
            <input type="number" step="0.5" min="0.5" max="16" class="rm-input" id="rm-c-hours" value="${defHours}" />
          </div>
          <div class="rm-field">
            <label>Revision Intervals (days, comma-separated)</label>
            <input class="rm-input" id="rm-c-rev" value="${esc(rm?.revision_intervals || "1,3,7,15,30")}" />
          </div>
          <div class="rm-field">
            <label>Weekly Test & Catch-up Day</label>
            <select class="rm-select" id="rm-c-testday">
              <option value="6" ${(rm?.weekly_test_day ?? 6) == 6 ? "selected" : ""}>Sunday</option>
              <option value="5" ${rm?.weekly_test_day == 5 ? "selected" : ""}>Saturday</option>
              <option value="4" ${rm?.weekly_test_day == 4 ? "selected" : ""}>Friday</option>
              <option value="" ${rm?.weekly_test_day == null ? "selected" : ""}>None</option>
            </select>
          </div>
          <div class="rm-field">
            <label>Weekly Study Days</label>
            <div style="display:flex;gap:6px;flex-wrap:wrap;padding-top:4px;">
              ${["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
                .map((d, idx) => {
                  const activeDays = (rm?.weekly_study_days || "0,1,2,3,4,5").split(",");
                  return `<label style="display:inline-flex;align-items:center;gap:3px;font-size:12px;"><input type="checkbox" class="rm-c-day" value="${idx}" ${activeDays.includes(String(idx)) ? "checked" : ""} /> ${d}</label>`;
                })
                .join("")}
            </div>
          </div>
        </div>
        <div style="display:flex;gap:14px;flex-wrap:wrap;margin:14px 0;">
          <label style="font-size:13px;display:inline-flex;align-items:center;gap:6px;"><input type="checkbox" id="rm-c-dailyrev" checked /> Include Daily Revision</label>
          <label style="font-size:13px;display:inline-flex;align-items:center;gap:6px;"><input type="checkbox" id="rm-c-weeklytest" checked /> Include Weekly Test & Backlog Catch-up</label>
        </div>
        <div class="rm-task-actions">
          <button class="rm-btn" id="rm-c-new">＋ Create as New Roadmap</button>
          ${rm ? `<button class="rm-btn rm-btn-primary" id="rm-c-gen">⚡ Generate Schedule for "${esc(rm.name)}"</button>` : ""}
        </div>
      </div>
    `;

    function collectPayload() {
      const days = [...document.querySelectorAll(".rm-c-day:checked")].map((c) => c.value).join(",") || "0,1,2,3,4,5";
      const mins = Math.round((parseFloat($("#rm-c-hours").value) || 3) * 60);
      const td = $("#rm-c-testday").value;
      return {
        name: $("#rm-c-name").value.trim() || "Study Roadmap",
        start_date: $("#rm-c-start").value,
        end_date: $("#rm-c-end").value,
        daily_study_minutes: mins,
        weekly_study_days: days,
        revision_intervals: $("#rm-c-rev").value.trim() || "1,3,7,15,30",
        weekly_test_day: td === "" ? null : Number(td),
        include_daily_revision: $("#rm-c-dailyrev").checked,
        include_weekly_test: $("#rm-c-weeklytest").checked,
      };
    }

    $("#rm-c-new").onclick = async () => {
      const p = collectPayload();
      const created = await api("/api/roadmaps", "POST", p);
      state.activeId = created.id;
      await loadRoadmaps();
      $("#rm-gen-alert").innerHTML = `<div class="rm-alert rm-alert-ok">Created "${esc(created.name)}". Now upload a syllabus PDF or add topics, then click Generate Schedule.</div>`;
    };

    const genBtn = $("#rm-c-gen");
    if (genBtn) {
      genBtn.onclick = async () => {
        const p = collectPayload();
        try {
          await api(`/api/roadmaps/${rm.id}`, "PUT", p);
          const res = await api(`/api/roadmaps/${rm.id}/generate`, "POST", p);
          await loadRoadmaps();
          const warnHtml = (res.warnings || []).map((w) => `<div class="rm-alert rm-alert-warn">⚠️ ${esc(w)}</div>`).join("");
          $("#rm-gen-alert").innerHTML = `${warnHtml}<div class="rm-alert rm-alert-ok">✅ Generated ${res.summary.total_tasks} tasks across ${res.summary.study_days} study days for ${res.summary.total_topics} topics!</div>`;
        } catch (err) {
          $("#rm-gen-alert").innerHTML = `<div class="rm-alert rm-alert-err">${esc(err.message)}</div>`;
        }
      };
    }
  }

  async function renderDailyPlan(el) {
    const rm = getActiveRoadmap();
    if (!rm) return renderDashboard(el);
    const data = await api(`/api/roadmaps/${rm.id}/daily?date=${state.selectedDate}`);

    el.innerHTML = `
      <div class="rm-card" style="margin-bottom:16px;">
        <div class="rm-card-header" style="margin-bottom:0;flex-wrap:wrap;">
          <div style="display:flex;align-items:center;gap:10px;">
            <button class="rm-btn rm-btn-sm" id="rm-day-prev">◀</button>
            <input type="date" class="rm-input" id="rm-day-pick" value="${esc(state.selectedDate)}" style="width:auto;" />
            <button class="rm-btn rm-btn-sm" id="rm-day-next">▶</button>
            <button class="rm-btn rm-btn-sm" id="rm-day-today">Today</button>
          </div>
          <div style="display:flex;align-items:center;gap:10px;">
            <span class="rm-kpi-label">${data.summary.completed}/${data.summary.total} Done (${data.summary.completion_pct}%)</span>
            <button class="rm-btn rm-btn-sm rm-btn-primary" id="rm-add-custom-task">＋ Add Task</button>
          </div>
        </div>
      </div>

      ${
        data.overdue_tasks.length
          ? `<div class="rm-alert rm-alert-warn">⚠️ You have <b>${data.overdue_tasks.length}</b> overdue task(s) from earlier dates. You can reschedule or complete them from Calendar / All Topics.</div>`
          : ""
      }

      <div class="rm-grid rm-grid-2">
        <div class="rm-card">
          <div class="rm-card-header"><h3 class="rm-card-title">Tasks for ${esc(state.selectedDate)}</h3></div>
          <div class="rm-task-list">
            ${data.tasks.length ? data.tasks.map(renderTaskCard).join("") : `<div class="rm-kpi-label">No tasks scheduled for this date.</div>`}
          </div>
        </div>
        <div style="display:flex;flex-direction:column;gap:16px;">
          ${renderTimerWidget()}
          <div class="rm-card">
            <div class="rm-card-header"><h3 class="rm-card-title">Revisions Due (${esc(state.selectedDate)})</h3></div>
            ${
              data.revisions.length
                ? data.revisions
                    .map(
                      (r) => `
                  <div class="rm-task-item" style="flex-direction:row;justify-content:space-between;align-items:center;margin-bottom:6px;">
                    <div>
                      <b>${esc(r.topic_name)}</b> <span class="rm-kpi-label">(Rev #${r.revision_number})</span>
                    </div>
                    <button class="rm-btn rm-btn-sm rm-rev-done" data-rid="${r.id}">${r.status === "completed" ? "✓ Done" : "Mark Done"}</button>
                  </div>`,
                    )
                    .join("")
                : `<div class="rm-kpi-label">No revisions due on this date.</div>`
            }
          </div>
        </div>
      </div>
    `;

    wireTaskActions(el);
    wireTimerButtons();
    $("#rm-day-pick").onchange = (e) => { state.selectedDate = e.target.value; render(); };
    $("#rm-day-prev").onclick = () => { state.selectedDate = addDays(state.selectedDate, -1); render(); };
    $("#rm-day-next").onclick = () => { state.selectedDate = addDays(state.selectedDate, 1); render(); };
    $("#rm-day-today").onclick = () => { state.selectedDate = localToday(); render(); };
    el.querySelectorAll(".rm-rev-done").forEach((b) => {
      b.onclick = async () => {
        await api(`/api/revisions/${b.dataset.rid}/status`, "PATCH", { status: "completed" });
        render();
      };
    });
    $("#rm-add-custom-task").onclick = () => {
      showModal(
        "Add Custom Study Task",
        `
          <div style="display:flex;flex-direction:column;gap:10px;">
            <div class="rm-field"><label>Title</label><input class="rm-input" id="rm-ct-title" placeholder="e.g. Practice SQL Joins" /></div>
            <div class="rm-field"><label>Description</label><input class="rm-input" id="rm-ct-desc" /></div>
            <div class="rm-grid rm-grid-2">
              <div class="rm-field"><label>Date</label><input type="date" class="rm-input" id="rm-ct-date" value="${esc(state.selectedDate)}" /></div>
              <div class="rm-field"><label>Planned Minutes</label><input type="number" class="rm-input" id="rm-ct-mins" value="45" /></div>
            </div>
            <button class="rm-btn rm-btn-primary" id="rm-ct-save">Add Task</button>
          </div>
        `,
        (wrap, close) => {
          wrap.querySelector("#rm-ct-save").onclick = async () => {
            const title = wrap.querySelector("#rm-ct-title").value.trim();
            if (!title) return;
            await api("/api/tasks", "POST", {
              roadmap_id: rm.id,
              title,
              description: wrap.querySelector("#rm-ct-desc").value,
              scheduled_date: wrap.querySelector("#rm-ct-date").value,
              planned_minutes: Number(wrap.querySelector("#rm-ct-mins").value) || 45,
            });
            close();
            render();
          };
        },
      );
    };
  }

  async function renderCalendar(el) {
    const rm = getActiveRoadmap();
    if (!rm) return renderDashboard(el);

    const [cy, cm] = state.calCursor.split("-").map(Number);
    const firstOfMonth = new Date(cy, cm - 1, 1);
    const lastOfMonth = new Date(cy, cm, 0);
    const startPad = (firstOfMonth.getDay() + 6) % 7; // Monday = 0
    const gridStart = addDays(`${cy}-${String(cm).padStart(2, "0")}-01`, -startPad);
    const gridEnd = addDays(gridStart, 41);

    const calData = await api(`/api/roadmaps/${rm.id}/calendar?start=${gridStart}&end=${gridEnd}`);
    const today = localToday();
    const byDate = {};
    for (const t of calData.tasks) {
      byDate[t.scheduled_date] = byDate[t.scheduled_date] || [];
      const isOver = t.scheduled_date < today && (t.status === "pending" || t.status === "in_progress");
      byDate[t.scheduled_date].push({ ...t, chipStatus: isOver ? "overdue" : t.status === "skipped" ? "rest" : t.status });
    }

    const days = [];
    for (let i = 0; i < 42; i++) days.push(addDays(gridStart, i));

    const monthTitle = firstOfMonth.toLocaleString("en-US", { month: "long", year: "numeric" });
    const dayTasks = byDate[state.selectedDate] || [];

    el.innerHTML = `
      <div class="rm-card" style="margin-bottom:16px;">
        <div class="rm-card-header" style="flex-wrap:wrap;">
          <div style="display:flex;align-items:center;gap:8px;">
            <button class="rm-btn rm-btn-sm" id="rm-cal-prev">◀</button>
            <h3 class="rm-card-title">${esc(monthTitle)}</h3>
            <button class="rm-btn rm-btn-sm" id="rm-cal-next">▶</button>
            <button class="rm-btn rm-btn-sm" id="rm-cal-today">Today</button>
          </div>
          <div class="rm-task-meta">
            <span>🟢 Completed</span><span>🟡 Pending</span><span>🔵 In Progress</span><span>🔴 Overdue</span><span>⚪ Rest</span>
          </div>
        </div>
        <div class="rm-cal-grid" style="margin-bottom:6px;">
          ${["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d) => `<div class="rm-cal-head">${d}</div>`).join("")}
        </div>
        <div class="rm-cal-grid">
          ${days
            .map((d) => {
              const items = byDate[d] || [];
              const inMonth = d.startsWith(`${cy}-${String(cm).padStart(2, "0")}`);
              return `
                <div class="rm-cal-cell ${d === today ? "today" : ""} ${d === state.selectedDate ? "selected" : ""} ${!inMonth ? "rest" : ""}" data-date="${d}">
                  <div class="rm-cal-daynum"><span>${Number(d.slice(-2))}</span><span style="font-size:10px;color:var(--text-muted);">${items.length ? items.length : ""}</span></div>
                  ${items.slice(0, 2).map((it) => `<div class="rm-cal-chip ${it.chipStatus}">${esc(it.title)}</div>`).join("")}
                  ${items.length > 2 ? `<div style="font-size:10px;color:var(--text-muted);">+${items.length - 2} more</div>` : ""}
                </div>`;
            })
            .join("")}
        </div>
      </div>

      <div class="rm-card">
        <div class="rm-card-header">
          <h3 class="rm-card-title">Tasks on ${esc(state.selectedDate)}</h3>
          <button class="rm-btn rm-btn-sm rm-btn-primary" id="rm-cal-open-day">Open in Daily Plan →</button>
        </div>
        <div class="rm-task-list">
          ${dayTasks.length ? dayTasks.map(renderTaskCard).join("") : `<div class="rm-kpi-label">Rest / No study tasks on this date.</div>`}
        </div>
      </div>
    `;

    wireTaskActions(el);
    el.querySelectorAll(".rm-cal-cell").forEach((c) => {
      c.onclick = () => {
        state.selectedDate = c.dataset.date;
        render();
      };
    });
    $("#rm-cal-prev").onclick = () => {
      const prev = new Date(cy, cm - 2, 1);
      state.calCursor = `${prev.getFullYear()}-${String(prev.getMonth() + 1).padStart(2, "0")}-01`;
      render();
    };
    $("#rm-cal-next").onclick = () => {
      const next = new Date(cy, cm, 1);
      state.calCursor = `${next.getFullYear()}-${String(next.getMonth() + 1).padStart(2, "0")}-01`;
      render();
    };
    $("#rm-cal-today").onclick = () => {
      state.calCursor = localToday();
      state.selectedDate = localToday();
      render();
    };
    $("#rm-cal-open-day").onclick = () => {
      setNavActive("daily");
      render();
    };
  }

  async function renderAllTopics(el) {
    const rm = getActiveRoadmap();
    if (!rm) return renderDashboard(el);
    const f = state.topicFilter;
    const qs = new URLSearchParams();
    if (f.q) qs.set("q", f.q);
    if (f.subject_id) qs.set("subject_id", f.subject_id);
    if (f.status) qs.set("status", f.status);
    if (f.sort) qs.set("sort", f.sort);

    const [subjects, topics] = await Promise.all([
      api(`/api/roadmaps/${rm.id}/subjects`),
      api(`/api/roadmaps/${rm.id}/topics?${qs.toString()}`),
    ]);

    el.innerHTML = `
      <div class="rm-card" style="margin-bottom:16px;">
        <div style="display:grid;grid-template-columns:1.5fr 1fr 1fr 1fr auto;gap:8px;align-items:center;">
          <input class="rm-input" id="rm-tf-q" placeholder="Search subject, chapter, topic, subtopics..." value="${esc(f.q)}" />
          <select class="rm-select" id="rm-tf-subj">
            <option value="">All Subjects</option>
            ${subjects.map((s) => `<option value="${s.id}" ${String(f.subject_id) === String(s.id) ? "selected" : ""}>${esc(s.subject_name)}</option>`).join("")}
          </select>
          <select class="rm-select" id="rm-tf-status">
            <option value="">All Statuses</option>
            <option value="pending" ${f.status === "pending" ? "selected" : ""}>Pending</option>
            <option value="in_progress" ${f.status === "in_progress" ? "selected" : ""}>In Progress</option>
            <option value="completed" ${f.status === "completed" ? "selected" : ""}>Completed</option>
            <option value="overdue" ${f.status === "overdue" ? "selected" : ""}>Overdue</option>
          </select>
          <select class="rm-select" id="rm-tf-sort">
            <option value="order" ${f.sort === "order" ? "selected" : ""}>Syllabus Order</option>
            <option value="date" ${f.sort === "date" ? "selected" : ""}>Scheduled Date</option>
            <option value="priority" ${f.sort === "priority" ? "selected" : ""}>Priority</option>
          </select>
          <button class="rm-btn rm-btn-primary" id="rm-add-topic-btn">＋ Add Topic</button>
        </div>
      </div>

      <div class="rm-card">
        <div class="rm-table-wrap">
          <table class="rm-table">
            <thead>
              <tr>
                <th>Subject / Chapter</th>
                <th>Topic & Subtopics</th>
                <th>Duration</th>
                <th>Scheduled</th>
                <th>Status</th>
                <th>Revisions</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              ${
                topics.length
                  ? topics
                      .map((t) => {
                        const st = t.is_overdue ? "overdue" : t.completion_status || "unscheduled";
                        return `
                      <tr>
                        <td><b>${esc(t.subject_name)}</b><div class="rm-kpi-label">${esc(t.chapter_name || "-")}</div></td>
                        <td><b>${esc(t.topic_name)}</b><div class="rm-kpi-label">${esc(t.subtopics || "")}</div></td>
                        <td>${formatDuration(t.estimated_minutes)}</td>
                        <td>${esc(t.scheduled_date || "Unscheduled")}</td>
                        <td><span class="rm-badge rm-badge-${st}">${esc(st.replace("_", " "))}</span></td>
                        <td>${t.completed_revisions}/${t.total_revisions}</td>
                        <td>
                          <div class="rm-task-actions">
                            <button class="rm-btn rm-btn-sm rm-t-notes" data-id="${t.id}" data-name="${esc(t.topic_name)}">📝 Notes (${t.notes_count || 0})</button>
                            <button class="rm-btn rm-btn-sm rm-t-edit" data-id="${t.id}">✎</button>
                            <button class="rm-btn rm-btn-sm rm-btn-danger rm-t-del" data-id="${t.id}">✕</button>
                          </div>
                        </td>
                      </tr>`;
                      })
                      .join("")
                  : `<tr><td colspan="7" class="rm-kpi-label">No topics match your filter.</td></tr>`
              }
            </tbody>
          </table>
        </div>
      </div>
    `;

    $("#rm-tf-q").oninput = (e) => { state.topicFilter.q = e.target.value; render(); };
    $("#rm-tf-subj").onchange = (e) => { state.topicFilter.subject_id = e.target.value; render(); };
    $("#rm-tf-status").onchange = (e) => { state.topicFilter.status = e.target.value; render(); };
    $("#rm-tf-sort").onchange = (e) => { state.topicFilter.sort = e.target.value; render(); };

    el.querySelectorAll(".rm-t-notes").forEach((b) => {
      b.onclick = () => openTopicNotesModal(Number(b.dataset.id), b.dataset.name);
    });
    el.querySelectorAll(".rm-t-del").forEach((b) => {
      b.onclick = async () => {
        if (!confirm("Delete this topic?")) return;
        await api(`/api/topics/${b.dataset.id}`, "DELETE");
        render();
      };
    });
    el.querySelectorAll(".rm-t-edit").forEach((b) => {
      b.onclick = () => {
        const t = topics.find((x) => x.id === Number(b.dataset.id));
        if (!t) return;
        showModal(
          "Edit Topic",
          `
            <div style="display:flex;flex-direction:column;gap:10px;">
              <div class="rm-field"><label>Topic Name</label><input class="rm-input" id="rm-et-name" value="${esc(t.topic_name)}" /></div>
              <div class="rm-field"><label>Chapter</label><input class="rm-input" id="rm-et-chap" value="${esc(t.chapter_name || "")}" /></div>
              <div class="rm-field"><label>Subtopics</label><input class="rm-input" id="rm-et-sub" value="${esc(t.subtopics || "")}" /></div>
              <div class="rm-grid rm-grid-3">
                <div class="rm-field"><label>Minutes</label><input type="number" class="rm-input" id="rm-et-min" value="${t.estimated_minutes}" /></div>
                <div class="rm-field"><label>Priority</label>
                  <select class="rm-select" id="rm-et-prio">
                    <option value="high" ${t.priority === "high" ? "selected" : ""}>High</option>
                    <option value="medium" ${t.priority === "medium" ? "selected" : ""}>Medium</option>
                    <option value="low" ${t.priority === "low" ? "selected" : ""}>Low</option>
                  </select>
                </div>
                <div class="rm-field"><label>Scheduled Date</label><input type="date" class="rm-input" id="rm-et-date" value="${esc(t.scheduled_date || "")}" /></div>
              </div>
              <button class="rm-btn rm-btn-primary" id="rm-et-save">Save Changes</button>
            </div>
          `,
          (wrap, close) => {
            wrap.querySelector("#rm-et-save").onclick = async () => {
              await api(`/api/topics/${t.id}`, "PUT", {
                topic_name: wrap.querySelector("#rm-et-name").value,
                chapter_name: wrap.querySelector("#rm-et-chap").value,
                subtopics: wrap.querySelector("#rm-et-sub").value,
                estimated_minutes: Number(wrap.querySelector("#rm-et-min").value) || 60,
                priority: wrap.querySelector("#rm-et-prio").value,
                scheduled_date: wrap.querySelector("#rm-et-date").value || undefined,
              });
              close();
              render();
            };
          },
        );
      };
    });

    $("#rm-add-topic-btn").onclick = () => {
      showModal(
        "Add New Topic",
        `
          <div style="display:flex;flex-direction:column;gap:10px;">
            <div class="rm-field"><label>Subject</label>
              <select class="rm-select" id="rm-nt-subj">
                ${subjects.map((s) => `<option value="${s.id}">${esc(s.subject_name)}</option>`).join("")}
              </select>
            </div>
            <div class="rm-field"><label>Topic Name</label><input class="rm-input" id="rm-nt-name" /></div>
            <div class="rm-field"><label>Subtopics</label><input class="rm-input" id="rm-nt-sub" /></div>
            <div class="rm-grid rm-grid-2">
              <div class="rm-field"><label>Minutes</label><input type="number" class="rm-input" id="rm-nt-min" value="60" /></div>
              <div class="rm-field"><label>Scheduled Date (optional)</label><input type="date" class="rm-input" id="rm-nt-date" value="${localToday()}" /></div>
            </div>
            <button class="rm-btn rm-btn-primary" id="rm-nt-save">Add Topic</button>
          </div>
        `,
        (wrap, close) => {
          wrap.querySelector("#rm-nt-save").onclick = async () => {
            const subjId = wrap.querySelector("#rm-nt-subj").value;
            const name = wrap.querySelector("#rm-nt-name").value.trim();
            if (!subjId || !name) return;
            await api(`/api/roadmaps/${rm.id}/topics`, "POST", {
              subject_id: Number(subjId),
              topic_name: name,
              subtopics: wrap.querySelector("#rm-nt-sub").value,
              estimated_minutes: Number(wrap.querySelector("#rm-nt-min").value) || 60,
              scheduled_date: wrap.querySelector("#rm-nt-date").value,
            });
            close();
            render();
          };
        },
      );
    };
  }

  async function renderRevisions(el) {
    const rm = getActiveRoadmap();
    if (!rm) return renderDashboard(el);
    const revs = await api(`/api/roadmaps/${rm.id}/revisions`);
    const filtered = revs.filter((r) => {
      if (state.revFilter === "pending") return r.status === "pending" && !r.is_overdue;
      if (state.revFilter === "overdue") return r.is_overdue;
      if (state.revFilter === "completed") return r.status === "completed";
      return true;
    });

    el.innerHTML = `
      <div class="rm-card">
        <div class="rm-card-header" style="flex-wrap:wrap;">
          <h3 class="rm-card-title">Spaced Repetition Revision Planner</h3>
          <div class="rm-task-actions">
            ${["all", "pending", "overdue", "completed"]
              .map((f) => `<button class="rm-btn rm-btn-sm ${state.revFilter === f ? "rm-btn-primary" : ""} rm-rev-f" data-f="${f}">${f}</button>`)
              .join("")}
          </div>
        </div>
        <div class="rm-table-wrap">
          <table class="rm-table">
            <thead><tr><th>Topic</th><th>Subject</th><th>Rev #</th><th>Scheduled</th><th>Status</th><th>Actions</th></tr></thead>
            <tbody>
              ${
                filtered.length
                  ? filtered
                      .map((r) => {
                        const st = r.is_overdue ? "overdue" : r.status;
                        return `
                      <tr>
                        <td><b>${esc(r.topic_name)}</b></td>
                        <td>${esc(r.subject_name)}</td>
                        <td>#${r.revision_number}</td>
                        <td>${esc(r.scheduled_date)}</td>
                        <td><span class="rm-badge rm-badge-${st}">${st}</span></td>
                        <td>
                          <div class="rm-task-actions">
                            ${r.status !== "completed" ? `<button class="rm-btn rm-btn-sm rm-btn-primary rm-r-done" data-id="${r.id}">✓ Done</button>` : ""}
                            <button class="rm-btn rm-btn-sm rm-r-resched" data-id="${r.id}" data-date="${r.scheduled_date}">📅 Reschedule</button>
                          </div>
                        </td>
                      </tr>`;
                      })
                      .join("")
                  : `<tr><td colspan="6" class="rm-kpi-label">No revisions yet. Complete any study topic to auto-schedule its 1/3/7/15/30-day revisions.</td></tr>`
              }
            </tbody>
          </table>
        </div>
      </div>
    `;

    el.querySelectorAll(".rm-rev-f").forEach((b) => {
      b.onclick = () => { state.revFilter = b.dataset.f; render(); };
    });
    el.querySelectorAll(".rm-r-done").forEach((b) => {
      b.onclick = async () => {
        await api(`/api/revisions/${b.dataset.id}/status`, "PATCH", { status: "completed" });
        render();
      };
    });
    el.querySelectorAll(".rm-r-resched").forEach((b) => {
      b.onclick = () => {
        showModal(
          "Reschedule Revision",
          `<div class="rm-field" style="margin-bottom:12px;"><label>New Date</label><input type="date" class="rm-input" id="rm-rr-d" value="${b.dataset.date}" /></div><button class="rm-btn rm-btn-primary" id="rm-rr-save">Save</button>`,
          (wrap, close) => {
            wrap.querySelector("#rm-rr-save").onclick = async () => {
              await api(`/api/revisions/${b.dataset.id}/reschedule`, "POST", { scheduled_date: wrap.querySelector("#rm-rr-d").value });
              close();
              render();
            };
          },
        );
      };
    });
  }

  async function renderMockTests(el) {
    const rm = getActiveRoadmap();
    if (!rm) return renderDashboard(el);
    const [tests, subjects, analytics] = await Promise.all([
      api(`/api/roadmaps/${rm.id}/tests`),
      api(`/api/roadmaps/${rm.id}/subjects`),
      api(`/api/roadmaps/${rm.id}/analytics`),
    ]);

    el.innerHTML = `
      <div class="rm-grid rm-grid-2" style="margin-bottom:16px;">
        <div class="rm-card">
          <div class="rm-card-header"><h3 class="rm-card-title">Add / Schedule Mock Test</h3></div>
          <div class="rm-grid rm-grid-2" style="gap:10px;">
            <div class="rm-field" style="grid-column:1 / -1;"><label>Test Name</label><input class="rm-input" id="rm-mt-name" placeholder="e.g. Week 1 Technical Test" /></div>
            <div class="rm-field"><label>Type</label>
              <select class="rm-select" id="rm-mt-type">
                <option value="weekly">Weekly Test</option>
                <option value="subject">Subject-wise Test</option>
                <option value="full_mock">Full Syllabus Mock</option>
              </select>
            </div>
            <div class="rm-field"><label>Subject (optional)</label>
              <select class="rm-select" id="rm-mt-subj">
                <option value="">All / General</option>
                ${subjects.map((s) => `<option value="${s.id}">${esc(s.subject_name)}</option>`).join("")}
              </select>
            </div>
            <div class="rm-field"><label>Test Date</label><input type="date" class="rm-input" id="rm-mt-date" value="${localToday()}" /></div>
            <div class="rm-field"><label>Total Marks</label><input type="number" class="rm-input" id="rm-mt-total" value="100" /></div>
            <div class="rm-field"><label>Obtained Marks (leave blank if upcoming)</label><input type="number" class="rm-input" id="rm-mt-obt" placeholder="e.g. 72" /></div>
            <div class="rm-field"><label>Remarks</label><input class="rm-input" id="rm-mt-rem" placeholder="Notes on weak areas" /></div>
          </div>
          <button class="rm-btn rm-btn-primary" id="rm-mt-add" style="margin-top:12px;">＋ Save Test</button>
        </div>

        <div class="rm-card">
          <div class="rm-card-header"><h3 class="rm-card-title">Performance Insights</h3></div>
          <div class="rm-kpi-value">${analytics.improvement_pct >= 0 ? "+" : ""}${analytics.improvement_pct}%</div>
          <div class="rm-kpi-label" style="margin-bottom:12px;">Score trend from first to latest test</div>
          <div class="rm-kpi-label" style="margin-bottom:6px;">Weak Subjects (&lt; 50% syllabus progress)</div>
          ${
            analytics.weak_subjects.length
              ? analytics.weak_subjects.map((w) => `<span class="rm-badge rm-badge-overdue" style="margin:2px;">${esc(w.subject_name)} (${w.percentage}%)</span>`).join("")
              : `<div class="rm-kpi-label">No weak subjects flagged.</div>`
          }
        </div>
      </div>

      <div class="rm-card">
        <div class="rm-card-header"><h3 class="rm-card-title">Test History</h3></div>
        <div class="rm-table-wrap">
          <table class="rm-table">
            <thead><tr><th>Test</th><th>Type</th><th>Subject</th><th>Date</th><th>Score</th><th>%</th><th>Actions</th></tr></thead>
            <tbody>
              ${
                tests.length
                  ? tests
                      .map(
                        (t) => `
                    <tr>
                      <td><b>${esc(t.test_name)}</b><div class="rm-kpi-label">${esc(t.remarks || "")}</div></td>
                      <td>${esc(t.test_type)}</td>
                      <td>${esc(t.subject_name || "Full Syllabus")}</td>
                      <td>${esc(t.test_date)}</td>
                      <td>${t.obtained_marks !== null ? `${t.obtained_marks} / ${t.total_marks}` : "Pending"}</td>
                      <td>${t.percentage !== null ? `<b>${t.percentage}%</b>` : "-"}</td>
                      <td>
                        <div class="rm-task-actions">
                          <button class="rm-btn rm-btn-sm rm-mt-score" data-id="${t.id}" data-obt="${t.obtained_marks ?? ""}" data-tot="${t.total_marks}">Enter Score</button>
                          <button class="rm-btn rm-btn-sm rm-btn-danger rm-mt-del" data-id="${t.id}">✕</button>
                        </div>
                      </td>
                    </tr>`,
                      )
                      .join("")
                  : `<tr><td colspan="7" class="rm-kpi-label">No mock tests added yet.</td></tr>`
              }
            </tbody>
          </table>
        </div>
      </div>
    `;

    $("#rm-mt-add").onclick = async () => {
      const name = $("#rm-mt-name").value.trim();
      if (!name) return;
      await api(`/api/roadmaps/${rm.id}/tests`, "POST", {
        test_name: name,
        test_type: $("#rm-mt-type").value,
        subject_id: $("#rm-mt-subj").value ? Number($("#rm-mt-subj").value) : null,
        test_date: $("#rm-mt-date").value,
        total_marks: Number($("#rm-mt-total").value) || 100,
        obtained_marks: $("#rm-mt-obt").value === "" ? null : Number($("#rm-mt-obt").value),
        remarks: $("#rm-mt-rem").value,
      });
      render();
    };
    el.querySelectorAll(".rm-mt-del").forEach((b) => {
      b.onclick = async () => { await api(`/api/tests/${b.dataset.id}`, "DELETE"); render(); };
    });
    el.querySelectorAll(".rm-mt-score").forEach((b) => {
      b.onclick = () => {
        showModal(
          "Update Test Score",
          `<div class="rm-grid rm-grid-2" style="margin-bottom:12px;">
            <div class="rm-field"><label>Obtained Marks</label><input type="number" class="rm-input" id="rm-sc-obt" value="${esc(b.dataset.obt)}" /></div>
            <div class="rm-field"><label>Total Marks</label><input type="number" class="rm-input" id="rm-sc-tot" value="${esc(b.dataset.tot)}" /></div>
          </div><button class="rm-btn rm-btn-primary" id="rm-sc-save">Save Score</button>`,
          (wrap, close) => {
            wrap.querySelector("#rm-sc-save").onclick = async () => {
              await api(`/api/tests/${b.dataset.id}`, "PUT", {
                obtained_marks: Number(wrap.querySelector("#rm-sc-obt").value),
                total_marks: Number(wrap.querySelector("#rm-sc-tot").value) || 100,
              });
              close();
              render();
            };
          },
        );
      };
    });
  }

  async function renderAnalytics(el) {
    const rm = getActiveRoadmap();
    if (!rm) return renderDashboard(el);
    const a = await api(`/api/roadmaps/${rm.id}/analytics`);

    el.innerHTML = `
      <div class="rm-grid rm-grid-4" style="margin-bottom:16px;">
        <div class="rm-card"><div class="rm-kpi-label">Total Subjects</div><div class="rm-kpi-value">${a.total_subjects}</div></div>
        <div class="rm-card"><div class="rm-kpi-label">Topics Completed</div><div class="rm-kpi-value">${a.completed_topics} / ${a.total_topics}</div><div class="rm-kpi-label">${a.overall_percentage}% overall</div></div>
        <div class="rm-card"><div class="rm-kpi-label">Overdue Topics</div><div class="rm-kpi-value">${a.overdue_topics}</div><div class="rm-kpi-label">Pending: ${a.pending_topics}</div></div>
        <div class="rm-card"><div class="rm-kpi-label">Total Study Hours</div><div class="rm-kpi-value">${a.total_study_hours}h</div><div class="rm-kpi-label">Avg/day: ${a.avg_daily_minutes}m</div></div>
      </div>

      <div class="rm-grid rm-grid-2">
        <div class="rm-card">
          <div class="rm-card-header"><h3 class="rm-card-title">Subject-wise Completion</h3><span class="rm-kpi-label">Weekly: ${a.weekly_completion_pct}%</span></div>
          ${a.subject_progress.map((s) => `
            <div style="margin-bottom:12px;">
              <div style="display:flex;justify-content:space-between;font-size:13px;font-weight:600;margin-bottom:4px;">
                <span>${esc(s.subject_name)}</span>
                <span>${s.completed}/${s.total} (${s.percentage}%)</span>
              </div>
              <div class="rm-progress-track"><div class="rm-progress-fill" style="width:${s.percentage}%"></div></div>
            </div>`).join("") || `<div class="rm-kpi-label">No subjects yet.</div>`}
        </div>

        <div class="rm-card">
          <div class="rm-card-header"><h3 class="rm-card-title">Revision & Test Summary</h3></div>
          <div style="display:flex;flex-direction:column;gap:8px;font-size:13.5px;">
            <div>✅ Completed Revisions: <b>${a.completed_revisions}</b></div>
            <div>📅 Upcoming Revisions: <b>${a.upcoming_revisions}</b></div>
            <div>⚠️ Overdue Revisions: <b>${a.overdue_revisions}</b></div>
            <div>📈 Test Score Improvement: <b>${a.improvement_pct >= 0 ? "+" : ""}${a.improvement_pct}%</b></div>
          </div>
          <div style="margin-top:14px;">
            ${a.test_history.map((t) => `
              <div style="margin-bottom:8px;">
                <div style="display:flex;justify-content:space-between;font-size:12px;"><span>${esc(t.test_name)}</span><b>${t.percentage}%</b></div>
                <div class="rm-progress-track"><div class="rm-progress-fill" style="width:${t.percentage}%"></div></div>
              </div>`).join("")}
          </div>
        </div>
      </div>
    `;
  }

  function renderSettings(el) {
    const rm = getActiveRoadmap();
    if (!rm) return renderDashboard(el);
    let dist = { core: 120, general: 45, revision: 15 };
    try { dist = JSON.parse(state.activeRoadmap?.time_distribution || "{}") || dist; } catch {}

    el.innerHTML = `
      <div class="rm-card" style="max-width:720px;">
        <div class="rm-card-header"><h3 class="rm-card-title">Roadmap Settings</h3></div>
        <div id="rm-set-msg"></div>
        <div class="rm-grid rm-grid-2" style="gap:12px;">
          <div class="rm-field" style="grid-column:1 / -1;"><label>Roadmap Name</label><input class="rm-input" id="rm-s-name" value="${esc(rm.name)}" /></div>
          <div class="rm-field"><label>Daily Study Minutes</label><input type="number" class="rm-input" id="rm-s-mins" value="${rm.daily_study_minutes}" /></div>
          <div class="rm-field"><label>Revision Intervals</label><input class="rm-input" id="rm-s-rev" value="${esc(rm.revision_intervals)}" /></div>
          <div class="rm-field"><label>Core / Technical Minutes</label><input type="number" class="rm-input" id="rm-s-core" value="${dist.core || 120}" /></div>
          <div class="rm-field"><label>General Subjects Minutes</label><input type="number" class="rm-input" id="rm-s-gen" value="${dist.general || 45}" /></div>
          <div class="rm-field"><label>Daily Revision Minutes</label><input type="number" class="rm-input" id="rm-s-revmin" value="${dist.revision || 15}" /></div>
        </div>
        <div class="rm-task-actions" style="margin-top:16px;">
          <button class="rm-btn rm-btn-primary" id="rm-s-save">Save Settings</button>
          <button class="rm-btn" id="rm-s-notif">🔔 Enable Browser Reminders</button>
          <button class="rm-btn rm-btn-danger" id="rm-s-del">Delete Roadmap</button>
        </div>
      </div>
    `;

    $("#rm-s-save").onclick = async () => {
      await api(`/api/roadmaps/${rm.id}`, "PUT", {
        name: $("#rm-s-name").value.trim(),
        daily_study_minutes: Number($("#rm-s-mins").value) || 180,
        revision_intervals: $("#rm-s-rev").value.trim(),
        time_distribution: {
          core: Number($("#rm-s-core").value) || 0,
          general: Number($("#rm-s-gen").value) || 0,
          revision: Number($("#rm-s-revmin").value) || 0,
        },
      });
      await loadRoadmaps();
      $("#rm-set-msg").innerHTML = `<div class="rm-alert rm-alert-ok">Settings saved!</div>`;
    };
    $("#rm-s-notif").onclick = async () => {
      if (!("Notification" in window)) return alert("Browser notifications are not supported.");
      const perm = await Notification.requestPermission();
      if (perm === "granted") new Notification("NoteFlow Reminders Enabled", { body: "You will receive study reminders." });
    };
    $("#rm-s-del").onclick = async () => {
      if (!confirm(`Delete roadmap "${rm.name}" and all its tasks/tests?`)) return;
      await api(`/api/roadmaps/${rm.id}`, "DELETE");
      state.activeId = null;
      await loadRoadmaps();
      setNavActive("dashboard");
      render();
    };
  }

  async function render() {
    const content = $("#rm-content");
    const titleEl = $("#rm-topbar-title");
    if (!content) return;
    const titles = {
      dashboard: "Study Roadmap Dashboard",
      upload: "Upload Syllabus PDF",
      create: "Create & Generate Roadmap",
      daily: "Daily Study Plan",
      calendar: "Study Calendar",
      topics: "All Topics",
      revisions: "Revision Planner",
      tests: "Mock Tests & Scores",
      analytics: "Progress Analytics",
      settings: "Roadmap Settings",
    };
    if (titleEl) titleEl.textContent = titles[state.view] || "Study Roadmap";

    try {
      if (state.view === "dashboard") await renderDashboard(content);
      else if (state.view === "upload") renderUploadSyllabus(content);
      else if (state.view === "create") renderCreateRoadmap(content);
      else if (state.view === "daily") await renderDailyPlan(content);
      else if (state.view === "calendar") await renderCalendar(content);
      else if (state.view === "topics") await renderAllTopics(content);
      else if (state.view === "revisions") await renderRevisions(content);
      else if (state.view === "tests") await renderMockTests(content);
      else if (state.view === "analytics") await renderAnalytics(content);
      else if (state.view === "settings") renderSettings(content);
    } catch (err) {
      content.innerHTML = `<div class="rm-alert rm-alert-err">Error: ${esc(err.message)}</div>`;
    }
  }

  function init() {
    document.querySelectorAll(".rm-nav-btn").forEach((btn) => {
      btn.onclick = () => {
        setNavActive(btn.dataset.view);
        render();
      };
    });
    const sel = $("#rm-active-select");
    if (sel) {
      sel.onchange = async () => {
        state.activeId = Number(sel.value) || null;
        if (state.activeId) {
          localStorage.setItem("noteflow_active_roadmap", String(state.activeId));
          state.activeRoadmap = await api(`/api/roadmaps/${state.activeId}`);
        }
        render();
      };
    }
    const togSide = $("#rm-toggle-sidebar");
    if (togSide) {
      togSide.onclick = () => document.body.classList.toggle("sidebar-collapsed");
    }
  }

  window.StudyRoadmap = {
    async open() {
      init();
      await loadRoadmaps();
      await render();
    },
  };
})();
