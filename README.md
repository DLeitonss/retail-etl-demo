# Retail ETL Demo

**Integración de reportes ficticios con Python, CSV, Excel y SQLite.**

Un pipeline reproducible que homologa tres formatos, explica qué pasó con cada registro y permite repetir una carga sin duplicar ventas.

> **Datos 100% sintéticos, creados desde cero.** No contiene datos, código ni exportaciones empresariales. Los errores son deliberados y las cifras pertenecen exclusivamente a la simulación.

[Probar el reporte interactivo](https://dleitonss.github.io/etl-quality.html) · [Ver resultados de muestra](reports/quality.json) · [Ver filas en revisión](reports/quarantine.csv)

## Problema que resuelve

Tres fuentes entregan ventas con nombres de columnas, fechas, códigos y formatos monetarios distintos. Concatenarlas directamente puede duplicar transacciones, confundir importes o perder trazabilidad.

El caso demuestra cómo llevar esas entradas a un contrato común y separar **datos nuevos, registros ya cargados, duplicados dentro del lote y errores**. Cada fila conserva archivo y número de registro.

## Ejecutar

Probado en Python 3.11.9, openpyxl 3.1.5 y Windows. Requiere Python 3.11 o superior.

```sh
python -m pip install -r requirements.txt
python src/pipeline.py run
python src/pipeline.py run
python -m unittest discover -s tests -v
```

Después, abrir `output/reports/quality.html` en el navegador. El selector permite comparar las ejecuciones. GitHub muestra el código de los HTML; la demo enlazada arriba ejecuta el reporte en el navegador.

El comando usa las muestras versionadas en `data/sample/`, escribe SQLite en `output/warehouse.sqlite` y los reportes en `output/reports/`. La operación se puede ejecutar sin conexión una vez instalada la dependencia.

Para generar otro conjunto ficticio en un directorio nuevo:

```sh
python src/pipeline.py sample --directory data/generated-sample --seed 2026
python src/pipeline.py run --input data/generated-sample --database output/alternative.sqlite --reports output/alternative-report
```

El generador rechaza sobrescribir muestras existentes. La semilla reproduce los valores; no se promete identidad binaria del archivo XLSX, que contiene metadatos de archivo.

## Tres adaptadores

| Fuente ficticia | Archivo | Fechas | Precios | Códigos de tienda |
| --- | --- | --- | --- | --- |
| Aurora | `alpha_sales.csv`, separador coma | ISO `2026-10-02` | `15999.90` | `A-1` |
| Brisa | `beta_sales.csv`, separador punto y coma | `02/10/2026` | `₡15.999,90` | `Local B01` |
| Cobalto | `gamma_sales.xlsx`, hoja `Ventas` | Celdas de fecha | Celdas numéricas | `C01` |

Los tres alias de tienda del ejemplo se homologan a `S001`. Los catálogos son ficticios y están definidos en el código para que se puedan inspeccionar fácilmente. Cada fuente aporta transacciones independientes: los identificadores externos solo son únicos dentro de su propia fuente.

## Decisiones de diseño

- **Clave de negocio:** `source + transaction_id + line_no`. Dos transacciones distintas pueden compartir fecha, tienda y SKU y deben conservarse.
- **Idempotencia de las ventas:** clave más hash del contenido normalizado. El nombre del archivo y el número de fila no forman parte del hash. Renombrar un archivo no crea ventas nuevas.
- **Conflictos:** una clave con valores distintos se rechaza para revisión. La primera versión válida se conserva; no se actualizan cantidades o precios silenciosamente.
- **Calidad:** columnas esperadas, campos requeridos, fecha válida, alias conocidos, cantidades enteras positivas y precios válidos. Un cambio de esquema o una fuente desconocida cancela todo el lote antes de escribir ventas.
- **Errores por fila:** las filas inválidas se registran para revisión y las válidas continúan. Por tanto, una ejecución puede terminar con filas rechazadas; esto es parte del contrato.
- **Dinero:** importes en centavos enteros, convertidos con `Decimal`. Las sumas en SQLite no dependen de aritmética monetaria de punto flotante.
- **Trazabilidad:** `runs`, `facts` y `row_audit` conservan ejecución, archivo, registro y resultado. Repetir la carga agrega auditoría, pero no ventas.

## Resultado medido con las muestras incluidas

| Indicador | Primera carga | Reejecución |
| --- | ---: | ---: |
| Filas recibidas | 129 | 129 |
| Insertadas | 120 | 0 |
| Ya cargadas, sin cambios | 0 | 120 |
| Duplicadas en el lote | 3 | 3 |
| En revisión | 6 | 6 |
| Líneas de venta en la base | 120 | 120 |

La base consolidada contiene **326 unidades**. Las seis filas en revisión corresponden a tres cantidades inválidas, un SKU desconocido, una fecha imposible y una clave en conflicto. El reporte reconcilia todas las entradas con un único resultado por fila.

Los tiempos del reporte son mediciones locales de lectura, validación y preparación de la carga. No incluyen la exportación de los reportes ni prueban capacidad a escala o ahorro comercial.

## Qué verifican las nueve pruebas

Reejecución sin duplicar hechos; renombrado de archivos; conservación de la base ante cambios de esquema; rechazo de conflictos sin sobrescribir el original; conservación de transacciones distintas; conversión de moneda y alias; rechazo de fórmulas y cantidades fraccionarias; reproducibilidad semántica de la semilla; rechazo de encabezados duplicados y fuentes desconocidas.

## Archivos

| Ruta | Contenido |
| --- | --- |
| `src/pipeline.py` | Generador, adaptadores, validación, carga y CLI |
| `src/report.html` | Plantilla del reporte interactivo |
| `data/sample/` | Dos CSV y un Excel sintéticos con errores deliberados |
| `tests/test_pipeline.py` | Nueve pruebas de comportamiento |
| `docs/data_contract.md` | Contratos de datos, claves y límites |
| `reports/` | Reporte de dos ejecuciones, rechazos y consolidado de muestra |
| `output/` | SQLite y reportes generados localmente; no versionados |

## Límites y mejoras futuras

El lote se lee en memoria y el caso usa un volumen pequeño. No incluye devoluciones, importes negativos, otras monedas, correcciones automáticas, ejecución concurrente ni migraciones de esquema. Las fórmulas de Excel se rechazan: se esperan valores explícitos.

La base de datos y los archivos de reporte son recursos separados. Si falla la exportación después de confirmar la carga, la base queda cargada y la CLI informa el problema. La reejecución es segura para los hechos, pero no existe una transacción distribuida entre SQLite y el sistema de archivos.

Próximas mejoras: extraer catálogos y contratos a configuración, incorporar métricas por período y añadir un adaptador nuevo con sus pruebas.

## Autoría

Portafolio de [Diego / DLeitonss](https://github.com/DLeitonss). Construido con asistencia de IA. El código, los supuestos, los datos ficticios y las pruebas se incluyen para revisión; no se presenta como un sistema empresarial propio desplegado en producción.

Documentación de referencia: [lectura de Excel con openpyxl](https://openpyxl.readthedocs.io/en/stable/optimized.html).
