// Only the authorized page returns data; no cloud credentials enter the browser.
function startSirajLiveMap(map, initial, areas = [], opts = {}) {
  let lamps = initial, busy = false;
  const markers = new Map();
  const color = s => ({on:'#4CAF7D',off:'#E05C5C',fault:'#F0B429'}[s] || '#9299A5');
  const esc = x => String(x ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const num = x => typeof x === 'number' && Number.isFinite(x) ? x.toFixed(1) : 'Unavailable';
  const validPos = l => Number.isFinite(l.lat) && Number.isFinite(l.lng) && Math.abs(l.lat)<=90 && Math.abs(l.lng)<=180;
  const areaById = new Map(areas.map(a => [a.id, a]));

  // ── Light pollution heatmap (Leaflet.heat) ──────────────────
  // Based on each area's latest WEEKLY AVERAGE ambient lux (same value as the
  // area badge). One fixed color per level, no gradient between levels:
  // Low (<= 6 lux) green · Medium (6–20 lux) amber · High (> 20 lux) red.
  // The glow sits on the area center and on every lamp of that area.
  const LEVEL_COLORS = {Low:'#2ECC8A', Medium:'#F0B429', High:'#E05C5C'};
  const heatLayers = {};
  if (typeof L.heatLayer === 'function') {
    for (const [level, c] of Object.entries(LEVEL_COLORS)) {
      heatLayers[level] = L.heatLayer([], {radius:50, blur:28, maxZoom:16, max:1.0, minOpacity:0.65,
        gradient:{0.0:c, 0.5:c, 1.0:c}});
    }
  }
  const heatToggle = document.getElementById('show-heat');
  function renderHeat() {
    const pts = {Low:[], Medium:[], High:[]};
    for (const a of areas) {
      if (!pts[a.pollution]) continue;
      if (validPos(a)) pts[a.pollution].push([a.lat, a.lng, 1]);
      for (const l of lamps) if (l.area_id === a.id && validPos(l)) pts[a.pollution].push([l.lat, l.lng, 1]);
    }
    const on = !heatToggle || heatToggle.checked;
    for (const [level, layer] of Object.entries(heatLayers)) {
      layer.setLatLngs(pts[level]);
      const show = on && pts[level].length > 0;
      if (show && !map.hasLayer(layer)) layer.addTo(map);
      if (!show && map.hasLayer(layer)) map.removeLayer(layer);
    }
  }

  // Open the map on ALL monitored areas and lamps, not only the first area.
  if (opts.fitAll !== false) {
    const pts = [...areas.filter(validPos).map(a => [a.lat, a.lng]), ...lamps.filter(validPos).map(l => [l.lat, l.lng])];
    if (pts.length > 1) map.fitBounds(L.latLngBounds(pts), {padding:[60, 60], maxZoom:16});
    else if (pts.length === 1) map.setView(pts[0], 15);
  }

  function popup(l) {
    let html = `<strong>Lamp #${esc(l.id)}</strong><br>${esc(l.area)}<br><span style="color:${color(l.status)}">${esc(l.label)}</span><br>${l.cloud ? 'Ambient lux' : 'Lux (database)'}: ${num(l.lux)}`;
    if (l.cloud) html += `<br>Reported PWM: ${num(l.pwm)}%<br>Model command: ${num(l.command)}%<br>Battery: ${num(l.battery)} V<br>Road lux: ${num(l.road_lux)}<br>Last received: ${esc(l.received || 'Unavailable')}`;
    else html += '<br>Stored database value; live status not verified';
    const a = areaById.get(l.area_id);
    if (a && a.pollution) html += `<br>Area level: ${esc(a.pollution)}${typeof a.avg_lux === 'number' ? ` (weekly avg ${num(a.avg_lux)} lux)` : ''}`;
    return `<div style="overflow-wrap:anywhere;line-height:1.6">${html}</div>`;
  }
  function render() {
    const ids = new Set();
    for (const l of lamps) {
      ids.add(l.id);
      if (!validPos(l)) continue;
      const icon=L.divIcon({className:'',html:`<div style="width:14px;height:14px;border-radius:50%;background:${color(l.status)};border:2px solid white"></div>`,iconSize:[14,14],iconAnchor:[7,7]});
      let marker=markers.get(l.id);
      if (!marker) { marker=L.marker([l.lat,l.lng],{icon}).bindPopup(popup(l),{maxWidth:280}); markers.set(l.id,marker); }
      else { marker.setLatLng([l.lat,l.lng]); marker.setIcon(icon); marker.setPopupContent(popup(l)); }
      const filter=l.status==='on'?'show-on':l.status==='off'?'show-off':l.status==='fault'?'show-fault':'show-unknown';
      if(document.getElementById(filter)?.checked) { if(!map.hasLayer(marker)) marker.addTo(map); }
      else map.removeLayer(marker);
    }
    for(const [id,marker] of markers) if(!ids.has(id)){map.removeLayer(marker);markers.delete(id);}
    renderHeat();
  }
  ['show-on','show-off','show-fault','show-unknown','show-heat'].forEach(id=>document.getElementById(id)?.addEventListener('change',render));
  async function refresh() {
    if(busy || document.hidden) return;
    busy=true;
    const notice=document.getElementById('siraj-map-notice');
    try {
      const url=new URL(location.href);url.searchParams.set('siraj_map_data','1');
      const response=await fetch(url,{credentials:'same-origin',cache:'no-store'});
      if(!response.ok || response.redirected) throw new Error('Unavailable');
      const data=await response.json();
      if(!Array.isArray(data.lamps)) throw new Error('Invalid data');
      lamps=data.lamps;render();
      notice.textContent='Map refreshed: '+new Date().toLocaleTimeString();
    } catch (_) {
      lamps=lamps.map(l=>l.cloud?{...l,status:'unknown',label:'Refresh unavailable - last known readings'}:l);
      render();notice.textContent='Live refresh unavailable. Last known readings may be outdated.';
    } finally {busy=false;}
  }
  render();setInterval(refresh,10000);
  document.getElementById('siraj-map-refresh')?.addEventListener('click',refresh);
}
