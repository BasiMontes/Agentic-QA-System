# Evidencia publicada

Snapshots curados de ejecuciones reales del sistema. El directorio `runs/` está ignorado por git porque contiene rutas locales y salidas completas; aquí se publica solo lo necesario para verificar los resultados que cita el portfolio.

## Reglas de curaduría

- Se copian únicamente los artefactos estructurados de cada etapa (`run`, `analysis`, `selection`, `plan`, `diff`, `execution`, `decisions`, `failure_analysis`) y el `report.md`.
- Quedan fuera `diff.patch`, `execution_stdout.txt`, `execution_stderr.txt`, `raw_model_output_*.txt`, `repo_context*.json` y `apply.json`: aportan volumen o contexto de código que no hace falta para verificar el resultado.
- Las rutas absolutas se sustituyen por `<repo>` y `<home>`. No se publican claves ni variables de entorno.
- Un snapshot no se edita. Si un run cambia, se publica un directorio nuevo con su propio nombre.

## Ejecuciones

| Directorio | Origen | Modelo | Estado | Fecha |
| --- | --- | --- | --- | --- |
| `live-008` | `runs/live-gemini-2026-12-10/live-008` | `gemini-3.1-flash-lite` | `failure_analysis_approved` | 2026-12-14 |
| `live-008-r3` | `runs/live-gemini-2026-12-14/live-008-r3` | `gemini-3.1-flash-lite` | `executed` | 2026-12-14 |

Ambas ejecuciones parten del requisito `REQ-1 — Allergy-safe weekly menu`. `live-008` ejecutó un spec que declaraba alérgenos no presentes en el requisito y el diagnóstico lo clasificó como `test_defect`. `live-008-r3` corrigió el spec y la ejecución pasó.

## Verificación

Cada cifra del portfolio (tokens, coste, latencia, estado, hallazgos) sale de estos JSON. El `report.md` de cada directorio es la vista legible del mismo run. El coste es 0 porque se usaron modelos gratuitos.
