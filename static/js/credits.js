const form = document.querySelector('[data-credit-autocomplete]');

if (form) {
  const inputs = [...form.querySelectorAll('[data-credit-suggest]')];
  const valuesOnFocus = new WeakMap();
  let exportClickPending = false;
  form.querySelector('[data-credit-export]')?.addEventListener('pointerdown', () => {
    exportClickPending = true;
    setTimeout(() => { exportClickPending = false; }, 1000);
  });
  form.addEventListener('focusin', (event) => {
    if (event.target.matches('[data-credit-suggest]')) {
      valuesOnFocus.set(event.target, event.target.value);
    }
  });
  form.addEventListener('focusout', (event) => {
    if (event.target.matches('[data-credit-suggest]')
        && !exportClickPending
        && !event.relatedTarget?.matches('[data-credit-export]')
        && event.target.value !== valuesOnFocus.get(event.target)) {
      form.requestSubmit();
    }
  });
  form.addEventListener('change', (event) => {
    if (event.target.matches('select[name="ordering"]')) {
      form.requestSubmit();
    }
  });

  inputs.forEach((input) => {
    const list = document.getElementById(input.getAttribute('aria-controls'));
    if (!list) return;
    let timer;
    let controller;
    let activeIndex = -1;
    let browsing = false;
    let hasMore = false;
    let nextOffset = 0;
    let loading = false;

    const options = () => [...list.querySelectorAll('[role="option"]')];
    const close = () => {
      list.hidden = true;
      input.setAttribute('aria-expanded', 'false');
      input.removeAttribute('aria-activedescendant');
      activeIndex = -1;
    };
    const activate = (index) => {
      const items = options();
      if (!items.length) return;
      activeIndex = (index + items.length) % items.length;
      items.forEach((item, itemIndex) => {
        item.setAttribute('aria-selected', String(itemIndex === activeIndex));
      });
      input.setAttribute('aria-activedescendant', items[activeIndex].id);
      items[activeIndex].scrollIntoView({ block: 'nearest' });
    };
    const select = (value) => {
      input.value = value;
      close();
      form.requestSubmit();
    };
    const show = (values, append = false) => {
      if (!append) {
        list.replaceChildren();
        activeIndex = -1;
        input.removeAttribute('aria-activedescendant');
      }
      values.forEach((value, index) => {
        const button = document.createElement('button');
        button.type = 'button';
        button.id = `${input.id}-option-${append ? nextOffset + index : index}`;
        button.className = 'credit-suggestion';
        button.setAttribute('role', 'option');
        button.setAttribute('aria-selected', 'false');
        button.textContent = value;
        button.addEventListener('click', () => select(value));
        list.append(button);
      });
      list.hidden = !options().length;
      input.setAttribute('aria-expanded', String(!list.hidden));
    };
    const load = async (append = false) => {
      if (append && (loading || !hasMore || !browsing)) return;
      if (!append) controller?.abort();
      const currentController = new AbortController();
      controller = currentController;
      loading = true;
      const params = new URLSearchParams(new FormData(form));
      params.delete('ordering');
      params.set('field', input.name);
      if (browsing) {
        params.set('browse', '1');
        params.set('offset', String(append ? nextOffset : 0));
      } else {
        params.set('term', input.value.trim());
      }
      try {
        const response = await fetch(`${form.dataset.optionsUrl}?${params}`, {
          credentials: 'same-origin', signal: currentController.signal,
        });
        if (!response.ok || document.activeElement !== input) return;
        const data = await response.json();
        if (currentController.signal.aborted) return;
        show(data.options || [], append);
        hasMore = Boolean(data.has_more);
        nextOffset = (append ? nextOffset : 0) + (data.options || []).length;
      } catch (error) {
        if (error.name !== 'AbortError') close();
      } finally {
        if (controller === currentController) loading = false;
      }
    };
    const schedule = (delay, showAll = false) => {
      clearTimeout(timer);
      controller?.abort();
      browsing = showAll;
      hasMore = false;
      nextOffset = 0;
      timer = setTimeout(() => load(), delay);
    };

    input.addEventListener('focus', () => schedule(0, true));
    input.addEventListener('click', () => schedule(0, true));
    input.addEventListener('input', () => schedule(250));
    list.addEventListener('scroll', () => {
      if (list.scrollTop + list.clientHeight >= list.scrollHeight - 40) load(true);
    });
    input.addEventListener('keydown', (event) => {
      if (list.hidden) return;
      if (event.key === 'ArrowDown') {
        event.preventDefault();
        activate(activeIndex + 1);
      } else if (event.key === 'ArrowUp') {
        event.preventDefault();
        activate(activeIndex - 1);
      } else if (event.key === 'Enter' && activeIndex >= 0) {
        event.preventDefault();
        select(options()[activeIndex].textContent);
      } else if (event.key === 'Escape') {
        close();
      }
    });
    list.addEventListener('pointerdown', (event) => event.preventDefault());
    document.addEventListener('pointerdown', (event) => {
      if (!input.parentElement.contains(event.target)) close();
    });
    input.addEventListener('blur', () => {
      clearTimeout(timer);
      controller?.abort();
      close();
    });
  });
}

const tableWrap = document.querySelector('.credit-table-wrap');
const tableBody = tableWrap?.querySelector('tbody');
const pagination = document.querySelector('.credit-pagination');
const loadStatus = document.querySelector('.credit-load-status');

if (tableWrap && tableBody && pagination && loadStatus) {
  const nextButton = pagination.querySelector('[data-credit-next]');
  let nextHref = nextButton?.getAttribute('href') || null;
  let loading = false;
  const total = Number(document.querySelector('[data-credit-total]')?.dataset.creditTotal || 0);

  const resizeTable = () => {
    const available = window.innerHeight - tableWrap.getBoundingClientRect().top - 24;
    tableWrap.style.setProperty('--credit-table-height', `${Math.max(140, available)}px`);
  };

  const loadMore = async () => {
    if (loading || !nextHref) return;
    loading = true;
    loadStatus.textContent = 'Carregando mais linhas…';
    try {
      const response = await fetch(nextHref, { credentials: 'same-origin' });
      if (!response.ok) throw new Error('Não foi possível carregar a próxima página.');
      const documentPage = new DOMParser().parseFromString(await response.text(), 'text/html');
      const nextBody = documentPage.querySelector('.credit-table tbody');
      if (!nextBody || !nextBody.children.length) throw new Error('A próxima página não retornou linhas.');
      tableBody.append(...nextBody.children);
      nextHref = documentPage.querySelector('[data-credit-next]')?.getAttribute('href') || null;
      if (nextHref && nextButton) nextButton.href = nextHref;
      loadStatus.textContent = nextHref
        ? `${tableBody.children.length} de ${total} linhas carregadas`
        : `Todas as ${total} linhas foram carregadas`;
    } catch (error) {
      loadStatus.textContent = `${error.message} Use “Próxima” para continuar.`;
      pagination.hidden = false;
      return;
    } finally {
      loading = false;
    }
    if (nextHref && tableWrap.scrollHeight <= tableWrap.clientHeight + 240) loadMore();
  };

  const checkScroll = () => {
    if (tableWrap.scrollTop + tableWrap.clientHeight >= tableWrap.scrollHeight - 240) loadMore();
  };

  pagination.hidden = true;
  resizeTable();
  tableWrap.addEventListener('scroll', checkScroll);
  window.addEventListener('resize', () => { resizeTable(); checkScroll(); });
  checkScroll();
}
