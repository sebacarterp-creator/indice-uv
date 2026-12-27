"""Lee las horas UV de cada lugar (Copernicus CAMS, por Open-Meteo.com, cielo despejado) y el pronóstico y la medición UV de Rancagua en la Dirección Meteorológica de Chile y los deja en dmc.json.
Si una parte falla o viene rara, se conserva lo último bueno."""
import datetime as dt, json, os, re, sys, urllib.request
from zoneinfo import ZoneInfo

PRON = "https://archivos.meteochile.gob.cl/portaldmc/meteochile/clima1/pronradUV.js"
MED = "https://climatologia.meteochile.gob.cl/application/diariob/radiacionIuv10DiasPrevios/340045/%Y/%m/%d"
LUGARES = {"caletones": (-34.11, -70.45), "colon": (-34.09, -70.45), "sewell": (-34.08, -70.38), "rancagua": (-34.17, -70.74)}
HORAS = ("https://air-quality-api.open-meteo.com/v1/air-quality?latitude=" + ",".join(str(a) for a, _ in LUGARES.values()) + "&longitude=" + ",".join(str(b) for _, b in LUGARES.values())
         + "&hourly=uv_index_clear_sky&forecast_days=5&timezone=America%2FSantiago&timeformat=unixtime")
DIAS = ["lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo"]

def bajar(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "indice-uv (GitHub Actions)"}), timeout=40) as r:
        crudo = r.read()
    try: return crudo.decode("utf-8")
    except UnicodeDecodeError: return crudo.decode("latin-1")

def valido(x):
    if not 0 <= x <= 25: raise ValueError(f"UV fuera de rango: {x}")
    return x

def pronostico(js, hoy):
    fechas = re.findall(r"fechasUV\['SCRG'\]\+='([^'|]+)'", js)
    valores = re.findall(r"pronosticosUV\['SCRG'\]\+='([\d.]+)'", js)
    if not fechas or len(fechas) != len(valores): raise ValueError("pronóstico con otro formato")
    salida = {}
    for f, v in zip(fechas, valores):
        nombre, num = f.split()
        cabeza = nombre.lower()[:2]
        # "Domingo 27" no trae mes: se busca el día cercano que calce en nombre y número
        calza = [d for d in (hoy + dt.timedelta(n) for n in range(-8, 12)) if d.day == int(num) and DIAS[d.weekday()][:2] == cabeza]
        if len(calza) != 1: raise ValueError(f"fecha que no calza: {f}")
        salida[calza[0].isoformat()] = valido(float(v))
    return salida

def medicion(html):
    salida = {}
    for fila in re.findall(r"<tr>(.*?)</tr>", html, re.S):
        c = [re.sub(r"<[^>]+>", "", x).strip() for x in re.findall(r"<td[^>]*>(.*?)</td>", fila, re.S)]
        if len(c) != 28 or not re.fullmatch(r"\d\d-\d\d-\d{4}", c[0]) or not re.fullmatch(r"\d+(\.\d+)?", c[25]): continue
        d, m, a = c[0].split("-")
        # Las 24 columnas están en hora UTC; el mediodía solar cae entre las 16 y las 17
        salida[f"{a}-{m}-{d}"] = {"uv": valido(float(c[25])), "hora": c[27], "completo": c[17] != "." and c[18] != "."}
    if not salida: raise ValueError("medición con otro formato")
    return salida

def horas(texto):
    lista = json.loads(texto)
    if len(lista) != len(LUGARES): raise ValueError("faltan lugares")
    salida = {}
    for lugar, d in zip(LUGARES, lista):
        t, uv = d["hourly"]["time"], d["hourly"]["uv_index_clear_sky"]
        while uv and uv[-1] is None: uv.pop()
        if len(uv) < 48 or max(valido(x) for x in uv) < .5 or t[1] - t[0] != 3600: raise ValueError("horas con otro formato")
        salida[lugar] = {"inicio": t[0], "uv": uv}
    return salida

def main():
    hoy = dt.datetime.now(ZoneInfo("America/Santiago")).date()
    ruta = "dmc.json"
    datos = json.load(open(ruta)) if os.path.exists(ruta) else {"pronostico": {}, "medicion": {}}
    fallas = 0
    for clave, fn in (("pronostico", lambda: pronostico(bajar(PRON), hoy)), ("medicion", lambda: medicion(bajar(hoy.strftime(MED))))):
        try: datos[clave].update(fn())
        except Exception as e: fallas += 1; print(f"::warning::{clave}: {e}")
        desde = (hoy - dt.timedelta(10)).isoformat()
        datos[clave] = {k: v for k, v in sorted(datos[clave].items()) if k >= desde}
    try: datos["horas"] = horas(bajar(HORAS))
    except Exception as e: fallas += 1; print(f"::warning::horas: {e}")
    datos["fuente"] = "Dirección Meteorológica de Chile, estación Rancagua (340045)"
    json.dump(datos, open(ruta, "w"), ensure_ascii=False, separators=(",", ":"))
    print(json.dumps(datos, ensure_ascii=False))
    sys.exit(1 if fallas == 3 else 0)

if __name__ == "__main__": main()
