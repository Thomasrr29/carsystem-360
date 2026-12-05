/**
 * Carsystem 360 · Sincronización del reporte con Google Sheets para Power BI.
 *
 * Qué hace:
 *   1. Cada hora llama a /api/reporte/todo de la API (con el encabezado X-Reporte-Token).
 *   2. Escribe cinco hojas: solicitudes, indicadores, referencias, campanas e historial_indicadores.
 *   3. Deja una hoja "sincronizacion" con cada corrida: hora, filas y resultado.
 *   4. Sirve cada hoja como CSV (doGet) para que Power BI la lea con el conector Web.
 *
 * Nada de esto toca la base: el script solo lee el reporte, que no trae datos personales.
 * El token y la clave viven en las propiedades del script, nunca en este archivo.
 *
 * Propiedades del script (Configuración del proyecto → Propiedades del script):
 *   API_URL            https://<dominio-de-railway>   (sin barra al final)
 *   REPORTE_TOKEN      el mismo valor de la variable REPORTE_TOKEN en Railway
 *   CLAVE_PUBLICACION  texto largo al azar; Power BI la manda para leer el CSV
 */

const HOJAS = ['solicitudes', 'indicadores', 'referencias', 'campanas'];
const HOJA_HISTORIAL = 'historial_indicadores';
const HOJA_REGISTRO = 'sincronizacion';
const PUBLICABLES = HOJAS.concat([HOJA_HISTORIAL]);
const ISO_FECHA_HORA = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/;
const ISO_FECHA = /^\d{4}-\d{2}-\d{2}$/;

/** Menú en la hoja para sincronizar a mano (por ejemplo, justo antes de mostrar el tablero). */
function onOpen() {
  SpreadsheetApp.getUi()
    .createMenu('Carsystem')
    .addItem('Sincronizar ahora', 'sincronizar')
    .addItem('Activar sincronización cada hora', 'instalarDisparador')
    .addItem('Revisar configuración', 'revisarConfiguracion')
    .addToUi();
}

/** Trae el reporte de la API y reescribe las hojas. Si la API falla, deja los datos anteriores. */
function sincronizar() {
  const candado = LockService.getScriptLock();
  if (!candado.tryLock(30000)) {
    registrar_('omitida', 0, 'Ya había una sincronización en curso.');
    return;
  }
  try {
    const datos = traerReporte_();
    const libro = libro_();
    let filas = 0;
    HOJAS.forEach(function (nombre) {
      filas += escribirHoja_(libro, nombre, datos[nombre] || []);
    });
    guardarHistorial_(libro, datos.generado, datos.indicadores || []);
    registrar_('ok', filas, 'Reporte generado por la API: ' + datos.generado);
  } catch (error) {
    registrar_('error', 0, String(error && error.message ? error.message : error));
    throw error; // Google avisa por correo al dueño cuando falla un disparador.
  } finally {
    candado.releaseLock();
  }
}

/** Crea (una sola vez) el disparador que sincroniza cada hora. */
function instalarDisparador() {
  ScriptApp.getProjectTriggers()
    .filter(function (d) { return d.getHandlerFunction() === 'sincronizar'; })
    .forEach(function (d) { ScriptApp.deleteTrigger(d); });
  ScriptApp.newTrigger('sincronizar').timeBased().everyHours(1).create();
  aviso_('Listo: el reporte se sincroniza cada hora.');
}

/** Dice qué propiedad falta, sin mostrar sus valores. */
function revisarConfiguracion() {
  const p = PropertiesService.getScriptProperties();
  const faltan = ['API_URL', 'REPORTE_TOKEN', 'CLAVE_PUBLICACION'].filter(function (k) { return !p.getProperty(k); });
  aviso_(faltan.length ? 'Faltan propiedades del script: ' + faltan.join(', ') : 'Configuración completa.');
}

/**
 * Power BI lee cada hoja como CSV:
 *   <url del despliegue>?hoja=solicitudes&clave=<CLAVE_PUBLICACION>
 * Solo se sirven las hojas del reporte, y solo con la clave.
 */
function doGet(e) {
  const p = (e && e.parameter) || {};
  const clave = PropertiesService.getScriptProperties().getProperty('CLAVE_PUBLICACION');
  if (!clave || !iguales_(p.clave || '', clave)) {
    return texto_('Acceso denegado: falta la clave o no coincide.');
  }
  if (PUBLICABLES.indexOf(p.hoja) < 0) {
    return texto_('Hoja no disponible. Usa una de: ' + PUBLICABLES.join(', '));
  }
  const hoja = libro_().getSheetByName(p.hoja);
  if (!hoja || hoja.getLastRow() === 0) {
    return texto_('La hoja ' + p.hoja + ' aún no tiene datos: corre sincronizar().');
  }
  const valores = hoja.getDataRange().getValues();
  const csv = valores.map(function (fila) { return fila.map(celdaCsv_).join(','); }).join('\r\n');
  return ContentService.createTextOutput(csv).setMimeType(ContentService.MimeType.CSV);
}

/* ---------- funciones internas ---------- */

function traerReporte_() {
  const p = PropertiesService.getScriptProperties();
  const base = (p.getProperty('API_URL') || '').replace(/\/+$/, '');
  const token = p.getProperty('REPORTE_TOKEN');
  if (!base || !token) throw new Error('Faltan API_URL o REPORTE_TOKEN en las propiedades del script.');
  if (base.indexOf('https://') !== 0) throw new Error('API_URL debe empezar por https:// para que el token no viaje en claro.');
  const respuesta = UrlFetchApp.fetch(base + '/api/reporte/todo', {
    method: 'get',
    headers: { 'X-Reporte-Token': token, 'Accept': 'application/json' },
    muteHttpExceptions: true,
    followRedirects: true
  });
  const codigo = respuesta.getResponseCode();
  if (codigo === 403) throw new Error('La API rechazó el token (403): revisa REPORTE_TOKEN aquí y en Railway.');
  if (codigo !== 200) throw new Error('La API respondió ' + codigo + '. ¿Está encendido el servicio en Railway?');
  const datos = JSON.parse(respuesta.getContentText());
  if (!datos || !Array.isArray(datos.solicitudes)) throw new Error('La respuesta de la API no tiene el formato esperado.');
  return datos;
}

/** Reescribe una hoja completa en una sola escritura. Devuelve el número de filas escritas. */
function escribirHoja_(libro, nombre, registros) {
  const hoja = libro.getSheetByName(nombre) || libro.insertSheet(nombre);
  const columnas = columnasDe_(registros, hoja);
  hoja.clearContents();
  if (!columnas.length) return 0;
  const tabla = [columnas].concat(registros.map(function (r) {
    return columnas.map(function (c) { return valorCelda_(r[c]); });
  }));
  hoja.getRange(1, 1, tabla.length, columnas.length).setValues(tabla);
  hoja.setFrozenRows(1);
  return registros.length;
}

/** Guarda una foto de los indicadores por hora: así el tablero muestra cómo bajan los tiempos. */
function guardarHistorial_(libro, generado, indicadores) {
  if (!indicadores.length) return;
  const hoja = libro.getSheetByName(HOJA_HISTORIAL) || libro.insertSheet(HOJA_HISTORIAL);
  const columnas = ['fecha_corte', 'numero', 'indicador', 'segmento', 'valor', 'unidad', 'linea_base', 'meta'];
  if (hoja.getLastRow() === 0) {
    hoja.getRange(1, 1, 1, columnas.length).setValues([columnas]);
    hoja.setFrozenRows(1);
  }
  const corte = new Date(generado);
  corte.setMinutes(0, 0, 0); // una foto por hora, aunque se sincronice a mano varias veces
  const ultima = hoja.getLastRow() > 1 ? hoja.getRange(hoja.getLastRow(), 1).getValue() : null;
  if (ultima instanceof Date && ultima.getTime() === corte.getTime()) return;
  const filas = indicadores.map(function (i) {
    return [corte, i.numero, i.indicador, valorCelda_(i.segmento), valorCelda_(i.valor), i.unidad, valorCelda_(i.linea_base), i.meta];
  });
  hoja.getRange(hoja.getLastRow() + 1, 1, filas.length, columnas.length).setValues(filas);
}

/** Columnas en el orden de la API; si no hay filas, conserva el encabezado que ya tenía la hoja. */
function columnasDe_(registros, hoja) {
  if (registros.length) {
    const vistas = [];
    registros.forEach(function (r) {
      Object.keys(r).forEach(function (k) { if (vistas.indexOf(k) < 0) vistas.push(k); });
    });
    return vistas;
  }
  return hoja.getLastRow() ? hoja.getRange(1, 1, 1, hoja.getLastColumn()).getValues()[0].filter(String) : [];
}

/** Fechas ISO como fecha de Sheets; vacíos como celda vacía; el resto, tal cual. */
function valorCelda_(v) {
  if (v === null || v === undefined) return '';
  if (typeof v === 'string' && (ISO_FECHA_HORA.test(v) || ISO_FECHA.test(v))) {
    const d = new Date(ISO_FECHA.test(v) ? v + 'T00:00:00' : v);
    if (!isNaN(d.getTime())) return d;
  }
  return v;
}

/** Celda para el CSV: fechas en ISO y números con punto, para que Power BI no dependa del idioma. */
function celdaCsv_(v) {
  let t;
  if (v instanceof Date) t = Utilities.formatDate(v, Session.getScriptTimeZone(), "yyyy-MM-dd'T'HH:mm:ss");
  else if (typeof v === 'boolean') t = v ? 'true' : 'false';
  else t = String(v);
  return /[",\r\n]/.test(t) ? '"' + t.replace(/"/g, '""') + '"' : t;
}

function registrar_(estado, filas, detalle) {
  const libro = libro_();
  const hoja = libro.getSheetByName(HOJA_REGISTRO) || libro.insertSheet(HOJA_REGISTRO);
  if (hoja.getLastRow() === 0) {
    hoja.getRange(1, 1, 1, 4).setValues([['fecha', 'estado', 'filas', 'detalle']]);
    hoja.setFrozenRows(1);
  }
  hoja.appendRow([new Date(), estado, filas, detalle]);
  if (hoja.getLastRow() > 500) hoja.deleteRows(2, hoja.getLastRow() - 500); // solo las últimas corridas
}

function libro_() {
  const id = PropertiesService.getScriptProperties().getProperty('HOJA_ID');
  return id ? SpreadsheetApp.openById(id) : SpreadsheetApp.getActiveSpreadsheet();
}

/** Comparación en tiempo constante, para no filtrar la clave por tiempos de respuesta. */
function iguales_(a, b) {
  const ha = Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, a);
  const hb = Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, b);
  let distinto = 0;
  for (let i = 0; i < ha.length; i++) distinto |= ha[i] ^ hb[i];
  return distinto === 0;
}

function texto_(mensaje) {
  return ContentService.createTextOutput(mensaje).setMimeType(ContentService.MimeType.TEXT);
}

function aviso_(mensaje) {
  try { SpreadsheetApp.getUi().alert(mensaje); } catch (e) { console.log(mensaje); }
}
