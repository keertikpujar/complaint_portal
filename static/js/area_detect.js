/* Fills in State, District, Taluk, Gram Panchayat and ward from a map pin.
   1. asks OpenStreetMap (Nominatim) which places are at the spot (free, no key),
   2. sends those names to our /api/locate, which matches them with the official list and with
      complaints filed nearby,
   3. selects the answer in the picker. It is only a suggestion: the citizen can change it.   */
(function () {
  'use strict';
  const root = document.querySelector('.gp-picker[data-mode="select"]');
  const note = document.getElementById('area-note');
  if (!root || !note) return;
  const ward = document.querySelector('select[name=ward]');
  const initialText = note.textContent;
  let latest = 0;
  let timer = null;

  async function reverse(lat, lng) {
    const url = 'https://nominatim.openstreetmap.org/reverse?format=jsonv2&addressdetails=1&zoom=16' +
                '&accept-language=en&lat=' + encodeURIComponent(lat) + '&lon=' + encodeURIComponent(lng);
    const res = await fetch(url);
    if (!res.ok) throw new Error('Nominatim ' + res.status);
    const data = await res.json();
    return data.address || {};
  }

  function show(text, kind) {
    note.textContent = text;
    note.className = 'area-note' + (kind ? ' ' + kind : '');
  }

  async function detect(lat, lng) {
    const mine = ++latest;
    show('Finding the Gram Panchayat for this spot...');
    let address = {};
    try { address = await reverse(lat, lng); } catch (e) { /* still try with nearby complaints */ }
    let r;
    try {
      const res = await fetch('/api/locate?lat=' + encodeURIComponent(lat) + '&lng=' + encodeURIComponent(lng) +
                              '&address=' + encodeURIComponent(JSON.stringify(address)));
      r = await res.json();
      if (!res.ok) throw new Error(r.error || 'error');
    } catch (e) {
      if (mine === latest) show('Could not detect the area automatically. Please choose it from the lists below.', 'warn');
      return;
    }
    if (mine !== latest) return;                       // a newer pin replaced this one
    if (r.state) await root._setValues({ state: r.state, district: r.district, block: r.block, gp: r.gp });
    if (mine !== latest) return;
    if (r.ward && ward) { ward.value = r.ward; ward.dispatchEvent(new Event('change')); }
    root.querySelector('.gp-gp').dispatchEvent(new Event('change'));
    show(r.message, r.level === 'gp' ? 'ok' : 'warn');
  }

  window.AreaDetect = { detect: detect };

  document.addEventListener('pin-set', function (e) {          // the complaint form announces every new pin
    clearTimeout(timer);
    timer = setTimeout(function () { detect(e.detail.lat, e.detail.lng); }, 500);
  });

  const button = document.getElementById('btn-detect-area');    // the registration page has its own button
  if (button) {
    button.addEventListener('click', function () {
      if (!navigator.geolocation) { show('This browser cannot detect your location.', 'warn'); return; }
      show('Detecting your location...');
      button.disabled = true;
      navigator.geolocation.getCurrentPosition(function (pos) {
        button.disabled = false;
        detect(pos.coords.latitude, pos.coords.longitude);
      }, function () {
        button.disabled = false;
        show('Location permission was blocked or unavailable. Please choose your Gram Panchayat from the lists.', 'warn');
      }, { enableHighAccuracy: true, timeout: 15000, maximumAge: 0 });
    });
  }
  if (initialText && !initialText.trim()) note.textContent = '';
})();
