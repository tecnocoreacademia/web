-- ============================================================================
-- MIGRACIÓN TECNOCORE 2.0 · CIUDAD IA v3 (9 AGENTES) + EXÁMENES AUTOCORREGIBLES
-- Script 100% idempotente (IF NOT EXISTS) listo para Supabase SQL Editor
-- ============================================================================

-- ----------------------------------------------------------------------------
-- 1. EXÁMENES AUTOCORREGIBLES
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.examenes_config (
    id SERIAL PRIMARY KEY,
    leccion_id INTEGER UNIQUE NOT NULL REFERENCES public.lecciones(id) ON DELETE CASCADE,
    modo VARCHAR(20) NOT NULL DEFAULT 'autocorregible'
        CHECK (modo IN ('manual', 'autocorregible', 'mixto')),
    nota_minima NUMERIC(4,2) NOT NULL DEFAULT 5.00 CHECK (nota_minima BETWEEN 0 AND 10),
    tiempo_limite_min INTEGER CHECK (tiempo_limite_min IS NULL OR tiempo_limite_min > 0),
    max_intentos INTEGER NOT NULL DEFAULT 0 CHECK (max_intentos >= 0),
    mezclar_preguntas BOOLEAN NOT NULL DEFAULT TRUE,
    mezclar_opciones BOOLEAN NOT NULL DEFAULT TRUE,
    mostrar_correccion VARCHAR(20) NOT NULL DEFAULT 'siempre'
        CHECK (mostrar_correccion IN ('siempre', 'al_agotar', 'solo_nota')),
    es_publico_gancho BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.examenes_preguntas (
    id SERIAL PRIMARY KEY,
    examen_id INTEGER NOT NULL REFERENCES public.examenes_config(id) ON DELETE CASCADE,
    orden INTEGER NOT NULL DEFAULT 1,
    tipo VARCHAR(25) NOT NULL DEFAULT 'opcion_unica'
        CHECK (tipo IN ('opcion_unica', 'opcion_multiple', 'verdadero_falso', 'respuesta_corta', 'rellenar_hueco')),
    enunciado TEXT NOT NULL,
    codigo_opcional TEXT,
    opciones_json JSONB DEFAULT '[]'::jsonb,
    respuesta_correcta_json JSONB NOT NULL,
    alternativas_validas_json JSONB DEFAULT '[]'::jsonb,
    puntos NUMERIC(5,2) NOT NULL DEFAULT 1.00 CHECK (puntos > 0),
    explicacion TEXT,
    dificultad VARCHAR(20) NOT NULL DEFAULT 'media'
        CHECK (dificultad IN ('facil', 'media', 'dificil')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_examenes_preguntas_examen ON public.examenes_preguntas(examen_id, orden);

CREATE TABLE IF NOT EXISTS public.examenes_intentos (
    id SERIAL PRIMARY KEY,
    examen_id INTEGER NOT NULL REFERENCES public.examenes_config(id) ON DELETE CASCADE,
    usuario_id INTEGER NOT NULL REFERENCES public.usuarios(id) ON DELETE CASCADE,
    numero_intento INTEGER NOT NULL DEFAULT 1,
    respuestas_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    correccion_detalle_json JSONB DEFAULT '[]'::jsonb,
    puntuacion_obtenida NUMERIC(6,2) NOT NULL DEFAULT 0,
    puntuacion_maxima NUMERIC(6,2) NOT NULL DEFAULT 0,
    nota_sobre_10 NUMERIC(4,2) NOT NULL DEFAULT 0,
    aprobado BOOLEAN NOT NULL DEFAULT FALSE,
    duracion_seg INTEGER NOT NULL DEFAULT 0,
    estado VARCHAR(25) NOT NULL DEFAULT 'corregido'
        CHECK (estado IN ('en_curso', 'corregido', 'pendiente_manual')),
    feedback_docente TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_examenes_intentos_user ON public.examenes_intentos(examen_id, usuario_id);

-- ----------------------------------------------------------------------------
-- 2. PREFERENCIAS DE EMAIL Y BAJA EN 1 CLIC
-- ----------------------------------------------------------------------------
ALTER TABLE public.usuarios ADD COLUMN IF NOT EXISTS acepta_promos BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE public.usuarios ADD COLUMN IF NOT EXISTS baja_email BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE public.usuarios ADD COLUMN IF NOT EXISTS token_baja TEXT;

ALTER TABLE public.leads_web ADD COLUMN IF NOT EXISTS acepta_promos BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE public.leads_web ADD COLUMN IF NOT EXISTS baja_email BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE public.leads_web ADD COLUMN IF NOT EXISTS token_baja TEXT;

CREATE INDEX IF NOT EXISTS idx_usuarios_token_baja ON public.usuarios(token_baja);
CREATE INDEX IF NOT EXISTS idx_leads_token_baja ON public.leads_web(token_baja);

-- ----------------------------------------------------------------------------
-- 3. TELEMETRÍA DE TECNITO Y CAMPAÑAS DE EMAIL
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.ia_dudas_tecnito (
    id BIGSERIAL PRIMARY KEY,
    tema TEXT,
    pregunta_resumida TEXT,
    pagina TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.ia_campanas_email (
    id SERIAL PRIMARY KEY,
    asunto TEXT NOT NULL,
    segmento TEXT NOT NULL DEFAULT 'todos',
    total_destinatarios INTEGER NOT NULL DEFAULT 0,
    enviados INTEGER NOT NULL DEFAULT 0,
    pendientes INTEGER NOT NULL DEFAULT 0,
    estado VARCHAR(25) NOT NULL DEFAULT 'borrador',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ----------------------------------------------------------------------------
-- 4. ECOSISTEMA DE JUNTA AUTÓNOMA Y 9 AGENTES
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.ia_agentes (
    id SERIAL PRIMARY KEY,
    slug VARCHAR(40) UNIQUE,
    nombre VARCHAR(100) NOT NULL,
    apodo VARCHAR(100),
    departamento VARCHAR(80),
    estado VARCHAR(30) NOT NULL DEFAULT 'activo',
    tarea_actual TEXT,
    bocadillo TEXT,
    bocadillo_actual TEXT,
    ultima_ejecucion TIMESTAMPTZ,
    stats_json JSONB DEFAULT '{}'::jsonb,
    fecha_actualizacion TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE public.ia_agentes ADD COLUMN IF NOT EXISTS slug VARCHAR(40);
ALTER TABLE public.ia_agentes ADD COLUMN IF NOT EXISTS codigo VARCHAR(40);
ALTER TABLE public.ia_agentes ADD COLUMN IF NOT EXISTS apodo VARCHAR(100);
ALTER TABLE public.ia_agentes ADD COLUMN IF NOT EXISTS departamento VARCHAR(80);
ALTER TABLE public.ia_agentes ADD COLUMN IF NOT EXISTS bocadillo_actual TEXT;
ALTER TABLE public.ia_agentes ADD COLUMN IF NOT EXISTS ultima_ejecucion TIMESTAMPTZ;
ALTER TABLE public.ia_agentes ADD COLUMN IF NOT EXISTS stats_json JSONB DEFAULT '{}'::jsonb;

DO $$
DECLARE
  t TEXT;
  seq_name TEXT;
  col_name TEXT;
BEGIN
  RAISE NOTICE '[1/5] Exámenes autocorregibles, columnas de usuarios/leads_web y tablas de dudas/campañas verificadas.';

  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname = 'ia_agentes_slug_key'
  ) THEN
    ALTER TABLE public.ia_agentes ADD CONSTRAINT ia_agentes_slug_key UNIQUE (slug);
    RAISE NOTICE '[2/5] Restricción UNIQUE(slug) añadida a ia_agentes.';
  ELSE
    RAISE NOTICE '[2/5] Restricción UNIQUE(slug) ya existía en ia_agentes (sin cambios).';
  END IF;

  -- Relajar NOT NULL de columnas legacy en ia_agentes
  FOREACH col_name IN ARRAY ARRAY['codigo', 'rol_titulo', 'distrito', 'edificio', 'tarea_actual']
  LOOP
    IF EXISTS (
      SELECT 1 FROM information_schema.columns
      WHERE table_schema = 'public' AND table_name = 'ia_agentes' AND column_name = col_name AND is_nullable = 'NO'
    ) THEN
      EXECUTE format('ALTER TABLE public.ia_agentes ALTER COLUMN %I DROP NOT NULL', col_name);
      RAISE NOTICE '[2/5] Columna legacy ia_agentes.% hecha nullable.', col_name;
    END IF;
  END LOOP;

  -- Actualizar CHECK de estado en ia_agentes para admitir valores v1 y v2
  ALTER TABLE public.ia_agentes DROP CONSTRAINT IF EXISTS ia_agentes_estado_check;
  ALTER TABLE public.ia_agentes ADD CONSTRAINT ia_agentes_estado_check
    CHECK (estado IN ('activo', 'en_junta', 'trabajando', 'esperando_ok', 'reposo', 'en_reunion', 'investigando', 'ejecutando', 'descansando'));

  UPDATE public.ia_agentes
     SET slug = NULL,
         codigo = CASE
           WHEN codigo IN ('rodolfo','paco','keka','carmela','pili','lolo','rufi','evaristo','facundo')
           THEN 'legacy_' || id::text
           ELSE codigo
         END
   WHERE id > 9;

  FOREACH t IN ARRAY ARRAY['ia_agentes', 'ia_reuniones', 'ia_propuestas', 'ia_facturas']
  LOOP
    IF EXISTS (
      SELECT 1 FROM information_schema.columns
      WHERE table_schema = 'public' AND table_name = t AND column_name = 'id' AND column_default IS NULL
    ) THEN
      seq_name := t || '_id_seq';
      EXECUTE format('CREATE SEQUENCE IF NOT EXISTS public.%I', seq_name);
      EXECUTE format('ALTER TABLE public.%I ALTER COLUMN id SET DEFAULT nextval(''public.%I'')', t, seq_name);
      EXECUTE format('SELECT setval(''public.%I'', COALESCE((SELECT MAX(id) FROM public.%I), 0) + 1, false)', seq_name, t);
      RAISE NOTICE '[3/5] Secuencia % creada y vinculada a %.id.', seq_name, t;
    ELSE
      RAISE NOTICE '[3/5] %.id ya tenía DEFAULT/SERIAL (sin cambios).', t;
    END IF;
  END LOOP;
END $$;

INSERT INTO public.ia_agentes (
  id, slug, codigo, nombre, rol_titulo, apodo, distrito, edificio, departamento,
  estado, tarea_actual, bocadillo, bocadillo_actual, avatar_color
)
VALUES
  (1, 'rodolfo',  'rodolfo',  'Rodolfo',     'Director de Vídeos & Reels MP4',  'El Spielberg del Terminal', 1, 'Estudio Multimedia',  'Vídeos & Reels MP4',         'reposo', 'Listo para renderizar MP4 virales de SMR/ASIR.',       'Listo para renderizar MP4.',       'Listo para renderizar MP4 virales de SMR/ASIR.',       '#06b6d4'),
  (2, 'paco',     'paco',     'Paco',        'Arquitecto de Cursos & Tests',    'Sudo Quiz',                 2, 'Facultad Curricular', 'Cursos & Exámenes',          'reposo', 'Diseñando cursos útiles y tests autocorregibles.',      'Diseñando cursos y tests.',        'Diseñando cursos útiles y tests autocorregibles.',      '#10b981'),
  (3, 'keka',     'keka',     'Keka',        'Especialista SEO, Guías & GEO',   'La Rata del SEO',           3, 'Torre de Posicionamiento', 'SEO, Guías & GEO',      'reposo', 'Buscando keywords de examen para posicionar en Google.', 'Buscando keywords FP.',           'Buscando keywords de examen para posicionar en Google.', '#f59e0b'),
  (4, 'carmela',  'carmela',  'Carmela',     'Directora de Captación & Leads',  'La Cierra-Leads',           4, 'Agencia Comercial',   'Captación & Comunidades',    'reposo', 'Preparando guiones para conseguir los primeros alumnos.','Pescando primeros alumnos.',       'Preparando guiones para conseguir los primeros alumnos.', '#ec4899'),
  (5, 'pili',     'pili',     'Pili',        'Directora de Email Marketing',    'La Promo con Gracia',       4, 'Central de Campañas', 'Email Marketing',            'reposo', 'Maquetando campaña hacia el 1 de febrero de 2027.',     'Maquetando campaña 2027.',         'Maquetando campaña hacia el 1 de febrero de 2027.',     '#8b5cf6'),
  (6, 'lolo',     'lolo',     'Lolo',        'Gestor de Retención & Retos',     'El Rescata-Vagos',          2, 'Club de Alumnos',     'Retención & Retos',          'reposo', 'Diseñando duelos 1vs1 y rachas semanales.',            'Diseñando duelos y rachas.',       'Diseñando duelos 1vs1 y rachas semanales.',            '#3b82f6'),
  (7, 'rufi',     'rufi',     'Rufi',        'Auditora QA & Conversión Web',    'La Policía del HTML',       3, 'Torre de Ingeniería', 'QA & Conversión Web',        'reposo', 'Vigilando fugas de conversión y enlaces rotos.',        'Auditando web y CTAs.',            'Vigilando fugas de conversión y enlaces rotos.',        '#ef4444'),
  (8, 'evaristo', 'evaristo', 'Evaristo',    'Pre-Corrector & QA Docente',      'El Boli Rojo',              2, 'Sala de Evaluación',  'QA Docente & Corrección',    'reposo', 'Auditando preguntas de test y prácticas al detalle.',   'Auditando tests y prácticas.',     'Auditando preguntas de test y prácticas al detalle.',   '#f97316'),
  (9, 'facundo',  'facundo',  'Don Facundo', 'Director Financiero & Storage',   'El Facturero',              5, 'Ayuntamiento & Cuentas', 'Precios, Costes 0€ & PDFs','reposo', 'Cuidando el presupuesto 0 € y el marcador a 100 alumnos.','Vigilando presupuesto 0 €.',      'Cuidando el presupuesto 0 € y el marcador a 100 alumnos.','#14b8a6')
ON CONFLICT (id) DO UPDATE SET
  slug = EXCLUDED.slug,
  codigo = EXCLUDED.codigo,
  nombre = EXCLUDED.nombre,
  rol_titulo = EXCLUDED.rol_titulo,
  apodo = EXCLUDED.apodo,
  distrito = EXCLUDED.distrito,
  edificio = EXCLUDED.edificio,
  departamento = EXCLUDED.departamento,
  estado = EXCLUDED.estado,
  tarea_actual = EXCLUDED.tarea_actual,
  bocadillo = EXCLUDED.bocadillo,
  bocadillo_actual = EXCLUDED.bocadillo_actual,
  avatar_color = EXCLUDED.avatar_color;

DO $$
DECLARE
  borrados INTEGER := 0;
BEGIN
  DELETE FROM public.ia_agentes WHERE slug IS NULL;
  GET DIAGNOSTICS borrados = ROW_COUNT;
  RAISE NOTICE '[4/5] 9 agentes v2 cargados/actualizados. Agentes legacy eliminados: %.', borrados;
EXCEPTION WHEN foreign_key_violation THEN
  RAISE NOTICE '[4/5] 9 agentes v2 cargados/actualizados. No se borraron agentes legacy porque tienen referencias históricas (no afecta).';
END $$;

CREATE TABLE IF NOT EXISTS public.ia_reuniones (
    id SERIAL PRIMARY KEY,
    edificio TEXT,
    titulo TEXT,
    modo_academia VARCHAR(30) DEFAULT 'captacion_cero',
    tema_principal TEXT,
    convocada_por VARCHAR(20) DEFAULT 'cron',
    orden_del_dia_json JSONB DEFAULT '[]'::jsonb,
    mensajes_json JSONB DEFAULT '[]'::jsonb,
    acuerdos_json JSONB DEFAULT '[]'::jsonb,
    resumen_ejecutivo TEXT,
    fecha TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE public.ia_reuniones ADD COLUMN IF NOT EXISTS modo_academia VARCHAR(30) DEFAULT 'captacion_cero';
ALTER TABLE public.ia_reuniones ADD COLUMN IF NOT EXISTS tema_principal TEXT;
ALTER TABLE public.ia_reuniones ADD COLUMN IF NOT EXISTS convocada_por VARCHAR(20) DEFAULT 'cron';
ALTER TABLE public.ia_reuniones ADD COLUMN IF NOT EXISTS orden_del_dia_json JSONB DEFAULT '[]'::jsonb;
ALTER TABLE public.ia_reuniones ADD COLUMN IF NOT EXISTS mensajes_json JSONB DEFAULT '[]'::jsonb;
ALTER TABLE public.ia_reuniones ADD COLUMN IF NOT EXISTS acuerdos_json JSONB DEFAULT '[]'::jsonb;
ALTER TABLE public.ia_reuniones ADD COLUMN IF NOT EXISTS resumen_ejecutivo TEXT;
ALTER TABLE public.ia_reuniones ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT NOW();

CREATE TABLE IF NOT EXISTS public.ia_buzon_junta (
    id SERIAL PRIMARY KEY,
    tema TEXT NOT NULL,
    estado VARCHAR(20) NOT NULL DEFAULT 'pendiente'
        CHECK (estado IN ('pendiente', 'debatido')),
    reunion_id INTEGER REFERENCES public.ia_reuniones(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.ia_propuestas (
    id SERIAL PRIMARY KEY,
    agente_slug VARCHAR(40),
    reunion_id INTEGER REFERENCES public.ia_reuniones(id) ON DELETE SET NULL,
    origen_agente VARCHAR(40),
    tipo VARCHAR(40),
    tipo_accion VARCHAR(40),
    titulo TEXT NOT NULL,
    resumen TEXT,
    resumen_ejecutivo TEXT,
    por_que_sirve TEXT,
    impacto_esperado TEXT,
    datos_json JSONB DEFAULT '{}'::jsonb,
    payload_json JSONB DEFAULT '{}'::jsonb,
    prioridad VARCHAR(20) NOT NULL DEFAULT 'media',
    estado VARCHAR(25) NOT NULL DEFAULT 'pendiente',
    feedback_admin TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE public.ia_propuestas ADD COLUMN IF NOT EXISTS agente_slug VARCHAR(40);
ALTER TABLE public.ia_propuestas ADD COLUMN IF NOT EXISTS reunion_id INTEGER;
ALTER TABLE public.ia_propuestas ADD COLUMN IF NOT EXISTS origen_agente VARCHAR(40);
ALTER TABLE public.ia_propuestas ADD COLUMN IF NOT EXISTS tipo_accion VARCHAR(40);
ALTER TABLE public.ia_propuestas ADD COLUMN IF NOT EXISTS resumen TEXT;
ALTER TABLE public.ia_propuestas ADD COLUMN IF NOT EXISTS por_que_sirve TEXT;
ALTER TABLE public.ia_propuestas ADD COLUMN IF NOT EXISTS impacto_esperado TEXT;
ALTER TABLE public.ia_propuestas ADD COLUMN IF NOT EXISTS payload_json JSONB DEFAULT '{}'::jsonb;
ALTER TABLE public.ia_propuestas ADD COLUMN IF NOT EXISTS prioridad VARCHAR(20) NOT NULL DEFAULT 'media';
ALTER TABLE public.ia_propuestas ADD COLUMN IF NOT EXISTS feedback_admin TEXT;
ALTER TABLE public.ia_propuestas ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT NOW();

CREATE TABLE IF NOT EXISTS public.ia_facturas (
    id SERIAL PRIMARY KEY,
    matricula_id INTEGER,
    numero_factura VARCHAR(50) UNIQUE,
    importe NUMERIC(8,2) DEFAULT 0,
    pdf_url TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE public.ia_facturas ADD COLUMN IF NOT EXISTS importe NUMERIC(8,2) DEFAULT 0;
ALTER TABLE public.ia_facturas ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT NOW();

-- Compatibilidad con restricciones NOT NULL / CHECK heredadas de Ciudad IA v1
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='public' AND table_name='ia_reuniones' AND column_name='titulo' AND is_nullable='NO') THEN
    ALTER TABLE public.ia_reuniones ALTER COLUMN titulo DROP NOT NULL;
  END IF;

  IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='public' AND table_name='ia_propuestas' AND column_name='tipo' AND is_nullable='NO') THEN
    ALTER TABLE public.ia_propuestas ALTER COLUMN tipo DROP NOT NULL;
  END IF;
  IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='public' AND table_name='ia_propuestas' AND column_name='resumen_ejecutivo' AND is_nullable='NO') THEN
    ALTER TABLE public.ia_propuestas ALTER COLUMN resumen_ejecutivo DROP NOT NULL;
  END IF;

  ALTER TABLE public.ia_propuestas DROP CONSTRAINT IF EXISTS ia_propuestas_tipo_check;
  ALTER TABLE public.ia_propuestas DROP CONSTRAINT IF EXISTS ia_propuestas_estado_check;

  IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='public' AND table_name='ia_facturas' AND column_name='cliente_nombre' AND is_nullable='NO') THEN
    ALTER TABLE public.ia_facturas ALTER COLUMN cliente_nombre DROP NOT NULL;
  END IF;
  IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='public' AND table_name='ia_facturas' AND column_name='cliente_email' AND is_nullable='NO') THEN
    ALTER TABLE public.ia_facturas ALTER COLUMN cliente_email DROP NOT NULL;
  END IF;
  IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='public' AND table_name='ia_facturas' AND column_name='concepto' AND is_nullable='NO') THEN
    ALTER TABLE public.ia_facturas ALTER COLUMN concepto DROP NOT NULL;
  END IF;

  RAISE NOTICE '[4b/5] Compatibilidad v1->v2 aplicada en ia_reuniones, ia_propuestas e ia_facturas.';
END $$;

-- ----------------------------------------------------------------------------
-- 5. RLS ESTRICTO (SOLO SERVICE ROLE DESDE BACKEND / EDGE FUNCTIONS)
-- ----------------------------------------------------------------------------
ALTER TABLE public.examenes_config ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.examenes_preguntas ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.examenes_intentos ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ia_dudas_tecnito ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ia_campanas_email ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ia_agentes ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ia_reuniones ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ia_buzon_junta ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ia_propuestas ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ia_facturas ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
  RAISE NOTICE '[5/5] RLS habilitado en todas las tablas de exámenes y Ciudad IA 2.0. ¡Migración finalizada!';
END $$;

-- ----------------------------------------------------------------------------
-- 6. RESUMEN VISUAL EN PANTALLA (TABLA DE RESULTADOS EN SUPABASE)
-- ----------------------------------------------------------------------------
SELECT
  id,
  slug,
  nombre,
  apodo,
  departamento,
  estado
FROM public.ia_agentes
ORDER BY id;
