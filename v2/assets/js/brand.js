(() => {
  const root = document.documentElement;
  const toggle = document.querySelector('#look');
  const remember = root.hasAttribute('data-remember-look');
  const key = 'pc-hot-v2-look';
  if (remember) {
    try {
      if (localStorage.getItem(key) === 'original') root.dataset.look = 'original';
    } catch { /* Local storage may be disabled for local files. */ }
  }
  function label() {
    const en = root.lang === 'en';
    toggle.textContent = root.dataset.look === 'brand'
      ? (en ? 'Original' : '看原版') : (en ? 'Lenovo style' : '看联想风格');
  }
  toggle.onclick = () => {
    root.dataset.look = root.dataset.look === 'brand' ? 'original' : 'brand';
    if (remember) {
      try { localStorage.setItem(key, root.dataset.look); } catch { /* Session only. */ }
    }
    label();
  };
  new MutationObserver(label).observe(root, {attributes:true, attributeFilter:['lang']});
  label();
})();
