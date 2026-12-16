/* Menú público: carrito en sesión, checkout y seguimiento del pedido. */
(function () {
  'use strict';

  const configEl = document.getElementById('menu-config');
  const cartDataEl = document.getElementById('cart-data');
  if (!configEl || !cartDataEl) return;

  const config = JSON.parse(configEl.textContent);
  const urls = config.urls || {};

  let cart = JSON.parse(cartDataEl.textContent) || { items: [], count: 0, subtotal: 0, subtotal_display: '$0' };
  let lastFocused = null;
  let toastTimer = null;
  let busy = false;
  let dialogProduct = null;
  let dialogQty = 1;

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

  const drawer = $('#cart-drawer');
  const overlay = $('[data-overlay]');
  const cartItemsEl = $('[data-cart-items]');
  const cartEmptyEl = $('[data-cart-empty]');
  const drawerTitleEl = $('[data-drawer-title]');
  const drawerFootEl = $('[data-drawer-foot]');
  const checkoutSummaryEl = $('[data-checkout-summary]');
  const dialog = $('#product-dialog');
  const productForm = $('#product-form');
  const checkoutForm = $('#checkout-form');
  const mobileBar = $('.mobile-cart-bar');
  const toastEl = $('#toast');

  const moneyFormat = (value) => {
    const n = Math.round(Number(value) || 0);
    return '$' + String(n).replace(/\B(?=(\d{3})+(?!\d))/g, '.');
  };

  const escapeHtml = (value) => String(value == null ? '' : value)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');

  const csrfToken = () => {
    const input = checkoutForm ? checkoutForm.querySelector('input[name="csrfmiddlewaretoken"]') : null;
    if (input && input.value) return input.value;
    const match = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
    return match ? decodeURIComponent(match[1]) : '';
  };

  const toast = (message, type = 'success') => {
    if (!toastEl) return;
    const msgEl = $('[data-toast-message]', toastEl);
    const iconEl = $('[data-toast-icon]', toastEl);
    if (msgEl) msgEl.textContent = message;
    if (iconEl) iconEl.textContent = type === 'success' ? '✓' : type === 'error' ? '!' : 'i';
    toastEl.dataset.type = type;
    toastEl.hidden = false;
    requestAnimationFrame(() => toastEl.classList.add('is-visible'));
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      toastEl.classList.remove('is-visible');
      setTimeout(() => { toastEl.hidden = true; }, 260);
    }, 2800);
  };

  const request = async (url, data) => {
    const body = new URLSearchParams();
    Object.keys(data || {}).forEach((key) => {
      if (data[key] !== undefined && data[key] !== null) body.append(key, data[key]);
    });
    const response = await fetch(url, {
      method: 'POST',
      credentials: 'same-origin',
      headers: {
        'Content-Type': 'application/x-www-form-urlencoded;charset=UTF-8',
        'X-Requested-With': 'XMLHttpRequest',
        'X-CSRFToken': csrfToken(),
      },
      body: body.toString(),
    });
    let payload = {};
    try { payload = await response.json(); } catch (error) { payload = {}; }
    if (!response.ok || payload.ok === false) {
      const firstError = payload && payload.errors
        ? Object.values(payload.errors).flat()[0]
        : null;
      const requestError = new Error(firstError || 'No pudimos procesar tu solicitud. Inténtalo de nuevo.');
      requestError.errors = payload && payload.errors ? payload.errors : null;
      throw requestError;
    }
    return payload;
  };

  /* ------------------------------------------------------------------ */
  /* Estado del carrito                                                  */
  /* ------------------------------------------------------------------ */
  const applyCart = (payload) => {
    if (!payload) return;
    cart = payload;
    const count = Number(cart.count) || 0;
    const subtotalDisplay = cart.subtotal_display || moneyFormat(cart.subtotal);

    $$('[data-cart-count]').forEach((el) => { el.textContent = String(count); });
    $$('[data-cart-total-header]').forEach((el) => { el.textContent = count ? subtotalDisplay : ''; });
    $$('[data-cart-total-mobile]').forEach((el) => { el.textContent = subtotalDisplay; });
    $$('[data-mobile-cart-count]').forEach((el) => {
      el.textContent = count + (count === 1 ? ' producto' : ' productos');
    });
    $$('[data-cart-subtotal]').forEach((el) => { el.textContent = subtotalDisplay; });

    if (mobileBar) mobileBar.classList.toggle('is-visible', count > 0);
    renderCart();
    renderCheckoutSummary();
    updateTotals();
  };

  const renderCart = () => {
    if (!cartItemsEl || !cartEmptyEl) return;
    const items = cart.items || [];
    if (!items.length) {
      cartItemsEl.innerHTML = '';
      cartItemsEl.hidden = true;
      cartEmptyEl.hidden = false;
      return;
    }
    cartEmptyEl.hidden = true;
    cartItemsEl.hidden = false;
    cartItemsEl.innerHTML = items.map((item) => `
      <li class="cart-item" data-item-id="${item.product_id}">
        <div class="cart-item-visual" aria-hidden="true">${escapeHtml(item.emoji)}</div>
        <div class="cart-item-info">
          <div class="cart-item-top">
            <strong>${escapeHtml(item.name)}</strong>
            <button type="button" class="cart-item-remove" data-remove aria-label="Quitar ${escapeHtml(item.name)}">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg>
            </button>
          </div>
          <span class="cart-item-unit">${escapeHtml(item.price_display)} c/u</span>
          <div class="cart-item-controls">
            <div class="qty-control qty-control--sm">
              <button type="button" data-dec aria-label="Quitar una unidad de ${escapeHtml(item.name)}">−</button>
              <span class="qty-value" aria-label="Cantidad">${item.qty}</span>
              <button type="button" data-inc aria-label="Agregar una unidad de ${escapeHtml(item.name)}">+</button>
            </div>
            <span class="cart-item-line">${escapeHtml(item.line_total_display)}</span>
          </div>
          <button type="button" class="cart-item-note-btn" data-edit-note>
            ${item.notes ? '📝 ' + escapeHtml(item.notes) : '+ Agregar indicación'}
          </button>
        </div>
      </li>
    `).join('');
  };

  const renderCheckoutSummary = () => {
    if (!checkoutSummaryEl) return;
    const items = cart.items || [];
    if (!items.length) {
      checkoutSummaryEl.innerHTML = '<p class="checkout-summary-empty">Tu pedido está vacío.</p>';
      return;
    }
    const fee = computeDeliveryFee();
    const total = (Number(cart.subtotal) || 0) + fee;
    const totalLabel = fee > 0 ? 'Total con delivery' : 'Total';
    checkoutSummaryEl.innerHTML = `
      <div class="checkout-summary-head">
        <strong>Tu pedido</strong>
        <button type="button" class="checkout-summary-edit" data-show-view="cart">Editar</button>
      </div>
      <ul class="checkout-mini">
        ${items.map((item) => `
          <li>
            <span class="checkout-mini-qty">${item.qty}×</span>
            <span class="checkout-mini-name">${escapeHtml(item.name)}${item.notes ? `<small>📝 ${escapeHtml(item.notes)}</small>` : ''}</span>
            <span class="checkout-mini-price">${escapeHtml(item.line_total_display)}</span>
          </li>
        `).join('')}
      </ul>
      <div class="checkout-mini-total"><span>${totalLabel}</span><strong data-checkout-summary-total>${moneyFormat(total)}</strong></div>
    `;
  };

  const setCartBusy = (isBusy) => {
    if (!cartItemsEl) return;
    cartItemsEl.classList.toggle('is-busy', isBusy);
    $$('button', cartItemsEl).forEach((button) => { button.disabled = isBusy; });
  };

  const cartAction = async (fn, successMessage) => {
    if (busy) return;
    busy = true;
    setCartBusy(true);
    try {
      const payload = await fn();
      if (payload && payload.cart) applyCart(payload.cart);
      if (successMessage) toast(successMessage);
    } catch (error) {
      toast(error.message || 'No pudimos actualizar tu pedido.', 'error');
    } finally {
      busy = false;
      setCartBusy(false);
    }
  };

  const updateItem = (id, qty, notes) => cartAction(async () => {
    const data = { product_id: id, quantity: qty };
    if (notes !== undefined && notes !== null) data.notes = notes;
    return request(urls.cartUpdate, data);
  });

  if (cartItemsEl) {
    cartItemsEl.addEventListener('click', (event) => {
      const button = event.target.closest('button');
      if (!button) return;
      const itemEl = button.closest('[data-item-id]');
      if (!itemEl) return;
      const id = itemEl.dataset.itemId;
      const item = (cart.items || []).find((entry) => String(entry.product_id) === String(id));
      if (!item) return;

      if (button.hasAttribute('data-inc')) {
        if (item.qty >= (config.maxQuantity || 20)) {
          toast(`Máximo ${config.maxQuantity || 20} unidades por producto.`, 'info');
          return;
        }
        updateItem(id, item.qty + 1);
      } else if (button.hasAttribute('data-dec')) {
        if (item.qty <= 1) {
          cartAction(() => request(urls.cartRemove, { product_id: id }), `${item.name} se quitó de tu pedido.`);
          return;
        }
        updateItem(id, item.qty - 1);
      } else if (button.hasAttribute('data-remove')) {
        cartAction(() => request(urls.cartRemove, { product_id: id }), `${item.name} se quitó de tu pedido.`);
      } else if (button.hasAttribute('data-edit-note')) {
        const current = item.notes || '';
        const next = window.prompt(`Indicación para ${item.name} (opcional):`, current);
        if (next === null) return;
        const clean = next.trim().slice(0, config.maxNoteLength || 200);
        if (clean === current) return;
        cartAction(() => request(urls.cartUpdate, { product_id: id, quantity: item.qty, notes: clean }), 'Indicación guardada.');
      }
    });
  }

  const clearCart = () => {
    if (!(cart.items || []).length) return;
    if (!window.confirm('¿Vaciar tu pedido? Se quitarán todos los productos.')) return;
    cartAction(() => request(urls.cartClear, {}), 'Vaciaste tu pedido.');
  };
  $$('[data-clear-cart]').forEach((button) => button.addEventListener('click', clearCart));

  /* ------------------------------------------------------------------ */
  /* Drawer                                                              */
  /* ------------------------------------------------------------------ */
  const setView = (view) => {
    if (!drawer) return;
    const isCheckout = view === 'checkout';
    $$('.drawer-view', drawer).forEach((el) => {
      el.hidden = el.dataset.view !== view;
    });
    if (drawerTitleEl) drawerTitleEl.textContent = isCheckout ? 'Tus datos' : 'Tu pedido';
    if (drawerFootEl) drawerFootEl.hidden = isCheckout;
    if (isCheckout) {
      renderCheckoutSummary();
      updateTotals();
    }
    const body = $('.drawer-body', drawer);
    if (body) body.scrollTop = 0;
  };

  const openCart = (view = 'cart', trigger = null) => {
    if (!drawer) return;
    lastFocused = trigger || document.activeElement;
    drawer.classList.add('is-open');
    drawer.setAttribute('aria-hidden', 'false');
    if (overlay) overlay.classList.add('is-visible');
    document.body.classList.add('cart-open');
    document.body.classList.add('no-scroll');
    setView(view);
    const closeButton = $('[data-close-cart]', drawer);
    if (closeButton) setTimeout(() => closeButton.focus(), 80);
  };

  const closeCart = () => {
    if (!drawer) return;
    drawer.classList.remove('is-open');
    drawer.setAttribute('aria-hidden', 'true');
    if (overlay) overlay.classList.remove('is-visible');
    document.body.classList.remove('cart-open');
    document.body.classList.remove('no-scroll');
    if (lastFocused && typeof lastFocused.focus === 'function') lastFocused.focus();
  };

  $$('[data-open-cart]').forEach((button) => {
    button.addEventListener('click', () => openCart('cart', button));
  });
  $$('[data-close-cart]').forEach((button) => {
    button.addEventListener('click', (event) => {
      closeCart();
      if (event.currentTarget.closest('.cart-empty')) {
        const menu = document.getElementById('menu');
        if (menu) menu.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }
    });
  });
  if (overlay) overlay.addEventListener('click', closeCart);

  if (drawer) {
    drawer.addEventListener('click', (event) => {
      const target = event.target.closest('[data-show-view]');
      if (!target) return;
      const view = target.dataset.showView;
      if (view === 'checkout' && !(cart.items || []).length) {
        toast('Tu pedido está vacío. Agrega productos del menú.', 'info');
        return;
      }
      setView(view);
      if (view === 'checkout') {
        const firstInput = $('#id_customer_name');
        if (firstInput) setTimeout(() => firstInput.focus(), 120);
      }
    });
  }

  document.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape') return;
    if (dialog && dialog.open) return;
    if (drawer && drawer.classList.contains('is-open')) closeCart();
  });

  /* ------------------------------------------------------------------ */
  /* Modal de producto                                                   */
  /* ------------------------------------------------------------------ */
  const syncDialogPrice = () => {
    if (!dialogProduct) return;
    const priceEl = $('[data-dialog-price]', productForm);
    if (priceEl) priceEl.textContent = moneyFormat(dialogProduct.price * dialogQty);
    const qtyInput = $('[data-dialog-qty]', productForm);
    if (qtyInput) qtyInput.value = String(dialogQty);
  };

  const clampDialogQty = (value) => {
    const max = config.maxQuantity || 20;
    const n = parseInt(value, 10);
    if (Number.isNaN(n)) return 1;
    return Math.max(1, Math.min(max, n));
  };

  if (dialog && productForm) {
    $$('.js-open-product').forEach((button) => {
      button.addEventListener('click', () => {
        const data = button.dataset;
        dialogProduct = {
          id: data.id,
          name: data.name || '',
          description: data.description || '',
          price: Number(data.price) || 0,
          emoji: data.emoji || '🍽️',
          category: data.category || '',
          categorySlug: data.categorySlug || '',
        };
        dialogQty = 1;

        const visual = $('[data-dialog-visual]', dialog);
        if (visual) visual.className = 'dialog-visual category-' + dialogProduct.categorySlug;
        const nameEl = $('[data-dialog-name]', dialog);
        if (nameEl) nameEl.textContent = dialogProduct.name;
        const descEl = $('[data-dialog-description]', dialog);
        if (descEl) descEl.textContent = dialogProduct.description || 'Preparado al momento con ingredientes frescos.';
        const emojiEl = $('[data-dialog-emoji]', dialog);
        if (emojiEl) emojiEl.textContent = dialogProduct.emoji;
        const categoryEl = $('[data-dialog-category]', dialog);
        if (categoryEl) categoryEl.textContent = dialogProduct.category;
        const noteEl = $('[data-dialog-note]', dialog);
        if (noteEl) noteEl.value = '';
        const submitEl = $('[data-dialog-submit]', dialog);
        if (submitEl) {
          submitEl.disabled = false;
          submitEl.textContent = 'Agregar al pedido';
        }
        syncDialogPrice();

        if (typeof dialog.showModal === 'function') dialog.showModal();
        else dialog.setAttribute('open', '');
        document.body.classList.add('no-scroll');
      });
    });

    dialog.addEventListener('click', (event) => {
      if (event.target === dialog) dialog.close();
      const close = event.target.closest('[data-close-dialog]');
      if (close) dialog.close();
    });
    dialog.addEventListener('close', () => {
      document.body.classList.remove('no-scroll');
    });

    const dec = $('[data-dialog-dec]', productForm);
    const inc = $('[data-dialog-inc]', productForm);
    const qtyInput = $('[data-dialog-qty]', productForm);
    if (dec) dec.addEventListener('click', () => { dialogQty = clampDialogQty(dialogQty - 1); syncDialogPrice(); });
    if (inc) inc.addEventListener('click', () => { dialogQty = clampDialogQty(dialogQty + 1); syncDialogPrice(); });
    if (qtyInput) {
      qtyInput.addEventListener('change', () => { dialogQty = clampDialogQty(qtyInput.value); syncDialogPrice(); });
    }

    productForm.addEventListener('submit', async (event) => {
      event.preventDefault();
      if (!dialogProduct || busy) return;
      busy = true;
      const submitEl = $('[data-dialog-submit]', productForm);
      if (submitEl) { submitEl.disabled = true; submitEl.textContent = 'Agregando...'; }
      const noteEl = $('[data-dialog-note]', productForm);
      const notes = noteEl ? noteEl.value.trim().slice(0, config.maxNoteLength || 200) : '';
      try {
        const payload = await request(urls.cartAdd, {
          product_id: dialogProduct.id,
          quantity: dialogQty,
          notes: notes,
        });
        if (payload.cart) applyCart(payload.cart);
        dialog.close();
        toast(`${dialogProduct.name} agregado a tu pedido.`);
      } catch (error) {
        toast(error.message || 'No pudimos agregar el producto.', 'error');
        if (submitEl) { submitEl.disabled = false; submitEl.textContent = 'Agregar al pedido'; }
      } finally {
        busy = false;
      }
    });
  }

  /* ------------------------------------------------------------------ */
  /* Checkout                                                            */
  /* ------------------------------------------------------------------ */
  const deliveryRadios = $$('input[name="delivery_method"]', checkoutForm || document);
  const addressField = $('[data-address-field]');
  const addressInput = $('#id_address');
  const locationUrlInput = $('#id_location_url');
  const latitudeInput = $('#id_latitude');
  const longitudeInput = $('#id_longitude');
  const useLocationButton = $('[data-use-location]');
  const locationStatusEl = $('[data-location-status]');
  const paymentSelect = checkoutForm ? $('#id_payment_method', checkoutForm) : null;
  const paymentNoteEl = $('[data-payment-note]');
  const deliveryFeeAmount = () => Number(config.deliveryFee) || 0;
  const getDeliveryMethod = () => {
    const checked = deliveryRadios.find((radio) => radio.checked);
    return checked ? checked.value : 'delivery';
  };
  const getPaymentMethod = () => (paymentSelect ? paymentSelect.value : 'mercadopago');
  const computeDeliveryFee = () => (getDeliveryMethod() === 'delivery' ? deliveryFeeAmount() : 0);
  const computeTotal = () => (Number(cart.subtotal) || 0) + computeDeliveryFee();

  const setLocationStatus = (message, type = '') => {
    if (!locationStatusEl) return;
    locationStatusEl.textContent = message || '';
    locationStatusEl.dataset.type = type;
  };

  const updatePaymentNote = () => {
    const method = getPaymentMethod();
    const totalText = moneyFormat(computeTotal());
    const label = $('[data-submit-label]', checkoutForm || document);
    if (method === 'mercadopago' || method === 'webpay') {
      if (paymentNoteEl) paymentNoteEl.textContent = `Te redirigiremos a Mercado Pago para pagar ${totalText}.`;
      if (label) label.textContent = 'Ir a pagar con Mercado Pago';
    } else {
      if (paymentNoteEl) paymentNoteEl.textContent = `Pagarás ${totalText} al recibir tu pedido (efectivo o tarjeta en el lugar).`;
      if (label) label.textContent = 'Confirmar pedido';
    }
  };

  const updateTotals = () => {
    const subtotal = Number(cart.subtotal) || 0;
    const isDelivery = getDeliveryMethod() === 'delivery';
    const fee = computeDeliveryFee();
    const total = subtotal + fee;
    $$('[data-checkout-subtotal]').forEach((el) => { el.textContent = moneyFormat(subtotal); });
    $$('[data-checkout-fee]').forEach((el) => { el.textContent = moneyFormat(fee); });
    $$('[data-checkout-fee-row]').forEach((el) => { el.hidden = !isDelivery; });
    $$('[data-checkout-total]').forEach((el) => { el.textContent = moneyFormat(total); });
    const summaryTotal = $('[data-checkout-summary-total]');
    if (summaryTotal) summaryTotal.textContent = moneyFormat(total);
    updatePaymentNote();
  };

  const syncAddressField = () => {
    if (!addressField || !addressInput) return;
    const isDelivery = getDeliveryMethod() === 'delivery';
    addressField.hidden = !isDelivery;
    addressInput.required = isDelivery;
    if (!isDelivery) {
      const error = $('[data-error-for="address"]');
      if (error) error.textContent = '';
      addressInput.classList.remove('is-invalid');
    }
    updateTotals();
  };
  deliveryRadios.forEach((radio) => radio.addEventListener('change', syncAddressField));
  if (paymentSelect) paymentSelect.addEventListener('change', updatePaymentNote);
  syncAddressField();

  if (locationUrlInput) {
    locationUrlInput.addEventListener('input', () => {
      if (latitudeInput) latitudeInput.value = '';
      if (longitudeInput) longitudeInput.value = '';
      setLocationStatus(locationUrlInput.value.trim() ? 'Enlace de mapa agregado.' : '');
    });
  }

  if (useLocationButton) {
    useLocationButton.addEventListener('click', () => {
      if (getDeliveryMethod() !== 'delivery') return;
      if (!('geolocation' in navigator)) {
        setLocationStatus('Tu navegador no permite obtener la ubicación. Pega el enlace de Google Maps.', 'error');
        return;
      }
      useLocationButton.disabled = true;
      setLocationStatus('Obteniendo tu ubicación...');
      navigator.geolocation.getCurrentPosition(
        (position) => {
          const lat = Number(position.coords.latitude).toFixed(6);
          const lng = Number(position.coords.longitude).toFixed(6);
          if (latitudeInput) latitudeInput.value = lat;
          if (longitudeInput) longitudeInput.value = lng;
          useLocationButton.disabled = false;
          setLocationStatus('Ubicación fijada. El repartidor la abrirá en Google Maps.', 'success');
        },
        (error) => {
          useLocationButton.disabled = false;
          let message = 'No pudimos obtener tu ubicación. Pega el enlace de Google Maps.';
          if (error && error.code === 1) message = 'Permiso de ubicación denegado. Pega el enlace de Google Maps.';
          if (error && error.code === 3) message = 'La ubicación tardó demasiado. Inténtalo de nuevo o pega el enlace.';
          setLocationStatus(message, 'error');
        },
        { enableHighAccuracy: true, timeout: 12000, maximumAge: 0 }
      );
    });
  }

  const clearFormErrors = () => {
    if (!checkoutForm) return;
    $$('.field-error', checkoutForm).forEach((el) => { el.textContent = ''; });
    $$('.is-invalid', checkoutForm).forEach((el) => { el.classList.remove('is-invalid'); });
    const banner = $('[data-form-error]', checkoutForm);
    if (banner) { banner.hidden = true; banner.textContent = ''; }
  };

  const showFormErrors = (errors) => {
    if (!checkoutForm || !errors) return;
    clearFormErrors();
    let firstInvalid = null;
    let general = '';
    Object.keys(errors).forEach((field) => {
      const message = (errors[field] || []).join(' ');
      if (!message) return;
      const errorEl = $(`[data-error-for="${field}"]`, checkoutForm);
      if (errorEl) {
        errorEl.textContent = message;
        const input = checkoutForm.querySelector(`[name="${field}"]`);
        if (input) {
          input.classList.add('is-invalid');
          if (!firstInvalid) firstInvalid = input;
        }
      } else {
        general += (general ? ' ' : '') + message;
      }
    });
    if (general) {
      const banner = $('[data-form-error]', checkoutForm);
      if (banner) { banner.hidden = false; banner.textContent = general; }
    }
    if (firstInvalid && typeof firstInvalid.focus === 'function') {
      firstInvalid.focus({ preventScroll: false });
      if (typeof firstInvalid.scrollIntoView === 'function') {
        firstInvalid.scrollIntoView({ behavior: 'smooth', block: 'center' });
      }
    }
  };

  if (checkoutForm) {
    checkoutForm.addEventListener('input', (event) => {
      const field = event.target;
      if (!field.name) return;
      field.classList.remove('is-invalid');
      const errorEl = $(`[data-error-for="${field.name}"]`, checkoutForm);
      if (errorEl) errorEl.textContent = '';
    });

    checkoutForm.addEventListener('submit', async (event) => {
      event.preventDefault();
      if (busy) return;
      clearFormErrors();

      const selectedDelivery = deliveryRadios.find((radio) => radio.checked);
      const deliveryMethod = selectedDelivery ? selectedDelivery.value : '';
      const rawLocation = deliveryMethod === 'delivery' && locationUrlInput ? locationUrlInput.value.trim() : '';
      const locationUrl = rawLocation && !/^https?:\/\//i.test(rawLocation) ? 'https://' + rawLocation : rawLocation;
      const data = {
        customer_name: ($('#id_customer_name', checkoutForm) || {}).value || '',
        customer_phone: ($('#id_customer_phone', checkoutForm) || {}).value || '',
        delivery_method: deliveryMethod,
        address: deliveryMethod === 'delivery' && addressInput ? addressInput.value : '',
        location_url: locationUrl,
        latitude: deliveryMethod === 'delivery' && latitudeInput ? latitudeInput.value : '',
        longitude: deliveryMethod === 'delivery' && longitudeInput ? longitudeInput.value : '',
        payment_method: ($('#id_payment_method', checkoutForm) || {}).value || '',
        notes: ($('#id_notes', checkoutForm) || {}).value || '',
      };

      const localErrors = {};
      if (data.customer_name.trim().length < 2) localErrors.customer_name = ['Ingresa tu nombre completo.'];
      const digits = data.customer_phone.replace(/\D/g, '');
      if (digits.length < 8 || digits.length > 15) localErrors.customer_phone = ['Ingresa un teléfono válido, por ejemplo +56 9 1234 5678.'];
      if (deliveryMethod === 'delivery' && data.address.trim().length < 5) localErrors.address = ['Ingresa la dirección de entrega (calle, número y referencias).'];
      if (deliveryMethod === 'delivery' && locationUrl) {
        try {
          const host = new URL(locationUrl).hostname.toLowerCase();
          const allowed = host === 'goo.gl' || host.endsWith('.goo.gl') || host === 'google.com' || host.endsWith('.google.com') || host === 'google.cl' || host.endsWith('.google.cl');
          if (!allowed) localErrors.location_url = ['El enlace debe ser de Google Maps (por ejemplo https://maps.app.goo.gl/...).'];
        } catch (error) {
          localErrors.location_url = ['Pega un enlace de Google Maps válido.'];
        }
      }
      if (Object.keys(localErrors).length) {
        showFormErrors(localErrors);
        return;
      }

      busy = true;
      const submitButton = $('[data-submit-order]', checkoutForm);
      const submitLabel = $('[data-submit-label]', checkoutForm);
      if (submitButton) submitButton.disabled = true;
      if (submitLabel) submitLabel.textContent = 'Enviando pedido...';
      try {
        const payload = await request(urls.createOrder, data);
        if (payload.redirect_url) {
          window.location.href = payload.redirect_url;
          return;
        }
        throw new Error('No pudimos generar tu pedido. Inténtalo nuevamente.');
      } catch (error) {
        if (error && error.errors) showFormErrors(error.errors);
        else {
          const banner = $('[data-form-error]', checkoutForm);
          if (banner) { banner.hidden = false; banner.textContent = error.message || 'No pudimos generar tu pedido. Revisa tu conexión e inténtalo otra vez.'; }
        }
        if (submitButton) submitButton.disabled = false;
        if (submitLabel) submitLabel.textContent = 'Confirmar pedido';
      } finally {
        busy = false;
      }
    });
  }

  /* ------------------------------------------------------------------ */
  /* Categorías activas al hacer scroll                                  */
  /* ------------------------------------------------------------------ */
  const categoryLinks = $$('[data-category-link]');
  const categorySections = $$('[data-category-section]');
  if (categoryLinks.length && categorySections.length && 'IntersectionObserver' in window) {
    const observer = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (!entry.isIntersecting) return;
        const slug = entry.target.dataset.categorySection;
        categoryLinks.forEach((link) => {
          link.classList.toggle('is-active', link.dataset.categoryLink === slug);
        });
      });
    }, { rootMargin: '-130px 0px -65% 0px', threshold: 0 });
    categorySections.forEach((section) => observer.observe(section));
  }

  /* ------------------------------------------------------------------ */
  /* Arranque                                                            */
  /* ------------------------------------------------------------------ */
  applyCart(cart);

  const params = new URLSearchParams(window.location.search);
  const wantsCheckout = params.get('carrito') === '1' || window.location.hash === '#checkout';
  const wantsCart = window.location.hash === '#cart';
  if (wantsCheckout) {
    openCart((cart.items || []).length ? 'checkout' : 'cart');
  } else if (wantsCart) {
    openCart('cart');
  }
})();
