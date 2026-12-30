"""Trae los precios de bencina del Gran Santiago desde la API de la CNE
y arma la página «Bencina con tus tarjetas» con esos precios.

Uso:  python traer_precios.py            (pide correo y contraseña si no están en variables de entorno)
      python traer_precios.py --salida index.html   (nombre de la página que se crea; para GitHub Pages)
      python traer_precios.py --crudo    (además guarda la respuesta original de la API, para revisar campos)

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
    if lista:
        print("Primera estación (recortada):")
        print(json.dumps(lista[0], ensure_ascii=False, indent=1)[:3000])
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
    try:
        t = str(v).strip().replace("$", "").replace(" ", "")
        if "," in t:                      # 1.465,0  ->  1465.0
            t = t.replace(".", "").replace(",", ".")
        elif t.count(".") == 1 and len(t.split(".")[1]) == 3:   # 1.465 -> 1465
            t = t.replace(".", "")
        x = float(t)
        return round(x) if 300 <= x <= 5000 else None   # descarta precios absurdos
    except (TypeError, ValueError):
        return None

def tipo_combustible(nombre):
    n = norm(nombre)
    if "diesel" in n or n in ("di", "pd"):
        return "diesel"
    for g in ("93", "95", "97"):
        if g in n:
            return g
    return None

def precios_de(est):
    """Devuelve {'93':..., '95':..., '97':..., 'diesel':...}. Prefiere atención asistida."""
    out, auto = {}, {}
    p = buscar(est, "precios", "combustibles", "precio")
    items = []
    if isinstance(p, dict):
        for k, v in p.items():
            if isinstance(v, dict):
                items.append((k, buscar(v, "precio", "valor", "precio_asistido", "asistido"), "asistido"))
                items.append((k, buscar(v, "precio_autoservicio", "autoservicio"), "auto"))
            else:
                items.append((k, v, "autoservicio" if "auto" in norm(k) else "asistido"))
    elif isinstance(p, list):
        for v in p:
            if isinstance(v, dict):
                nom = buscar(v, "combustible", "nombre", "tipo", "nombre_largo", "nombre_corto")
                aten = norm(buscar(v, "tipo_atencion", "atencion") or "asistido")
                items.append((nom, buscar(v, "precio", "valor"), "auto" if "auto" in aten else "asistido"))
    for nom, val, aten in items:
        t, x = tipo_combustible(nom), numero(val)
        if t and x:
            (auto if aten.startswith("auto") else out).setdefault(t, x)
    for t, x in auto.items():
        out.setdefault(t, x)
    return out

def cadena(est):
    m = norm(buscar(est, "marca", "distribuidor", "nombre_distribuidor", "razon_social", "bandera") or "")
    if "copec" in m: return "Copec"
    if "shell" in m or "enex" in m: return "Shell"
    if "aramco" in m or "petrobras" in m: return "Aramco"
    return m.title() if m else "Sin bandera"

def lista_estaciones(r):
    if isinstance(r, list):
        return r
    if isinstance(r, dict):
        for k in ("data", "estaciones", "results", "items"):
            if isinstance(r.get(k), list):
                return r[k]
    return []

def normalizar(raw, toda_region=False):
    salida, sin_precio = [], 0
    for e in lista_estaciones(raw):
        e = e.get("data", e) if isinstance(e, dict) else e
        com = buscar(e, "nombre_comuna", "comuna")
        com = com.get("nombre") if isinstance(com, dict) else com
        reg = norm(buscar(e, "nombre_region", "region") or "")
        idreg = str(buscar(e, "id_region", "codigo_region") or "")
        es_rm = "metropolitana" in reg or idreg in ("13", "RM")
        nombre = COMUNAS.get(norm(com))
        if not nombre:
            if not (toda_region and es_rm):
                continue
            nombre = str(com).strip().title()
        pr = precios_de(e)
        if "93" not in pr:
            sin_precio += 1
            continue
        calle = buscar(e, "direccion_calle", "direccion", "calle") or ""
        num = buscar(e, "direccion_numero", "numero") or ""
        salida.append({
            "id": str(buscar(e, "id", "codigo", "id_estacion") or ""),
            "co": nombre, "ca": cadena(e),
            "di": f"{calle} {num}".strip() or "Sin dirección",
            "p": pr["93"], "p95": pr.get("95"), "p97": pr.get("97"), "diesel": pr.get("diesel"),
            "lat": buscar(e, "latitud", "lat"), "lon": buscar(e, "longitud", "lng", "lon"),
            "fecha": str(buscar(e, "fecha_hora_actualizacion", "fecha_actualizacion", "fecha") or ""),
        })
    return salida, sin_precio

def armar_pagina(estaciones, fecha, salida="pagina_bencina.html"):
    dj = json.load(open(os.path.join(AQUI, "descuentos.json"), encoding="utf-8"))
    desc = dj["lista"] if isinstance(dj, dict) else dj
    meta = dj if isinstance(dj, dict) else {}
    tpl = open(os.path.join(AQUI, "plantilla.html"), encoding="utf-8").read()
    datos = json.dumps({"desc": desc, "st": estaciones, "fecha": fecha,
                        "mes": meta.get("mes", ""), "revisado": meta.get("revisado", ""),
                        "fuente": "Precios de lista de la API de la CNE. Descuentos según BioBioChile, Meganoticias y Chócale."},
                       ensure_ascii=False).replace("</", "<\\/")
    html = tpl.replace("__DATA__", datos)
    ruta = os.path.join(AQUI, salida)
    open(ruta, "w", encoding="utf-8").write(html)
    manifiesto = {
        "name": "Litra", "short_name": "Litra",
        "description": "Carga mejor. Paga menos.",
        "start_url": salida, "scope": "./", "display": "standalone",
        "background_color": "#f4f7f5", "theme_color": "#377a45", "lang": "es-CL",
        "icons": [{"src": "icono-192.png", "sizes": "192x192", "type": "image/png"},
                  {"src": "icono-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"}],
    }
    json.dump(manifiesto, open(os.path.join(AQUI, "manifest.webmanifest"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return ruta

def main():
    crudo_flag = "--crudo" in sys.argv
    toda = "--toda-la-region" in sys.argv
    salida = sys.argv[sys.argv.index("--salida") + 1] if "--salida" in sys.argv else "pagina_bencina.html"
    tok = login()
    lista, raw = traer_estaciones(tok)
    if crudo_flag:
        json.dump(raw, open(os.path.join(AQUI, "respuesta_cne_cruda.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    est, sin = normalizar(lista, toda)
    if not est:
        diagnostico(raw, lista)
        sys.exit("No encontré estaciones del Gran Santiago con precio 93. Revisa el diagnóstico de arriba.")
    if "--diagnostico" in sys.argv:
        diagnostico(raw, lista)
    ahora = datetime.now(CHILE) if CHILE else datetime.now()
    fecha = ahora.strftime("%d/%m/%Y %H:%M")
    json.dump({"fecha": fecha, "estaciones": est}, open(os.path.join(AQUI, "precios_gran_santiago.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    ruta = armar_pagina(est, fecha, salida)
    con_xy = sum(1 for e in est if e.get("lat") and e.get("lon"))
    print(f"Listo: {len(est)} estaciones en {len({e['co'] for e in est})} comunas ({sin} sin precio 93; {con_xy} con ubicación).")
    print("Abre:", ruta)

if __name__ == "__main__":
    main()
