/* Catálogo público: el cliente busca, cotiza y ve la respuesta en pantalla. Las reglas viven en la API.
   Las llamadas van sin la sesión del CRM: aunque un asesor tenga sesión abierta en el mismo navegador,
   lo que se envía desde aquí siempre entra como solicitud del cliente (canal Web o Campaña). */
'use strict';

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const COP = n => new Intl.NumberFormat('es-CO', { style: 'currency', currency: 'COP', maximumFractionDigits: 0 }).format(n);
const ic = n => `<svg class="ic" aria-hidden="true"><use href="#i-${n}"/></svg>`;
const plano = s => String(s).normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
const fechaLarga = iso => new Date(iso + 'T12:00:00').toLocaleDateString('es-CO', { day: 'numeric', month: 'long', year: 'numeric' });

document.body.insertAdjacentHTML('afterbegin',
  `<svg width="0" height="0" style="position:absolute" aria-hidden="true">${Object.entries(ICONOS).map(([k, v]) => `<symbol id="i-${k}" viewBox="0 0 24 24">${v}</symbol>`).join('')}</svg>`);

/* El código de campaña llega en el enlace (?c=WA-CMP01) y se conserva mientras el cliente navega. */
const PATRON_CAMPANA = /^[A-Z0-9][A-Z0-9-]{1,29}$/;
const CAMPANA = (() => {
  const enlace = (new URLSearchParams(location.search).get('c') || '').trim().toUpperCase();
  try {
    if (PATRON_CAMPANA.test(enlace)) sessionStorage.setItem('campana', enlace);
    return sessionStorage.getItem('campana') || '';
  } catch {
    return PATRON_CAMPANA.test(enlace) ? enlace : '';
  }
})();

/* Primer paso del embudo de la campaña: una visita por sesión, sin datos de quien visita. */
(function contarVisita() {
  if (!CAMPANA) return;
  try {
    if (sessionStorage.getItem('visita_contada') === CAMPANA) return;
    sessionStorage.setItem('visita_contada', CAMPANA);
  } catch { /* sin sessionStorage se cuenta igual */ }
  fetch('/api/visitas', {
    method: 'POST', credentials: 'omit', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ codigo: CAMPANA }),
  }).catch(() => {});
})();

let TIPO = 'Particular';
let REFS = [];
let INFO = {};
let CATEGORIA = '';
let BUSQUEDA = '';

function mensajeError(datos) {
  const d = datos?.detail;
  if (typeof d === 'string') return d;
  if (Array.isArray(d) && d.length) return String(d[0].msg || 'Revisa los datos.').replace(/^Value error, /, '');
  return 'No pudimos registrar la solicitud. Intenta de nuevo.';
}

async function cargar() {
  try {
    const r = await fetch(`/api/referencias?tipo_cliente=${encodeURIComponent(TIPO)}`, { credentials: 'omit' });
    if (!r.ok) throw new Error(r.status);
    INFO = await r.json();
    REFS = INFO.referencias;
    pintarChips();
    pintar();
  } catch {
    $('#grid').innerHTML = '<p class="vacio">No pudimos cargar el catálogo. Recarga la página en un momento.</p>';
  }
}

function pintarChips() {
  const categorias = [...new Set(REFS.map(r => r.categoria))].sort();
  $('#chips').innerHTML = [['', 'Todo'], ...categorias.map(c => [c, c])]
    .map(([v, t]) => `<button type="button" class="chip" data-cat="${esc(v)}" aria-pressed="${CATEGORIA === v}">${esc(t)}</button>`).join('');
}

function pintar() {
  const q = plano(BUSQUEDA.trim());
  const lista = REFS.filter(r => (!CATEGORIA || r.categoria === CATEGORIA) && plano(`${r.sku} ${r.producto} ${r.categoria}`).includes(q));
  const ruta = INFO.proxima_ruta?.texto ? ` · ${INFO.proxima_ruta.texto} · domicilio ${COP(INFO.domicilio_cop)}` : '';
  $('#nota').textContent = `${lista.length} de ${REFS.length} referencias${ruta}`;
  $('#cupon').innerHTML = INFO.cupon ? `${ic('check')} Oferta de Inauguración: usa el cupón <b>${esc(INFO.cupon.codigo)}</b> y ahorra ${Math.round(INFO.cupon.descuento * 100)} % en tu primer pedido web (hasta el ${esc(fechaLarga(INFO.cupon.hasta))}).` : '';
  $('#cupon').hidden = !INFO.cupon;
  $('#grid').innerHTML = lista.length ? lista.map(r => `
    <article class="item">
      <span class="cat">${esc(r.categoria)}</span>
      <h3>${esc(r.producto)}</h3>
      <span class="sku">Ref. ${esc(r.sku)}${r.marca_comercial ? ' · ' + esc(r.marca_comercial) : ''}${r.garantia_meses ? ` · garantía ${r.garantia_meses} meses` : ''}</span>
      ${r.vehiculos ? `<p class="veh">${esc(r.vehiculos)}${r.compatibilidad === 'por_validar' ? ' · <i>un asesor confirma la compatibilidad</i>' : ''}</p>` : ''}
      ${r.advertencia ? `<p class="advertencia">${ic('alert')}${esc(r.advertencia)}</p>` : ''}
      <div class="etiquetas">
        ${r.existencias > 0 ? `<span class="estado estado--si">${ic('check')}Disponible: ${r.existencias}</span>` : `<span class="estado estado--no">${ic('clock')}Por encargo</span>`}
        ${r.precio_cupon ? `<span class="oferta">Con cupón ${COP(r.precio_cupon)}</span>` : ''}
      </div>
      <p class="precio num">${COP(r.precio)} <small>c/u</small></p>
      ${TIPO === 'Taller' ? `<p class="aliado">Taller Aliado: ${COP(r.precio_aliado)} c/u desde ${INFO.aliado_min_unidades} unidades</p>` : ''}
      <button type="button" class="btn btn--primary" data-sku="${esc(r.sku)}">Cotizar</button>
    </article>`).join('')
    : '<p class="vacio">No encontramos ese repuesto. Prueba con otra palabra o con la referencia, por ejemplo FR-101.</p>';
}

const AVISO_CUPON = {
  EXPIRED: 'El cupón ya venció: te cotizamos al precio de lista.',
  NOT_STARTED: 'El cupón aún no está vigente: te cotizamos al precio de lista.',
  NOT_STACKABLE: 'Ya tienes el descuento de tu segmento; el cupón no se suma.',
  ALREADY_USED: 'Ya usaste el cupón en una compra anterior.',
};

/* ---------- panel de cotización ---------- */
let focoAnterior = null;

function cerrar() {
  $('#capa').innerHTML = '';
  document.body.style.overflow = '';
  focoAnterior?.focus();
}

function abrir(sku) {
  const r = REFS.find(x => x.sku === sku);
  if (!r) return;
  focoAnterior = document.activeElement;
  document.body.style.overflow = 'hidden';
  $('#capa').innerHTML = `<div class="velo" data-cerrar></div>
  <aside class="panel" role="dialog" aria-modal="true" aria-labelledby="pt">
    <div class="panel__h"><div><p>Ref. ${esc(r.sku)} · ${esc(r.categoria)}</p><h2 id="pt" tabindex="-1">Cotizar ${esc(r.producto)}</h2></div>
      <button type="button" class="x" data-cerrar aria-label="Cerrar">${ic('x')}</button></div>
    <div class="panel__b" id="pb">
      <div class="resumen" id="resumen" aria-live="polite"></div>
      <form class="form" id="form" novalidate>
        <div class="field"><label for="fc">Cantidad</label><input id="fc" type="number" inputmode="numeric" min="1" max="100" value="1" required></div>
        <div class="field"><label for="fn">Tu nombre</label><input id="fn" autocomplete="name" maxlength="80" required></div>
        <div class="field"><label for="fe">Tu correo</label><input id="fe" type="email" autocomplete="email" maxlength="120" required><span class="ayuda">Aquí te llega la cotización.</span></div>
        <fieldset class="field"><legend>Tu vehículo (opcional)</legend>
          <div class="tres">
            <input id="fma" aria-label="Marca" placeholder="Marca" maxlength="40">
            <input id="fli" aria-label="Línea" placeholder="Línea" maxlength="40">
            <input id="fan" class="anio" aria-label="Año" placeholder="Año" type="number" inputmode="numeric" min="1980" max="2030">
          </div>
        </fieldset>
        <div class="field"><label for="fcu">Cupón (opcional)</label><input id="fcu" maxlength="20" autocapitalize="characters" placeholder="${INFO.cupon ? esc(INFO.cupon.codigo) : ''}"><span class="ayuda">Solo primer pedido web; no se suma a otros descuentos.</span></div>
        <div class="field"><label for="fco">Comentario (opcional)</label><textarea id="fco" rows="3" maxlength="500" placeholder="Por ejemplo: lo necesito para el viernes"></textarea></div>
        <label class="check"><input type="checkbox" id="fley"> <span>Autorizo a Carsystem a tratar mis datos personales para responder esta cotización, según la Ley 1581 de 2012.</span></label>
        <label class="check"><input type="checkbox" id="fseg"> <span>Quiero recibir seguimiento de esta cotización (máximo dos mensajes; puedo darme de baja cuando quiera).</span></label>
        <p class="error" id="ferr" role="alert"></p>
        <button class="btn btn--primary" type="submit" id="fenviar">Recibir mi cotización</button>
        ${CAMPANA ? `<p class="legal">Código de campaña: ${esc(CAMPANA)}</p>` : ''}
      </form>
    </div>
  </aside>`;
  const resumen = () => {
    const n = Math.max(1, Math.min(100, Number($('#fc').value) || 1));
    $('#resumen').innerHTML = `
      <div class="fila"><span>Precio de lista</span><span class="num">${COP(r.precio)}</span></div>
      <div class="fila"><span>Cantidad</span><span class="num">${n}</span></div>
      <div class="fila total"><span>Total de lista</span><span class="num">${COP(r.precio * n)}</span></div>
      <p class="aviso">Tu precio final (descuento de Taller Aliado, Particular Frecuente o cupón) lo calcula el sistema al enviar. El domicilio (${COP(INFO.domicilio_cop)}) se informa antes de despachar.</p>
      ${n > r.existencias ? `<p class="aviso">Hoy tenemos ${r.existencias}. Igual puedes pedirla: un asesor te confirma la reposición.</p>` : ''}`;
  };
  resumen();
  $('#fc').oninput = resumen;
  $('#pt').focus();
  $('#form').onsubmit = e => { e.preventDefault(); enviar(r); };
}

async function enviar(r) {
  const error = $('#ferr');
  error.textContent = '';
  const cliente = $('#fn').value.trim();
  const correo = $('#fe').value.trim();
  if (cliente.length < 2) { error.textContent = 'Escribe tu nombre.'; $('#fn').focus(); return; }
  if (!/^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$/.test(correo)) { error.textContent = 'Escribe un correo válido.'; $('#fe').focus(); return; }
  if (!$('#fley').checked) { error.textContent = 'Para cotizar necesitamos tu autorización de tratamiento de datos.'; $('#fley').focus(); return; }
  const cantidad = Number($('#fc').value);
  const anio = $('#fan').value ? Number($('#fan').value) : null;
  const boton = $('#fenviar');
  boton.disabled = true;
  boton.textContent = 'Calculando…';
  try {
    const respuesta = await fetch('/api/solicitudes', {
      method: 'POST',
      credentials: 'omit',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        cliente, correo, tipo_cliente: TIPO, sku: r.sku, cantidad,
        marca: $('#fma').value.trim() || null, linea: $('#fli').value.trim() || null, anio,
        comentario: $('#fco').value.trim() || null,
        ley_1581: true, autoriza_seguimiento: $('#fseg').checked,
        codigo_campana: CAMPANA || null,
        cupon: $('#fcu').value.trim() || null,
      }),
    });
    const datos = await respuesta.json().catch(() => null);
    if (!respuesta.ok) throw new Error(mensajeError(datos));
    resultado(r, datos, correo, cantidad);
  } catch (err) {
    error.textContent = err.message;
    boton.disabled = false;
    boton.textContent = 'Recibir mi cotización';
  }
}

function resultado(r, datos, correo, cantidad) {
  const listo = datos.estado === 'respondida';
  $('#pb').innerHTML = `<div class="listo">
    <span class="sello${listo ? '' : ' sello--espera'}">${ic(listo ? 'check' : 'clock')}</span>
    ${listo ? `
      <h3 tabindex="-1" id="rt">Tu cotización ${esc(datos.codigo)} está lista</h3>
      <div class="resumen">
        <div class="fila"><span>${esc(r.producto)}</span><span class="num">× ${cantidad}</span></div>
        <div class="fila"><span>Precio de lista</span><span class="num">${COP(datos.precio_lista)}</span></div>
        <div class="fila"><span>Tu precio (${esc(datos.regla_precio)})</span><span class="num">${COP(datos.precio_unitario)}</span></div>
        <div class="fila total"><span>Total</span><span class="num">${COP(datos.total)}</span></div>
        <div class="fila"><span>Válida hasta</span><span>${esc(fechaLarga(datos.vigencia_hasta))}</span></div>
      </div>
      ${AVISO_CUPON[datos.promo_status] ? `<p class="aviso">${AVISO_CUPON[datos.promo_status]}</p>` : ''}
      ${INFO.proxima_ruta?.texto ? `<p>${esc(INFO.proxima_ruta.texto)}.</p>` : ''}
      <p>Te enviamos una copia a <b>${esc(correo)}</b>. Para separarla, responde ese correo o acércate a la tienda con el número <b>${esc(datos.codigo)}</b>.</p>`
    : `
      <h3 tabindex="-1" id="rt">Recibimos tu solicitud ${esc(datos.codigo)}</h3>
      <p>Hoy no tenemos ${cantidad} unidades de ${esc(r.producto)}. Un asesor revisa la reposición y te responde a <b>${esc(correo)}</b>.</p>`}
    <button type="button" class="btn btn--ghost" data-cerrar>Seguir viendo repuestos</button>
  </div>`;
  $('#rt').focus();
}

/* ---------- eventos ---------- */
$('.seg').onclick = e => {
  const b = e.target.closest('[data-tipo]');
  if (!b || b.dataset.tipo === TIPO) return;
  TIPO = b.dataset.tipo;
  $$('.seg [data-tipo]').forEach(x => x.setAttribute('aria-pressed', x.dataset.tipo === TIPO));
  cargar();
};
$('#chips').onclick = e => {
  const b = e.target.closest('[data-cat]');
  if (!b) return;
  CATEGORIA = b.dataset.cat;
  $$('#chips .chip').forEach(c => c.setAttribute('aria-pressed', c.dataset.cat === CATEGORIA));
  pintar();
};
$('#q').oninput = e => { BUSQUEDA = e.target.value; pintar(); };
$('#grid').onclick = e => { const b = e.target.closest('[data-sku]'); if (b) abrir(b.dataset.sku); };
$('#capa').onclick = e => { if (e.target.closest('[data-cerrar]')) cerrar(); };
document.addEventListener('keydown', e => { if (e.key === 'Escape' && $('#capa').innerHTML) cerrar(); });

cargar();
