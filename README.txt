========================================================
  BUSCADOR DE DUPLICADOS OFFLINE (100% Local / En RAM)
========================================================

COMO EJECUTAR:
1. Opcion facil: Haz doble clic en "Iniciar_Duplicados.bat".
2. Opcion por terminal:
   python -B main.py

INSTALACION DE DEPENDENCIAS (solo si cambias de PC):
   pip install -r requirements.txt

   Nota para fotos .heic (iPhone):
   Si necesitas analizar archivos .heic, instala opcionalmente:
   pip install pillow-heif

PRIVACIDAD Y RENDIMIENTO:
- 100% Offline: no usa Internet, APIs, modelos en la nube ni telemetria.
- Cero rastros en disco: no crea caches, bases de datos SQLite, logs ni
  miniaturas guardadas en disco. Se ejecuta con "-B" para no generar __pycache__.
- Sin analisis de significado: no ejecuta OCR, deteccion de objetos ni lectura
  de metadatos EXIF/GPS/camara.
- Todas las firmas/hashes y miniaturas viven solo en RAM y se descartan al
  cerrar la aplicacion.
- Optimizado para volumenes grandes (9 TB+ / 16 GB RAM) con lectura por bloques,
  procesamiento por lotes y exclusiones automaticas de carpetas del sistema de
  Windows (Windows, Program Files, ProgramData, AppData, $Recycle.Bin,
  System Volume Information y _CUARENTENA_DUPLICADOS).

MODO SEGURO (POR DEFECTO):
- "Modo Simulacion / Solo lectura" inicia ACTIVADO por defecto.
- Cuando desactivas el modo simulacion y aplicas cambios, los archivos NO se
  eliminan permanentemente: se mueven a la carpeta "_CUARENTENA_DUPLICADOS"
  en la raiz de su propia unidad (ej. D:\_CUARENTENA_DUPLICADOS\...),
  conservando su estructura de carpetas para que puedas revisarlos o
  recuperarlos facilmente.
