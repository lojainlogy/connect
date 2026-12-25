
// Doctor dashboard: overview, queue, three-panel review workspace.
import { h, icon, get, post, state, field, pageHead, toast, showError, modal, confirmDialog, fmtDate, fmtDateTime, empty, clear, onLeave } from "./core.js";
import { statusBadge, timeline, aiLive, messagesPanel, casesList, notificationsPage, profilePage, doctorDirectory } from "./shared.js";
import { createViewer } from "./viewer.js";

export async function dashboard() {
  const st = await get("/api/doctor/stats");
  const stat = (v, l, href) => h(href ? "a" : "div", { class: "card stat", href, style: { textDecoration: "none" } }, h("b", null, v), h("span", null, l));
  const root = h("div", null, pageHead(`Welcome, ${state.user.profile.full_name}`, [["Dashboard"]], h("a", { class: "btn primary", href: "#/queue" }, "Open case queue")));

  root.append(h("div", { class: "grid g4" },
    stat(st.total, "Total cases", "#/queue"),
    stat(st.new, "New cases", "#/queue"),
    stat(st.pending_review, "Pending reviews", "#/queue"),
    stat(st.under_review, "Currently under review", "#/queue"),
    stat(st.completed, "Completed / report ready", "#/queue"),
    stat(st.priority_flagged, "Flagged by you as priority", "#/queue")
  ));

  if (st.ai_priority_experimental) {
    root.append(h("div", { class: "alert a-warn", style: { marginTop: "1rem" } },
      `${st.ai_priority_experimental} case(s) carry an experimental AI "Priority Review" label. This is a research output, not a clinical triage decision. Use your own judgment.`
    ));
  }

  const act = h("div", { class: "card", style: { marginTop: "1rem" } }, h("h3", null, "Recent activity"));

  if (!st.recent.length) {
    act.append(empty("No activity yet. Cases sent to you will appear here.", "folder"));
  } else {
    act.append(h("ul", { class: "timeline" },
      st.recent.map((e) => h("li", null,
        h("a", { class: "mono", href: `#/review/${e.case_id}` }, e.case_code),
        " · ",
        e.detail || e.event,
        h("div", { class: "muted small" }, fmtDateTime(e.created_at))
      ))
    ));
  }

  root.append(act);
  return root;
}

export const queue = () => h("div", null,
  pageHead("Case queue", [["Dashboard", "#/dashboard"], ["Case queue"]], null,
    "Experimental AI labels are not clinically validated. Review cases using your own professional judgment."),
  casesList({ role: "doctor", extraFilters: true, pageSize: 15 })
);

export const priorityCases = () => h("div", null,
  pageHead("Priority review", [["Dashboard", "#/dashboard"], ["Priority review"]], null,
    "Cases explicitly flagged by you. This is a workflow marker, not an automated medical urgency decision."),
  h("div", { class: "alert a-info", style: { marginBottom: "1rem" } },
    "Priority flags are set and cleared by the assigned physician. AI urgency classification is unavailable until a trained and evaluated model is connected."
  ),
  casesList({ role: "doctor", extraFilters: true, pageSize: 15, priorityOnly: true })
);

export const notifications = async () => h("div", null,
  pageHead("Notifications", [["Dashboard", "#/dashboard"], ["Notifications"]]),
  await notificationsPage("doctor")
);

export const profile = async () => h("div", null,
  pageHead("Profile", [["Dashboard", "#/dashboard"], ["Profile"]]),
  await profilePage()
);

export async function review(id) {
  let c;

  try {
    c = await get(`/api/cases/${id}`);
  } catch (e) {
    return h("div", { class: "alert a-err" }, e.message);
  }

  const root = h("div");
  const body = h("div");
  root.append(body);

  let viewer = null;
  let historyRows = [];
  let historyError = "";

  async function loadHistory() {
    try {
      const result = await get(`/api/doctor/cases/${id}/history`);
      historyRows = result.history || [];
      historyError = "";
    } catch (e) {
      historyRows = [];
      historyError = e.message;
    }
  }

  function draw() {
    clear(body);

    const startBtn = ["awaiting_doctor", "ai_completed", "processing_failed", "uploaded", "processing"].includes(c.status)
      ? h("button", {
          class: "btn teal",
          onclick: async () => {
            try {
              await post(`/api/doctor/cases/${id}/start`);
              toast("Review started", "ok");
              await reload();
            } catch (e) {
              showError(e);
            }
          }
        }, icon("eye"), "Start review")
      : null;

    body.append(pageHead(
      c.title,
      [["Dashboard", "#/dashboard"], ["Case queue", "#/queue"], [c.case_code]],
      [
        statusBadge(c.status),
        startBtn,
        h("button", {
          class: "btn sm" + (c.priority ? " danger" : ""),
          onclick: async () => {
            try {
              await post(`/api/doctor/cases/${id}/priority`, { priority: !c.priority });
              await reload();
            } catch (e) {
              showError(e);
            }
          }
        }, icon("flag"), c.priority ? "Unflag priority" : "Flag priority"),
        h("button", { class: "btn sm", onclick: refer }, "Refer")
      ],
      h("span", null,
        h("span", { class: "mono" }, c.case_code),
        " · patient ",
        h("span", { class: "mono" }, c.patient.patient_code),
        " · submitted ",
        fmtDate(c.submitted_at)
      )
    ));

    // LEFT: patient + case information
    const left = h("div", { class: "side col" });

    left.append(h("div", { class: "card" },
      h("h3", null, "Patient and case"),
      h("dl", { class: "kv" },
        h("dt", null, "Case ID"),
        h("dd", { class: "mono" }, c.case_code),
        h("dt", null, "Patient"),
        h("dd", null,
          `${c.patient.patient_code}${c.patient.sex ? " · " + c.patient.sex : ""}${c.patient.dob ? " · DOB " + c.patient.dob : ""}`
        ),
        h("dt", null, "Specialty"),
        h("dd", null, c.specialty || "—"),
        h("dt", null, "Modality"),
        h("dd", null, c.modality || "—"),
        h("dt", null, "Exam date"),
        h("dd", null, fmtDate(c.imaging_date)),
        h("dt", null, "Symptoms"),
        h("dd", null, c.symptoms || "—"),
        h("dt", null, "History"),
        h("dd", null, c.history || "—"),
        h("dt", null, "Notes"),
        h("dd", null, c.notes || "—")
      )
    ));

    const fl = h("div", { class: "card" }, h("h3", null, "Uploaded documents"));

    c.files.forEach((f) => {
      fl.append(h("div", {
        class: "row",
        style: { marginBottom: ".3rem", cursor: "pointer" },
        onclick: () => viewer && viewer.select(f.id)
      },
        icon("file"),
        h("span", { class: "small", style: { wordBreak: "break-all" } }, f.name),
        h("span", { class: "badge" }, f.kind)
      ));
    });

    // PATIENT MEDICAL HISTORY
    const historyCard = h("div", { class: "card" },
      h("h3", null, "Patient Medical History")
    );

    if (historyError) {
      historyCard.append(h("div", { class: "alert a-err" }, historyError));
    } else if (!historyRows.length) {
      historyCard.append(empty("No medical history records yet.", "folder"));
    } else {
      historyRows.forEach((entry) => {
        const item = h("div", {
          class: "card",
          style: { marginBottom: ".6rem" }
        },
          h("b", null, entry.entry_type),
          h("p", null, entry.description),
          h("div", { class: "muted small" },
            `Date: ${entry.recorded_date || "Not specified"} · Source: ${entry.source_type} · Status: ${entry.verification_status}`
          )
        );

        if (c.status !== "completed") {
          item.append(h("div", { class: "row" },
            h("button", {
              class: "btn sm teal",
              disabled: entry.verification_status === "verified",
              onclick: async () => {
                try {
                  await post(`/api/doctor/cases/${id}/history/${entry.id}/review`, {
                    action: "verified"
                  });
                  await loadHistory();
                  draw();
                  toast("History entry reviewed", "ok");
                } catch (e) {
                  showError(e);
                }
              }
            }, "Verify"),

            h("button", {
              class: "btn sm danger",
              disabled: entry.verification_status === "disputed",
              onclick: async () => {
                try {
                  await post(`/api/doctor/cases/${id}/history/${entry.id}/review`, {
                    action: "disputed"
                  });
                  await loadHistory();
                  draw();
                  toast("History entry marked for clarification", "ok");
                } catch (e) {
                  showError(e);
                }
              }
            }, "Dispute")
          ));
        }

        historyCard.append(item);
      });
    }

    left.append(
      fl,
      historyCard,
      h("div", { class: "card" },
        h("h3", null, "Timeline"),
        timeline(c.timeline)
      )
    );

    // CENTER: viewer + messages
    const center = h("div", { class: "col" });
    viewer = createViewer(c.files);
    center.append(viewer);
    center.append(h("div", { class: "card" },
      h("h3", null, "Messages with patient"),
      messagesPanel(id, { canWrite: c.status !== "completed" })
    ));

    // RIGHT: AI + assessment
    const right = h("div", { class: "side col" },
      h("div", { class: "card" },
        h("h3", null, "AI analysis"),
        aiLive(id, c.ai)
      ),
      assessmentCard()
    );

    body.append(h("div", { class: "ws" }, left, center, right));
  }

  function assessmentCard() {
    const a = c.assessment || {};
    const locked = !["under_review", "info_requested", "report_ready"].includes(c.status);

    const ta = (v, ph, rows = 3) => h("textarea", {
      value: v || "",
      placeholder: ph,
      style: { minHeight: rows * 24 + "px" },
      disabled: locked || c.status === "completed"
    });

    const f = {
      findings: ta(a.findings, "Your independent findings", 4),
      assessment: ta(a.assessment, "Your assessment", 3),
      recommendations: ta(a.recommendations, "Recommendations"),
      additional_requests: ta(a.additional_requests, "Additional examination requests", 2),
      followup: ta(a.followup, "Follow-up instructions", 2),
      report_text: ta(a.report_text, "Additional report text", 3),
      ai_review_note: ta(a.ai_review_note, "Note on AI findings (optional)", 2)
    };

    const aiReview = h("select", { disabled: locked },
      [["not_reviewed", "Not reviewed"],
       ["confirmed", "Confirm AI findings"],
       ["rejected", "Reject AI findings"],
       ["modified", "Modify AI findings (explain below)"]]
        .map(([v, l]) => h("option", {
          value: v,
          selected: (a.ai_review || "not_reviewed") === v
        }, l))
    );

    const collect = (action) => ({
      action,
      ai_review: aiReview.value,
      ...Object.fromEntries(Object.entries(f).map(([k, el]) => [k, el.value]))
    });

    const run = (fn, msg) => async () => {
      try {
        await fn();
        if (msg) toast(msg, "ok");
        await reload();
      } catch (e) {
        showError(e);
      }
    };

    const card = h("div", { class: "card" },
      h("h3", null, "Doctor assessment"),
      h("div", { class: "docbox" },
        h("span", { class: "tag" }, "Physician · stored separately from AI output"),
        locked ? h("div", { class: "alert a-info small" },
          "Start the review to write your assessment."
        ) : null,
        field("Findings", f.findings),
        field("Assessment", f.assessment),
        field("Recommendations", f.recommendations),
        field("Additional examination requests", f.additional_requests, { optional: true }),
        field("Follow-up instructions", f.followup, { optional: true }),
        field("Report text", f.report_text, { optional: true }),
        field("Your review of the AI output", aiReview, {
          hint: "Required before confirming when a model produced output."
        }),
        field("AI review note", f.ai_review_note, { optional: true })
      )
    );

    const acts = h("div", { class: "col" });

    if (!locked && c.status !== "completed") {
      acts.append(
        h("div", { class: "row" },
          h("button", {
            class: "btn",
            onclick: run(() => post(`/api/doctor/cases/${id}/assessment`, collect("draft")), "Draft saved")
          }, "Save draft"),
          h("button", {
            class: "btn teal",
            onclick: run(() => post(`/api/doctor/cases/${id}/assessment`, collect("confirm")), "Assessment confirmed")
          }, icon("check"), "Confirm assessment")
        ),

        h("div", { class: "row" },
          h("button", {
            class: "btn",
            disabled: c.status !== "under_review",
            onclick: requestInfo
          }, "Request information"),
          h("button", {
            class: "btn",
            onclick: run(async () => {
              await post(`/api/doctor/cases/${id}/assessment`, collect(a.status === "final" ? "confirm" : "draft"));
              await post(`/api/doctor/cases/${id}/report`, { action: "generate" });
              previewReport();
            })
          }, "Generate report")
        ),

        c.report ? h("div", { class: "row" },
          h("a", {
            class: "btn sm",
            target: "_blank",
            href: `/api/cases/${id}/report.pdf`
          }, icon("download"), `Report PDF (${c.report.status})`)
        ) : null,

        h("div", { class: "row" },
          c.report && c.report.status !== "published"
            ? h("button", {
                class: "btn primary",
                disabled: a.status !== "final",
                title: a.status !== "final" ? "Confirm your assessment first" : "",
                onclick: async () => {
                  if (await confirmDialog(
                    "Publish report",
                    "Publish this report to the patient's dashboard? This cannot be undone.",
                    "Publish"
                  )) {
                    run(() => post(`/api/doctor/cases/${id}/report`, {
                      action: "publish"
                    }), "Report published")();
                  }
                }
              }, "Publish to patient")
            : null,

          c.report && c.report.status === "published" && c.status === "report_ready"
            ? h("button", {
                class: "btn primary",
                onclick: async () => {
                  if (await confirmDialog(
                    "Complete case",
                    "Mark this case as completed? Messaging will close.",
                    "Complete"
                  )) {
                    run(() => post(`/api/doctor/cases/${id}/complete`), "Case completed")();
                  }
                }
              }, "Complete case")
            : null
        )
      );
    }

    card.append(acts);
    return card;
  }

  function previewReport() {
    modal("Report preview",
      h("iframe", {
        class: "pdfview",
        src: `/api/cases/${id}/report.pdf`,
        title: "Report preview"
      }),
      { wide: true }
    );
  }

  function requestInfo() {
    const t = h("textarea", {
      placeholder: "What additional information or images do you need from the patient?"
    });

    const m = modal("Request additional information",
      h("div", null,
        t,
        h("div", {
          class: "row",
          style: { marginTop: ".6rem", justifyContent: "flex-end" }
        },
          h("button", {
            class: "btn primary",
            onclick: async () => {
              try {
                await post(`/api/doctor/cases/${id}/request-information`, {
                  message: t.value
                });
                m.close();
                toast("Request sent", "ok");
                await reload();
              } catch (e) {
                showError(e);
              }
            }
          }, "Send request")
        )
      )
    );
  }

  async function refer() {
    let m;

    const dir = await doctorDirectory({
      onSelect: async (d) => {
        if (await confirmDialog(
          "Refer case",
          `Refer this case to ${d.full_name}? You will lose access to it.`,
          "Refer"
        )) {
          try {
            await post(`/api/doctor/cases/${id}/refer`, { doctor_id: d.id });
            if (m) m.close();
            toast("Case referred", "ok");
            location.hash = "#/queue";
          } catch (e) {
            showError(e);
          }
        }
      }
    });

    m = modal("Refer to another doctor", dir, { wide: true });
  }

  async function reload() {
    c = await get(`/api/cases/${id}`);
    await loadHistory();
    draw();
  }

  await loadHistory();
  draw();

  const t = setInterval(async () => {
    try {
      const s = await get(`/api/cases/${id}/status`);
      if (s.status !== c.status) await reload();
    } catch { /* */ }
  }, 6000);

  onLeave(() => clearInterval(t));
  return root;
}
