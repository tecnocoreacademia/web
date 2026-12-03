# Reel Viral: Error crítico de SQL en ASIR

## 1. Guion Palabra por Palabra (Duración: 45s)

* **[0:00 - 0:03] Gancho visual y auditivo:**
  *(Imagen: Pantalla negra con texto rojo gigante: "¡NO HAGAS ESTO EN TU BASE DE DATOS DE ASIR!". Suena un pitido de error fuerte).* 
  **Profe Carlos (a cámara, muy dinámico):** "Si estudias ASIR o SMR y haces esto en una base de datos de producción... estás despedido antes de empezar las prácticas."

* **[0:03 - 0:15] El Problema:**
  *(Transición rápida a la pantalla del ordenador. Se muestra una consulta SQL en la terminal).* 
  **Profe Carlos (VO):** "Imagina que necesitas borrar registros antiguos con un `DELETE FROM usuarios WHERE activo = 0;`. ¿Qué pasa si te olvidas del `WHERE`? ¡Exacto! Borras toda la tabla de producción de la empresa. ¡Adiós clientes, adiós datos, adiós FCT!"

* **[0:15 - 0:30] La Solución Pro:**
  *(Primer plano de Carlos escribiendo rápido en la consola).* 
  **Profe Carlos (VO):** "Para evitar que tu jefe te eche la bronca del siglo, usa siempre una transacción antes de cagarla: pon `BEGIN TRANSACTION;`, ejecuta tu comando y si algo falla, un `ROLLBACK;` te salva la vida. Y si estás seguro, `COMMIT;`."

* **[0:30 - 0:45] Llamada a la Acción (CTA):**
  *(Carlos vuelve a cámara, sonriendo, señalando hacia abajo).* 
  **Profe Carlos:** "¿Quieres dominar Linux, redes y bases de datos sin morir en el intento y aprobar tus exámenes de FP con notaza? Entra en tecnocore.es. ¡Nos vemos en clase!"

---

## 2. Código en Pantalla (Añadir como B-Roll)
```sql
-- LA PESADILLA DEL SYSADMIN:
DELETE FROM clientes; -- ¡BUM! Todo borrado.

-- EL SALVAVIDAS PROFESIONAL:
BEGIN TRANSACTION;
DELETE FROM clientes WHERE activo = 0;
-- Si ves que la liaste:
ROLLBACK;
-- Si todo está OK:
COMMIT;
```

---

## 3. Copy para Redes (TikTok, YouTube Shorts, Instagram Reels)

**Título del Vídeo:** El error de SQL que te cuesta el puesto en ASIR 😱

**Descripción / Caption:**
El pan de cada día en administración de sistemas y bases de datos. Si estás cursando FP ASIR o SMR, guárdate este reel porque te va a salvar de más de un sofoco en los examenes prácticos y en tu futuro profesional.

¿Quieres aprobar todo el ciclo sin sufrir y con explicaciones que van directo al grano? 
👉 Accede a nuestros cursos especializados en tecnocore.es (¡100% prácticos y adaptados a lo que piden los profesores!)

**Hashtags:**
#ASIR #SMR #FPASIR #BasesDeDatos #SQL #ProfeCarlos #TecnoCore #SysAdmin #Informática #EstudiantesFP