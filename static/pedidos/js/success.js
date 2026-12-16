/* Seguimiento en vivo del estado del pedido en la página de confirmación. */
(function () {
  'use strict';

  const root = document.querySelector('[data-order-tracking]');
  if (!root) return;

  const statusUrl = root.dataset.statusUrl;
  const pill = root.querySelector('[data-status-pill]');
  const messageEl = root.querySelector('[data-status-message]');
  const trackWrap = root.querySelector('[data-status-track-wrap]');
  const track = root.querySelector('[data-status-track]');
  const cancelNote = root.querySelector('[data-cancel-note]');
  const steps = Array.from(root.querySelectorAll('.status-step'));

  let currentStatus = root.dataset.status || '';
  let progress = Number(root.dataset.progress) || 0;
  let isFinal = root.dataset.final === 'true';
  let timer = null;
  let inFlight = false;

  const paint = (status, step, label, message) => {
    currentStatus = status || currentStatus;
    progress = Number(step) || 0;

    if (pill) {
      pill.textContent = label || pill.textContent;
      pill.className = 'status-pill status-' + currentStatus;
    }
    if (messageEl && message) messageEl.textContent = message;

    const cancelled = currentStatus === 'cancelado';
    if (trackWrap) trackWrap.classList.toggle('is-hidden', cancelled);
    if (cancelNote) cancelNote.hidden = !cancelled;

    steps.forEach((el) => {
      const n = Number(el.dataset.step);
      el.classList.toggle('is-done', n <= progress);
      el.classList.toggle('is-current', n === progress && progress < 4 && !cancelled);
    });
  };

  const markFinal = (final) => {
    isFinal = Boolean(final);
    root.dataset.final = isFinal ? 'true' : 'false';
    if (isFinal) stopPolling();
  };

  const stopPolling = () => {
    if (timer) {
      clearInterval(timer);
      timer = null;
    }
  };

  const refresh = async () => {
    if (inFlight || isFinal || !statusUrl) return;
    inFlight = true;
    try {
      const response = await fetch(statusUrl, {
        headers: { 'Accept': 'application/json' },
        credentials: 'same-origin',
        cache: 'no-store',
      });
      if (!response.ok) return;
      const data = await response.json();
      paint(data.status, data.progress_step, data.status_label, data.status_message);
      markFinal(data.is_final);
    } catch (error) {
      /* Sin conexión: se reintenta en el próximo ciclo. */
    } finally {
      inFlight = false;
    }
  };

  paint(currentStatus, progress, null, null);
  markFinal(isFinal);

  if (!isFinal) {
    timer = setInterval(refresh, 10000);
    document.addEventListener('visibilitychange', () => {
      if (document.visibilityState === 'visible') refresh();
    });
    window.addEventListener('beforeunload', stopPolling);
  }
})();
