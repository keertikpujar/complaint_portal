/* "Where is the problem?" box on the complaint form:
   - "Use my current location" asks the browser for the device position (works without any key)
   - with a Google Maps key you also get a map: tap it or drag the pin to the exact spot. */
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
  let map = null;
  let marker = null;
  let quiet = false;               // true while restoring a pin after a form error

  const ERRORS = {
    1: 'Location permission was blocked. Allow location for this site in your browser settings and try again.',
    2: 'Your device could not find its position. Try again outdoors or with GPS turned on.',
    3: 'Finding your location took too long. Please try again.'
  };

  async function showMarker(la, ln) {
    if (!map) return;
    const pos = { lat: la, lng: ln };
    if (!marker) {
      marker = await GPMaps.addMarker(map, pos, { draggable: true, title: 'Problem location' });
      marker.addListener('dragend', function () {
        const p = marker.position;
        setPoint(GPMaps.latOf(p), GPMaps.lngOf(p), null, false);
      });
    } else {
      marker.position = pos;
    }
    map.setCenter(pos);
    if (map.getZoom() < 16) map.setZoom(17);
  }

  function setPoint(la, ln, accuracy, moveMarker) {
    lat.value = la.toFixed(6);
    lng.value = ln.toFixed(6);
    status.textContent = 'Pin set: ' + la.toFixed(5) + ', ' + ln.toFixed(5) +
      (accuracy ? ' (about ' + Math.round(accuracy) + ' m accuracy)' : '');
    link.href = GPMaps.viewLink(la.toFixed(6), ln.toFixed(6));
    link.hidden = false;
    btnClear.hidden = false;
    if (moveMarker !== false) showMarker(la, ln);
    if (!quiet) document.dispatchEvent(new CustomEvent('pin-set', { detail: { lat: la, lng: ln } }));
  }

  function clearPoint() {
    lat.value = '';
    lng.value = '';
    status.textContent = 'No location pin yet.';
    link.hidden = true;
    btnClear.hidden = true;
    if (marker) { marker.map = null; marker = null; }
  }

  btnLocate.addEventListener('click', function () {
    if (!navigator.geolocation) {
      status.textContent = 'This browser cannot detect your location.';
      return;
    }
    status.textContent = 'Detecting your location...';
    btnLocate.disabled = true;
    navigator.geolocation.getCurrentPosition(function (pos) {
      btnLocate.disabled = false;
      setPoint(pos.coords.latitude, pos.coords.longitude, pos.coords.accuracy);
    }, function (err) {
      btnLocate.disabled = false;
      status.textContent = ERRORS[err.code] || 'Could not detect your location.';
    }, { enableHighAccuracy: true, timeout: 15000, maximumAge: 0 });
  });
  btnClear.addEventListener('click', clearPoint);

  if (lat.value && lng.value) { quiet = true; setPoint(parseFloat(lat.value), parseFloat(lng.value), null, false); quiet = false; }
  else status.textContent = 'No location pin yet.';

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
