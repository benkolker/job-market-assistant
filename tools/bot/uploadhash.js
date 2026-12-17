// Run before file_upload. Records the SHA-256 of every file the page receives in window.UPH.
(() => {
  if (window.UPH) return 'on';
  window.UPH = [];
  document.addEventListener('change', async e => {
    const t = e.target;
    if (!t || t.type !== 'file') return;
    for (const f of [...t.files]) {
      const h = await crypto.subtle.digest('SHA-256', await f.arrayBuffer());
      window.UPH.push({ name: f.name, size: f.size, sha256: [...new Uint8Array(h)].map(b => b.toString(16).padStart(2, '0')).join('') });
    }
  }, true);
  return 'on';
})()
