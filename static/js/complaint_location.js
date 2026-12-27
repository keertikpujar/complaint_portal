/* "Where is the problem?" box on the complaint form:
   - "Use my current location" asks the browser for the device position (works without any key)
   - with a Google Maps key you also get a map: tap it or drag the pin to the exact spot.
   Every time the pin is set, the area is detected and checked against the citizen's registered
   Gram Panchayat. If it falls in a different Gram Panchayat, the pin is removed and the citizen
   sees a clear message. If it matches, the ward is suggested. */
(function () {
  'use strict';
  const lat = document.getElementById('loc-lat');
  const lng = document.getElementById('loc-lng');
  if (!lat) return;
  const status = document.getElementById('loc-status');
  const link = document.getElementById('loc-link');
  const mapEl = document.getElementById('loc-map');
  const btnLocate = document.getElementById('btn-locate');
  const btnClear = document.getElementById('btn-clear');
  const btnDetect = document.getElementById('btn-detect');
  const panel = document.getElementById('detect');
  const radar = document.getElementById('radar');
  const radarCoords = document.getElementById('radar-coords');
  const stepsEl = document.getElementById('detect-steps');
  const mapScan = document.getElementById('map-scan');
  const wardSelect = document.getElementById('ward-select');
  const gpInput = document.querySelector('.gp-gp');
  const registeredGpCode = gpInput ? gpInput.value.trim() : '';
  const registeredGpName = gpInput ? (gpInput.dataset.name || '').trim() : '';
  const LOCATE_URL = '/api/locate';
  let map = null;
  let marker = null;
  let runId = 0;                                   // a newer detection cancels an older one

  const ERRORS = {
    1: GPT('Location permission was blocked. Allow location for this site in your browser settings and try again.'),
    2: GPT('Your device could not find its position. Try again outdoors or with GPS turned on.'),
    3: GPT('Finding your location took too long. Please try again.')
  };

  function setStatus(text, isError) {
    status.textContent = text;
    status.classList.toggle('loc-error', Boolean(isError));
  }

  async function showMarker(la, ln) {
    if (!map) return;
    const pos = { lat: la, lng: ln };
    if (!marker) {
      marker = await GPMaps.addMarker(map, pos, { draggable: true, title: GPT('Problem location'), pulse: true });
      marker.addListener('dragend', function () {
        const p = marker.position;
        setPoint(GPMaps.latOf(p), GPMaps.lngOf(p), null, false);
      });
    } else {
      marker.position = pos;
    }
    if (map.getZoom() < 16) await GPMaps.flyTo(map, pos, 17);     // animated zoom-in to the spot
    else map.panTo(pos);
  }

  function setPoint(la, ln, accuracy, moveMarker, skipDetect) {
    lat.value = la.toFixed(6);
    lng.value = ln.toFixed(6);
    setStatus(GPT('Pin set: {lat}, {lng}', { lat: la.toFixed(5), lng: ln.toFixed(5) }) +
      (accuracy ? ' ' + GPT('(about {m} m accuracy)', { m: Math.round(accuracy) }) : ''), false);
    link.href = GPMaps.viewLink(la.toFixed(6), ln.toFixed(6));
    link.hidden = false;
    btnClear.hidden = false;
    btnDetect.hidden = false;
    if (moveMarker !== false) showMarker(la, ln);
    if (!skipDetect) detectArea(la, ln);
  }

  function clearPoint(keepMessage) {
    lat.value = '';
    lng.value = '';
    if (!keepMessage) setStatus(GPT('No location pin yet.'), false);
    link.hidden = true;
    btnClear.hidden = true;
    btnDetect.hidden = true;
    runId++;
    panel.hidden = true;
    mapScan.hidden = true;
    if (marker) { marker.map = null; marker = null; }
  }

  // ------------------------------------------------------------------ area detection
  const sleep = function (ms) { return new Promise(function (r) { setTimeout(r, ms); }); };
  const li = function (name) { return stepsEl.querySelector('[data-step="' + name + '"]'); };

  function stepState(name, state, text) {
    const item = li(name);
    if (!item) return;
    item.className = state || '';
    item.querySelector('b').textContent = text || '';
  }

  function resetSteps() {
    stepsEl.querySelectorAll('li').forEach(function (item) { item.className = ''; item.querySelector('b').textContent = ''; });
    radar.className = 'radar';
  }

  function wardOption(value) {
    return wardSelect && Array.prototype.some.call(wardSelect.options, function (o) { return o.value === String(value); });
  }

  async function detectArea(la, ln) {
    const me = ++runId;
    const alive = function () { return me === runId; };
    resetSteps();
    panel.hidden = false;
    radarCoords.textContent = la.toFixed(4) + ', ' + ln.toFixed(4);
    if (map) mapScan.hidden = false;
    stepState('locate', 'done', la.toFixed(4) + ', ' + ln.toFixed(4));
    stepState('address', 'active');
    await sleep(400);

    // 1. names of the place: Google (in the browser) when there is a key, else the server asks OpenStreetMap
    let url = LOCATE_URL + '?lat=' + la.toFixed(6) + '&lng=' + ln.toFixed(6);
    if (GPMaps.hasKey) {
      const geo = await GPMaps.reverseGeocode({ lat: la, lng: ln });
      if (geo) url += '&c=' + encodeURIComponent(JSON.stringify(geo.components)) + '&addr=' + encodeURIComponent(geo.address || '');
    }
    let data = null;
    try {
      const res = await fetch(url, { headers: { 'Accept': 'application/json' } });
      data = await res.json();
    } catch (e) {
      data = { ok: false, error: GPT('Could not reach the server. You can still submit the complaint for your registered Gram Panchayat.') };
    }
    if (!alive()) return;
    mapScan.hidden = true;
    radar.classList.add('found');
    if (!data.ok) {
      stepState('address', 'skip', GPT('not available'));
      setStatus(data.error || GPT('Could not detect the area. You can still submit the complaint for your registered Gram Panchayat.'), false);
      return;
    }
    stepState('address', 'done', data.address ? data.address.split(',').slice(0, 2).join(',') : '');

    // 2. check detected Gram Panchayat against the citizen's registered Gram Panchayat
    const detectedGp = data.gp && data.gp.code ? data.gp : null;
    if (detectedGp && registeredGpCode && String(detectedGp.code) !== String(registeredGpCode)) {
      const msg = GPT('This location is in {detected} Gram Panchayat. You can file complaints only for {registered}.',
        { detected: detectedGp.name, registered: registeredGpName });
      clearPoint(true);
      setStatus(msg, true);
      return;
    }

    ['state', 'district', 'block', 'gp'].forEach(function (l) {
      const info = data[l];
      if (info && info.name) stepState(l, 'done', info.name);
      else if (l === 'block' && data.district && data.district.code) stepState(l, 'skip', GPT('not used in this state'));
      else stepState(l, 'skip', GPT('not detected'));
    });

    // 3. ward suggestion (only when pin did not conflict with registered GP)
    stepState('ward', 'active');
    await sleep(300);
    if (!alive()) return;
    if (data.ward && data.ward.value && wardOption(data.ward.value) && wardSelect) {
      wardSelect.value = String(data.ward.value);
      wardSelect.dispatchEvent(new Event('change'));
      const label = document.getElementById('ward-label');
      if (label) { label.classList.remove('auto-filled'); void label.offsetWidth; label.classList.add('auto-filled'); }
      stepState('ward', 'done', GPT('Ward {n}', { n: data.ward.value }));
    } else {
      stepState('ward', 'skip', GPT('please choose'));
    }
    radar.classList.add('done');

    if (detectedGp) {
      setStatus(data.ward && data.ward.detail
        ? GPT('Location matches your registered Gram Panchayat ({registered}). Please check the ward ({detail}).',
            { registered: registeredGpName, detail: data.ward.detail })
        : GPT('Location matches your registered Gram Panchayat ({registered}). Please choose the ward.',
            { registered: registeredGpName }), false);
    } else {
      setStatus(GPT('Could not match this spot to a Gram Panchayat. You can still submit the complaint for {registered}.',
        { registered: registeredGpName }), false);
    }
  }

  btnDetect.addEventListener('click', function () {
    if (lat.value && lng.value) detectArea(parseFloat(lat.value), parseFloat(lng.value));
  });

  btnLocate.addEventListener('click', function () {
    if (!navigator.geolocation) {
      setStatus(GPT('This browser cannot detect your location.'), false);
      return;
    }
    setStatus(GPT('Detecting your location...'), false);
    btnLocate.disabled = true;
    navigator.geolocation.getCurrentPosition(function (pos) {
      btnLocate.disabled = false;
      setPoint(pos.coords.latitude, pos.coords.longitude, pos.coords.accuracy);
    }, function (err) {
      btnLocate.disabled = false;
      setStatus(ERRORS[err.code] || GPT('Could not detect your location.'), false);
    }, { enableHighAccuracy: true, timeout: 15000, maximumAge: 0 });
  });
  btnClear.addEventListener('click', function () { clearPoint(false); });

  if (lat.value && lng.value) setPoint(parseFloat(lat.value), parseFloat(lng.value), null, false, true);
  else status.textContent = GPT('No location pin yet.');

  if (GPMaps.hasKey) {
    const start = lat.value && lng.value ? { lat: parseFloat(lat.value), lng: parseFloat(lng.value) } : null;
    GPMaps.createMap(mapEl, start || GPMaps.INDIA, start ? 17 : 5).then(function (m) {
      map = m;
      mapEl.hidden = false;
      map.addListener('click', function (e) { setPoint(e.latLng.lat(), e.latLng.lng(), null); });
      if (start) showMarker(start.lat, start.lng);
    }).catch(function () {
      mapEl.hidden = true;
      status.textContent += ' (The map could not be loaded, but you can still use your current location.)';
    });
    document.addEventListener('gmaps-failed', function () { mapEl.hidden = true; });
  }
})();
