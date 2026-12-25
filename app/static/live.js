(() => {
  const tabs = document.querySelectorAll('[data-tab]');
  function show(name) {
    tabs.forEach(t => t.setAttribute('aria-pressed', t.dataset.tab === name));
    document.querySelectorAll('[data-pane]').forEach(p => p.hidden = p.dataset.pane !== name);
  }
  tabs.forEach(t => t.onclick = () => show(t.dataset.tab));
  if (tabs.length) show('queue');
  document.querySelectorAll('table').forEach(table => {
    if (!table.closest('.scroll,.tablewrap,[data-live]')) {
      const wrap = document.createElement('div');
      wrap.className = 'tablewrap';
      table.before(wrap);
      wrap.append(table);
    }
  });
  const badge = document.querySelector('[data-sync]');
  if (!badge) return;
  badge.setAttribute('role','status');
  const delay = Number(badge.dataset.sync) * 1000;
  const customer = document.querySelector('#live-orders');
  let busy = false;
  // Keep editable forms on the current page when validation fails. Never retry a write.
  document.addEventListener('submit', async event => {
    const form = event.target;
    if (!form.matches('#payment form, [data-pane="create"] form, form.form[method="post"]')) return;
    event.preventDefault();
    if (form.dataset.sending) return;
    form.dataset.sending = '1';
    const button = event.submitter;
    if (button) button.disabled = true;
    let alert = form.querySelector('[data-feedback]');
    if (!alert) {
      alert = document.createElement('p');
      alert.dataset.feedback = '';
      alert.setAttribute('role','alert');
      form.prepend(alert);
    }
    alert.textContent = '正在提交…';
    try {
      const res = await fetch(form.action, {
        method: 'POST', body: new FormData(form), headers: {Accept:'text/html'},
        signal: AbortSignal.timeout(20000)
      });
      if (res.redirected && res.ok) {
        location.assign(res.url);
        return;
      }
      const doc = new DOMParser().parseFromString(await res.text(),'text/html');
      alert.textContent = doc.querySelector('[role=alert]')?.textContent ||
        '未能确认操作结果，请先核对最新记录，避免重复提交。';
    } catch {
      alert.textContent = '连接中断，未能确认操作结果。请先核对最新记录，避免重复提交。';
    }
    delete form.dataset.sending;
    if (button) button.disabled = false;
    alert.scrollIntoView({block:'nearest'});
  });
  const edited = new Set();
  document.addEventListener('input', e => {
    const section = e.target.closest('[data-live]');
    if (section) {
      const dirty = [...section.querySelectorAll('input,select,textarea')].some(el =>
        el.tagName === 'SELECT' ? el.selectedIndex !== 0 : el.value !== el.defaultValue);
      if (dirty) edited.add(section);
      else edited.delete(section);
    }
  });
  async function refresh() {
    if (busy || document.hidden) return;
    const form = customer?.querySelector('article form');
    if (customer && (!form || !customer.querySelector('[data-open]'))) {
      badge.textContent = '订单已结束';
      return;
    }
    busy = true;
    try {
      const options = {cache:'no-store', signal:AbortSignal.timeout(10000), headers:{'X-Queue-Refresh':'1'}};
      if (form) Object.assign(options,{method:'POST',body:new FormData(form)});
      const res = await fetch(form ? form.action : badge.dataset.url || location.href, options);
      if (res.redirected || res.status === 401 || res.status === 403) {
        badge.textContent = customer ? '页面已失效，请返回点餐入口重新查询' : '登录已失效或权限已变更，请重新登录';
        return;
      }
      if (!res.ok) throw Error();
      const doc = new DOMParser().parseFromString(await res.text(),'text/html');
      const remote = doc.querySelector('[data-sync]');
      if (!remote) throw Error();
      if (remote.dataset.owner !== badge.dataset.owner) {
        badge.textContent = '登录身份已变更，请重新登录后再操作';
        return;
      }
      let paused = false;
      for (const current of document.querySelectorAll('[data-live]')) {
        const next = doc.getElementById(current.id);
        if (!next) throw Error();
        if (edited.has(current) || current.contains(document.activeElement) && document.activeElement.matches('input,select,textarea')) {
          paused = true;
          continue;
        }
        if (!current.isEqualNode(next)) {
          const left = current.querySelector('.scroll')?.scrollLeft;
          current.replaceChildren(...next.childNodes);
          if (left && current.querySelector('.scroll')) current.querySelector('.scroll').scrollLeft=left;
        }
      }
      badge.textContent = paused ? '编辑中，暂停更新' : '已同步 '+new Date().toLocaleTimeString('zh-CN',{hour12:false});
    } catch {
      badge.textContent = '同步失败，保留上次数据 · 将自动重试';
    } finally { busy=false; }
  }
  setInterval(refresh,delay);
  document.addEventListener('visibilitychange',refresh);
  window.addEventListener('focus',refresh);
})();
