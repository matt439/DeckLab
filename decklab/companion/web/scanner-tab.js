/* Tab 2 — Precision Scanner -> ManaBox CSV: webcam viewfinder, upload/tap-to-capture, Phone QR, review table. */
"use strict";

(() => {
  const { el, api, toast, openPrintingPicker } = window.DeckLab;

  const CONDITIONS = [
    ["near_mint", "NM"],
    ["lightly_played", "LP"],
    ["moderately_played", "MP"],
    ["heavily_played", "HP"],
    ["damaged", "DMG"],
    ["mint", "Mint"],
  ];

  const ui = {
    batches: [],
    batchId: null,
    batch: null,
    lan: null,
    qrOpen: false,
    stream: null,
    busy: false,
    manualQuery: "",
    manualResults: [],
  };

  function root() { return document.getElementById("view-scanner"); }

  async function loadBatches() {
    try {
      const res = await api("/api/scan/batches?ensure=1");
      ui.batches = res.batches || [];
      if (!ui.batchId || !ui.batches.some((b) => b.id === ui.batchId)) {
        ui.batchId = ui.batches[0]?.id || null;
      }
      if (ui.batchId) {
        const detail = await api(`/api/scan/batches/${encodeURIComponent(ui.batchId)}`);
        ui.batch = detail.batch;
      } else {
        ui.batch = null;
      }
      render();
    } catch (err) {
      toast(err.message, { error: true });
    }
  }

  async function loadLanQr() {
    try {
      ui.lan = await api("/api/lan");
      renderQrPanel();
    } catch (err) {
      toast(err.message, { error: true });
    }
  }

  function stopCamera() {
    if (ui.stream) {
      for (const track of ui.stream.getTracks()) track.stop();
      ui.stream = null;
    }
  }

  async function startCamera(videoEl) {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      toast("Live viewfinder requires localhost or HTTPS. Use Tap-to-Capture or Upload Photos instead.", { error: true });
      return;
    }
    try {
      stopCamera();
      ui.stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: "environment" }, width: { ideal: 1920 }, height: { ideal: 1080 } },
        audio: false,
      });
      videoEl.srcObject = ui.stream;
      await videoEl.play();
    } catch (err) {
      toast(`Camera unavailable: ${err.message}`, { error: true });
    }
  }

  async function uploadPhotoBlob(blob) {
    if (!ui.batchId) await loadBatches();
    if (!ui.batchId) return;
    ui.busy = true;
    const form = new FormData();
    form.append("photo", blob, "card.jpg");
    try {
      const res = await api(`/api/scan/batches/${encodeURIComponent(ui.batchId)}/scan`, {
        method: "POST",
        body: form,
      });
      const item = res.item;
      if (item?.name) {
        toast(`Scanned ${item.name}${item.set_code ? ` (${item.set_code.toUpperCase()} #${item.collector_number})` : ""}`);
      } else {
        toast("Photo added for review — pick card name or printing.", { error: true });
      }
      await loadBatches();
    } catch (err) {
      toast(err.message, { error: true });
    } finally {
      ui.busy = false;
    }
  }

  async function snapFromVideo(videoEl) {
    if (!ui.stream || !videoEl.videoWidth) {
      toast("Start the camera first.", { error: true });
      return;
    }
    const canvas = document.createElement("canvas");
    const scale = Math.min(1, 2000 / Math.max(videoEl.videoWidth, videoEl.videoHeight));
    canvas.width = Math.round(videoEl.videoWidth * scale);
    canvas.height = Math.round(videoEl.videoHeight * scale);
    canvas.getContext("2d").drawImage(videoEl, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.92));
    if (blob) await uploadPhotoBlob(blob);
  }

  async function handleFiles(fileList) {
    const files = [...(fileList || [])].filter((f) => /^image\/(jpeg|png)$/i.test(f.type) || /\.(jpe?g|png)$/i.test(f.name));
    if (!files.length) {
      toast("Choose JPEG or PNG card photos.", { error: true });
      return;
    }
    for (const file of files) {
      await uploadPhotoBlob(file);
    }
  }

  function renderQrPanel() {
    const slot = document.getElementById("dl-qr-slot");
    if (!slot) return;
    if (!ui.qrOpen) {
      slot.replaceChildren();
      return;
    }
    if (!ui.lan) {
      slot.replaceChildren(el("p", { class: "dl-muted", style: "margin-top:10px;" }, "Loading LAN QR code…"));
      return;
    }
    const lan = ui.lan;
    const svgWrap = el("div", { class: "dl-qr-svg" });
    svgWrap.innerHTML = lan.qr_svg || "";

    slot.replaceChildren(el("div", { class: "dl-qr-box" }, [
      svgWrap,
      el("div", { style: "flex:1; min-width:190px;" }, [
        el("div", { class: "dl-eyebrow" }, "Scan on your phone over Wi-Fi"),
        el("p", { style: "margin:4px 0 8px; font-family:var(--font-mono); font-size:0.82rem; word-break:break-all;" }, lan.active_url),
        !lan.lan_enabled ? el("div", { class: "dl-notice", style: "margin-bottom:8px;" }, [
          "LAN access is currently off (localhost only). ",
          el("button", {
            type: "button",
            class: "btn btn-sm btn-primary",
            style: "margin-left:6px;",
            onclick: async () => {
              await api("/api/settings", { method: "PATCH", json: { lan_enabled: true } });
              toast("LAN Phone Mode enabled.");
              await loadLanQr();
            },
          }, "Enable LAN Mode"),
        ]) : null,
        el("p", { class: "dl-muted", style: "margin:0; font-size:0.8rem;" },
          lan.scheme === "https"
            ? "HTTPS active: live browser viewfinder works directly on iOS & Android once you accept the local certificate."
            : "Over plain HTTP Wi-Fi, use the phone's Tap-to-Capture button (native camera). Enable local HTTPS in Setup & Add-ons for live browser viewfinder."),
      ]),
    ]));
  }

  function renderCapturePane() {
    const videoEl = el("video", { autoplay: true, playsinline: true, muted: true });
    if (ui.stream) videoEl.srcObject = ui.stream;

    const fileInput = el("input", {
      type: "file",
      accept: "image/jpeg,image/png",
      multiple: true,
      hidden: true,
      onchange: (e) => handleFiles(e.target.files),
    });

    const mobileCapture = el("input", {
      type: "file",
      accept: "image/*",
      capture: "environment",
      hidden: true,
      onchange: (e) => handleFiles(e.target.files),
    });

    const dropzone = el("div", {
      class: "dl-dropzone",
      onclick: () => fileInput.click(),
      ondragover: (e) => { e.preventDefault(); dropzone.classList.add("is-over"); },
      ondragleave: () => dropzone.classList.remove("is-over"),
      ondrop: (e) => {
        e.preventDefault();
        dropzone.classList.remove("is-over");
        handleFiles(e.dataTransfer?.files);
      },
    }, [
      el("strong", {}, "Drop card photos here or click to browse"),
      el("div", { class: "dl-muted", style: "margin-top:4px;" }, "JPEG or PNG up to 6 MiB • Multiple photos supported"),
    ]);

    // Quick manual add by card name
    const manualList = el("div", { style: "margin-top:6px; display:flex; flex-direction:column; gap:4px;" });
    let searchTimer = null;
    const manualInput = el("input", {
      type: "search",
      value: ui.manualQuery,
      placeholder: "Type card name to add manually…",
      style: "width:100%;",
      oninput: (e) => {
        ui.manualQuery = e.target.value;
        clearTimeout(searchTimer);
        if (ui.manualQuery.trim().length < 2) { manualList.replaceChildren(); return; }
        searchTimer = setTimeout(async () => {
          try {
            const res = await api(`/api/cards/search?q=${encodeURIComponent(ui.manualQuery)}&limit=6`);
            manualList.replaceChildren(...(res.results || []).map((c) => el("button", {
              type: "button",
              class: "btn btn-sm btn-quiet",
              style: "justify-content:space-between; width:100%;",
              onclick: () => openPrintingPicker(c.name, async (picked) => {
                await api(`/api/scan/batches/${encodeURIComponent(ui.batchId)}/items`, {
                  method: "POST",
                  json: {
                    name: picked.name,
                    set_code: picked.set_code,
                    set_name: picked.set_name,
                    collector_number: picked.collector_number,
                    scryfall_id: picked.scryfall_id,
                    finish: picked.finishes?.[0] || "nonfoil",
                    status: "confirmed",
                  },
                });
                ui.manualQuery = "";
                manualInput.value = "";
                manualList.replaceChildren();
                toast(`Added ${picked.name} (${picked.set_code.toUpperCase()} #${picked.collector_number})`);
                await loadBatches();
              }),
            }, [el("span", {}, c.name), el("span", { class: "dl-muted" }, "Pick printing →")])));
          } catch {
            // ignore search hiccups
          }
        }, 200);
      },
    });

    const panel = el("section", { class: "dl-panel" }, [
      el("div", { class: "dl-panel-head" }, [
        el("h2", {}, "Capture Card"),
        el("button", {
          type: "button",
          class: `btn btn-sm${ui.qrOpen ? " btn-accent" : ""}`,
          onclick: () => {
            ui.qrOpen = !ui.qrOpen;
            render();
            if (ui.qrOpen) loadLanQr();
          },
        }, "Phone on Wi-Fi (QR)"),
      ]),
      el("div", { class: "dl-viewfinder" }, [
        videoEl,
        el("div", { class: "dl-card-guide", "aria-hidden": "true" }),
      ]),
      el("div", { class: "dl-row", style: "margin-bottom:12px;" }, [
        el("button", {
          type: "button",
          class: "btn btn-sm",
          onclick: () => ui.stream ? (stopCamera(), render()) : startCamera(videoEl).then(render),
        }, ui.stream ? "Stop Camera" : "Start Webcam"),
        el("button", {
          type: "button",
          class: "btn btn-primary btn-sm",
          onclick: () => snapFromVideo(videoEl),
        }, "Snap Card"),
        el("button", {
          type: "button",
          class: "btn btn-sm btn-accent",
          onclick: () => mobileCapture.click(),
        }, "Phone Camera"),
      ]),
      fileInput,
      mobileCapture,
      dropzone,
      el("div", { id: "dl-qr-slot" }),
      el("div", { style: "margin-top:14px;" }, [
        el("div", { class: "dl-eyebrow", style: "margin-bottom:6px;" }, "Manual Fallback"),
        manualInput,
        manualList,
      ]),
    ]);
    setTimeout(renderQrPanel, 0);
    return panel;
  }

  function renderBatchPane() {
    const batch = ui.batch;
    const items = batch?.items || [];
    const totalCopies = items.reduce((sum, it) => sum + (it.quantity || 1), 0);
    const confirmed = items.filter((it) => it.status === "confirmed").length;
    const review = items.length - confirmed;

    const batchSel = el("select", {
      onchange: async (e) => {
        ui.batchId = e.target.value;
        await loadBatches();
      },
    }, ui.batches.map((b) => el("option", { value: b.id, selected: b.id === ui.batchId }, `${b.title} (${b.total_cards || 0})`)));

    const rows = items.map((item) => {
      const printingLabel = item.set_code
        ? `${item.set_code.toUpperCase()} #${item.collector_number || "?"}`
        : "Pick printing";

      const finishGroup = el("div", { class: "dl-finish-group" }, [
        ["nonfoil", "Normal"],
        ["foil", "Foil"],
        ["etched", "Etched"],
      ].map(([val, label]) => el("button", {
        type: "button",
        class: `dl-finish-btn${item.finish === val ? " is-active" : ""}`,
        onclick: async () => {
          await api(`/api/scan/items/${encodeURIComponent(item.id)}`, { method: "PATCH", json: { finish: val } });
          await loadBatches();
        },
      }, label)));

      const qtyIn = el("input", {
        type: "number",
        min: 1,
        max: 99,
        value: item.quantity || 1,
        style: "width:58px; min-height:28px; padding:2px 6px; font-family:var(--font-mono);",
        onchange: async () => {
          await api(`/api/scan/items/${encodeURIComponent(item.id)}`, {
            method: "PATCH",
            json: { quantity: Math.max(1, Number(qtyIn.value) || 1) },
          });
          await loadBatches();
        },
      });

      const condSel = el("select", {
        style: "min-height:28px; padding:2px 24px 2px 6px; font-size:0.8rem;",
        onchange: async () => {
          await api(`/api/scan/items/${encodeURIComponent(item.id)}`, {
            method: "PATCH",
            json: { condition: condSel.value },
          });
          await loadBatches();
        },
      }, CONDITIONS.map(([val, label]) => el("option", { value: val, selected: item.condition === val }, label)));

      return el("tr", {}, [
        el("td", {}, [
          el("strong", {}, item.name || "(Unread card)"),
          item.note ? el("div", { class: "dl-muted", style: "font-size:0.76rem;" }, item.note) : null,
        ]),
        el("td", {}, el("button", {
          type: "button",
          class: `btn btn-sm${item.status === "confirmed" ? "" : " btn-accent"}`,
          onclick: () => {
            const targetName = item.name || prompt("Enter card name to search printings:") || "";
            if (!targetName.trim()) return;
            openPrintingPicker(targetName.trim(), async (picked) => {
              await api(`/api/scan/items/${encodeURIComponent(item.id)}`, {
                method: "PATCH",
                json: {
                  name: picked.name,
                  set_code: picked.set_code,
                  set_name: picked.set_name,
                  collector_number: picked.collector_number,
                  scryfall_id: picked.scryfall_id,
                  status: "confirmed",
                },
              });
              toast(`Confirmed ${picked.name} (${picked.set_code.toUpperCase()} #${picked.collector_number})`);
              await loadBatches();
            }, { candidates: item.candidates || [] });
          },
        }, printingLabel)),
        el("td", {}, finishGroup),
        el("td", {}, qtyIn),
        el("td", {}, condSel),
        el("td", {}, el("span", {
          class: `dl-pill ${item.status === "confirmed" ? "dl-pill-good" : "dl-pill-warn"}`,
        }, item.status === "confirmed" ? "Confirmed" : "Review")),
        el("td", {}, el("button", {
          type: "button",
          class: "btn btn-sm btn-danger",
          title: "Remove card",
          onclick: async () => {
            await api(`/api/scan/items/${encodeURIComponent(item.id)}`, { method: "DELETE" });
            await loadBatches();
          },
        }, "✕")),
      ]);
    });

    return el("section", { class: "dl-panel" }, [
      el("div", { class: "dl-panel-head" }, [
        el("div", { class: "dl-row" }, [
          batchSel,
          el("button", {
            type: "button",
            class: "btn btn-sm",
            onclick: async () => {
              const title = prompt("New scan batch name:", `Scan Session ${new Date().toISOString().slice(0, 10)}`);
              if (title == null) return;
              const res = await api("/api/scan/batches", { method: "POST", json: { title } });
              ui.batchId = res.batch.id;
              await loadBatches();
            },
          }, "+ New Batch"),
        ]),
        el("a", {
          class: "btn btn-primary",
          href: batch ? `/api/scan/batches/${encodeURIComponent(batch.id)}/export.csv` : "#",
          download: "",
        }, `Export ManaBox CSV (${totalCopies})`),
      ]),
      el("div", { class: "dl-row", style: "margin-bottom:12px;" }, [
        el("span", { class: "dl-pill" }, `${totalCopies} total cards`),
        el("span", { class: "dl-pill dl-pill-good" }, `${confirmed} confirmed`),
        review ? el("span", { class: "dl-pill dl-pill-warn" }, `${review} needs review`) : null,
      ]),
      items.length
        ? el("div", { class: "dl-table-wrap" }, el("table", { class: "dl-table" }, [
            el("thead", {}, el("tr", {}, [
              el("th", {}, "Card"),
              el("th", {}, "Printing"),
              el("th", {}, "Finish"),
              el("th", {}, "Qty"),
              el("th", {}, "Cond"),
              el("th", {}, "Status"),
              el("th", {}, ""),
            ])),
            el("tbody", {}, rows),
          ]))
        : el("p", { class: "dl-muted" }, "Snap a card with your webcam, drop photos, or connect your phone on Wi-Fi. Every confirmed printing exports cleanly to ManaBox CSV with exact Set Code, Collector Number, Finish, and Scryfall ID."),
    ]);
  }

  function render() {
    const container = root();
    if (!container) return;
    container.replaceChildren(el("div", { class: "dl-scanner-split" }, [
      renderCapturePane(),
      renderBatchPane(),
    ]));
  }

  window.addEventListener("decklab:ready", loadBatches);
  window.addEventListener("decklab:tab", (e) => {
    if (e.detail?.tab !== "scanner") stopCamera();
    else loadBatches();
  });
  window.addEventListener("decklab:open-qr", () => {
    ui.qrOpen = true;
    render();
    loadLanQr();
  });
})();
