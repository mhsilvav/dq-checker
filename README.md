# dq-checker

**Data Quality Dimensions Checker**

Herramienta educativa y de uso practico, independiente de cualquier plataforma o producto, que evalua un dataset (CSV o pandas DataFrame) contra las **9 dimensiones de calidad de datos definidas en DMBOK2-R1 (2024)** y entrega un reporte tipo semaforo (verde / amarillo / rojo) por dimension, mas un score general.

No requiere una base de datos, un proveedor de nube ni ninguna
plataforma especifica. Solo Python y un archivo CSV.

## Por qué existe esta herramienta?

Muchos equipos hablan de "calidad de datos" en abstracto, pero pocas veces la miden de forma estructurada. Este script traduce el marco DMBOK2-R1 en checks concretos y reproducibles, para que cualquier persona, sin importar su experiencia tecnica, pueda correr una evaluacion rapida sobre un dataset y entender que tan confiable es.

## Instalación

Requiere Python 3.x. Las dependencias son minimas:

```bash
pip install pandas pyyaml
# opcional, solo si quieres el reporte HTML con plantillas jinja2:
pip install jinja2
```

Si `jinja2` no esta instalado, el script igual genera el reporte HTML
usando un metodo alternativo sin esa libreria.

## Uso rápido

```bash
python dq_checker.py \
  --input sample_data/sample.csv \
  --config config_example.yaml \
  --output-json reports/report.json \
  --html \
  --output-html reports/report.html
```

Parámetros disponibles:

| Flag            | Obligatorio | Descripción                                                      |
| --------------- | ----------- | ---------------------------------------------------------------- |
| `--input`       | si          | Ruta al archivo CSV a evaluar                                    |
| `--config`      | no          | Ruta al archivo YAML de configuracion                            |
| `--output-json` | no          | Ruta de salida del reporte JSON (default: `reports/report.json`) |
| `--html`        | no          | Si se incluye, tambien genera un dashboard HTML                  |
| `--output-html` | no          | Ruta de salida del reporte HTML (default: `reports/report.html`) |
| `--quiet`       | no          | No imprime el reporte en la consola                              |

Si se ejecuta sin `--config`, el script sigue funcionando: evalua las dimensiones que se pueden calcular solo a partir de los datos (completeness y uniqueness) y marca el resto como no evaluadas (`n_a`), en vez de asumir valores que no puede sustentar.

## Uso como libreria

```python
import pandas as pd
from dq_checker import DataQualityChecker, load_config

df = pd.read_csv("sample_data/sample.csv")
config = load_config("config_example.yaml")

checker = DataQualityChecker(df, config)
report = checker.run_all()

print(report["overall_score"], report["overall_traffic_light"])
```

## Las 9 dimensiones de calidad de datos (DMBOK2-R1), explicadas en lenguaje simple

Estas 9 dimensiones corresponden a las que DAMA International lista oficialmente en la revision de DMBOK 2.0 (DMBOK2-R1): las 8 dimensiones ya existentes en DMBOK2 (Accuracy, Validity, Completeness, Integrity, Uniqueness, Timeliness, Reasonableness, Consistency) mas **Currency**, que fue agregada como novena dimension en esta revision.
Fuente: [damadmbok.org/dmbok2-revisions](https://www.damadmbok.org/dmbok2-revisions).

Cada dimension responde una pregunta distinta sobre tus datos. Ninguna por si sola te da el cuadro completo: un dataset puede estar completo pero ser inexacto, o ser unico pero estar desactualizado.

### 1. Accuracy (Exactitud)

**Pregunta que responde:** ¿el valor representa correctamente la realidad?
Un dato puede estar presente, tener el formato correcto y aun asi ser incorrecto: por ejemplo, un codigo de pais que existe en el catalogo pero no corresponde al cliente real. Medir esto requiere comparar contra una fuente de verdad externa (un catalogo maestro, un sistema de origen, una regla de negocio validada). Por eso esta dimension necesita configuracion adicional (`accuracy.checks` en el YAML).

### 2. Completeness (Completitud)

**Pregunta que responde:** ¿faltan valores donde deberian existir?
Se mide el porcentaje de celdas con datos frente al total de celdas esperadas en las columnas que definiste como obligatorias. Un campo de email vacio en un registro de cliente es un problema de completitud.

### 3. Consistency (Consistencia)

**Pregunta que responde:** ¿el mismo dato coincide entre distintas columnas o sistemas?
Por ejemplo, si el pais de envio y el pais de facturacion deberian coincidir para la mayoria de los clientes, esta dimension mide en que porcentaje realmente lo hacen. Util para detectar datos que se capturaron dos veces y quedaron desalineados.

### 4. Validity (Validez)

**Pregunta que responde:** ¿el valor cumple el formato y las reglas de negocio esperadas?
Un email sin arroba, una edad negativa, o un codigo de pais que no existe en la lista de valores permitidos son problemas de validez. Se configura con expresiones regulares, listas de valores permitidos o rangos numericos.

### 5. Uniqueness (Unicidad)

**Pregunta que responde:** ¿hay registros duplicados que deberian ser uno solo?
Se calcula sobre una o mas columnas que identifican a la entidad (por ejemplo, `customer_id`). Si el mismo cliente aparece dos veces, la unicidad baja.

### 6. Timeliness (Oportunidad)

**Pregunta que responde:** ¿los datos estan disponibles y actualizados dentro de la frecuencia que el negocio espera?
Un dato puede ser exacto y estar bien formado, pero si no se actualizo en meses, deja de ser util para tomar decisiones. Se configura con una columna de fecha y la cantidad maxima de dias de antiguedad aceptable.

### 7. Referential Integrity (Integridad Referencial)

**Pregunta que responde:** ¿las relaciones entre tablas son validas?
Si una columna es una llave foranea (por ejemplo, un codigo de pais que deberia existir en una tabla maestra de paises), esta dimension verifica que ese valor efectivamente exista en la tabla de referencia. Es distinta de accuracy: aqui no importa si el dato "tiene sentido" en el negocio, sino si la relacion entre las tablas no esta rota.

### 8. Reasonableness (Razonabilidad)

**Pregunta que responde:** ¿el valor es plausible dentro del contexto de negocio, aunque cumpla el formato?
Una edad de 150 años puede ser un numero valido tecnicamente (entero, positivo), pero no es razonable para una persona. Esta dimension exige rangos definidos por quien conoce el negocio, no solo reglas de formato.

### 9. Currency (Vigencia)

**Pregunta que responde:** ¿el valor sigue reflejando la realidad actual?
Es distinta de timeliness. Timeliness pregunta si el dato llego y se actualizo dentro del ciclo esperado (el proceso funciona a tiempo). Currency pregunta si, mas alla de cuando llego, el valor sigue siendo verdad hoy. Cada atributo pierde vigencia a un ritmo distinto: un precio puede quedar obsoleto en un dia, mientras que la direccion de un cliente puede seguir siendo valida por años. Por eso esta dimension se configura columna por columna, con su propia fecha de referencia y su propia antiguedad maxima aceptable.

## Semáforo y score

Cada dimension recibe un score de 0 a 100 y un color:

| Score                        | Semaforo          |
| ---------------------------- | ----------------- |
| 80 o mas                     | Verde             |
| 50 a 79.99                   | Amarillo          |
| menos de 50                  | Rojo              |
| sin configuracion suficiente | N/A (no evaluado) |

El score general es el promedio de las dimensiones que si pudieron evaluarse. Las dimensiones marcadas como N/A no se incluyen en el promedio ni penalizan el resultado, para no confundir "no lo medimos" con "esta mal".

## Configuración (YAML)

Las dimensiones 1 (accuracy), 6 (timeliness), 8 (reasonableness) y 9 (currency) requieren contexto que no puede inferirse solo del archivo de datos: datos de referencia, frecuencia esperada de actualizacion, o el ritmo de decaimiento propio de cada atributo. Revisa `config_example.yaml` para ver la estructura completa y los comentarios de cada seccion. Si una seccion no se incluye, esa dimension se reporta como N/A en lugar de forzar un resultado sin respaldo.

## Alcance y limitaciones

- Esta versión evalua **una sola tabla o archivo a la vez**. La comparacion entre multiples fuentes (por ejemplo, contrastar dos sistemas distintos campo por campo) queda fuera de alcance para esta version.
- El reporte por consola (CLI) es el modo por defecto. El dashboard HTML es opcional, activado con el flag `--html`.
- Las dimensiones que requieren contexto externo (1, 6, 8, 9) dependen totalmente de la calidad de la configuracion que se les entregue. La herramienta no puede validar si tus reglas de negocio son correctas,
  solo aplica las reglas que le indiques.
- Diseñado para datasets que caben comodamente en memoria via pandas. Para volumenes muy grandes, se recomienda evaluar una muestra representativa o adaptar la carga de datos (por ejemplo, con lectura en chunks).
- Esta pensado como punto de partida educativo y practico, no como un reemplazo de una plataforma de gobierno de datos empresarial.

## Estructura del repositorio

```
dq-checker/
├── README.md               Este archivo
├── dq_checker.py           Script principal
├── config_example.yaml     Configuracion de ejemplo, comentada
├── sample_data/            Datos de ejemplo para probar la herramienta
│   ├── sample.csv
│   └── reference_countries.csv
└── reports/                Carpeta de salida para reportes JSON/HTML
```

## Licencia

MIT. Uso libre para fines educativos y practicos.

## Autor

Mariano Silva - [linkedin.com/in/masilvav](https://www.linkedin.com/in/masilvav/)

