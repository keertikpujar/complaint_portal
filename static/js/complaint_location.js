/* "Where is the problem?" box on the complaint form:
   - "Use my current location" asks the browser for the device position (works without any key)
   - with a Google Maps key you also get a map: tap it or drag the pin to the exact spot.
   Every time the pin is set, the area is detected: State > District > Taluk > Gram Panchayat > Ward
   are selected automatically (with a radar animation and a step list). The citizen can still change them. */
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
  const suggest = document.getElementById('detect-suggest');
  const mapScan = document.getElementById('map-scan');
  const wardSelect = document.getElementById('ward-select');
  const pickerRoot = document.querySelector('.gp-picker');
  const LOCATE_URL = '/api/locate';
  let map = null;
  let marker = null;
  let runId = 0;                                   // a newer detection cancels an older one

  const ERRORS = {
    1: GPT('Location permission was blocked. Allow location for this site in your browser settings and try again.'),
    2: GPT('Your device could not find its position. Try again outdoors or with GPS turned on.'),
    3: GPT('Finding your location took too long. Please try again.')
  };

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
    status.textContent = GPT('Pin set: {lat}, {lng}', { lat: la.toFixed(5), lng: ln.toFixed(5) }) +
      (accuracy ? ' ' + GPT('(about {m} m accuracy)', { m: Math.round(accuracy) }) : '');
    link.href = GPMaps.viewLink(la.toFixed(6), ln.toFixed(6));
    link.hidden = false;
    btnClear.hidden = false;
    btnDetect.hidden = false;
    if (moveMarker !== false) showMarker(la, ln);
    if (!skipDetect) detectArea(la, ln);
  }

  function clearPoint() {
    lat.value = '';
    lng.value = '';
    status.textContent = GPT('No location pin yet.');
    link.hidden = true;
    btnClear.hidden = true;
    btnDetect.hidden = true;
    runId++;
    panel.hidden = true;
    suggest.hidden = true;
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
    suggest.hidden = true;
    suggest.textContent = '';
  }

  function wardOption(value) {
    return wardSelect && Array.prototype.some.call(wardSelect.options, function (o) { return o.value === String(value); });
  }

  function showSuggestions(list, selBase) {
    suggest.textContent = '';
    if (!list || !list.length) { suggest.hidden = true; return; }
    const label = document.createElement('span');
    label.textContent = GPT('Is it one of these Gram Panchayats?');
    suggest.appendChild(label);
    list.forEach(function (g) {
      const b = document.createElement('button');
      b.type = 'button';
      b.textContent = g.name;
      b.addEventListener('click', function () {
        suggest.hidden = true;
        if (pickerRoot && pickerRoot.gpApply) pickerRoot.gpApply(Object.assign({}, selBase, { gp: g.code }));
      });
      suggest.appendChild(b);
    });
    suggest.hidden = false;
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
      data = { ok: false, error: GPT('Could not reach the server. Please choose the area yourself.') };
    }
    if (!alive()) return;
    mapScan.hidden = true;
    radar.classList.add('found');
    if (!data.ok) {
      stepState('address', 'skip', GPT('not available'));
      status.textContent = data.error || GPT('Could not detect the area. Please choose it from the lists.');
      return;
    }
    stepState('address', 'done', data.address ? data.address.split(',').slice(0, 2).join(',') : '');

    // 2. fill the lists one level at a time, with the step list ticking along
    const sel = {
      state: data.state && data.state.code, district: data.district && data.district.code,
      block: data.block ? data.block.code : undefined, gp: data.gp && data.gp.code
    };
    const names = {
      state: data.state && data.state.name, district: data.district && data.district.name,
      block: data.block && data.block.name, gp: data.gp && data.gp.name
    };
    ['state', 'district', 'block', 'gp'].forEach(function (l) { if (names[l]) stepState(l, 'active'); });
    let done = [];
    if (pickerRoot && pickerRoot.gpApply && sel.state) {
      done = await pickerRoot.gpApply(sel, async function (level) {
        if (!alive()) return;
        if (level === 'block-skipped') { stepState('block', 'skip', GPT('not used in this state')); return; }
        stepState(level, 'done', names[level] || '');
        await sleep(280);
      });
    }
    if (!alive()) return;
    ['state', 'district', 'block', 'gp'].forEach(function (l) {
      const item = li(l);
      if (!item.classList.contains('done') && !item.classList.contains('skip')) stepState(l, 'skip', GPT('choose manually'));
    });

    // 3. ward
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

    const complete = done.indexOf('gp') !== -1;
    status.textContent = complete
      ? (data.ward && data.ward.detail
          ? GPT('Area detected from the pin. Please check the Gram Panchayat and ward below ({detail}).', { detail: data.ward.detail })
          : GPT('Area detected from the pin. Please check the Gram Panchayat and ward below (the ward could not be detected, please choose it).'))
      : (done.length ? GPT('Part of the area was detected. Please choose the rest from the lists.')
                     : GPT('Could not match this spot to a Gram Panchayat. Please choose the area from the lists.'));
    if (!complete) showSuggestions(data.suggestions, sel);
  }

  btnDetect.addEventListener('click', function () {
    if (lat.value && lng.value) detectArea(parseFloat(lat.value), parseFloat(lng.value));
  });

  btnLocate.addEventListener('click', function () {
    if (!navigator.geolocation) {
      status.textContent = GPT('This browser cannot detect your location.');
      return;
    }
    status.textContent = GPT('Detecting your location...');
    btnLocate.disabled = true;
    navigator.geolocation.getCurrentPosition(function (pos) {
      btnLocate.disabled = false;
      setPoint(pos.coords.latitude, pos.coords.longitude, pos.coords.accuracy);
    }, function (err) {
      btnLocate.disabled = false;
      status.textContent = ERRORS[err.code] || GPT('Could not detect your location.');
    }, { enableHighAccuracy: true, timeout: 15000, maximumAge: 0 });
  });
  btnClear.addEventListener('click', clearPoint);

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
