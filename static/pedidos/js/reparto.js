/* Panel de reparto: polling de pedidos + alertas al celular (notificación, vibración y sonido). */
(function () {
  "use strict";

  var root = document.querySelector("[data-reparto-root]");
  if (!root) return;

  var updatesUrl = root.dataset.updatesUrl;
  var notifyStateEl = document.querySelector("[data-notify-state]");
  var enableBtn = document.querySelector("[data-enable-alerts]");
  var testBtn = document.querySelector("[data-test-alert]");
  var refreshBtn = document.querySelector("[data-refresh-page]");
  var toast = document.getElementById("toast");
  var toastMessage = toast ? toast.querySelector("[data-toast-message]") : null;
  var toastIcon = toast ? toast.querySelector("[data-toast-icon]") : null;
  var audioCtx = null;
  var toastTimer = null;
  var snapshotKey = "monsterfood-reparto-snapshot-v1";
  var POLL_MS = 10000;

  function notificationsSupported() {
    return "Notification" in window;
  }

  function permissionGranted() {
    return notificationsSupported() && Notification.permission === "granted";
  }

  function updateNotifyState() {
    if (!notifyStateEl) return;
    if (!notificationsSupported()) {
      notifyStateEl.textContent = "Sin notificaciones en este navegador";
      return;
    }
    if (Notification.permission === "granted") {
      notifyStateEl.textContent = "Alertas activadas ✓";
      if (enableBtn) enableBtn.textContent = "Alertas activas";
    } else if (Notification.permission === "denied") {
      notifyStateEl.textContent = "Notificaciones bloqueadas";
      if (enableBtn) enableBtn.textContent = "Cómo desbloquear";
    } else {
      notifyStateEl.textContent = "Alertas desactivadas";
    }
  }

  function ensureAudio() {
    try {
      var AudioCtor = window.AudioContext || window.webkitAudioContext;
      if (!AudioCtor) return null;
      if (!audioCtx) audioCtx = new AudioCtor();
      if (audioCtx.state === "suspended") audioCtx.resume();
      return audioCtx;
    } catch (error) {
      return null;
    }
  }

  function playBeep() {
    var ctx = ensureAudio();
    if (!ctx) return;
    try {
      [0, 0.24, 0.48].forEach(function (offset) {
        var osc = ctx.createOscillator();
        var gain = ctx.createGain();
        osc.type = "sine";
        osc.frequency.value = 880;
        gain.gain.setValueAtTime(0.0001, ctx.currentTime + offset);
        gain.gain.exponentialRampToValueAtTime(0.25, ctx.currentTime + offset + 0.02);
        gain.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + offset + 0.18);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(ctx.currentTime + offset);
        osc.stop(ctx.currentTime + offset + 0.2);
      });
    } catch (error) {
      /* Sin audio disponible. */
    }
  }

  function vibrate(pattern) {
    if (navigator.vibrate) {
      try { navigator.vibrate(pattern); } catch (error) { /* Ignorar. */ }
    }
  }

  function showToast(message, icon) {
    if (!toast || !toastMessage) return;
    toastMessage.textContent = message;
    if (toastIcon && icon) toastIcon.textContent = icon;
    toast.hidden = false;
    toast.classList.add("is-visible");
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(function () {
      toast.classList.remove("is-visible");
      window.setTimeout(function () { toast.hidden = true; }, 250);
    }, 5000);
  }

  function alertCourier(title, body, tag) {
    showToast(title + " — " + body, "🛵");
    playBeep();
    vibrate([250, 120, 250, 120, 450]);
    if (permissionGranted()) {
      try {
        var notification = new Notification(title, {
          body: body,
          tag: tag || "monsterfood-reparto",
          icon: "/static/pedidos/img/favicon.png",
          badge: "/static/pedidos/img/favicon.png",
          requireInteraction: true,
        });
        notification.onclick = function () {
          window.focus();
          notification.close();
          window.location.reload();
        };
      } catch (error) {
        /* Algunos navegadores solo permiten notificaciones vía service worker. */
      }
    }
  }

  function readSnapshot() {
    try {
      var raw = window.sessionStorage.getItem(snapshotKey);
      return raw ? JSON.parse(raw) : null;
    } catch (error) {
      return null;
    }
  }

  function writeSnapshot(snapshot) {
    try { window.sessionStorage.setItem(snapshotKey, JSON.stringify(snapshot)); } catch (error) { /* Ignorar. */ }
  }

  function buildSnapshot(payload) {
    var orders = {};
    (payload.orders || []).forEach(function (order) {
      orders[order.id] = { status: order.status, updated_at: order.updated_at };
    });
    return { latest: payload.latest || "", orders: orders };
  }

  function describeOrder(order) {
    var parts = [];
    if (order.address) parts.push(order.address);
    var items = (order.items || []).map(function (item) {
      return item.quantity + "× " + item.name;
    }).join(", ");
    if (items) parts.push(items);
    if (order.is_on_site) parts.push("Cobrar " + order.amount_to_collect_clp);
    if (order.notes) parts.push("Nota: " + order.notes);
    return parts.join(" · ");
  }

  function enableAlerts() {
    ensureAudio();
    if (!notificationsSupported()) {
      showToast("Este navegador no permite notificaciones. Usa Chrome o Safari actualizado.", "⚠️");
      return;
    }
    if (Notification.permission === "denied") {
      showToast("Las notificaciones están bloqueadas. Actívalas desde la configuración del sitio en tu navegador.", "⚠️");
      return;
    }
    if (Notification.permission === "granted") {
      updateNotifyState();
      showToast("Las alertas ya están activadas en este celular.", "✓");
      return;
    }
    Notification.requestPermission().then(function (permission) {
      updateNotifyState();
      if (permission === "granted") {
        alertCourier("Alertas activadas", "Recibirás avisos de nuevos deliveries y pedidos listos.", "reparto-bienvenida");
      } else {
        showToast("No se activaron las notificaciones. Puedes intentarlo de nuevo.", "⚠️");
      }
    });
  }

  function poll() {
    if (!updatesUrl) return;
    fetch(updatesUrl, {
      headers: { "X-Requested-With": "XMLHttpRequest" },
      credentials: "same-origin",
      cache: "no-store",
    })
      .then(function (response) {
        if (!response.ok) throw new Error("No se pudo actualizar");
        return response.json();
      })
      .then(function (payload) {
        var previous = readSnapshot();
        var current = buildSnapshot(payload);
        writeSnapshot(current);

        if (!previous) return;

        var alerts = [];
        (payload.orders || []).forEach(function (order) {
          var oldOrder = previous.orders ? previous.orders[order.id] : null;
          if (!oldOrder) {
            alerts.push({ order: order, title: "🔔 Nuevo delivery " + order.display_code });
          } else if (order.status === "listo" && oldOrder.status !== "listo") {
            alerts.push({ order: order, title: "🛵 Pedido " + order.display_code + " listo para salir" });
          }
        });

        var changed = previous.latest !== current.latest;
        if (alerts.length) {
          alerts.slice(0, 4).forEach(function (entry) {
            alertCourier(entry.title, describeOrder(entry.order), "reparto-" + entry.order.id);
          });
        }

        if (changed) {
          window.setTimeout(function () { window.location.reload(); }, alerts.length ? 2200 : 900);
        }
      })
      .catch(function () {
        /* Se reintenta en el siguiente ciclo. */
      });
  }

  if (enableBtn) enableBtn.addEventListener("click", enableAlerts);
  if (testBtn) {
    testBtn.addEventListener("click", function () {
      ensureAudio();
      alertCourier("Prueba de alerta", "Así sonarán y vibrarán los avisos de nuevos deliveries en tu celular.", "reparto-prueba");
    });
  }
  if (refreshBtn) refreshBtn.addEventListener("click", function () { window.location.reload(); });

  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      if (!window.confirm(form.dataset.confirm)) event.preventDefault();
    });
  });

  updateNotifyState();
  poll();
  window.setInterval(function () {
    if (!document.hidden) poll();
  }, POLL_MS);
})();
