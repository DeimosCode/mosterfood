/* Panel de cocina: acciones de pedidos, copiar enlaces y refresco automático. */
(function () {
  'use strict';

  /* ------------------------------------------------------------------ */
  /* Copiar enlaces y mensajes                                           */
  /* ------------------------------------------------------------------ */
  const copyText = async (text) => {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
      return;
    }
    const helper = document.createElement('textarea');
    helper.value = text;
    helper.setAttribute('readonly', '');
    helper.style.position = 'fixed';
    helper.style.top = '-1000px';
    helper.style.opacity = '0';
    document.body.appendChild(helper);
    helper.select();
    helper.setSelectionRange(0, helper.value.length);
    const ok = document.execCommand('copy');
    document.body.removeChild(helper);
    if (!ok) throw new Error('No se pudo copiar');
  };

  const flashButton = (button, text) => {
    const original = button.dataset.originalLabel || button.textContent;
    button.dataset.originalLabel = original;
    button.textContent = text;
    button.classList.add('is-copied');
    clearTimeout(button._copyTimer);
    button._copyTimer = setTimeout(() => {
      button.textContent = original;
      button.classList.remove('is-copied');
    }, 1800);
  };

  document.querySelectorAll('[data-copy]').forEach((button) => {
    button.addEventListener('click', async () => {
      const target = document.querySelector(button.dataset.copy);
      if (!target) return;
      const text = ('value' in target ? target.value : target.textContent).trim();
      if (!text) return;
      try {
        await copyText(text);
        flashButton(button, '¡Copiado!');
      } catch (error) {
        if (target.select) target.select();
        flashButton(button, 'Selecciona y copia');
      }
    });
  });

  /* ------------------------------------------------------------------ */
  /* Confirmación y protección ante doble envío                          */
  /* ------------------------------------------------------------------ */
  document.querySelectorAll('[data-order-form]').forEach((form) => {
    form.addEventListener('submit', (event) => {
      const confirmText = form.dataset.confirm;
      if (confirmText && !window.confirm(confirmText)) {
        event.preventDefault();
        return;
      }
      const buttons = form.querySelectorAll('button[type="submit"]');
      buttons.forEach((button) => {
        button.disabled = true;
        button.classList.add('is-loading');
      });
    });
  });

  /* ------------------------------------------------------------------ */
  /* Panel en vivo                                                       */
  /* ------------------------------------------------------------------ */
  const root = document.querySelector('[data-kitchen-root]');
  if (!root) return;

  const updatesUrl = root.dataset.updatesUrl;
  const liveLabel = root.querySelector('[data-live-label]');
  const POLL_MS = 15000;
  let latest = root.dataset.latest || '';
  let inFlight = false;
  let timer = null;

  const setLiveLabel = (text) => {
    if (liveLabel) liveLabel.textContent = text;
  };

  const applyCounts = (data) => {
    const mapping = {
      active_count: data.active_count,
      pending_count: data.pending_count,
    };
    Object.keys(mapping).forEach((key) => {
      const el = root.querySelector(`[data-stat="${key}"]`);
      if (el && mapping[key] !== undefined) el.textContent = String(mapping[key]);
    });
    const tabCounts = {
      activos: data.active_count,
      pendiente: data.pending_count,
    };
    Object.keys(tabCounts).forEach((key) => {
      const el = root.querySelector(`[data-tab-count="${key}"]`);
      if (el && tabCounts[key] !== undefined) el.textContent = String(tabCounts[key]);
    });
  };

  const refresh = async () => {
    if (inFlight || document.hidden || !updatesUrl) return;
    inFlight = true;
    try {
      const response = await fetch(updatesUrl, {
        headers: { 'Accept': 'application/json' },
        credentials: 'same-origin',
        cache: 'no-store',
      });
      if (!response.ok) {
        setLiveLabel('No pudimos actualizar. Reintentando...');
        return;
      }
      const data = await response.json();
      applyCounts(data);
      if (data.latest && data.latest !== latest) {
        setLiveLabel('Hay cambios en los pedidos. Actualizando...');
        window.location.reload();
        return;
      }
      const now = new Date();
      const time = now.toLocaleTimeString('es-CL', { hour: '2-digit', minute: '2-digit' });
      setLiveLabel(`Actualizado ${time} · cada 15 segundos`);
    } catch (error) {
      setLiveLabel('Sin conexión. Reintentando...');
    } finally {
      inFlight = false;
    }
  };

  if (updatesUrl) {
    timer = setInterval(refresh, POLL_MS);
    document.addEventListener('visibilitychange', () => {
      if (document.visibilityState === 'visible') refresh();
    });
    window.addEventListener('beforeunload', () => { if (timer) clearInterval(timer); });
  }
})();
