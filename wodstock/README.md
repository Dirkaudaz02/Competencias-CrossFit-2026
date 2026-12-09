# Cronograma Wodstock · Summer Heat 2026

La página pública sigue en [Competencias-CrossFit-2026/wodstock/](https://dirkaudaz02.github.io/Competencias-CrossFit-2026/wodstock/). El HTML generado carga sin Internet tras descargarlo. Al elegir un atleta, “Compartir para quienes van a verme” copia el resumen de horarios y enlaces. “Copiar con logística de atleta” añade acreditación, kit y briefings. Ninguna opción envía mensajes ni publica una búsqueda. Respeta los filtros activos. Los turnos de sábado y domingo derivados del viernes se muestran como referencia, sin carril.

## Archivos

- `src/index.template.html`: diseño y búsqueda.
- `data/cronograma.json`: heats de referencia, escenarios, horas, WOD y premiaciones.
- `data/heats.json`: asignaciones confirmadas del viernes, más las nóminas que anuncie la organización.
- `data/logistica.json`: texto oficial de acreditación y accesos, briefings e Instagram.
- `data/puntajes.json`: reservado para integrar resultados; todavía no se muestra un ranking.
- `index.html`: salida autocontenida. No editar directamente.

## Cómo actualizar una nómina

1. Descarga la lista oficial y coteja fecha, categorías, nombres, heats y carriles. En `data/heats.json`, agrega a `days` un objeto con `day` (12 o 13), `source` (título o URL pública de la fuente oficial) y `athletes` (filas con `name`, `heat` y opcionalmente `lane`). No inventes carriles ni incluyas información privada. Usa el nombre del registro del viernes si la correspondencia está verificada. Una nómina parcial solo confirma las filas incluidas.
2. Desde la raíz del repositorio, corre `python3 wodstock/tools/test_build.py` y `python3 wodstock/tools/build.py`. Por defecto se valida y se muestran cambios respecto al HTML vigente, sin escribir. Si hay nombres ambiguos, carriles duplicados, cruces o modificaciones al viernes confirmado, se bloquea la actualización. La fuente se coteja manualmente; el validador no autentica un PDF.
3. Cuando el diff esté revisado, corre `python3 wodstock/tools/build.py --write`. Prueba la búsqueda y pega el itinerario de muestra antes de subir. Sube los datos y el HTML generado juntos, verifica el despliegue en Pages y conserva el commit anterior como respaldo. El comando local no publica nada ni altera la agenda de otros proyectos.

Cuando un heat oficial reemplaza una referencia, la tarjeta personal marca, por ejemplo, `09:28 → 09:42`. Mientras un atleta no figure en una nueva nómina, su fin de semana sigue marcado como referencia.
