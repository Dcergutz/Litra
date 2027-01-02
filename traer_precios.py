"""Trae los precios de bencina de todo Chile desde la API de la CNE
y arma la página «Bencina con tus tarjetas» con esos precios.

Uso:  python traer_precios.py            (pide correo y contraseña si no están en variables de entorno)
      python traer_precios.py --salida index.html   (nombre de la página que se crea; para GitHub Pages)
      python traer_precios.py --crudo    (además guarda la respuesta original de la API, para revisar campos)
      python traer_precios.py --solo-santiago   (solo el Gran Santiago, como la primera versión)

Credenciales: variables de entorno CNE_EMAIL y CNE_PASSWORD, o se piden al correr.
No se guardan en ningún archivo.
Solo usa la biblioteca estándar de Python 3.8+.
"""
import getpass, json, os, sys, unicodedata, urllib.error, urllib.parse, urllib.request
from datetime import datetime
try:
    from zoneinfo import ZoneInfo
    CHILE = ZoneInfo("America/Santiago")
except Exception:
    CHILE = None

API = "https://api.cne.cl"
AQUI = os.path.dirname(os.path.abspath(__file__))

# Gran Santiago: provincia de Santiago + Puente Alto, San Bernardo, Pirque, San José de Maipo.
# Para sumar comunas, agrégalas aquí (o usa --toda-la-region).
GRAN_SANTIAGO = """Cerrillos, Cerro Navia, Conchalí, El Bosque, Estación Central, Huechuraba,
Independencia, La Cisterna, La Florida, La Granja, La Pintana, La Reina, Las Condes, Lo Barnechea,
Lo Espejo, Lo Prado, Macul, Maipú, Ñuñoa, Pedro Aguirre Cerda, Peñalolén, Providencia, Pudahuel,
Quilicura, Quinta Normal, Recoleta, Renca, San Joaquín, San Miguel, San Ramón, Santiago, Vitacura,
Puente Alto, San Bernardo, Pirque, San José de Maipo"""

def norm(s):
    s = unicodedata.normalize("NFD", str(s or "")).encode("ascii", "ignore").decode()
    return " ".join(s.lower().replace("-", " ").split())

COMUNAS = {norm(c): c.strip() for c in GRAN_SANTIAGO.replace("\n", " ").split(",")}
COMUNAS[norm("Santiago Centro")] = "Santiago"

# Regiones de norte a sur: (palabra clave en el nombre que da la CNE, nombre corto para la app, código)
REGIONES = [("arica", "Arica y Parinacota", "15"), ("tarapac", "Tarapacá", "1"), ("antofagasta", "Antofagasta", "2"),
            ("atacama", "Atacama", "3"), ("coquimbo", "Coquimbo", "4"), ("valpara", "Valparaíso", "5"),
            ("metropolitana", "Metropolitana", "13"), ("higgins", "O'Higgins", "6"), ("libertador", "O'Higgins", "6"),
            ("maule", "Maule", "7"), ("nuble", "Ñuble", "16"), ("biobio", "Biobío", "8"), ("bio bio", "Biobío", "8"),
            ("araucan", "La Araucanía", "9"), ("los rios", "Los Ríos", "14"), ("los lagos", "Los Lagos", "10"),
            ("aysen", "Aysén", "11"), ("aisen", "Aysén", "11"), ("magallanes", "Magallanes", "12")]
POR_CODIGO = {c: n for _, n, c in REGIONES}

def region(nombre, codigo):
    n = norm(nombre)
    for clave, corto, _ in REGIONES:
        if clave in n:
            return corto
    c = str(codigo or "").strip().upper().lstrip("0")
    c = {"RM": "13", "XIII": "13", "XV": "15", "XVI": "16"}.get(c, c)
    return POR_CODIGO.get(c) or (str(nombre).strip().title() if nombre else "")

MINUS = {"de", "del", "la", "las", "los", "el", "y"}
def titulo(s):
    """VIÑA DEL MAR -> Viña del Mar"""
    pal = str(s).strip().lower().split()
    return " ".join(w if (i and w in MINUS) else w[:1].upper() + w[1:] for i, w in enumerate(pal))

def coord(x):
    try:
        v = round(float(x), 5)
        return v if v else None
    except (TypeError, ValueError):
        return None

def pedir(url, data=None, token=None, como_json=False):
    headers = {"Accept": "application/json", "User-Agent": "litra/1.0"}
    if token:
        headers["Authorization"] = "Bearer " + token
    body = None
    if data is not None:
        if como_json:
            body = json.dumps(data).encode()
            headers["Content-Type"] = "application/json"
        else:
            body = urllib.parse.urlencode(data).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(url, data=body, headers=headers)
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read().decode("utf-8"))

def sacar_token(r):
    if isinstance(r, dict):
        for k in ("token", "access_token", "accessToken", "jwt"):
            if isinstance(r.get(k), str) and r[k]:
                return r[k]
        for v in r.values():
            t = sacar_token(v) if isinstance(v, dict) else None
            if t:
                return t
    return None

def login():
    email = os.environ.get("CNE_EMAIL") or input("Correo de tu cuenta CNE: ").strip()
    clave = os.environ.get("CNE_PASSWORD") or getpass.getpass("Contraseña CNE (no se muestra): ")
    if not email or not clave:
        sys.exit("Faltan CNE_EMAIL o CNE_PASSWORD (revisa los secretos del repositorio).")
    ultimo = ""
    for ruta in ("/api/login", "/api/v4/login", "/api/auth/login"):
        for como_json in (False, True):
            try:
                r = pedir(API + ruta, {"email": email, "password": clave}, como_json=como_json)
            except urllib.error.HTTPError as e:
                ultimo = f"{ruta} respondió HTTP {e.code}"
                print("Login:", ultimo)
                if e.code in (401, 403, 422):
                    try:
                        detalle = json.loads(e.read().decode("utf-8", "ignore"))
                        print("Detalle:", str({k: v for k, v in detalle.items() if k in ("message", "error", "errors")})[:300])
                    except Exception:
                        pass
                continue
            except urllib.error.URLError as e:
                ultimo = f"{ruta}: {e.reason}"
                print("Login:", ultimo)
                continue
            tok = sacar_token(r)
            if tok:
                print(f"Login correcto ({ruta}).")
                return tok
            ultimo = f"{ruta} no devolvió token; claves de la respuesta: {list(r)[:10] if isinstance(r, dict) else type(r).__name__}"
            print("Login:", ultimo)
    sys.exit("La CNE no devolvió un token. Último intento: " + ultimo + ". Si dice 401 o 422, revisa correo y contraseña en los secretos.")

def traer_estaciones(tok):
    """Pide /api/v4/estaciones y sigue las páginas si la respuesta viene paginada."""
    url, todas, crudo, n = API + "/api/v4/estaciones", [], None, 0
    while url and n < 200:
        r = pedir(url, token=tok)
        n += 1
        crudo = crudo if crudo is not None else r
        todas.extend(lista_estaciones(r))
        sig = None
        if isinstance(r, dict):
            links = r.get("links") if isinstance(r.get("links"), dict) else {}
            meta = r.get("meta") if isinstance(r.get("meta"), dict) else {}
            sig = r.get("next_page_url") or links.get("next") or meta.get("next_page_url")
        url = sig if isinstance(sig, str) and sig.startswith("http") else None
    print(f"API: {len(todas)} estaciones recibidas en {n} página(s).")
    return todas, crudo

def diagnostico(crudo, lista):
    print("---- Diagnóstico de la respuesta de la CNE ----")
    if isinstance(crudo, dict):
        print("Claves de la respuesta:", list(crudo)[:20])
    else:
        print("Tipo de respuesta:", type(crudo).__name__)
    claves = {}
    for e in lista:
        p = e.get("precios") if isinstance(e, dict) else None
        if isinstance(p, dict):
            for k, v in p.items():
                aten = v.get("tipo_atencion") if isinstance(v, dict) else ""
                claves[(k, aten)] = claves.get((k, aten), 0) + 1
    print("Combustibles (clave, atención): cantidad ->", sorted(claves.items(), key=lambda x: -x[1])[:25])
    rm = [e for e in lista if isinstance(e, dict) and "metropolitana" in norm(buscar(e, "nombre_region") or "")]
    marcas = {}
    for e in rm:
        m = cadena(e); marcas[m] = marcas.get(m, 0) + 1
    print(f"Estaciones en la RM: {len(rm)}. Marcas:", sorted(marcas.items(), key=lambda x: -x[1])[:15])
    ejemplo = rm[0] if rm else (lista[0] if lista else None)
    if ejemplo:
        corto = {k: v for k, v in ejemplo.items() if k not in ("servicios", "metodos_de_pago")}
        print("Ejemplo de estación (recortada):")
        print(json.dumps(corto, ensure_ascii=False, indent=1)[:2500])
    print("-----------------------------------------------")

# ---------- lectura flexible de la respuesta (la doc de v4 no publica los campos) ----------

def buscar(d, *claves):
    """Primer valor no vacío entre varias claves posibles, mirando también un nivel adentro."""
    if not isinstance(d, dict):
        return None
    low = {norm(k): v for k, v in d.items()}
    for k in claves:
        v = low.get(norm(k))
        if v not in (None, "", [], {}):
            return v
    for v in d.values():
        if isinstance(v, dict):
            x = buscar(v, *claves)
            if x not in (None, ""):
                return x
    return None

def numero(v):
    """Convierte '1265.000', '1.265', '1265,5' o 1265.0 en un entero; None si no es un precio razonable."""
    t = str(v if v is not None else "").strip().replace("$", "").replace(" ", "")
    if not t:
        return None
    candidatos = []
    if "," in t:                                   # 1.265,0  ->  1265.0
        candidatos.append(t.replace(".", "").replace(",", "."))
    else:
        candidatos.append(t)                       # 1265.000 (formato de la API de la CNE)
        if t.count(".") == 1 and len(t.split(".")[1]) == 3:
            candidatos.append(t.replace(".", ""))  # 1.265 con punto de miles
    for c in candidatos:
        try:
            x = float(c)
        except ValueError:
            continue
        if 300 <= x <= 5000:
            return round(x)
    return None

def tipo_combustible(nombre):
    n = norm(nombre)
    if "diesel" in n or n in ("di", "adi", "pd"):   # ADI = diésel autoservicio
        return "diesel"
    for g in ("93", "95", "97"):
        if g in n:
            return g
    return None

def es_autoservicio(nombre, aten):
    """La CNE marca el autoservicio en el tipo de atención o con una A delante (A93, ADI)."""
    n = norm(nombre).replace(" ", "")
    return "auto" in norm(aten) or n.startswith(("a93", "a95", "a97", "adi")) or "autoserv" in n

def precios_de(est):
    """Devuelve (asistido, autoservicio, fechas). asistido y autoservicio son {'93':..., '95':..., '97':..., 'diesel':...};
    fechas[(tipo, es_auto)] es la fecha en que la bencinera informó ese precio."""
    out, auto, fechas = {}, {}, {}
    p = est.get("precios") if isinstance(est, dict) else None
    if p is None:
        p = buscar(est, "precios", "combustibles", "precio")
    items = []
    if isinstance(p, dict):
        for k, v in p.items():
            if isinstance(v, dict):
                aten = v.get("tipo_atencion") or v.get("atencion") or ""
                fecha = f"{v.get('fecha_actualizacion') or ''} {v.get('hora_actualizacion') or ''}".strip()
                items.append((k, v.get("precio", v.get("valor")), es_autoservicio(k, aten), fecha))
            else:
                items.append((k, v, es_autoservicio(k, ""), ""))
    elif isinstance(p, list):
        for v in p:
            if isinstance(v, dict):
                nom = buscar(v, "combustible", "nombre", "tipo", "nombre_largo", "nombre_corto")
                aten = buscar(v, "tipo_atencion", "atencion") or ""
                fecha = str(buscar(v, "fecha_actualizacion", "fecha") or "")
                items.append((nom, buscar(v, "precio", "valor"), es_autoservicio(nom or "", aten), fecha))
    for nom, val, es_auto, fecha in items:
        t, x = tipo_combustible(nom), numero(val)
        if t and x:
            destino = auto if es_auto else out
            if t not in destino:
                destino[t] = x
                fechas[(t, es_auto)] = fecha
    return out, auto, fechas

def cadena(est):
    d = est.get("distribuidor") if isinstance(est, dict) else None
    m = d.get("marca") if isinstance(d, dict) else (d if isinstance(d, str) else None)
    m = norm(m or buscar(est, "marca", "bandera") or "")
    if "copec" in m: return "Copec"
    if "shell" in m or "enex" in m: return "Shell"
    if "aramco" in m or "petrobras" in m: return "Aramco"
    return titulo(m) if m and m != "sin bandera" else "Sin bandera"

def antiguedad_dias(fecha):
    try:
        f = datetime.strptime(str(fecha)[:10], "%Y-%m-%d")
    except (TypeError, ValueError):
        return None
    hoy = datetime.now(CHILE).replace(tzinfo=None) if CHILE else datetime.now()
    return (hoy - f).days

def lista_estaciones(r):
    if isinstance(r, list):
        return r
    if isinstance(r, dict):
        for k in ("data", "estaciones", "results", "items"):
            if isinstance(r.get(k), list):
                return r[k]
    return []

MAX_DIAS = 45   # precios del 93 más viejos que esto se descartan (estación que no reporta)

def normalizar(raw, solo_santiago=False):
    """Todo Chile. Con solo_santiago=True deja solo el Gran Santiago, como antes."""
    salida, sin_precio, viejos, mantencion = [], 0, 0, 0
    for e in lista_estaciones(raw):
        e = e.get("data", e) if isinstance(e, dict) else e
        if not isinstance(e, dict):
            continue
        com = buscar(e, "nombre_comuna", "comuna")
        com = com.get("nombre") if isinstance(com, dict) else com
        rnom = buscar(e, "nombre_region", "region")
        rnom = rnom.get("nombre") if isinstance(rnom, dict) else rnom
        re_ = region(rnom or "", buscar(e, "codigo_region", "id_region"))
        nombre = COMUNAS.get(norm(com)) if re_ in ("Metropolitana", "") else None
        if nombre and not re_:
            re_ = "Metropolitana"
        if solo_santiago and not nombre:
            continue
        if not nombre:
            if not com:
                continue
            nombre = titulo(com)
        if str(e.get("en_mantenimiento") or "0") not in ("0", "False", "false"):
            mantencion += 1
            continue
        asi, aut, fechas = precios_de(e)
        pr = dict(asi)
        respaldo = [t for t in aut if t not in asi]   # sin asistido: se usa el autoservicio (páginas antiguas)
        for t in respaldo:
            pr[t] = aut[t]
        fecha93 = fechas.get(("93", False)) or fechas.get(("93", True), "")
        if "93" not in pr:
            sin_precio += 1
            continue
        dias = antiguedad_dias(fecha93)
        if dias is not None and dias > MAX_DIAS:
            viejos += 1
            continue
        calle = buscar(e, "direccion_calle", "direccion", "calle") or ""
        num = buscar(e, "direccion_numero", "numero") or ""
        salida.append({
            "id": str(buscar(e, "codigo", "id", "id_estacion") or ""),
            "re": re_ or "Sin región", "co": nombre, "ca": cadena(e),
            "di": f"{calle} {num}".strip() or "Sin dirección",
            "p": pr["93"], "p95": pr.get("95"), "p97": pr.get("97"), "diesel": pr.get("diesel"),
            "lat": coord(buscar(e, "latitud", "lat")), "lon": coord(buscar(e, "longitud", "lng", "lon")),
            "fecha": fecha93,
        })
        if aut:   # precios de autoservicio por separado, para el selector asistido / autoservicio
            fila = salida[-1]
            fila.update({"a93": aut.get("93"), "a95": aut.get("95"), "a97": aut.get("97"), "adiesel": aut.get("diesel"),
                         "fa": fechas.get(("93", True), "")})
            if respaldo:
                fila["fb"] = respaldo
    for fila in salida:   # sin campos vacíos, para que la página pese menos
        for k in [k for k, v in fila.items() if v is None]:
            del fila[k]
    print(f"Chile: {len(salida)} con precio 93 en {len({f['re'] for f in salida})} regiones; {sin_precio} sin 93; {viejos} con precio de más de {MAX_DIAS} días; {mantencion} en mantención.")
    return salida, sin_precio

# ---------- limpieza de ubicaciones (la CNE a veces informa coordenadas malas) ----------

CHILE_LAT, CHILE_LON = (-56.0, -17.0), (-110.0, -66.0)   # incluye Rapa Nui y Juan Fernández
RUTA = ("ruta", "km", "carretera", "panamericana", "camino", "cruce", "acceso")

def en_chile(la, lo):
    return la is not None and lo is not None and CHILE_LAT[0] < la < CHILE_LAT[1] and CHILE_LON[0] < lo < CHILE_LON[1]

def km_entre(a, b, c, d):
    from math import radians, sin, cos, asin, sqrt
    h = sin(radians(c - a) / 2) ** 2 + cos(radians(a)) * cos(radians(c)) * sin(radians(d - b) / 2) ** 2
    return 12742 * asin(sqrt(h))

def limpiar_coords(estaciones, max_km=60, min_vecinas=6):
    """Corrige o quita coordenadas malas. Sin coordenadas, la página busca la bencinera por su dirección.
    1) Si falta la latitud o la longitud, se quitan las dos (antes daba distancias falsas).
    2) Fuera de Chile: prueba con lat y lon cambiadas o con el signo olvidado; si no calza, se quitan.
    3) Muy lejos del resto de su comuna (más de max_km) y con dirección urbana, se quitan."""
    from statistics import median
    arregladas, quitadas = [], []
    for e in estaciones:
        la, lo = e.get("lat"), e.get("lon")
        if la is None and lo is None:
            continue
        if la is None or lo is None:
            quitadas.append((e, "le falta latitud o longitud"))
        elif not en_chile(la, lo):
            for a, b in ((lo, la), (-abs(la), -abs(lo)), (-abs(lo), -abs(la))):
                if en_chile(a, b):
                    e["lat"], e["lon"] = a, b
                    arregladas.append(e)
                    break
            else:
                quitadas.append((e, "fuera de Chile"))
    for e, _ in quitadas:
        e.pop("lat", None); e.pop("lon", None); e["ubx"] = 1
    grupos = {}
    for e in estaciones:
        if e.get("lat") is not None and e.get("lon") is not None:
            grupos.setdefault((e["re"], e["co"]), []).append(e)
    for g in grupos.values():
        if len(g) < min_vecinas:
            continue
        ml, mo = median(x["lat"] for x in g), median(x["lon"] for x in g)
        for e in g:
            lejos = km_entre(ml, mo, e["lat"], e["lon"])
            if lejos > max_km and not any(p in norm(e.get("di")) for p in RUTA):
                e.pop("lat"); e.pop("lon"); e["ubx"] = 1
                quitadas.append((e, f"a {lejos:.0f} km del resto de {e['co']}"))
    for e in arregladas:
        print(f"Ubicación corregida: {e['ca']} {e['di']} ({e['co']})")
    for e, por in quitadas:
        print(f"Ubicación descartada: {e['ca']} {e['di']} ({e['co']}): {por}")
    return len(arregladas), len(quitadas)

def revisar_cantidad(est):
    """Si la CNE devuelve muchas menos estaciones que la última vez, no publica (deja la página anterior)."""
    try:
        antes = len(json.load(open(os.path.join(AQUI, "precios_gran_santiago.json"), encoding="utf-8")).get("estaciones", []))
    except Exception:
        return
    if antes and len(est) < antes * 0.6:
        sys.exit(f"La CNE devolvió {len(est)} estaciones y la última vez fueron {antes}. No publico para no dejar la página a medias.")

def armar_pagina(estaciones, fecha, salida="pagina_bencina.html"):
    dj = json.load(open(os.path.join(AQUI, "descuentos.json"), encoding="utf-8"))
    desc = dj["lista"] if isinstance(dj, dict) else dj
    meta = dj if isinstance(dj, dict) else {}
    tpl = open(os.path.join(AQUI, "plantilla.html"), encoding="utf-8").read()
    sin = dj.get("sin", []) if isinstance(dj, dict) else []
    datos = json.dumps({"desc": desc, "sin": sin, "st": estaciones, "fecha": fecha,
                        "mes": meta.get("mes", ""), "revisado": meta.get("revisado", ""),
                        "fuente": "Precios de lista de la API de la CNE. " + meta.get("fuente", "Descuentos según BioBioChile, Meganoticias y Chócale.")},
                       ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    html = tpl.replace("__DATA__", datos)
    ruta = os.path.join(AQUI, salida)
    open(ruta, "w", encoding="utf-8").write(html)
    manifiesto = {
        "name": "Litra", "short_name": "Litra",
        "description": "Carga mejor. Paga menos.",
        "start_url": salida, "scope": "./", "display": "standalone",
        "background_color": "#34716a", "theme_color": "#34716a", "lang": "es-CL",
        "icons": [{"src": "icono-192.png", "sizes": "192x192", "type": "image/png"},
                  {"src": "icono-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"}],
    }
    json.dump(manifiesto, open(os.path.join(AQUI, "manifest.webmanifest"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return ruta

def main():
    crudo_flag = "--crudo" in sys.argv
    solo_stgo = "--solo-santiago" in sys.argv
    salida = sys.argv[sys.argv.index("--salida") + 1] if "--salida" in sys.argv else "pagina_bencina.html"
    tok = login()
    lista, raw = traer_estaciones(tok)
    if crudo_flag:
        json.dump(raw, open(os.path.join(AQUI, "respuesta_cne_cruda.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    est, sin = normalizar(lista, solo_stgo)
    if not est:
        diagnostico(raw, lista)
        sys.exit("No encontré estaciones con precio 93. Revisa el diagnóstico de arriba.")
    if "--diagnostico" in sys.argv:
        diagnostico(raw, lista)
    if not solo_stgo:
        revisar_cantidad(est)
    limpiar_coords(est)
    ahora = datetime.now(CHILE) if CHILE else datetime.now()
    fecha = ahora.strftime("%d/%m/%Y %H:%M")
    # El archivo conserva su nombre porque el robot de GitHub lo guarda con ese nombre; ahora trae todo Chile.
    json.dump({"fecha": fecha, "estaciones": est}, open(os.path.join(AQUI, "precios_gran_santiago.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    ruta = armar_pagina(est, fecha, salida)
    con_xy = sum(1 for e in est if e.get("lat") and e.get("lon"))
    print(f"Listo: {len(est)} estaciones en {len({e['co'] for e in est})} comunas ({sin} sin precio 93; {con_xy} con ubicación).")
    print("Abre:", ruta)

if __name__ == "__main__":
    main()
