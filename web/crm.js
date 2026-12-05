/* CRM interno de Carsystem: asesores y gerencia. Toda regla vive en la API; esta pantalla solo muestra y pide. */
'use strict';

/* ---------- utilidades ---------- */
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const COP = n => n == null ? '—' : new Intl.NumberFormat('es-CO', { style: 'currency', currency: 'COP', maximumFractionDigits: 0 }).format(n);
const ic = (n, c = '') => `<svg class="ic ${c}" aria-hidden="true"><use href="#i-${n}"/></svg>`;
const badge = (t, c = 'muted') => `<span class="badge badge--${c}">${esc(t)}</span>`;
const fecha = iso => iso ? new Date(iso).toLocaleString('es-CO', { timeZone: 'America/Bogota', day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' }) : '—';
const minutos = s => s.hora_respuesta ? Math.max(0, Math.round((new Date(s.hora_respuesta) - new Date(s.hora_llegada)) / 60000)) : null;
const duracion = m => m == null ? '—' : m < 1 ? '< 1 min' : m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60} min`;
const mediana = xs => { const v = xs.filter(x => x != null).sort((a, b) => a - b); if (!v.length) return null; const m = Math.floor(v.length / 2); return v.length % 2 ? v[m] : Math.round((v[m - 1] + v[m]) / 2); };

const ESTADO = {
  'respondida': ['Respondida', 'info'],
  'esperando asesor': ['Espera al asesor', 'warn'],
  'confirmada': ['Confirmada', 'info'],
  'ganada': ['Ganada', 'pos'],
  'perdida': ['Perdida', 'neg'],
};
const URGENCIA = { alta: 'neg', media: 'warn', baja: 'muted' };
const estadoBadge = s => badge(ESTADO[s.estado]?.[0] ?? s.estado, ESTADO[s.estado]?.[1] ?? 'muted');

document.body.insertAdjacentHTML('afterbegin',
  `<svg width="0" height="0" style="position:absolute" aria-hidden="true">${Object.entries(ICONOS).map(([k, v]) => `<symbol id="i-${k}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${v}</symbol>`).join('')}</svg>
   <div class="toasts" id="toasts" role="status" aria-live="polite"></div>`);

function toast(t, error = false) {
  const el = document.createElement('div');
  el.className = 'toast';
  el.innerHTML = ic(error ? 'alert' : 'check', 'ic--sm') + esc(t);
  $('#toasts').append(el);
  setTimeout(() => el.remove(), 4000);
}

class ErrorApi extends Error {
  constructor(mensaje, estado) { super(mensaje); this.estado = estado; }
}

function mensajeError(datos) {
  const d = datos?.detail;
  if (typeof d === 'string') return d;
  if (Array.isArray(d) && d.length) return String(d[0].msg || 'Revisa los datos.').replace(/^Value error, /, '');
  return 'Algo falló. Intenta de nuevo.';
}

async function api(ruta, { method = 'GET', body } = {}) {
  const r = await fetch('/api' + ruta, {
    method,
    credentials: 'same-origin',
    headers: body ? { 'Content-Type': 'application/json' } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  const datos = (r.headers.get('content-type') || '').includes('json') ? await r.json() : null;
  if (r.status === 401 && ruta !== '/sesion') { YO = null; vistaLogin(); throw new ErrorApi('Inicia sesión', 401); }
  if (!r.ok) throw new ErrorApi(mensajeError(datos), r.status);
  return datos;
}

/* ---------- estado ---------- */
let YO = null;
let LISTAS = null;
const FILTRO = { estado: '', q: '' };
const LOGO = 'data:image/svg+xml,' + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><circle cx="32" cy="32" r="32" fill="#FFFFFF"/><text x="32" y="40" font-family="Inter,Arial,sans-serif" font-size="22" font-weight="700" fill="#16255C" text-anchor="middle">CS</text></svg>');

/* ---------- sesión ---------- */
function vistaLogin(error = '') {
  $('#app').className = '';
  $('#app').innerHTML = `
  <main class="login" id="main">
    <section class="card card--p">
      <img src="${LOGO}" alt="" width="40" height="40" style="border-radius:50%;background:#16255C;margin-bottom:12px">
      <h1>CRM Carsystem</h1>
      <p>Acceso para asesores y gerencia. Los usuarios de prueba se entregan aparte.</p>
      <form class="form" id="flogin" novalidate>
        <div class="field"><label for="lc">Correo</label><input class="input" id="lc" type="email" autocomplete="username" required></div>
        <div class="field"><label for="lk">Clave</label><input class="input" id="lk" type="password" autocomplete="current-password" required></div>
        <span class="error" id="lerr" role="alert">${esc(error)}</span>
        <div class="formact"><button class="btn btn--primary" type="submit">Entrar</button></div>
      </form>
    </section>
  </main>`;
  $('#lc').focus();
  $('#flogin').onsubmit = async e => {
    e.preventDefault();
    try {
      YO = await api('/sesion', { method: 'POST', body: { correo: $('#lc').value.trim(), clave: $('#lk').value } });
      arrancar();
    } catch (err) { $('#lerr').textContent = err.message; }
  };
}

async function cerrarSesion() {
  await api('/sesion', { method: 'DELETE' }).catch(() => {});
  YO = null;
  location.hash = '';
  vistaLogin();
}

/* ---------- marco ---------- */
function marco() {
  const items = [
    ['cotizaciones', 'Cotizaciones', 'inbox'],
    ['referencias', 'Referencias', 'package'],
    ...(YO.rol === 'gerencia' ? [['parametros', 'Precios y márgenes', 'sliders']] : []),
  ];
  $('#app').className = 'app';
  $('#app').innerHTML = `
  <aside class="nav" id="nav" aria-label="Menú">
    <div class="nav__head"><img src="${LOGO}" alt=""><div><b>Carsystem</b><span>Portal comercial</span></div></div>
    <nav><div class="nav__sec">Comercial</div>
      ${items.map(([v, t, i]) => `<a class="nav__item" href="#${v}" data-v="${v}">${ic(i)}<span>${t}</span></a>`).join('')}
      <div class="nav__sec">Clientes</div>
      <a class="nav__item" href="/" target="_blank" rel="noopener">${ic('arrow')}<span>Catálogo público</span></a>
    </nav>
    <div class="nav__foot"><a class="nav__item" href="#" id="salir">${ic('logout')}<span>Cerrar sesión</span></a></div>
  </aside>
  <div class="main">
    <header class="top"><h2>CRM</h2><div class="top__sp"></div>
      <div class="user"><span class="avatar">${esc(YO.nombre.split(' ').map(p => p[0]).slice(0, 2).join('').toUpperCase())}</span>
      <span class="nm2">${esc(YO.nombre)} · ${YO.rol === 'gerencia' ? 'Gerencia' : 'Asesor'}</span></div></header>
    <main id="main" class="page"></main><div id="dw"></div>
  </div>`;
  $('#salir').onclick = e => { e.preventDefault(); cerrarSesion(); };
}

const pagina = () => $('#main');
function ponerPagina(html) {
  cerrarPanel();
  pagina().innerHTML = html;
  window.scrollTo(0, 0);
}
function cerrarPanel() { const dw = $('#dw'); if (dw) dw.innerHTML = ''; }
const cargando = () => ponerPagina(`<div class="empty">${ic('clock')}<b>Cargando…</b></div>`);
const errorPagina = err => { if (err.estado !== 401) ponerPagina(`<div class="empty">${ic('alert')}<b>No se pudo cargar</b><p>${esc(err.message)}</p></div>`); };

function enrutar() {
  if (!YO) return;
  const [vista, id] = (location.hash.slice(1) || 'cotizaciones').split('/');
  $$('.nav__item[data-v]').forEach(a => {
    const activo = a.dataset.v === vista;
    a.classList.toggle('is-active', activo);
    activo ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current');
  });
  if (vista === 'cotizaciones' && id) return vistaDetalle(decodeURIComponent(id));
  if (vista === 'referencias') return vistaReferencias();
  if (vista === 'parametros' && YO.rol === 'gerencia') return vistaParametros();
  return vistaCotizaciones();
}

/* ---------- cotizaciones ---------- */
async function vistaCotizaciones() {
  cargando();
  let datos;
  try { datos = await api('/solicitudes'); } catch (err) { return errorPagina(err); }
  const S = datos.solicitudes;
  const espera = S.filter(s => s.estado === 'esperando asesor');
  const auto = S.filter(s => s.respuesta_automatica);
  const ganadas = S.filter(s => s.estado === 'ganada').length, perdidas = S.filter(s => s.estado === 'perdida').length;
  const med = mediana(S.map(minutos));
  ponerPagina(`
  <div class="ph"><div><h1>Cotizaciones</h1><p>Cada solicitud tiene número desde que llega. Con existencias se responde sola; sin existencias, la IA propone y el asesor confirma.</p></div>
    <div class="ph__act"><button class="btn btn--secondary" id="recargar">${ic('refresh', 'ic--sm')}Actualizar</button><button class="btn btn--primary" id="nueva">${ic('plus', 'ic--sm')}Registrar solicitud</button></div></div>
  <section class="kpis" aria-label="Resumen">
    <article class="kpi"><div class="kpi__l"><span>Esperan al asesor</span>${ic('alert')}</div><div class="kpi__v num">${espera.length}</div><div class="kpi__m"><span>${espera.filter(s => s.urgencia === 'alta').length} de urgencia alta</span></div></article>
    <article class="kpi"><div class="kpi__l"><span>Respuesta automática</span>${ic('zap')}</div><div class="kpi__v num">${S.length ? Math.round(100 * auto.length / S.length) : 0} %</div><div class="kpi__m"><span>${auto.length} de ${S.length} solicitudes</span></div></article>
    <article class="kpi"><div class="kpi__l"><span>Mediana de respuesta</span>${ic('clock')}</div><div class="kpi__v num">${duracion(med)}</div><div class="kpi__m"><span>Línea base: 4 h</span></div></article>
    <article class="kpi"><div class="kpi__l"><span>Tasa de cierre</span>${ic('target')}</div><div class="kpi__v num">${ganadas + perdidas ? Math.round(100 * ganadas / (ganadas + perdidas)) : 0} %</div><div class="kpi__m"><span>${ganadas} ganadas · ${perdidas} perdidas · base 45,8 %</span></div></article>
  </section>
  <div class="tools"><div class="search" style="width:260px">${ic('search')}<input class="input" id="buscar" value="${esc(FILTRO.q)}" placeholder="Buscar número, cliente o referencia" aria-label="Buscar"></div>
    <div class="chips" id="chips">${[['', 'Todas'], ['esperando asesor', 'Esperan al asesor'], ['respondida', 'Respondidas'], ['confirmada', 'Confirmadas'], ['ganada', 'Ganadas'], ['perdida', 'Perdidas']]
      .map(([v, t]) => `<button class="chip" data-e="${v}" aria-pressed="${FILTRO.estado === v}">${t}<small class="num">${v ? S.filter(s => s.estado === v).length : S.length}</small></button>`).join('')}</div></div>
  <section class="card"><div class="tscroll" id="tabla"></div></section>`);
  const pintar = () => {
    const q = FILTRO.q.toLowerCase();
    const L = S.filter(s => (!FILTRO.estado || s.estado === FILTRO.estado) && `${s.codigo} ${s.cliente} ${s.sku} ${s.producto}`.toLowerCase().includes(q));
    $('#tabla').innerHTML = L.length ? `<table class="table"><thead><tr><th>Número</th><th>Cliente</th><th>Canal</th><th>Pedido</th><th>Estado</th><th>Urgencia</th><th>Llegó</th><th class="r">Respuesta</th><th class="r">Total</th></tr></thead><tbody>
      ${L.map(s => `<tr data-go="${esc(s.codigo)}" tabindex="0">
        <td class="num">${esc(s.codigo)}</td>
        <td>${esc(s.cliente)}<small class="sm" style="display:block;color:var(--text-3)">${esc(s.tipo_cliente)}</small></td>
        <td>${esc(s.canal)}${s.codigo_campana ? `<small class="sm" style="display:block;color:var(--text-3)">${esc(s.codigo_campana)}</small>` : ''}</td>
        <td>${esc(s.producto)} × ${s.cantidad}<small class="sm" style="display:block;color:var(--text-3)">${esc(s.sku)}</small></td>
        <td>${estadoBadge(s)}</td>
        <td>${s.urgencia ? badge(s.urgencia, URGENCIA[s.urgencia]) : '—'}</td>
        <td>${fecha(s.hora_llegada)}</td>
        <td class="r">${s.respuesta_automatica ? badge('Automática', 'pos') : duracion(minutos(s))}</td>
        <td class="r">${COP(s.total)}</td></tr>`).join('')}</tbody></table>`
      : `<div class="empty">${ic('inbox')}<b>No hay solicitudes con este filtro</b><p>Registra una o cambia el filtro.</p></div>`;
    $$('#tabla tr[data-go]').forEach(tr => {
      const ir = () => { location.hash = 'cotizaciones/' + tr.dataset.go; };
      tr.onclick = ir;
      tr.onkeydown = e => { if (e.key === 'Enter') ir(); };
    });
  };
  pintar();
  $('#buscar').oninput = e => { FILTRO.q = e.target.value; pintar(); };
  $('#chips').onclick = e => {
    const b = e.target.closest('[data-e]');
    if (!b) return;
    FILTRO.estado = b.dataset.e;
    $$('#chips .chip').forEach(c => c.setAttribute('aria-pressed', c.dataset.e === FILTRO.estado));
    pintar();
  };
  $('#nueva').onclick = panelNueva;
  $('#recargar').onclick = vistaCotizaciones;
}

async function panelNueva() {
  let refs;
  try { refs = (await api('/referencias')).referencias; } catch (err) { return toast(err.message, true); }
  $('#dw').innerHTML = `<aside class="drawer" role="dialog" aria-modal="false" aria-labelledby="dwt">
    <div class="drawer__h"><div><span class="hint">Teléfono, mostrador, WhatsApp o correo</span><h2 id="dwt" tabindex="-1">Registrar solicitud</h2></div><button class="btn btn--ghost btn--icon" id="dwx" aria-label="Cerrar panel">${ic('x')}</button></div>
    <div class="drawer__b"><div class="pad"><form class="form" id="fnueva" novalidate>
      <div class="field"><label for="ncli">Nombre del cliente</label><input class="input" id="ncli" required maxlength="80"></div>
      <div class="field"><label for="ncor">Correo</label><input class="input" id="ncor" type="email" required maxlength="120"><span class="hint">Para clientes de prueba, usa correos del equipo.</span></div>
      <div class="grid2">
        <div class="field"><label for="ntip">Tipo de cliente</label><select class="input" id="ntip"><option>Particular</option><option>Taller</option></select></div>
        <div class="field"><label for="ncan">Canal</label><select class="input" id="ncan">${LISTAS.canales.filter(c => c !== 'Web').map(c => `<option>${esc(c)}</option>`).join('')}</select></div>
      </div>
      <div class="field"><label for="nref">Referencia</label><select class="input" id="nref">${refs.map(r => `<option value="${esc(r.sku)}">${esc(r.sku)} · ${esc(r.producto)} · ${r.existencias} en existencia</option>`).join('')}</select></div>
      <div class="grid2">
        <div class="field"><label for="ncant">Cantidad</label><input class="input" id="ncant" type="number" min="1" max="100" value="1"></div>
        <div class="field"><label for="ncamp">Código de campaña (opcional)</label><input class="input" id="ncamp" maxlength="30" placeholder="WA-CMP01"></div>
      </div>
      <div class="field"><label for="nveh">Vehículo (opcional)</label><input class="input" id="nveh" maxlength="80" placeholder="Marca, línea y año. Por ejemplo: Renault Logan 2018"></div>
      <div class="field"><label for="ncom">Comentario (opcional)</label><textarea class="input" id="ncom" rows="3" maxlength="500"></textarea></div>
      <label class="chk-line"><input type="checkbox" id="nley"> El cliente autorizó el tratamiento de sus datos personales (Ley 1581 de 2012).</label>
      <label class="chk-line"><input type="checkbox" id="nseg"> El cliente acepta recibir seguimiento de esta cotización (máximo dos mensajes; puede darse de baja).</label>
      <span class="error" id="nerr" role="alert"></span>
      <div class="formact"><button class="btn btn--primary" type="submit">Registrar solicitud</button><button class="btn btn--ghost" type="button" id="nno">Cancelar</button></div>
    </form></div></div></aside>`;
  $('#dwt').focus();
  $('#dwx').onclick = $('#nno').onclick = cerrarPanel;
  $('#fnueva').onsubmit = async e => {
    e.preventDefault();
    const veh = $('#nveh').value.trim();
    const anio = (veh.match(/\b(19[89]\d|20[0-3]\d)\b/) || [])[0];
    const partes = veh.replace(anio || '', '').trim().split(/\s+/).filter(Boolean);
    try {
      const r = await api('/solicitudes', {
        method: 'POST', body: {
          cliente: $('#ncli').value, correo: $('#ncor').value.trim(), tipo_cliente: $('#ntip').value,
          canal: $('#ncan').value, sku: $('#nref').value, cantidad: Number($('#ncant').value),
          codigo_campana: $('#ncamp').value.trim() || null, comentario: $('#ncom').value.trim() || null,
          marca: partes[0] || null, linea: partes.slice(1).join(' ') || null, anio: anio ? Number(anio) : null,
          ley_1581: $('#nley').checked, autoriza_seguimiento: $('#nseg').checked,
        },
      });
      toast(r.estado === 'respondida' ? `${r.codigo}: respondida en segundos, ${COP(r.total)}` : `${r.codigo}: sin existencias, pasa al asesor`);
      cerrarPanel();
      location.hash = 'cotizaciones/' + r.codigo;
    } catch (err) { $('#nerr').textContent = err.message; }
  };
}

async function vistaDetalle(codigo, reintento = 0) {
  cargando();
  let datos;
  try { datos = await api('/solicitudes/' + encodeURIComponent(codigo)); } catch (err) { return errorPagina(err); }
  const s = datos.solicitud;
  const esperando = s.estado === 'esperando asesor';
  const cerrable = s.estado === 'respondida' || s.estado === 'confirmada';
  const iaPendiente = esperando && !s.borrador;
  ponerPagina(`
  <a class="back" href="#cotizaciones">${ic('arrow', 'ic--sm')}Cotizaciones</a>
  <div class="ph"><div style="display:flex;gap:12px;align-items:center;flex-wrap:wrap"><h1 class="num">${esc(s.codigo)}</h1>${estadoBadge(s)}${s.respuesta_automatica ? badge('Respuesta automática', 'pos') : ''}${s.codigo_campana ? `<span class="erptag">${ic('target', 'ic--sm')}${esc(s.codigo_campana)}</span>` : ''}</div></div>
  <div class="grid2">
    <section class="card"><div class="card__h"><h2 class="card__t">Cliente y pedido</h2></div><div class="card__b pad">
      <dl class="dl2">
        <dt>Cliente</dt><dd>${esc(s.cliente)} · ${esc(s.tipo_cliente)}</dd>
        <dt>Correo</dt><dd>${esc(s.correo)}</dd>
        <dt>Canal</dt><dd>${esc(s.canal)}</dd>
        <dt>Referencia</dt><dd>${esc(s.sku)} · ${esc(s.producto)}</dd>
        <dt>Cantidad</dt><dd>${s.cantidad} (hay ${s.existencias} en existencia)</dd>
        ${s.marca || s.linea || s.anio ? `<dt>Vehículo</dt><dd>${esc([s.marca, s.linea, s.anio].filter(Boolean).join(' '))}</dd>` : ''}
        ${s.comentario ? `<dt>Comentario</dt><dd>${esc(s.comentario)}</dd>` : ''}
        <dt>Seguimiento</dt><dd>${s.autoriza_seguimiento ? 'Autorizado' : 'No autorizado'}${s.baja ? ' · se dio de baja' : ''}</dd>
      </dl></div></section>
    <section class="card"><div class="card__h"><h2 class="card__t">Precio de la API</h2><span class="hint">Lo calcula la regla de precio, nunca la IA</span></div><div class="card__b pad">
      <dl class="dl2">
        <dt>Precio unitario</dt><dd class="num">${COP(s.precio_unitario)}</dd>
        <dt>Total</dt><dd class="num"><b>${COP(s.total)}</b></dd>
        <dt>Vigencia</dt><dd>${s.vigencia_hasta ? 'Hasta el ' + esc(s.vigencia_hasta) : 'Se fija al confirmar'}</dd>
        <dt>Llegó</dt><dd>${fecha(s.hora_llegada)}</dd>
        <dt>Respondida</dt><dd>${s.hora_respuesta ? `${fecha(s.hora_respuesta)} · ${duracion(minutos(s))}` : 'Pendiente'}</dd>
        ${s.asesor ? `<dt>Asesor</dt><dd>${esc(s.asesor)}</dd>` : ''}
        ${s.resultado ? `<dt>Resultado</dt><dd>${esc(s.resultado)} · ${esc(s.motivo)}</dd>` : ''}
      </dl></div></section>
  </div>
  ${esperando ? `<section class="card"><div class="card__h"><h2 class="card__t">${ic('spark', 'ic--sm')} Propuesta de la IA</h2><span class="hint">La IA clasifica y redacta; tú revisas y confirmas</span></div><div class="card__b pad">
    ${iaPendiente ? `<p class="hint">La IA está preparando la urgencia y el borrador…</p><button class="btn btn--secondary" id="reintentar">${ic('refresh', 'ic--sm')}Actualizar</button>` : `
    <p style="margin:0 0 12px">${badge('Urgencia ' + s.urgencia, URGENCIA[s.urgencia] || 'muted')} <span class="hint">${esc(s.motivo_urgencia || '')}</span></p>
    <div class="field"><label for="borr">Borrador para el cliente</label><textarea class="input" id="borr" rows="6" maxlength="2000">${esc(s.borrador)}</textarea><span class="hint">{nombre} se reemplaza por el primer nombre del cliente. No escribas precios: el correo los toma de la API. Versión: ${esc(s.version_instrucciones || '')}</span></div>
    <span class="error" id="berr" role="alert"></span>
    <div class="formact"><button class="btn btn--primary" id="confirmar">${ic('send', 'ic--sm')}Confirmar y enviar</button></div>`}
  </div></section>` : ''}
  ${s.borrador_final ? `<section class="card"><div class="card__h"><h2 class="card__t">Mensaje enviado</h2></div><div class="card__b pad"><p style="white-space:pre-wrap;margin:0">${esc(s.borrador_final)}</p></div></section>` : ''}
  ${cerrable ? `<section class="card" id="cierre"><div class="card__h"><h2 class="card__t">Cerrar ${esc(s.codigo)}</h2><span class="hint">Sin resultado y motivo no se puede cerrar</span></div><div class="card__b pad close">
    <div class="seg" role="group" aria-label="Resultado"><button data-r="ganada" aria-pressed="true">Ganada</button><button data-r="perdida" aria-pressed="false">Perdida</button></div>
    <div class="field" style="margin-top:12px"><label for="cmot">Motivo</label><select class="input" id="cmot"></select><span class="hint">Si se gana, la venta descuenta ${s.cantidad} de las existencias de ${esc(s.sku)}.</span></div>
    <span class="error" id="cerr" role="alert"></span>
    <div class="formact"><button class="btn btn--primary" id="cerrar">Cerrar como ganada</button></div>
  </div></section>` : ''}
  <section class="card"><div class="card__h"><h2 class="card__t">Historial</h2><span class="hint">Quién hizo qué y cuándo</span></div><div class="card__b pad">
    <ul class="hist">${datos.historial.map(h => `<li><span>${esc(h.accion)}${h.detalle ? ` · <small>${esc(h.detalle)}</small>` : ''}</span><small>${esc(h.usuario)} · ${fecha(h.fecha_hora)}</small></li>`).join('')}</ul>
  </div></section>`);

  if (iaPendiente) {
    $('#reintentar').onclick = () => vistaDetalle(codigo);
    if (reintento < 3) setTimeout(() => { if (location.hash === '#cotizaciones/' + codigo) vistaDetalle(codigo, reintento + 1); }, 2000);
  }
  if ($('#confirmar')) $('#confirmar').onclick = async () => {
    try {
      await api(`/solicitudes/${encodeURIComponent(codigo)}/confirmar`, { method: 'POST', body: { borrador_final: $('#borr').value } });
      toast(`${codigo} confirmada: el correo sale por Make`);
      vistaDetalle(codigo);
    } catch (err) { $('#berr').textContent = err.message; }
  };
  if (cerrable) {
    let resultado = 'ganada';
    const motivos = () => {
      const L = resultado === 'ganada' ? LISTAS.motivos_ganada : LISTAS.motivos_perdida;
      $('#cmot').innerHTML = `<option value="">Elige el motivo</option>` + L.map(m => `<option>${esc(m)}</option>`).join('');
      $('#cerrar').textContent = 'Cerrar como ' + resultado;
    };
    motivos();
    $('#cierre .seg').onclick = e => {
      const b = e.target.closest('[data-r]');
      if (!b) return;
      resultado = b.dataset.r;
      $$('#cierre .seg [data-r]').forEach(x => x.setAttribute('aria-pressed', x.dataset.r === resultado));
      motivos();
    };
    $('#cerrar').onclick = async () => {
      if (!$('#cmot').value) { $('#cerr').textContent = 'Elige el motivo.'; return; }
      try {
        await api(`/solicitudes/${encodeURIComponent(codigo)}/cerrar`, { method: 'POST', body: { resultado, motivo: $('#cmot').value } });
        toast(`${codigo} cerrada como ${resultado}`);
        vistaDetalle(codigo);
      } catch (err) { $('#cerr').textContent = err.message; }
    };
  }
}

/* ---------- referencias ---------- */
async function vistaReferencias() {
  cargando();
  let taller, particular;
  try {
    [taller, particular] = await Promise.all([api('/referencias?tipo_cliente=Taller'), api('/referencias?tipo_cliente=Particular')]);
  } catch (err) { return errorPagina(err); }
  const precioTaller = Object.fromEntries(taller.referencias.map(r => [r.sku, r.precio]));
  const R = particular.referencias;
  const ger = YO.rol === 'gerencia';
  const bajo = R.filter(r => r.existencias <= r.stock_minimo);
  ponerPagina(`
  <div class="ph"><div><h1>Referencias</h1><p>Las 12 referencias de INV-01 con la existencia del conteo físico. El precio sale de la regla: costo más el margen del tipo de cliente, nunca por debajo del margen mínimo.</p></div></div>
  <section class="kpis" aria-label="Resumen de existencias">
    <article class="kpi"><div class="kpi__l"><span>Referencias</span>${ic('package')}</div><div class="kpi__v num">${R.length}</div><div class="kpi__m"><span>Inventario INV-01</span></div></article>
    <article class="kpi"><div class="kpi__l"><span>Unidades en existencia</span>${ic('check')}</div><div class="kpi__v num">${R.reduce((a, r) => a + r.existencias, 0)}</div><div class="kpi__m"><span>El sistema anterior registraba 284</span></div></article>
    <article class="kpi"><div class="kpi__l"><span>En o bajo el mínimo</span>${ic('alert')}</div><div class="kpi__v num">${bajo.length}</div><div class="kpi__m">${bajo.length ? `<span class="pill pill--warn">${bajo.map(r => esc(r.sku)).join(', ')}</span>` : '<span class="pill pill--pos">Ninguna</span>'}</div></article>
  </section>
  <section class="card"><div class="tscroll"><table class="table"><thead><tr><th>Referencia</th><th>Ubicación</th><th class="r">Existencia</th><th class="r">Mínimo</th><th class="r">Precio taller</th><th class="r">Precio particular</th>${ger ? '<th class="r">Costo</th><th class="r">Precio mínimo</th>' : ''}</tr></thead><tbody>
  ${R.map(r => `<tr><td>${esc(r.producto)}<small class="sm" style="display:block;color:var(--text-3)">${esc(r.sku)} · ${esc(r.categoria)}</small></td>
    <td>${esc(r.ubicacion)}</td>
    <td class="r">${r.existencias} ${r.existencias <= r.stock_minimo ? badge('Bajo mínimo', 'warn') : ''}</td>
    <td class="r">${r.stock_minimo}</td>
    <td class="r">${COP(precioTaller[r.sku])}</td>
    <td class="r">${COP(r.precio)}${r.en_oferta ? ' ' + badge('Oferta', 'pos') : ''}</td>
    ${ger ? `<td class="r">${COP(r.costo_promedio_cop)}</td><td class="r">${COP(r.precio_minimo)}</td>` : ''}</tr>`).join('')}
  </tbody></table></div></section>`);
}

/* ---------- parámetros (gerencia) ---------- */
async function vistaParametros() {
  cargando();
  let datos;
  try { datos = await api('/parametros'); } catch (err) { return errorPagina(err); }
  ponerPagina(`
  <div class="ph"><div><h1>Precios y márgenes</h1><p>Solo gerencia cambia estos valores. Cada cambio queda registrado con usuario y hora, y ningún margen puede quedar por debajo del margen mínimo.</p></div></div>
  <section class="card"><div class="tscroll"><table class="table"><thead><tr><th>Parámetro</th><th>Valor</th><th>Nota</th><th></th></tr></thead><tbody>
  ${datos.parametros.map(p => `<tr><td class="num">${esc(p.clave)}</td>
    <td><input class="input" style="max-width:160px" data-k="${esc(p.clave)}" data-guardado="${esc(p.valor)}" value="${esc(p.valor)}" aria-label="${esc(p.clave)}"></td>
    <td><small>${esc(p.nota)}</small></td>
    <td><button class="btn btn--secondary btn--sm" data-g="${esc(p.clave)}">Guardar</button></td></tr>`).join('')}
  </tbody></table></div></section>`);
  pagina().onclick = async e => {
    const b = e.target.closest('[data-g]');
    if (!b) return;
    const clave = b.dataset.g;
    const campo = $(`input[data-k="${clave}"]`);
    try {
      const r = await api('/parametros/' + encodeURIComponent(clave), { method: 'PUT', body: { valor: campo.value } });
      campo.value = campo.dataset.guardado = r.valor;
      toast(`${clave} actualizado`);
    } catch (err) {
      campo.value = campo.dataset.guardado;
      toast(err.message, true);
    }
  };
}

/* ---------- arranque ---------- */
async function arrancar() {
  try { LISTAS = LISTAS || await api('/listas'); } catch { /* el inicio de sesión se muestra solo */ }
  marco();
  enrutar();
}

window.addEventListener('hashchange', () => { pagina() && (pagina().onclick = null); enrutar(); });

(async () => {
  try {
    YO = await api('/sesion');
    arrancar();
  } catch (err) {
    vistaLogin(err.estado === 401 ? '' : 'No se pudo conectar con la API.');
  }
})();
