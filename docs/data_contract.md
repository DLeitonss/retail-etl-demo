# Contrato de datos

Las tres fuentes de este repositorio son simuladas. Cada fila de venta representa una línea de una transacción, no el total diario por tienda o producto.

## Esquema canónico

| Campo | Tipo y regla |
| --- | --- |
| source | alpha, beta o gamma; espacio de identificadores independiente |
| transaction_id | Texto no vacío, hasta 100 caracteres |
| line_no | Entero positivo, hasta 1.000.000 |
| sale_date | Fecha válida, almacenada como YYYY-MM-DD |
| store_id | S001 a S006, obtenido del catálogo ficticio |
| sku | P001 a P010, obtenido del catálogo ficticio |
| quantity | Entero positivo, hasta 1.000.000 |
| unit_price_cents | Precio en centavos enteros; admite cero; tope de 10.000.000 CRC |

Clave: `(source, transaction_id, line_no)`. El hash usa todo el contenido canónico, no el archivo ni su posición. Los importes de todas las fuentes se interpretan exclusivamente en CRC.

## Columnas de entrada

| Canónico | Aurora / alpha | Brisa / beta | Cobalto / gamma |
| --- | --- | --- | --- |
| transaction_id | transaction_id | comprobante | Venta |
| line_no | line_no | linea | Linea |
| sale_date | sale_date | fecha | Fecha |
| store_id (alias de origen) | store | sucursal | Punto |
| sku (alias de origen) | sku | articulo | Codigo |
| quantity | qty | cantidad | Unidades |
| unit_price_cents (precio en CRC en origen) | unit_price | precio | PrecioCRC |

El orden de las columnas puede cambiar; sus nombres deben coincidir exactamente, sin columnas extra ni encabezados duplicados. Los CSV se leen en UTF-8 o UTF-8 con BOM. Los archivos se identifican por prefijo `alpha_`, `beta_` o `gamma_` y extensión esperada.

En CSV, `source_row` cuenta registros desde 2, incluyendo la cabecera como registro 1; si hay saltos de línea dentro de una celda, no equivale al número físico de línea. En Excel corresponde a la fila de la hoja Ventas.

## Resultados por registro

| Resultado | Significado |
| --- | --- |
| inserted | Clave nueva válida; se agrega un hecho |
| unchanged | Clave existente con contenido canónico idéntico |
| duplicates | Misma clave y contenido ya vistos dentro del lote |
| rejected | Error de validación o clave con contenido distinto |

`input_rows = inserted + unchanged + duplicates + rejected`. Un conflicto no se interpreta como una corrección autorizada. Dos fuentes con el mismo transaction_id pueden representar transacciones distintas; no se realiza deduplicación entre fuentes por similitud de atributos.

## Trazabilidad y persistencia

`facts` conserva el archivo y registro de la primera inserción. `row_audit` registra todas las llegadas, incluidas las de ejecuciones posteriores. `quarantine.csv` contiene los rechazos de la última ejecución, con motivo y procedencia; no es un mecanismo para aprobar correcciones.

Un esquema de entrada inválido cancela el lote antes de abrir SQLite para escritura y deja el reporte previo disponible. Un error por registro se aísla para que las filas válidas continúen. SQLite confirma los hechos y su auditoría en la misma transacción. La exportación de reportes ocurre después: si falla, la base permanece cargada y se informa el error.

## Escenarios sintéticos

Semilla 2026; 20 transacciones de dos líneas por fuente, con seis tiendas y diez SKU ficticios. A cada fuente se agregan una repetición, una cantidad negativa y una anomalía adicional: conflicto en Aurora, SKU desconocido en Brisa y fecha imposible en Cobalto. Total: 129 registros de entrada.

Este conjunto demuestra reglas e integración; no es una anonimización de archivos reales ni evidencia de rendimiento en producción.
