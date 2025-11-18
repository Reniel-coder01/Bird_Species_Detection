// icons-replace.js
// Replace <i class="fas fa-..."> placeholders with lightweight inline SVGs
(() => {
  const ICONS = {
    'fa-bird': `<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="currentColor"><path d="M4 12c1-2 4-4 7-4 1 0 2 .5 3 1.2C16.8 9.2 18 10 20 10c0 0-1.1 3-5 4-3.3.9-6 0-8-2zM21 7c-.6 0-1 .4-1 1 0 .6.4 1 1 1 .6 0 1-.4 1-1 0-.6-.4-1-1-1z"/></svg>`,
    'fa-user-circle': `<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="currentColor"><circle cx="12" cy="8" r="3"/><path d="M12 15c-3 0-5 1.5-5 2.5V19h10v-1.5C17 16.5 15 15 12 15z"/></svg>`,
    'fa-user': `<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="currentColor"><circle cx="12" cy="8" r="3"/><path d="M12 14c-3 0-5 1.5-5 2.5V18h10v-1.5C17 15.5 15 14 12 14z"/></svg>`,
    'fa-times': `<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="currentColor"><path d="M6 6l12 12M18 6L6 18" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" fill="none"/></svg>`,
    'fa-sign-out-alt': `<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="currentColor"><path d="M10 17l5-5-5-5v3H3v4h7v3z"/><path d="M19 3v18h-2V3h2z"/></svg>`,
    'fa-video': `<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="currentColor"><rect x="2" y="6" width="14" height="12" rx="2" ry="2"/><path d="M20 8l4-2v12l-4-2z"/></svg>`,
    'fa-file-alt': `<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="currentColor"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/></svg>`,
    'fa-chart-bar': `<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="currentColor"><rect x="3" y="11" width="4" height="10"/><rect x="9" y="7" width="4" height="14"/><rect x="15" y="3" width="4" height="18"/></svg>`,
    'fa-server': `<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="currentColor"><ellipse cx="12" cy="6" rx="9" ry="3"/><path d="M3 6v6c0 1.7 4 3 9 3s9-1.3 9-3V6"/><path d="M3 12v6c0 1.7 4 3 9 3s9-1.3 9-3v-6"/></svg>`,
    'fa-folder-open': `<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="currentColor"><path d="M2 7a2 2 0 0 1 2-2h5l2 2h9a2 2 0 0 1 2 2v6H2z"/></svg>`,
    'fa-archive': `<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="currentColor"><rect x="3" y="3" width="18" height="4" rx="1"/><path d="M21 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7"/><rect x="9" y="11" width="6" height="2" rx="1"/></svg>`,
    'fa-check': `<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="currentColor"><path d="M20 6L9 17l-5-5" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" fill="none"/></svg>`
  };

  function replaceIcons(root=document) {
    const nodes = Array.from(root.querySelectorAll('i'));
    nodes.forEach(n => {
      const cls = Array.from(n.classList).find(c => c.startsWith('fa-'));
      if (!cls) return;
      const svg = ICONS[cls];
      if (!svg) return;
      const span = document.createElement('span');
      span.className = 'inline-icon ' + cls;
      span.setAttribute('role','img');
      span.setAttribute('aria-hidden','true');
      span.innerHTML = svg;
      // inherit size/color
      span.style.display = 'inline-flex';
      span.style.width = '1.2em';
      span.style.height = '1.2em';
      span.style.verticalAlign = 'middle';
      span.style.fill = 'currentColor';
      n.replaceWith(span);
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => replaceIcons(document));
  } else {
    replaceIcons(document);
  }

  // Observer to replace icons in dynamically loaded fragments
  const observer = new MutationObserver(mutations => {
    mutations.forEach(m => {
      m.addedNodes.forEach(node => {
        if (node.nodeType === 1) replaceIcons(node);
      });
    });
  });
  observer.observe(document.documentElement, { childList: true, subtree: true });
})();
