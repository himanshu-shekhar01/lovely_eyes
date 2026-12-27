(() => {
  "use strict";

  const state = {
    statusFilter: "",
    search: "",
    orders: [],
    pendingAction: null, // { orderId, action }
    refreshTimer: null,
    searchTimer: null,
  };

  const el = {
    loginView: document.getElementById("admin-login-view"),
    dashboardView: document.getElementById("admin-dashboard-view"),
    loginForm: document.getElementById("admin-login-form"),
    loginUsername: document.getElementById("login-username"),
    loginPassword: document.getElementById("login-password"),
    loginError: document.getElementById("login-error"),
    btnLoginSubmit: document.getElementById("btn-login-submit"),
    adminUserPill: document.getElementById("admin-user-pill"),
    btnLogout: document.getElementById("btn-admin-logout"),

    statRevenue: document.getElementById("stat-revenue"),
    statPriceHint: document.getElementById("stat-price-hint"),
    statTotal: document.getElementById("stat-total"),
    statAwaiting: document.getElementById("stat-awaiting"),
    statPending: document.getElementById("stat-pending"),
    statApproved: document.getElementById("stat-approved"),
    statRejected: document.getElementById("stat-rejected"),
    statExpired: document.getElementById("stat-expired"),

    togglePayments: document.getElementById("toggle-payments-enabled"),
    availStatusText: document.getElementById("avail-status-text"),
    inputAvailMsg: document.getElementById("input-avail-message"),
    btnSaveAvail: document.getElementById("btn-save-availability"),
    btnRunCleanup: document.getElementById("btn-run-cleanup"),
    storagePill: document.getElementById("storage-pill"),

    searchInput: document.getElementById("admin-search"),
    btnRefresh: document.getElementById("btn-refresh-orders"),
    toast: document.getElementById("admin-toast"),
    ordersTbody: document.getElementById("orders-tbody"),

    actionModal: document.getElementById("action-modal"),
    actionBackdrop: document.getElementById("action-modal-backdrop"),
    actionTitle: document.getElementById("action-modal-title"),
    actionDesc: document.getElementById("action-modal-desc"),
    actionUtrGroup: document.getElementById("action-utr-group"),
    actionUtrInput: document.getElementById("action-utr-input"),
    actionNoteInput: document.getElementById("action-note-input"),
    actionError: document.getElementById("action-error"),
    btnActionClose: document.getElementById("btn-action-close"),
    btnActionCancel: document.getElementById("btn-action-cancel"),
    btnActionConfirm: document.getElementById("btn-action-confirm"),
  };

  function showToast(msg, isError = false) {
    el.toast.textContent = msg;
    el.toast.classList.toggle("error", isError);
    el.toast.classList.remove("hidden");
    clearTimeout(showToast._timer);
    showToast._timer = setTimeout(() => el.toast.classList.add("hidden"), 4500);
  }

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatDate(iso) {
    if (!iso) return "—";
    try {
      return new Date(iso).toLocaleString(undefined, {
        month: "short",
        day: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      });
    } catch {
      return iso;
    }
  }

  function formatBytes(bytes) {
    if (!bytes) return "0 MB";
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  }

  function statusClass(status) {
    if (status === "Pending verification") return "st-pending";
    if (status === "Approved") return "st-approved";
    if (status === "Rejected") return "st-rejected";
    if (status === "Expired") return "st-expired";
    return "st-awaiting";
  }

  async function apiFetch(url, options = {}) {
    const headers = { ...(options.headers || {}) };
    if (options.method === "POST") {
      headers["X-Requested-With"] = "LovelyEyes";
      if (options.body && !headers["Content-Type"]) {
        headers["Content-Type"] = "application/json";
      }
    }
    const resp = await fetch(url, { ...options, headers, cache: "no-store" });
    if (resp.status === 401 && url !== "/api/admin/login" && url !== "/api/admin/me") {
      showLogin();
      throw new Error("Session expired. Please sign in again.");
    }
    const data = await resp.json().catch(() => null);
    if (!resp.ok) {
      if (!data && (resp.status === 404 || resp.status === 405 || resp.status === 501)) {
        throw new Error(
          `Backend server is not running on this URL (HTTP ${resp.status}). Start "python3 server.py" and open http://127.0.0.1:8000/admin instead of Live Server.`
        );
      }
      throw new Error(data?.error || `Request failed (${resp.status})`);
    }
    return data;
  }

  function showLogin() {
    el.loginView.classList.remove("hidden");
    el.dashboardView.classList.add("hidden");
    el.adminUserPill.classList.add("hidden");
    el.btnLogout.classList.add("hidden");
    clearInterval(state.refreshTimer);
    state.refreshTimer = null;
  }

  function showDashboard(username) {
    el.loginView.classList.add("hidden");
    el.dashboardView.classList.remove("hidden");
    el.adminUserPill.textContent = username;
    el.adminUserPill.classList.remove("hidden");
    el.btnLogout.classList.remove("hidden");
    refreshAll();
    clearInterval(state.refreshTimer);
    state.refreshTimer = setInterval(refreshAll, 15000);
  }

  async function checkSession() {
    try {
      const me = await apiFetch("/api/admin/me");
      showDashboard(me.username);
    } catch {
      showLogin();
    }
  }

  async function loadStats() {
    const s = await apiFetch("/api/admin/stats");
    el.statRevenue.textContent = `₹${s.totalRevenue}`;
    el.statPriceHint.textContent = `₹${s.videoPriceInr} / video`;
    el.statTotal.textContent = String(s.totalOrders);
    el.statAwaiting.textContent = `${s.awaitingPayments} awaiting payment`;
    el.statPending.textContent = String(s.pendingPayments);
    el.statApproved.textContent = String(s.approvedPayments);
    el.statRejected.textContent = String(s.rejectedPayments);
    el.statExpired.textContent = `${s.expiredPayments} expired`;

    el.togglePayments.checked = Boolean(s.paymentsEnabled);
    el.availStatusText.textContent = s.paymentsEnabled ? "Payments Enabled" : "Payments Paused";
    if (document.activeElement !== el.inputAvailMsg) {
      el.inputAvailMsg.value = s.availabilityMessage || "";
    }
    el.storagePill.textContent = `${s.storage.fileCount} files · ${formatBytes(s.storage.totalBytes)}`;
  }

  async function loadOrders() {
    const params = new URLSearchParams();
    if (state.statusFilter) params.set("status", state.statusFilter);
    if (state.search) params.set("q", state.search);
    const data = await apiFetch(`/api/admin/orders?${params.toString()}`);
    state.orders = data.orders || [];
    renderOrders();
  }

  function renderOrders() {
    if (!state.orders.length) {
      el.ordersTbody.innerHTML = '<tr><td colspan="8" class="empty-cell">No matching orders yet.</td></tr>';
      return;
    }

    el.ordersTbody.innerHTML = state.orders
      .map((o) => {
        const isPending = o.status === "Pending verification";
        const isApproved = o.status === "Approved";
        const isExpired = o.status === "Expired";
        const submitted = o.submittedAt ? formatDate(o.submittedAt) : formatDate(o.createdAt);
        const utrDisplay = o.transactionRef
          ? `<span class="mono-inline">${escapeHtml(o.transactionRef)}</span>`
          : o.utrRequested
            ? '<span class="sub-meta" style="color:var(--warn)">UTR requested</span>'
            : '<span class="sub-meta">—</span>';

        const actions = [];
        if (!isApproved && !isExpired) {
          actions.push(
            `<button type="button" class="btn btn-xs btn-approve" data-act="approve" data-id="${escapeHtml(o.orderId)}">Approve</button>`
          );
          if (o.status !== "Rejected") {
            actions.push(
              `<button type="button" class="btn btn-xs btn-reject" data-act="reject" data-id="${escapeHtml(o.orderId)}">Reject</button>`
            );
          }
          if (isPending || o.status === "Awaiting payment") {
            actions.push(
              `<button type="button" class="btn btn-xs btn-ghost" data-act="request-utr" data-id="${escapeHtml(o.orderId)}">Ask UTR</button>`
            );
          }
        } else if (isApproved) {
          actions.push(
            `<span class="sub-meta">${o.downloadCount} dl${o.filesDeleted ? " · cleaned" : ""}</span>`
          );
        } else {
          actions.push(`<span class="sub-meta">${o.filesDeleted ? "Files deleted" : "—"}</span>`);
        }

        return `
          <tr class="${isPending ? "row-pending" : ""}">
            <td data-label="Order ID"><span class="mono-inline">${escapeHtml(o.orderId)}</span></td>
            <td data-label="Payer">${escapeHtml(o.payerName || "—")}</td>
            <td data-label="Video" class="filename-cell" title="${escapeHtml(o.videoFilename)}">
              ${escapeHtml(o.videoFilename)}
              <span class="sub-meta">${formatBytes(o.fileSizeBytes)}</span>
            </td>
            <td data-label="Amount"><span class="mono-inline">₹${o.amount}</span></td>
            <td data-label="Submitted">${escapeHtml(submitted)}</td>
            <td data-label="UTR">${utrDisplay}</td>
            <td data-label="Status"><span class="status-badge ${statusClass(o.status)}">${escapeHtml(o.status)}</span></td>
            <td data-label="Actions"><div class="action-group">${actions.join("")}</div></td>
          </tr>
        `;
      })
      .join("");
  }

  async function refreshAll() {
    try {
      await Promise.all([loadStats(), loadOrders()]);
    } catch (err) {
      showToast(err.message, true);
    }
  }

  function openActionModal(orderId, action) {
    const order = state.orders.find((o) => o.orderId === orderId);
    if (!order) return;

    state.pendingAction = { orderId, action };
    el.actionError.classList.add("hidden");
    el.actionNoteInput.value = "";
    el.actionUtrInput.value = order.transactionRef || "";

    if (action === "approve") {
      el.actionTitle.textContent = `Approve ${orderId}`;
      el.actionDesc.textContent = `Verify that ₹${order.amount} from "${order.payerName || "customer"}" actually arrived in your UPI app before approving. Enter the UTR if you want to lock it against duplicate claims.`;
      el.actionUtrGroup.classList.remove("hidden");
      el.btnActionConfirm.textContent = "Approve & Unlock Download";
    } else if (action === "reject") {
      el.actionTitle.textContent = `Reject ${orderId}`;
      el.actionDesc.textContent = "Mark this payment as rejected. The customer will see your note and can retry.";
      el.actionUtrGroup.classList.add("hidden");
      el.btnActionConfirm.textContent = "Reject Payment";
    } else {
      el.actionTitle.textContent = `Request UTR for ${orderId}`;
      el.actionDesc.textContent = "Ask the customer to enter their 12-digit UPI transaction reference (UTR) inside the waiting modal.";
      el.actionUtrGroup.classList.add("hidden");
      el.btnActionConfirm.textContent = "Send UTR Request";
    }
    el.actionModal.classList.remove("hidden");
  }

  function closeActionModal() {
    el.actionModal.classList.add("hidden");
    state.pendingAction = null;
  }

  async function confirmAction() {
    if (!state.pendingAction) return;
    const { orderId, action } = state.pendingAction;
    el.actionError.classList.add("hidden");
    el.btnActionConfirm.disabled = true;

    try {
      await apiFetch(`/api/admin/orders/${encodeURIComponent(orderId)}/${action}`, {
        method: "POST",
        body: JSON.stringify({
          transactionRef: el.actionUtrInput.value.trim(),
          adminNote: el.actionNoteInput.value.trim(),
        }),
      });
      closeActionModal();
      showToast(
        action === "approve"
          ? `Order ${orderId} approved! Customer's download unlocks within 5 seconds.`
          : action === "reject"
            ? `Order ${orderId} rejected.`
            : `Requested UTR from customer for ${orderId}.`
      );
      await refreshAll();
    } catch (err) {
      el.actionError.textContent = err.message;
      el.actionError.classList.remove("hidden");
    } finally {
      el.btnActionConfirm.disabled = false;
    }
  }

  function bindEvents() {
    el.loginForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      el.loginError.classList.add("hidden");
      el.btnLoginSubmit.disabled = true;
      try {
        const res = await apiFetch("/api/admin/login", {
          method: "POST",
          body: JSON.stringify({
            username: el.loginUsername.value.trim(),
            password: el.loginPassword.value,
          }),
        });
        el.loginPassword.value = "";
        showDashboard(res.username);
      } catch (err) {
        el.loginError.textContent = err.message;
        el.loginError.classList.remove("hidden");
      } finally {
        el.btnLoginSubmit.disabled = false;
      }
    });

    el.btnLogout.addEventListener("click", async () => {
      try {
        await apiFetch("/api/admin/logout", { method: "POST" });
      } catch {}
      showLogin();
    });

    el.togglePayments.addEventListener("change", () => {
      el.availStatusText.textContent = el.togglePayments.checked ? "Payments Enabled" : "Payments Paused";
    });

    el.btnSaveAvail.addEventListener("click", async () => {
      try {
        await apiFetch("/api/admin/settings", {
          method: "POST",
          body: JSON.stringify({
            paymentsEnabled: el.togglePayments.checked,
            availabilityMessage: el.inputAvailMsg.value.trim(),
          }),
        });
        showToast("Payment availability updated.");
        await loadStats();
      } catch (err) {
        showToast(err.message, true);
      }
    });

    el.btnRunCleanup.addEventListener("click", async () => {
      try {
        const res = await apiFetch("/api/admin/cleanup", { method: "POST" });
        showToast(`Cleanup complete: ${res.deletedFiles} files removed, ${res.expiredOrders} orders expired.`);
        await refreshAll();
      } catch (err) {
        showToast(err.message, true);
      }
    });

    el.searchInput.addEventListener("input", () => {
      clearTimeout(state.searchTimer);
      state.searchTimer = setTimeout(() => {
        state.search = el.searchInput.value.trim();
        loadOrders().catch((e) => showToast(e.message, true));
      }, 250);
    });

    document.querySelectorAll(".filter-tab").forEach((tab) => {
      tab.addEventListener("click", () => {
        document.querySelectorAll(".filter-tab").forEach((t) => t.classList.toggle("active", t === tab));
        state.statusFilter = tab.dataset.status || "";
        loadOrders().catch((e) => showToast(e.message, true));
      });
    });

    el.btnRefresh.addEventListener("click", refreshAll);

    el.ordersTbody.addEventListener("click", (e) => {
      const btn = e.target.closest("button[data-act]");
      if (!btn) return;
      openActionModal(btn.dataset.id, btn.dataset.act);
    });

    el.btnActionClose.addEventListener("click", closeActionModal);
    el.btnActionCancel.addEventListener("click", closeActionModal);
    el.actionBackdrop.addEventListener("click", closeActionModal);
    el.btnActionConfirm.addEventListener("click", confirmAction);
  }

  bindEvents();
  checkSession();
})();
