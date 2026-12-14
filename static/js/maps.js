/* Google Maps helper. Needs an API key (see README). Without a key every page still works:
   the portal then shows coordinates and "Open in Google Maps" links, which need no key. */
window.GPMaps = (function () {
  'use strict';
  const key = document.documentElement.dataset.mapsKey || '';
  const INDIA = { lat: 22.9734, lng: 78.6569 };
  let loader = null;

  function load() {
    if (!key) return Promise.reject(new Error('no key'));
    if (loader) return loader;
    loader = new Promise(function (resolve, reject) {
      window.gm_authFailure = function () {                 // Google calls this when the key or billing is wrong
        document.dispatchEvent(new Event('gmaps-failed'));
        reject(new Error('auth'));
      };
      window.__gmReady = function () { resolve(window.google.maps); };
      const s = document.createElement('script');
      s.src = 'https://maps.googleapis.com/maps/api/js?key=' + encodeURIComponent(key) +
              '&v=weekly&loading=async&libraries=maps,marker,geocoding&callback=__gmReady';
      s.async = true;
      s.onerror = function () { reject(new Error('network')); };
      document.head.appendChild(s);
    });
    return loader;
  }

  async function createMap(el, center, zoom) {
    const maps = await load();
    const lib = await maps.importLibrary('maps');
    return new lib.Map(el, {
      center: center || INDIA, zoom: zoom || 5, mapId: 'DEMO_MAP_ID',
      streetViewControl: false, fullscreenControl: true
    });
  }

  async function addMarker(map, position, options) {
    const marker = await window.google.maps.importLibrary('marker');
    const pin = new marker.PinElement({
      background: (options && options.color) || '#c9503c', borderColor: '#ffffff', glyphColor: '#ffffff'
    });
    let content = pin.element || pin;
    if (options && options.pulse) {                  // pin that drops in and sends out a soft pulse
      const wrap = document.createElement('div');
      wrap.className = 'pin-wrap';
      const ring = document.createElement('span');
      ring.className = 'pin-pulse';
      wrap.appendChild(ring);
      wrap.appendChild(content);
      content = wrap;
    }
    return new marker.AdvancedMarkerElement({
      map: map, position: position, title: (options && options.title) || '',
      content: content, gmpDraggable: !!(options && options.draggable)
    });
  }

  /* Reverse geocoding in the browser (works with a website-restricted key; needs the Geocoding API).
     Resolves {components, address} or null. */
  async function reverseGeocode(position) {
    try {
      const lib = await (await load()).importLibrary('geocoding');
      const res = await new lib.Geocoder().geocode({ location: position });
      const list = (res && res.results) || [];
      const components = [];
      list.slice(0, 6).forEach(function (r) {
        (r.address_components || []).forEach(function (c) {
          components.push({ types: c.types, long_name: c.long_name });
        });
      });
      return components.length ? { components: components, address: list[0] ? list[0].formatted_address : '' } : null;
    } catch (e) {
      return null;                                   // Geocoding API not enabled: the server uses OpenStreetMap
    }
  }

  /* Smooth "fly in": from a wide view down to the exact spot, a little at a time. */
  function flyTo(map, position, finalZoom) {
    return new Promise(function (resolve) {
      const start = Math.min(map.getZoom() || 5, 9);
      map.setZoom(start);
      map.panTo(position);
      let z = start;
      const timer = setInterval(function () {
        z += 1;
        map.setZoom(z);
        if (z >= finalZoom) { clearInterval(timer); map.setCenter(position); resolve(); }
      }, 170);
    });
  }

  function latOf(p) { return typeof p.lat === 'function' ? p.lat() : p.lat; }
  function lngOf(p) { return typeof p.lng === 'function' ? p.lng() : p.lng; }

  return {
    hasKey: !!key, INDIA: INDIA, load: load, createMap: createMap, addMarker: addMarker,
    reverseGeocode: reverseGeocode, flyTo: flyTo,
    latOf: latOf, lngOf: lngOf,
    viewLink: function (lat, lng) { return 'https://www.google.com/maps/search/?api=1&query=' + lat + ',' + lng; },
    directionsLink: function (lat, lng) { return 'https://www.google.com/maps/dir/?api=1&destination=' + lat + ',' + lng; }
  };
})();
