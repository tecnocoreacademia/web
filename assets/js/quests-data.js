// Datos de los 7 videojuegos TecnoCore Quest (Niveles 1-5 Gratis · 6-10 Campus)
window.TC_QUESTS = {
  html: {
    id: "html", title: "HTML5 Quest", icon: "🌐", accent: "#f97316",
    worlds: [
      { cls: "w1", tag: "MUNDO 1 · GRATIS", title: "Etiquetas y Textos", levels: [1, 2, 3] },
      { cls: "w2", tag: "MUNDO 2 · GRATIS", title: "Enlaces, Imágenes y Listas", levels: [4, 5] },
      { cls: "w3", tag: "MUNDO 3 · CAMPUS", title: "Tablas, Formularios y Semántica", levels: [6, 7, 8, 9] },
      { cls: "w4", tag: "MUNDO FINAL · CAMPUS", title: "Castillo del DOM", levels: [10] }
    ],
    levels: [
      { id: 1, icon: "🏷️", name: "Etiquetas", steps: [
        { type: "teach", tecnito: "¡Hola! En HTML todo funciona con <strong>etiquetas</strong> entre <code>&lt; &gt;</code>.", title: "📘 Lección 1: Tu primera etiqueta <h1>", explain: "La etiqueta <code>&lt;h1&gt;</code> crea el título principal de una web. Casi todas las etiquetas se abren y se cierran con una barra <code>/</code>.", example: '<h1>Hola TecnoCore</h1>', tip: "Usa solo un <h1> por página para tener buen SEO." },
        { type: "tiles", tecnito: "Ordena los bloques para crear un título principal.", title: "Construye un <h1>", bank: ['<h1>', 'Hola', '</h1>'], answer: '<h1>Hola</h1>' },
        { type: "code", tecnito: "Escribe un título <code>&lt;h1&gt;Web&lt;/h1&gt;</code> en el editor.", title: "Tu primer HTML en vivo", starter: '<h1></h1>', check: (c) => /<h1>\s*web\s*<\/h1>/i.test(c) }
      ]},
      { id: 2, icon: "📝", name: "Párrafos", steps: [
        { type: "teach", tecnito: "Para escribir texto normal usamos la etiqueta <strong>&lt;p&gt;</strong>.", title: "📘 Lección 2: Párrafos y Negritas", explain: "<code>&lt;p&gt;</code> define un párrafo y <code>&lt;strong&gt;</code> resalta texto importante en negrita.", example: '<p>Aprende <strong>HTML</strong> fácil.</p>', tip: "Evita usar <b> si quieres semántica SEO: usa <strong>." },
        { type: "blank", tecnito: "Completa la etiqueta de cierre del párrafo.", title: "Cierra el párrafo", codeBefore: '<p>Hola mundo</', codeAfter: '>', blankAnswer: "p" },
        { type: "choice", tecnito: "¿Cuál etiqueta destaca texto importante para Google?", title: "Semántica HTML", opts: ["<p>", "<strong>", "<br>", "<div>"], correct: 1 }
      ]},
      { id: 3, icon: "🔗", name: "Enlaces", steps: [
        { type: "teach", tecnito: "Internet existe gracias a los enlaces con <strong>&lt;a&gt;</strong>.", title: "📘 Lección 3: Hipervínculos <a href>", explain: "La etiqueta <code>&lt;a&gt;</code> lleva el atributo <code>href</code> con la dirección URL de destino.", example: '<a href="cursos.html">Ver Cursos</a>', tip: "Si añades target=\"_blank\" se abrirá en una pestaña nueva." },
        { type: "tiles", tecnito: "Construye un enlace válido.", title: "Arma el enlace", bank: ['<a', ' href="https://a.es">', 'Ir', '</a>'], answer: '<ahref="https://a.es">Ir</a>' },
        { type: "blank", tecnito: "¿Qué atributo indica la URL del enlace?", title: "Atributo de destino", codeBefore: '<a ', codeAfter: '="index.html">Inicio</a>', blankAnswer: "href" }
      ]},
      { id: 4, icon: "🖼️", name: "Imágenes", steps: [
        { type: "teach", tecnito: "Las imágenes usan <strong>&lt;img&gt;</strong> y NO necesitan etiqueta de cierre.", title: "📘 Lección 4: Imágenes y texto alternativo", explain: "<code>src</code> indica la ruta de la foto y <code>alt</code> describe la imagen para accesibilidad y SEO.", example: '<img src="logo.png" alt="Logo TecnoCore">', tip: "Siempre rellena alt, Google lo valora muchísimo." },
        { type: "choice", tecnito: "¿Cuál atributo marca la ruta del archivo de imagen?", title: "Atributo de imagen", opts: ["href", "src", "link", "url"], correct: 1 },
        { type: "code", tecnito: "Inserta <code>logo.png</code> en la etiqueta <code>&lt;img&gt;</code>.", title: "Muestra el logo", starter: '<img src="" alt="Logo">', check: (c) => /src=["']logo\.png["']/i.test(c) }
      ]},
      { id: 5, icon: "📋", name: "Listas", steps: [
        { type: "teach", tecnito: "Para hacer listas con viñetas usamos <strong>&lt;ul&gt;</strong> y <strong>&lt;li&gt;</strong>.", title: "📘 Lección 5: Listas desordenadas", explain: "<code>&lt;ul&gt;</code> envuelve toda la lista y cada elemento va dentro de <code>&lt;li&gt;</code>.", example: '<ul>\n  <li>Linux</li>\n  <li>Bash</li>\n</ul>', tip: "Para listas numeradas (1, 2, 3) cambia <ul> por <ol>." },
        { type: "tiles", tecnito: "Crea un elemento de lista con Python.", title: "Elemento <li>", bank: ['<ul>', '<li>Python</li>', '</ul>'], answer: '<ul><li>Python</li></ul>' },
        { type: "choice", tecnito: "¿Qué etiqueta envuelve una lista numerada?", title: "Lista ordenada", opts: ["<ul>", "<ol>", "<li>", "<dl>"], correct: 1 }
      ]},
      { id: 6, icon: "📊", name: "Tablas", steps: [
        { type: "teach", tecnito: "¡Bienvenido al Mundo Campus! Vamos con tablas de datos.", title: "📘 Lección 6: Tablas HTML", explain: "<code>&lt;table&gt;</code> crea la tabla, <code>&lt;tr&gt;</code> cada fila y <code>&lt;td&gt;</code> cada celda.", example: '<table><tr><td>ASIR</td><td>9,4</td></tr></table>', tip: "Usa <th> para las cabeceras de columna." },
        { type: "blank", tecnito: "¿Qué etiqueta crea una fila de tabla?", title: "Fila en HTML", codeBefore: '<table><', codeAfter: '><td>Hola</td></tr></table>', blankAnswer: "tr" }
      ]},
      { id: 7, icon: "📝", name: "Formularios", steps: [
        { type: "teach", tecnito: "Los formularios recogen datos del usuario con <strong>&lt;form&gt;</strong> e <strong>&lt;input&gt;</strong>.", title: "📘 Lección 7: Inputs y Botones", explain: "Usa <code>type=\"email\"</code>, <code>type=\"password\"</code> y <code>&lt;button&gt;</code> para enviar.", example: '<form><input type="email" required><button>Enviar</button></form>', tip: "El atributo required impide enviar el campo vacío." },
        { type: "choice", tecnito: "¿Qué tipo oculta la contraseña con puntos?", title: "Seguridad en inputs", opts: ['type="text"', 'type="secret"', 'type="password"', 'type="hidden"'], correct: 2 }
      ]},
      { id: 8, icon: "🧱", name: "Semántica", steps: [
        { type: "teach", tecnito: "HTML5 ordena la página con etiquetas semánticas claras.", title: "📘 Lección 8: Header, Main y Footer", explain: "Divide tu web en <code>&lt;header&gt;</code>, <code>&lt;nav&gt;</code>, <code>&lt;main&gt;</code> y <code>&lt;footer&gt;</code> en lugar de llenar todo de <code>&lt;div&gt;</code>.", example: '<main><section>Contenido</section></main>', tip: "Solo debe haber un <main> visible por página." },
        { type: "blank", tecnito: "¿Qué etiqueta envuelve el contenido principal?", title: "Etiqueta principal", codeBefore: '<', codeAfter: '><h1>Hola</h1></main>', blankAnswer: "main" }
      ]},
      { id: 9, icon: "🎬", name: "Multimedia", steps: [
        { type: "teach", tecnito: "Inserta vídeo y audio nativos sin plugins.", title: "📘 Lección 9: <video> y <audio>", explain: "Añade el atributo <code>controls</code> para que el usuario pueda dar al Play.", example: '<video src="clase.mp4" controls></video>', tip: "controls muestra barra de reproducción." },
        { type: "choice", tecnito: "¿Qué atributo muestra los botones de Play y volumen?", title: "Controles de vídeo", opts: ["play", "controls", "ui", "auto"], correct: 1 }
      ]},
      { id: 10, icon: "🐉", name: "JEFE FINAL", boss: true, steps: [
        { type: "choice", tecnito: "¡Ataca al Dragón del DOM! ¿Qué etiqueta es obligatoria para enlaces?", title: "Ataque 1: Hipervínculo", opts: ["<link>", "<a>", "<href>", "<url>"], correct: 1 },
        { type: "tiles", tecnito: "¡Segundo golpe! Arma una imagen accesible.", title: "Ataque 2: Imagen SEO", bank: ['<img', ' src="a.png"', ' alt="A">'], answer: '<imgsrc="a.png"alt="A">' },
        { type: "code", tecnito: "¡GOLPE FINAL! Crea una tarjeta con <code>&lt;h2&gt;TecnoCore&lt;/h2&gt;</code> y un botón <code>&lt;button&gt;Entrar&lt;/button&gt;</code>.", title: "Ataque Final HTML5", starter: '<h2></h2>\n<button></button>', check: (c) => /<h2>.*tecnocore.*<\/h2>/i.test(c) && /<button>.*entrar.*<\/button>/i.test(c) }
      ]}
    ]
  },

  css: {
    id: "css", title: "CSS3 Quest", icon: "🎨", accent: "#38bdf8",
    worlds: [
      { cls: "w1", tag: "MUNDO 1 · GRATIS", title: "Colores y Tipografía", levels: [1, 2, 3] },
      { cls: "w2", tag: "MUNDO 2 · GRATIS", title: "Modelo de Caja y Bordes", levels: [4, 5] },
      { cls: "w3", tag: "MUNDO 3 · CAMPUS", title: "Flexbox, Grid y Animaciones", levels: [6, 7, 8, 9] },
      { cls: "w4", tag: "MUNDO FINAL · CAMPUS", title: "Castillo del Diseño", levels: [10] }
    ],
    levels: [
      { id: 1, icon: "🖌️", name: "Colores", steps: [
        { type: "teach", tecnito: "¡Hola! CSS da color y estilo a todo tu HTML.", title: "📘 Lección 1: Selector, propiedad y valor", explain: "Escribes a quién quieres pintar (ej. <code>h1</code>), abres llaves <code>{}</code> y pones <code>color: #38bdf8;</code>.", example: 'h1 {\n  color: #38bdf8;\n}', tip: "Nunca olvides el punto y coma ; al final de cada regla." },
        { type: "tiles", tecnito: "Ordena la regla para pintar el texto de azul.", title: "Regla CSS básica", bank: ['p {', 'color:', 'blue;', '}'], answer: 'p{color:blue;}' },
        { type: "code", tecnito: "Pinta el fondo de negro usando <code>background: black;</code>.", title: "CSS en vivo", starter: 'body {\n  \n}', check: (c) => /background(-color)?\s*:\s*(black|#000)/i.test(c) }
      ]},
      { id: 2, icon: "🔤", name: "Fuentes", steps: [
        { type: "teach", tecnito: "Con <strong>font-family</strong> y <strong>font-size</strong> controlas la letra.", title: "📘 Lección 2: Tipografía Poppins", explain: "Puedes elegir la fuente con <code>font-family: 'Poppins';</code> y su tamaño con <code>font-size: 24px;</code>.", example: 'body {\n  font-family: Poppins, sans-serif;\n  font-size: 16px;\n}', tip: "Usa font-weight: 700 para poner negrita." },
        { type: "blank", tecnito: "¿Qué propiedad cambia el tamaño de la letra?", title: "Tamaño de fuente", codeBefore: 'h1 { ', codeAfter: ': 32px; }', blankAnswer: "font-size" },
        { type: "choice", tecnito: "¿Cuál valor pone el texto en negrita gruesa?", title: "Peso de fuente", opts: ["font-weight: 800", "font-style: thick", "text-bold: yes", "size: big"], correct: 0 }
      ]},
      { id: 3, icon: "🎯", name: "Clases", steps: [
        { type: "teach", tecnito: "Para dar estilo a elementos concretos usamos <strong>clases (.)</strong> e <strong>IDs (#)</strong>.", title: "📘 Lección 3: Selectores .clase y #id", explain: "Las clases empiezan por punto <code>.btn</code> y puedes reutilizarlas en muchos botones.", example: '.btn {\n  background: #0071e3;\n  color: white;\n}', tip: "Usa clases para estilos y #id solo para elementos únicos." },
        { type: "choice", tecnito: "¿Con qué símbolo empieza una clase en CSS?", title: "Selector de clase", opts: ["#", ".", "@", "$"], correct: 1 },
        { type: "tiles", tecnito: "Define la clase .card con fondo blanco.", title: "Selector .card", bank: ['.card {', 'background:', 'white;', '}'], answer: '.card{background:white;}' }
      ]},
      { id: 4, icon: "📦", name: "Box Model", steps: [
        { type: "teach", tecnito: "En CSS todo es una caja con <strong>padding</strong> (aire dentro) y <strong>margin</strong> (aire fuera).", title: "📘 Lección 4: Padding vs Margin", explain: "<code>padding</code> separa el texto del borde de su tarjeta; <code>margin</code> separa una tarjeta de otra.", example: '.card {\n  padding: 20px;\n  margin: 12px;\n}', tip: "box-sizing: border-box evita que el padding agrande la caja." },
        { type: "choice", tecnito: "¿Qué propiedad añade espacio INTERIOR dentro del botón?", title: "Espacio interior", opts: ["margin", "padding", "border", "gap"], correct: 1 },
        { type: "code", tecnito: "Añade <code>padding: 16px;</code> a la clase .caja.", title: "Espaciado en vivo", starter: '.caja {\n  \n}', check: (c) => /padding\s*:\s*16px/i.test(c) }
      ]},
      { id: 5, icon: "🔘", name: "Bordes", steps: [
        { type: "teach", tecnito: "Redondea esquinas al estilo Apple con <strong>border-radius</strong>.", title: "📘 Lección 5: Esquinas redondeadas", explain: "<code>border-radius: 16px;</code> suaviza tarjetas y <code>999px</code> crea píldoras perfectas.", example: '.pill {\n  border-radius: 999px;\n  border: 1px solid #38bdf8;\n}', tip: "border-radius: 50% convierte un cuadrado en círculo." },
        { type: "blank", tecnito: "Completa la propiedad para redondear esquinas.", title: "Redondear caja", codeBefore: '.btn { ', codeAfter: ': 999px; }', blankAnswer: "border-radius" },
        { type: "choice", tecnito: "¿Qué valor convierte un cuadrado de 100x100px en un círculo?", title: "Círculo perfecto", opts: ["10px", "50%", "100px 0", "0px"], correct: 1 }
      ]},
      { id: 6, icon: "📐", name: "Flexbox", steps: [
        { type: "teach", tecnito: "¡Bienvenido al Mundo Campus! Alinea elementos en fila con <strong>display: flex</strong>.", title: "📘 Lección 6: Flexbox en 1 línea", explain: "Pon <code>display: flex;</code> en el padre y usa <code>justify-content: center;</code> y <code>gap: 12px;</code>.", example: '.fila {\n  display: flex;\n  gap: 12px;\n}', tip: "align-items: center centra verticalmente." },
        { type: "blank", tecnito: "Activa Flexbox en el contenedor.", title: "Display flex", codeBefore: '.row { display: ', codeAfter: '; }', blankAnswer: "flex" }
      ]},
      { id: 7, icon: "🕸️", name: "CSS Grid", steps: [
        { type: "teach", tecnito: "Crea columnas limpias con <strong>display: grid</strong>.", title: "📘 Lección 7: Rejillas con Grid", explain: "<code>grid-template-columns: repeat(3, 1fr);</code> reparte 3 columnas iguales.", example: '.grid {\n  display: grid;\n  grid-template-columns: repeat(3, 1fr);\n  gap: 16px;\n}', tip: "1fr significa 1 fracción del espacio libre." },
        { type: "choice", tecnito: "¿Cuántas columnas crea repeat(3, 1fr)?", title: "Columnas Grid", opts: ["1", "2", "3", "4"], correct: 2 }
      ]},
      { id: 8, icon: "📱", name: "Responsive", steps: [
        { type: "teach", tecnito: "Adapta tu diseño a móviles con <strong>@media</strong>.", title: "📘 Lección 8: Media Queries", explain: "Con <code>@media (max-width: 768px)</code> aplicas reglas solo en pantallas pequeñas.", example: '@media (max-width: 768px) {\n  .grid { grid-template-columns: 1fr; }\n}', tip: "Siempre prueba primero en móvil." },
        { type: "blank", tecnito: "¿Qué regla CSS detecta el ancho de pantalla?", title: "Media Query", codeBefore: '', codeAfter: ' (max-width: 768px) { }', blankAnswer: "@media" }
      ]},
      { id: 9, icon: "✨", name: "Transiciones", steps: [
        { type: "teach", tecnito: "Suaviza cualquier hover con <strong>transition</strong>.", title: "📘 Lección 9: Hover y Transiciones", explain: "<code>transition: 0.2s ease;</code> hace que el cambio de color o escala sea fluido.", example: '.btn:hover {\n  transform: translateY(-2px);\n}', tip: "0.2s es la duración ideal para botones." },
        { type: "choice", tecnito: "¿Qué pseudoclase se activa al pasar el ratón encima?", title: "Estado Hover", opts: [":click", ":hover", ":focus", ":over"], correct: 1 }
      ]},
      { id: 10, icon: "🐉", name: "JEFE FINAL", boss: true, steps: [
        { type: "choice", tecnito: "¡Ataca al Dragón del Diseño! ¿Qué propiedad separa el contenido del borde?", title: "Ataque 1: Box Model", opts: ["margin", "padding", "gap", "top"], correct: 1 },
        { type: "tiles", tecnito: "¡Segundo golpe! Centra con Flexbox.", title: "Ataque 2: Flexbox", bank: ['display:', 'flex;', 'justify-content:', 'center;'], answer: 'display:flex;justify-content:center;' },
        { type: "code", tecnito: "¡GOLPE FINAL! Crea una clase <code>.hero</code> con <code>display: flex;</code> y <code>border-radius: 20px;</code>.", title: "Ataque Final CSS3", starter: '.hero {\n  \n}', check: (c) => /display\s*:\s*flex/i.test(c) && /border-radius\s*:\s*20px/i.test(c) }
      ]}
    ]
  },

  js: {
    id: "js", title: "JavaScript Quest", icon: "⚡", accent: "#eab308",
    worlds: [
      { cls: "w1", tag: "MUNDO 1 · GRATIS", title: "Consola y Variables", levels: [1, 2, 3] },
      { cls: "w2", tag: "MUNDO 2 · GRATIS", title: "Condicionales y Funciones", levels: [4, 5] },
      { cls: "w3", tag: "MUNDO 3 · CAMPUS", title: "Arrays, Bucles y DOM", levels: [6, 7, 8, 9] },
      { cls: "w4", tag: "MUNDO FINAL · CAMPUS", title: "Castillo Async", levels: [10] }
    ],
    levels: [
      { id: 1, icon: "💬", name: "console.log", steps: [
        { type: "teach", tecnito: "¡Hola! JavaScript da vida e interactividad a cualquier web.", title: "📘 Lección 1: console.log()", explain: "Para mostrar mensajes en la consola del navegador usamos <code>console.log(\"Texto\");</code>.", example: 'console.log("Hola JS");', tip: "Pulsa F12 en tu navegador para ver la consola real." },
        { type: "tiles", tecnito: "Ordena los bloques para imprimir Hola.", title: "Primer console.log", bank: ['console.log(', '"Hola"', ');'], answer: 'console.log("Hola");' },
        { type: "code", tecnito: "Ejecuta JavaScript real para imprimir <strong>TecnoCore</strong>.", title: "JS en vivo", starter: 'console.log("");', expected: "TecnoCore" }
      ]},
      { id: 2, icon: "📦", name: "let / const", steps: [
        { type: "teach", tecnito: "En JS moderno declaramos variables con <strong>let</strong> y constantes con <strong>const</strong>.", title: "📘 Lección 2: let vs const", explain: "Usa <code>const</code> cuando el valor no vaya a cambiar y <code>let</code> cuando sí cambie.", example: 'const web = "TecnoCore";\nlet puntos = 100;\nconsole.log(web);', tip: "Evita usar var en código moderno." },
        { type: "blank", tecnito: "Declara una constante llamada nombre.", title: "Palabra clave const", codeBefore: '', codeAfter: ' nombre = "Carlos";', blankAnswer: "const" },
        { type: "code", tecnito: "Crea <code>let x = 7;</code> e imprime <code>x</code>.", title: "Variable JS en vivo", starter: 'let x = 7;\n', expected: "7" }
      ]},
      { id: 3, icon: "➕", name: "Operadores", steps: [
        { type: "teach", tecnito: "Puedes operar números y unir textos con <code>+</code> o backticks <code>`${}`</code>.", title: "📘 Lección 3: Operaciones y Plantillas", explain: "Con <code>5 + 3</code> sumas números; con <code>===</code> comparas igualdad estricta.", example: 'console.log(4 * 5); // 20', tip: "En JS usa siempre === en lugar de ==." },
        { type: "choice", tecnito: "¿Qué operador compara valor Y tipo de dato?", title: "Igualdad estricta", opts: ["=", "==", "===", "!="], correct: 2 },
        { type: "code", tecnito: "Imprime el resultado de <strong>8 * 5</strong>.", title: "Calcula en JS", starter: 'console.log(0);', expected: "40" }
      ]},
      { id: 4, icon: "🔀", name: "if / else", steps: [
        { type: "teach", tecnito: "Las decisiones en JS llevan paréntesis <code>()</code> y llaves <code>{}</code>.", title: "📘 Lección 4: Condicionales en JS", explain: "Si la condición dentro de <code>if (...)</code> es cierta, se ejecuta el bloque de llaves.", example: 'if (nota >= 5) {\n  console.log("Aprobado");\n}', tip: "Los paréntesis en la condición son obligatorios en JS." },
        { type: "tiles", tecnito: "Ordena la condición if.", title: "Estructura if", bank: ['if', '(x > 5)', '{', '}'], answer: 'if(x>5){}' },
        { type: "code", tecnito: "Si <code>ok = true</code>, imprime <strong>Si</strong>.", title: "Condicional real", starter: 'let ok = true;\nif (ok) {\n  console.log("");\n}', expected: "Si" }
      ]},
      { id: 5, icon: "⚡", name: "Funciones", steps: [
        { type: "teach", tecnito: "Crea funciones reutilizables con <strong>function</strong> o flechas <code>=></code>.", title: "📘 Lección 5: Funciones en JS", explain: "Una función recibe parámetros y devuelve un valor con <code>return</code>.", example: 'function suma(a, b) {\n  return a + b;\n}\nconsole.log(suma(2, 3));', tip: "Las funciones flecha const f = x => x * 2 son muy usadas." },
        { type: "blank", tecnito: "Completa la palabra clave de función.", title: "Declara función", codeBefore: '', codeAfter: ' hola() { console.log("Hi"); }', blankAnswer: "function" },
        { type: "code", tecnito: "Llama a <code>doble(6)</code> dentro de <code>console.log</code> para imprimir <strong>12</strong>.", title: "Función en vivo", starter: 'function doble(n) { return n * 2; }\nconsole.log(0);', expected: "12" }
      ]},
      { id: 6, icon: "📋", name: "Arrays", steps: [
        { type: "teach", tecnito: "¡Bienvenido al Mundo Campus! Los arrays guardan listas con <code>[]</code>.", title: "📘 Lección 6: Arrays y .push()", explain: "Lee elementos con <code>arr[0]</code> y añade al final con <code>arr.push()</code>.", example: 'const langs = ["HTML", "CSS"];\nlangs.push("JS");', tip: "arr.length te da la cantidad de elementos." },
        { type: "choice", tecnito: "¿Qué método añade un elemento al final del array?", title: "Añadir al array", opts: [".add()", ".append()", ".push()", ".insert()"], correct: 2 }
      ]},
      { id: 7, icon: "🔁", name: "Bucles", steps: [
        { type: "teach", tecnito: "El bucle <strong>for</strong> clásico tiene inicio, condición y paso.", title: "📘 Lección 7: Bucle for", explain: "<code>for (let i = 0; i < 3; i++)</code> repite 3 veces.", example: 'for (let i = 1; i <= 3; i++) {\n  console.log(i);\n}', tip: "i++ suma 1 en cada vuelta." },
        { type: "code", tecnito: "Imprime <strong>1</strong> y <strong>2</strong> con un bucle.", title: "For en JS", starter: 'for (let i = 1; i <= 2; i++) {\n  console.log(i);\n}', expected: "1\n2" }
      ]},
      { id: 8, icon: "🌐", name: "DOM", steps: [
        { type: "teach", tecnito: "Con el <strong>DOM</strong> JavaScript cambia el HTML en vivo.", title: "📘 Lección 8: document.querySelector", explain: "Selecciona un botón o título con <code>document.querySelector('#id')</code> y cambia su <code>textContent</code>.", example: 'document.querySelector("h1").textContent = "Hola";', tip: "Nunca uses innerHTML con texto de usuarios sin limpiar." },
        { type: "blank", tecnito: "¿Qué objeto representa toda la página HTML?", title: "Objeto DOM", codeBefore: '', codeAfter: '.querySelector("#btn")', blankAnswer: "document" }
      ]},
      { id: 9, icon: "🖱️", name: "Eventos", steps: [
        { type: "teach", tecnito: "Reacciona a clics y teclas con <strong>addEventListener</strong>.", title: "📘 Lección 9: Eventos click", explain: "<code>btn.addEventListener('click', () => { ... });</code> ejecuta código al pulsar.", example: 'btn.addEventListener("click", () => alert("¡Hola!"));', tip: "También existe keydown para detectar Enter." },
        { type: "choice", tecnito: "¿Qué método escucha clics en un elemento?", title: "Escuchar eventos", opts: ["onEvent()", "addEventListener()", "listenClick()", "watch()"], correct: 1 }
      ]},
      { id: 10, icon: "🐉", name: "JEFE FINAL", boss: true, steps: [
        { type: "choice", tecnito: "¡Ataca al Dragón del Bug! ¿Cuál declara una constante?", title: "Ataque 1: Variables", opts: ["let", "var", "const", "fixed"], correct: 2 },
        { type: "tiles", tecnito: "¡Segundo golpe! Crea un selector DOM.", title: "Ataque 2: DOM", bank: ['document', '.querySelector(', '"#app"', ')'], answer: 'document.querySelector("#app")' },
        { type: "code", tecnito: "¡GOLPE FINAL! Imprime los números <code>10</code> y <code>20</code> multiplicando <code>[5, 10]</code> por 2.", title: "Ataque Final JS", starter: '[5, 10].forEach(n => console.log(n * 2));', expected: "10\n20" }
      ]}
    ]
  },

  php: {
    id: "php", title: "PHP 8 Quest", icon: "🐘", accent: "#818cf8",
    worlds: [
      { cls: "w1", tag: "MUNDO 1 · GRATIS", title: "Etiquetas <?php y echo", levels: [1, 2, 3] },
      { cls: "w2", tag: "MUNDO 2 · GRATIS", title: "Condicionales y Arrays", levels: [4, 5] },
      { cls: "w3", tag: "MUNDO 3 · CAMPUS", title: "Bucles, Funciones y $_POST", levels: [6, 7, 8, 9] },
      { cls: "w4", tag: "MUNDO FINAL · CAMPUS", title: "Castillo del Servidor", levels: [10] }
    ],
    levels: [
      { id: 1, icon: "🐘", name: "echo", steps: [
        { type: "teach", tecnito: "¡Hola! PHP corre en el servidor y siempre empieza con <code>&lt;?php</code>.", title: "📘 Lección 1: Tu primer echo en PHP", explain: "Usamos <code>echo \"Hola\";</code> para enviar texto al navegador. ¡Cada línea termina en <code>;</code>!", example: '<?php\necho "Hola TecnoCore";\n?>', tip: "Sin el punto y coma ; PHP dará syntax error." },
        { type: "tiles", tecnito: "Ordena un script PHP que imprima Hola.", title: "Primer echo PHP", bank: ['<?php', 'echo', '"Hola";', '?>'], answer: '<?phecho"Hola";?>' },
        { type: "code", tecnito: "Haz que PHP muestre <code>TecnoCore</code> con <code>echo</code>.", title: "PHP en vivo", starter: '<?php\necho "TecnoCore";\n?>', check: (c) => /echo\s+["']TecnoCore["']\s*;/i.test(c), simOut: "TecnoCore" }
      ]},
      { id: 2, icon: "💲", name: "Variables $", steps: [
        { type: "teach", tecnito: "En PHP TODAS las variables empiezan por el símbolo del dólar <strong>$</strong>.", title: "📘 Lección 2: Variables con $", explain: "Por ejemplo: <code>$nombre = \"Carlos\";</code>. Puedes unir texto con punto <code>.</code>.", example: '<?php\n$curso = "ASIR";\necho $curso;\n?>', tip: "En PHP se concatena texto con . (punto), no con +." },
        { type: "blank", tecnito: "Completa el símbolo obligatorio de toda variable PHP.", title: "Símbolo de variable", codeBefore: '', codeAfter: 'edad = 20;', blankAnswer: "$" },
        { type: "choice", tecnito: "¿Qué carácter une dos textos en PHP?", title: "Concatenar en PHP", opts: ["+", ".", "&", ","], correct: 1 }
      ]},
      { id: 3, icon: "🧮", name: "Operaciones", steps: [
        { type: "teach", tecnito: "PHP opera números con <code>+</code>, <code>-</code>, <code>*</code> y <code>/</code>.", title: "📘 Lección 3: Cálculos en servidor", explain: "<code>$total = 10 + 5;</code> guarda <code>15</code> en <code>$total</code>.", example: '$a = 6;\n$b = 4;\necho $a * $b; // 24', tip: "Las comillas dobles \"$a\" evalúan la variable dentro." },
        { type: "choice", tecnito: "¿Qué imprime echo 5 + 7;?", title: "Suma PHP", opts: ["57", "12", "Error", "5+7"], correct: 1 },
        { type: "code", tecnito: "Calcula <code>10 * 2</code> y muéstralo con <code>echo</code>.", title: "Opera en PHP", starter: '<?php\necho 10 * 2;\n?>', check: (c) => /echo\s+10\s*\*\s*2\s*;/.test(c), simOut: "20" }
      ]},
      { id: 4, icon: "🔀", name: "If / Else", steps: [
        { type: "teach", tecnito: "En PHP las decisiones funcionan igual que en JS: <code>if ($nota >= 5) { ... }</code>.", title: "📘 Lección 4: Condicionales PHP", explain: "Usa <code>elseif</code> (todo junto) para encadenar condiciones.", example: 'if ($nota >= 5) {\n  echo "Aprobado";\n} else {\n  echo "Suspenso";\n}', tip: "Recuerda el $ delante de la variable dentro del if." },
        { type: "tiles", tecnito: "Arma la condición con $edad.", title: "If en PHP", bank: ['if', '($edad >= 18)', '{ echo "OK"; }'], answer: 'if($edad>=18){echo"OK";}' },
        { type: "blank", tecnito: "Completa la palabra de alternativa.", title: "Else en PHP", codeBefore: 'if ($ok) { echo 1; } ', codeAfter: ' { echo 0; }', blankAnswer: "else" }
      ]},
      { id: 5, icon: "📋", name: "Arrays", steps: [
        { type: "teach", tecnito: "Guarda listas en PHP con <code>[\"Linux\", \"PHP\"]</code> o arrays asociativos con <code>=></code>.", title: "📘 Lección 5: Arrays y foreach", explain: "Un array asociativo relaciona clave y valor: <code>[\"rol\" => \"Admin\"]</code>.", example: '$user = ["nombre" => "Ana"];\necho $user["nombre"];', tip: "foreach ($lista as $item) recorre arrays muy limpio." },
        { type: "choice", tecnito: "¿Qué flecha separa clave y valor en un array asociativo PHP?", title: "Array asociativo", opts: ["->", "=>", ":", "="], correct: 1 },
        { type: "code", tecnito: "Imprime el primer elemento <code>$s[0]</code> del array.", title: "Array en PHP", starter: '<?php\n$s = ["Linux", "PHP"];\necho $s[0];\n?>', check: (c) => /echo\s+\$s\[0\]\s*;/.test(c), simOut: "Linux" }
      ]},
      { id: 6, icon: "🔁", name: "Foreach", steps: [
        { type: "teach", tecnito: "¡Bienvenido al Mundo Campus! Recorre listas con <strong>foreach</strong>.", title: "📘 Lección 6: Bucle foreach", explain: "<code>foreach ($items as $x) { echo $x; }</code> recorre cada elemento.", example: 'foreach ([1, 2] as $n) {\n  echo $n;\n}', tip: "Ideal para pintar filas de una base de datos." },
        { type: "blank", tecnito: "Completa la palabra clave del bucle de arrays.", title: "Foreach PHP", codeBefore: '', codeAfter: ' ($lista as $x) { echo $x; }', blankAnswer: "foreach" }
      ]},
      { id: 7, icon: "⚡", name: "Funciones", steps: [
        { type: "teach", tecnito: "Define funciones con <code>function nombre($param)</code>.", title: "📘 Lección 7: Funciones PHP", explain: "Puedes tipar parámetros en PHP 8: <code>function doble(int $n): int</code>.", example: 'function hola($n) {\n  return "Hola $n";\n}', tip: "Los parámetros también llevan $." },
        { type: "choice", tecnito: "¿Cuál es válida en PHP?", title: "Sintaxis de función", opts: ["def f($x)", "function f($x)", "fn f(x)", "func f($x)"], correct: 1 }
      ]},
      { id: 8, icon: "📨", name: "$_POST / $_GET", steps: [
        { type: "teach", tecnito: "Recoge datos de formularios HTML con <strong>$_POST</strong> y URLs con <strong>$_GET</strong>.", title: "📘 Lección 8: Superglobales", explain: "<code>$email = $_POST['email'] ?? '';</code> lee el campo enviado de forma segura.", example: '$q = $_GET["q"] ?? "";', tip: "Usa siempre htmlspecialchars() al imprimir datos del usuario." },
        { type: "blank", tecnito: "¿Qué superglobal lee datos enviados por método POST?", title: "Leer formulario", codeBefore: '$user = ', codeAfter: '["user"];', blankAnswer: "$_POST" }
      ]},
      { id: 9, icon: "🗄️", name: "PDO MySQL", steps: [
        { type: "teach", tecnito: "Conecta PHP a MySQL de forma segura usando <strong>PDO</strong>.", title: "📘 Lección 9: Consultas preparadas", explain: "Nunca concatenes variables en un SQL: usa <code>$stmt->execute([$id])</code> para evitar SQL Injection.", example: '$stmt = $pdo->prepare("SELECT * FROM users WHERE id = ?");\n$stmt->execute([$id]);', tip: "PDO protege tus bases de datos frente a ataques." },
        { type: "choice", tecnito: "¿Por qué usamos prepare() y execute()?", title: "Seguridad SQL", opts: ["Va más lento", "Evita SQL Injection", "Borra tablas", "Es obligatorio en HTML"], correct: 1 }
      ]},
      { id: 10, icon: "🐉", name: "JEFE FINAL", boss: true, steps: [
        { type: "choice", tecnito: "¡Ataca al Dragón PHP! ¿Qué falta al final de cada instrucción?", title: "Ataque 1: Sintaxis", opts: [":", ";", ".", ","], correct: 1 },
        { type: "tiles", tecnito: "¡Segundo golpe! Declara e imprime $ok.", title: "Ataque 2: Variable", bank: ['$ok = "Si";', 'echo', '$ok;'], answer: '$ok="Si";echo$ok;' },
        { type: "code", tecnito: "¡GOLPE FINAL! Escribe <code>&lt;?php $x = 10; echo $x; ?&gt;</code>.", title: "Ataque Final PHP", starter: '<?php\n$x = 10;\necho $x;\n?>', check: (c) => /\$x\s*=\s*10\s*;/.test(c) && /echo\s+\$x\s*;/.test(c), simOut: "10" }
      ]}
    ]
  },

  sql: {
    id: "sql", title: "SQL / MySQL Quest", icon: "🗄️", accent: "#22c55e",
    worlds: [
      { cls: "w1", tag: "MUNDO 1 · GRATIS", title: "SELECT y Filtros WHERE", levels: [1, 2, 3] },
      { cls: "w2", tag: "MUNDO 2 · GRATIS", title: "Ordenar e Insertar", levels: [4, 5] },
      { cls: "w3", tag: "MUNDO 3 · CAMPUS", title: "UPDATE, DELETE y JOIN", levels: [6, 7, 8, 9] },
      { cls: "w4", tag: "MUNDO FINAL · CAMPUS", title: "Castillo de la Base de Datos", levels: [10] }
    ],
    levels: [
      { id: 1, icon: "🔍", name: "SELECT", steps: [
        { type: "teach", tecnito: "¡Hola! En SQL pedimos datos a una tabla usando <strong>SELECT ... FROM</strong>.", title: "📘 Lección 1: Tu primera consulta SELECT", explain: "<code>SELECT * FROM alumnos;</code> trae todas las columnas (<code>*</code>) de la tabla <code>alumnos</code>.", example: 'SELECT nombre, email FROM alumnos;', tip: "Las palabras clave SQL suelen escribirse en MAYÚSCULAS por claridad." },
        { type: "tiles", tecnito: "Ordena la consulta para ver todos los cursos.", title: "SELECT completo", bank: ['SELECT', '*', 'FROM', 'cursos;'], answer: 'SELECT*FROMcursos;' },
        { type: "code", tecnito: "Consulta todas las filas de la tabla <code>usuarios</code>.", title: "SQL en vivo", starter: 'SELECT * FROM usuarios;', check: (c) => /select\s+\*\s+from\s+usuarios/i.test(c), simOut: "id | nombre | rol\n1  | Carlos | admin\n2  | Lucia  | alumno" }
      ]},
      { id: 2, icon: "🎯", name: "WHERE", steps: [
        { type: "teach", tecnito: "Para filtrar filas exactas usamos la cláusula <strong>WHERE</strong>.", title: "📘 Lección 2: Filtrar con WHERE", explain: "Por ejemplo: <code>SELECT * FROM alumnos WHERE nota >= 5;</code>.", example: "SELECT * FROM cursos WHERE nivel = 'ASIR';", tip: "Los textos en SQL van entre comillas simples 'ASIR'." },
        { type: "blank", tecnito: "Completa la cláusula de filtrado.", title: "Filtrar resultados", codeBefore: 'SELECT * FROM alumnos ', codeAfter: ' id = 1;', blankAnswer: "WHERE" },
        { type: "choice", tecnito: "¿Cómo se comparan textos en SQL?", title: "Comillas en SQL", opts: ['nivel = "ASIR"', "nivel = 'ASIR'", "nivel == ASIR", "nivel : ASIR"], correct: 1 }
      ]},
      { id: 3, icon: "📊", name: "ORDER BY", steps: [
        { type: "teach", tecnito: "Ordena tus resultados de mayor a menor o alfabéticamente con <strong>ORDER BY</strong>.", title: "📘 Lección 3: ORDER BY ASC / DESC", explain: "<code>DESC</code> ordena de mayor a menor y <code>ASC</code> de menor a mayor.", example: 'SELECT nombre, nota FROM alumnos ORDER BY nota DESC;', tip: "Añade LIMIT 3 al final para ver solo el Top 3." },
        { type: "choice", tecnito: "¿Qué palabra ordena de MAYOR a MENOR?", title: "Orden descendente", opts: ["ASC", "DOWN", "DESC", "TOP"], correct: 2 },
        { type: "code", tecnito: "Ordena los alumnos por <code>nota DESC</code>.", title: "Top notas SQL", starter: 'SELECT * FROM alumnos ORDER BY nota DESC;', check: (c) => /order\s+by\s+nota\s+desc/i.test(c), simOut: "Carlos (9.5)\nLucia (8.8)\nAlex (8.0)" }
      ]},
      { id: 4, icon: "➕", name: "INSERT", steps: [
        { type: "teach", tecnito: "Guarda nuevos registros en una tabla con <strong>INSERT INTO</strong>.", title: "📘 Lección 4: Insertar filas", explain: "Indicas la tabla, las columnas y los <code>VALUES</code> en el mismo orden.", example: "INSERT INTO cursos (titulo, nivel) VALUES ('Linux', 'SMR');", tip: "Asegúrate de que el número de columnas coincide con los valores." },
        { type: "tiles", tecnito: "Construye una inserción válida.", title: "INSERT INTO", bank: ['INSERT INTO', 'tags', '(nombre)', "VALUES ('SQL');"], answer: "INSERTINTOtags(nombre)VALUES('SQL');" },
        { type: "blank", tecnito: "¿Qué palabra introduce los datos a guardar?", title: "Palabra VALUES", codeBefore: "INSERT INTO users (nombre) ", codeAfter: " ('Ana');", blankAnswer: "VALUES" }
      ]},
      { id: 5, icon: "🧮", name: "COUNT / AVG", steps: [
        { type: "teach", tecnito: "Calcula estadísticas al instante con <strong>COUNT(*)</strong>, <strong>SUM()</strong> y <strong>AVG()</strong>.", title: "📘 Lección 5: Funciones agregadas", explain: "<code>SELECT COUNT(*) FROM alumnos;</code> devuelve cuántos alumnos hay.", example: 'SELECT AVG(nota) FROM examenes;', tip: "Combínalo con GROUP BY curso para agrupar por clase." },
        { type: "choice", tecnito: "¿Qué función calcula la media aritmética?", title: "Media en SQL", opts: ["MEAN()", "AVG()", "MED()", "COUNT()"], correct: 1 },
        { type: "code", tecnito: "Cuenta todos los registros de <code>diplomas</code> con <code>COUNT(*)</code>.", title: "Contar en SQL", starter: 'SELECT COUNT(*) FROM diplomas;', check: (c) => /select\s+count\(\*\)\s+from\s+diplomas/i.test(c), simOut: "COUNT(*)\n42" }
      ]},
      { id: 6, icon: "✏️", name: "UPDATE", steps: [
        { type: "teach", tecnito: "¡Bienvenido al Mundo Campus! Modifica registros con <strong>UPDATE ... SET</strong>.", title: "📘 Lección 6: Actualizar datos", explain: "Nunca olvides el <code>WHERE</code> en un UPDATE o cambiarás toda la tabla.", example: "UPDATE alumnos SET nota = 10 WHERE id = 5;", tip: "¡Always WHERE!" },
        { type: "blank", tecnito: "¿Qué palabra asigna el nuevo valor?", title: "UPDATE SET", codeBefore: "UPDATE users ", codeAfter: " rol = 'profe' WHERE id = 2;", blankAnswer: "SET" }
      ]},
      { id: 7, icon: "🗑️", name: "DELETE", steps: [
        { type: "teach", tecnito: "Borra filas específicas con <strong>DELETE FROM ... WHERE</strong>.", title: "📘 Lección 7: Borrado seguro", explain: "Haz primero un <code>SELECT</code> con el mismo <code>WHERE</code> para confirmar qué vas a borrar.", example: "DELETE FROM sesiones WHERE expirada = 1;", tip: "Un DELETE sin WHERE vacía la tabla entera." },
        { type: "choice", tecnito: "¿Qué ocurre si lanzas DELETE FROM usuarios; sin WHERE?", title: "Peligro SQL", opts: ["Borra el último", "Da error", "Borra TODOS los usuarios", "No hace nada"], correct: 2 }
      ]},
      { id: 8, icon: "🔗", name: "INNER JOIN", steps: [
        { type: "teach", tecnito: "Une dos tablas relacionadas mediante su clave foránea con <strong>INNER JOIN</strong>.", title: "📘 Lección 8: Unir tablas con JOIN", explain: "Relaciona <code>matriculas.curso_id = cursos.id</code> con <code>ON</code>.", example: "SELECT a.nombre, c.titulo FROM matriculas m INNER JOIN cursos c ON m.curso_id = c.id;", tip: "Usa alias cortos como a, c, m." },
        { type: "blank", tecnito: "¿Qué palabra indica la condición de unión en un JOIN?", title: "JOIN ON", codeBefore: "INNER JOIN cursos c ", codeAfter: " m.curso_id = c.id;", blankAnswer: "ON" }
      ]},
      { id: 9, icon: "🏗️", name: "CREATE TABLE", steps: [
        { type: "teach", tecnito: "Crea tablas desde cero con <strong>CREATE TABLE</strong> y <strong>PRIMARY KEY</strong>.", title: "📘 Lección 9: Diseño DDL", explain: "Define tipos como <code>INT</code>, <code>VARCHAR(100)</code> y <code>NOT NULL</code>.", example: "CREATE TABLE aulas (id INT PRIMARY KEY, nombre VARCHAR(50));", tip: "La clave primaria identifica de forma única cada fila." },
        { type: "choice", tecnito: "¿Qué restricción impide valores repetidos y nulos como identificador?", title: "Clave Primaria", opts: ["UNIQUE KEY", "PRIMARY KEY", "TEXT KEY", "INDEX"], correct: 1 }
      ]},
      { id: 10, icon: "🐉", name: "JEFE FINAL", boss: true, steps: [
        { type: "choice", tecnito: "¡Ataca al Dragón de la BD! ¿Qué cláusula filtra filas?", title: "Ataque 1: Filtro", opts: ["FILTER", "WHERE", "IF", "WHEN"], correct: 1 },
        { type: "tiles", tecnito: "¡Segundo golpe! Ordena la consulta Top 5.", title: "Ataque 2: Orden", bank: ['SELECT *', 'FROM notas', 'ORDER BY valor', 'DESC LIMIT 5;'], answer: 'SELECT*FROMnotasORDERBYvalorDESCLIMIT5;' },
        { type: "code", tecnito: "¡GOLPE FINAL! Consulta los alumnos con <code>nota >= 5</code>.", title: "Ataque Final SQL", starter: 'SELECT * FROM alumnos WHERE nota >= 5;', check: (c) => /select\s+\*\s+from\s+alumnos\s+where\s+nota\s*>=\s*5/i.test(c), simOut: "Carlos (9.5) | Lucia (8.8) | Alex (8.0)" }
      ]}
    ]
  },

  bash: {
    id: "bash", title: "Bash Scripting Quest", icon: "🐧", accent: "#4ade80",
    worlds: [
      { cls: "w1", tag: "MUNDO 1 · GRATIS", title: "Comandos y Shebang", levels: [1, 2, 3] },
      { cls: "w2", tag: "MUNDO 2 · GRATIS", title: "Permisos chmod y Variables", levels: [4, 5] },
      { cls: "w3", tag: "MUNDO 3 · CAMPUS", title: "If, Bucles, Grep y Tuberías", levels: [6, 7, 8, 9] },
      { cls: "w4", tag: "MUNDO FINAL · CAMPUS", title: "Castillo del Kernel", levels: [10] }
    ],
    levels: [
      { id: 1, icon: "🐧", name: "Shebang & echo", steps: [
        { type: "teach", tecnito: "¡Hola! Todo script Bash empieza con el <strong>Shebang</strong>: <code>#!/usr/bin/env bash</code>.", title: "📘 Lección 1: Tu primer script Bash", explain: "Usamos <code>echo \"Mensaje\"</code> para imprimir en la terminal Linux.", example: '#!/usr/bin/env bash\necho "Hola Linux"', tip: "La línea #! le dice a Linux qué intérprete usar." },
        { type: "tiles", tecnito: "Ordena el primer script Bash.", title: "Script con echo", bank: ['#!/bin/bash', 'echo', '"Hola Linux"'], answer: '#!/bin/bashecho"HolaLinux"' },
        { type: "code", tecnito: "Imprime <code>TecnoCore</code> con <code>echo</code>.", title: "Bash en vivo", starter: 'echo "TecnoCore"', check: (c) => /echo\s+["']?TecnoCore["']?/i.test(c), simOut: "TecnoCore" }
      ]},
      { id: 2, icon: "📁", name: "Archivos", steps: [
        { type: "teach", tecnito: "Muévete y crea carpetas sin tocar el ratón.", title: "📘 Lección 2: ls, pwd, mkdir y touch", explain: "<code>ls -la</code> lista todo, <code>mkdir</code> crea carpetas y <code>touch</code> crea archivos vacíos.", example: 'mkdir proyectos\ncd proyectos\ntouch app.sh', tip: "Usa tabulador para autocompletar rutas." },
        { type: "choice", tecnito: "¿Qué comando crea un directorio nuevo?", title: "Crear carpeta", opts: ["touch", "mkdir", "ls", "cat"], correct: 1 },
        { type: "blank", tecnito: "¿Qué comando muestra la ruta actual donde estás?", title: "Ruta actual", codeBefore: '$ ', codeAfter: '\n/home/carlos', blankAnswer: "pwd" }
      ]},
      { id: 3, icon: "📦", name: "Variables", steps: [
        { type: "teach", tecnito: "En Bash las variables se asignan <strong>SIN ESPACIOS</strong> junto al <code>=</code>.", title: "📘 Lección 3: Variables en Bash", explain: "Escribe <code>nombre=\"Carlos\"</code> (sin espacios) y léela con <code>$nombre</code>.", example: 'user="admin"\necho "Hola $user"', tip: "Si pones user = \"admin\" con espacios, Bash dará error." },
        { type: "choice", tecnito: "¿Cuál asignación es correcta en Bash?", title: "Sin espacios en =", opts: ['x = 5', 'x=5', '$x=5', 'let x = 5'], correct: 1 },
        { type: "code", tecnito: "Crea <code>curso=\"ASIR\"</code> e imprímelo con <code>echo $curso</code>.", title: "Variable Bash", starter: 'curso="ASIR"\necho $curso', check: (c) => /curso=["']?ASIR["']?/i.test(c) && /echo\s+\$curso/.test(c), simOut: "ASIR" }
      ]},
      { id: 4, icon: "🔐", name: "chmod", steps: [
        { type: "teach", tecnito: "Antes de ejecutar un script con <code>./script.sh</code> debes darle permiso de ejecución.", title: "📘 Lección 4: Permisos chmod", explain: "<code>chmod +x script.sh</code> o <code>chmod 755 script.sh</code> (r=4, w=2, x=1).", example: 'chmod 755 backup.sh\n./backup.sh', tip: "7 = rwx (4+2+1), 5 = r-x (4+1)." },
        { type: "blank", tecnito: "Añade permiso de ejecución a mi_script.sh.", title: "Dar ejecución", codeBefore: '', codeAfter: ' +x mi_script.sh', blankAnswer: "chmod" },
        { type: "choice", tecnito: "¿Qué número equivale a lectura (4) + escritura (2) + ejecución (1)?", title: "Permisos octales", opts: ["5", "6", "7", "4"], correct: 2 }
      ]},
      { id: 5, icon: "🔀", name: "Condicionales", steps: [
        { type: "teach", tecnito: "En Bash el <code>if</code> lleva corchetes con espacios y cierra al revés: <strong>fi</strong>.", title: "📘 Lección 5: if ... then ... fi", explain: "Para comparar números en <code>[ ]</code> usa <code>-eq</code> (igual), <code>-gt</code> (mayor) o <code>-ge</code>.", example: 'if [ $nota -ge 5 ]; then\n  echo "Aprobado"\nfi', tip: "Deja siempre un espacio después de [ y antes de ]." },
        { type: "tiles", tecnito: "Cierra el bloque if en Bash.", title: "Estructura if Bash", bank: ['if [ $x -eq 1 ]; then', 'echo "OK"', 'fi'], answer: 'if[$x-eq1];thenecho"OK"fi' },
        { type: "blank", tecnito: "¿Con qué palabra se cierra un if en Bash?", title: "Cerrar if", codeBefore: 'if [ $a -eq 1 ]; then echo "Si"; ', codeAfter: '', blankAnswer: "fi" }
      ]},
      { id: 6, icon: "🔁", name: "Bucles", steps: [
        { type: "teach", tecnito: "¡Bienvenido al Mundo Campus! Automatiza tareas con <strong>for ... do ... done</strong>.", title: "📘 Lección 6: Bucle for en Bash", explain: "<code>for i in 1 2 3; do echo $i; done</code> recorre la lista.", example: 'for f in *.log; do\n  echo "Revisando $f"\ndone', tip: "Cierra el bucle siempre con done." },
        { type: "blank", tecnito: "¿Con qué palabra termina un bucle for en Bash?", title: "Cerrar bucle", codeBefore: 'for i in 1 2; do echo $i; ', codeAfter: '', blankAnswer: "done" }
      ]},
      { id: 7, icon: "🔎", name: "grep & Pipes", steps: [
        { type: "teach", tecnito: "Conecta comandos con tuberías <code>|</code> y busca texto con <strong>grep</strong>.", title: "📘 Lección 7: Tuberías y grep", explain: "<code>cat syslog | grep -i error</code> filtra solo las líneas con la palabra error.", example: 'ps aux | grep nginx', tip: "-i hace que grep ignore mayúsculas/minúsculas." },
        { type: "choice", tecnito: "¿Qué símbolo conecta la salida de un comando con la entrada del siguiente?", title: "Tubería (Pipe)", opts: ["&", "|", ">", ";"], correct: 1 }
      ]},
      { id: 8, icon: "⏰", name: "Cron", steps: [
        { type: "teach", tecnito: "Programa backups automáticos con <strong>crontab -e</strong>.", title: "📘 Lección 8: Tareas programadas Cron", explain: "Los 5 campos son: minuto, hora, día del mes, mes y día de la semana.", example: '0 3 * * * /home/carlos/backup.sh', tip: "0 3 * * * ejecuta el script cada día a las 03:00." },
        { type: "choice", tecnito: "¿Cuántos campos de tiempo tiene una línea cron estándar?", title: "Formato Crontab", opts: ["3", "4", "5", "6"], correct: 2 }
      ]},
      { id: 9, icon: "🛡️", name: "Red y Firewall", steps: [
        { type: "teach", tecnito: "Diagnostica puertos con <code>ss -tulnp</code> y protege el servidor con <strong>ufw</strong>.", title: "📘 Lección 9: Redes en Linux", explain: "<code>sudo ufw allow 22/tcp</code> abre SSH de forma segura.", example: 'ip addr\nss -tulnp', tip: "Nunca cierres el puerto 22 si estás conectado por SSH." },
        { type: "blank", tecnito: "¿Qué comando moderno sustituye a netstat para ver puertos?", title: "Puertos abiertos", codeBefore: '$ ', codeAfter: ' -tulnp', blankAnswer: "ss" }
      ]},
      { id: 10, icon: "🐉", name: "JEFE FINAL", boss: true, steps: [
        { type: "choice", tecnito: "¡Ataca al Dragón del Kernel! ¿Qué comando da permisos 755?", title: "Ataque 1: Permisos", opts: ["chown 755", "chmod 755", "perm 755", "sudo 755"], correct: 1 },
        { type: "tiles", tecnito: "¡Segundo golpe! Filtra errores de un log.", title: "Ataque 2: Tubería", bank: ['cat app.log', '|', 'grep', '"ERROR"'], answer: 'catapp.log|grep"ERROR"' },
        { type: "code", tecnito: "¡GOLPE FINAL! Escribe un bucle <code>for</code> que imprima <code>OK</code>.", title: "Ataque Final Bash", starter: 'for i in 1; do echo "OK"; done', check: (c) => /for\s+.*do\s+echo.*OK.*done/i.test(c), simOut: "OK" }
      ]}
    ]
  },

  powershell: {
    id: "powershell", title: "PowerShell Quest", icon: "💠", accent: "#0ea5e9",
    worlds: [
      { cls: "w1", tag: "MUNDO 1 · GRATIS", title: "Cmdlets Verbo-Sustantivo", levels: [1, 2, 3] },
      { cls: "w2", tag: "MUNDO 2 · GRATIS", title: "Tuberías y Variables $", levels: [4, 5] },
      { cls: "w3", tag: "MUNDO 3 · CAMPUS", title: "Servicios, Procesos y Scripts", levels: [6, 7, 8, 9] },
      { cls: "w4", tag: "MUNDO FINAL · CAMPUS", title: "Castillo Windows Server", levels: [10] }
    ],
    levels: [
      { id: 1, icon: "💠", name: "Write-Host", steps: [
        { type: "teach", tecnito: "¡Hola! En PowerShell los comandos (cmdlets) siempre siguen el formato <strong>Verbo-Sustantivo</strong>.", title: "📘 Lección 1: Write-Host", explain: "Para mostrar texto en pantalla usamos <code>Write-Host \"Hola\"</code>.", example: 'Write-Host "Hola Windows Server"', tip: "PowerShell no distingue mayúsculas de minúsculas en los cmdlets." },
        { type: "tiles", tecnito: "Ordena tu primer cmdlet.", title: "Imprime con Write-Host", bank: ['Write-Host', '"Hola', 'PowerShell"'], answer: 'Write-Host"HolaPowerShell"' },
        { type: "code", tecnito: "Imprime <code>TecnoCore</code> con <code>Write-Host</code>.", title: "PowerShell en vivo", starter: 'Write-Host "TecnoCore"', check: (c) => /write-host\s+["']TecnoCore["']/i.test(c), simOut: "TecnoCore" }
      ]},
      { id: 2, icon: "🔍", name: "Get-ChildItem", steps: [
        { type: "teach", tecnito: "Para listar archivos y carpetas en PowerShell usamos <strong>Get-ChildItem</strong> (alias <code>dir</code> / <code>ls</code>).", title: "📘 Lección 2: Explorar con Get-*", explain: "Casi todos los comandos de consulta empiezan por <code>Get-</code>.", example: 'Get-ChildItem C:\\Users', tip: "Get-Help <comando> te muestra la ayuda oficial." },
        { type: "choice", tecnito: "¿Qué verbo usan los cmdlets que consultan información?", title: "Verbos PowerShell", opts: ["Set-", "Get-", "New-", "Remove-"], correct: 1 },
        { type: "blank", tecnito: "Completa el cmdlet para listar archivos.", title: "Listar archivos", codeBefore: 'PS> ', codeAfter: '-ChildItem', blankAnswer: "Get" }
      ]},
      { id: 3, icon: "💲", name: "Variables $", steps: [
        { type: "teach", tecnito: "Al igual que PHP, todas las variables en PowerShell empiezan por <strong>$</strong>.", title: "📘 Lección 3: Variables y Objetos", explain: "Puedes guardar texto o números: <code>$servidor = \"DC01\"</code>.", example: '$equipo = "ASIR-PC"\nWrite-Host $equipo', tip: "En PowerShell todo es un objeto .NET con propiedades." },
        { type: "blank", tecnito: "Completa el símbolo de variable.", title: "Variable PowerShell", codeBefore: '', codeAfter: 'ip = "192.168.1.10"', blankAnswer: "$" },
        { type: "code", tecnito: "Crea <code>$a = \"OK\"</code> y muéstrala con <code>Write-Host</code>.", title: "Variable en vivo", starter: '$a = "OK"\nWrite-Host $a', check: (c) => /\$a\s*=\s*["']OK["']/i.test(c) && /write-host\s+\$a/i.test(c), simOut: "OK" }
      ]},
      { id: 4, icon: "⚙️", name: "Servicios", steps: [
        { type: "teach", tecnito: "Administra servicios y procesos de Windows en 1 línea.", title: "📘 Lección 4: Get-Service y Get-Process", explain: "<code>Get-Service</code> muestra los servicios de Windows y <code>Stop-Process</code> detiene un proceso.", example: 'Get-Service -Name Spooler\nRestart-Service -Name Spooler', tip: "Con -Name filtras directamente por nombre." },
        { type: "choice", tecnito: "¿Qué cmdlet muestra los servicios del sistema Windows?", title: "Servicios Windows", opts: ["Get-Daemon", "Get-Service", "Show-Services", "List-Svc"], correct: 1 },
        { type: "tiles", tecnito: "Consulta el proceso explorer.", title: "Consultar proceso", bank: ['Get-Process', '-Name', 'explorer'], answer: 'Get-Process-Nameexplorer' }
      ]},
      { id: 5, icon: "🧪", name: "Where-Object", steps: [
        { type: "teach", tecnito: "En PowerShell la tubería <code>|</code> pasa <strong>objetos reales</strong>, no solo texto.", title: "📘 Lección 5: Filtrar con Where-Object", explain: "Usa <code>$_</code> para referirte al objeto actual dentro de <code>Where-Object</code>.", example: 'Get-Service | Where-Object { $_.Status -eq "Running" }', tip: "-eq significa igual, -gt mayor que, -lt menor que." },
        { type: "blank", tecnito: "¿Qué operador significa 'igual que' en PowerShell?", title: "Comparación -eq", codeBefore: '$_.Status ', codeAfter: ' "Running"', blankAnswer: "-eq" },
        { type: "choice", tecnito: "¿Qué representa $_ dentro de Where-Object?", title: "Objeto actual", opts: ["El disco duro", "El objeto actual de la tubería", "La fecha", "El usuario"], correct: 1 }
      ]},
      { id: 6, icon: "🔀", name: "If / Else", steps: [
        { type: "teach", tecnito: "¡Bienvenido al Mundo Campus! Condicionales con llaves <code>{ }</code>.", title: "📘 Lección 6: If en PowerShell", explain: "<code>if ($nota -ge 5) { Write-Host \"Aprobado\" }</code>.", example: 'if ($x -gt 10) { Write-Host "Alto" }', tip: "Usa -ge para mayor o igual." },
        { type: "blank", tecnito: "¿Qué operador significa mayor o igual?", title: "Operador -ge", codeBefore: 'if ($nota ', codeAfter: ' 5) { }', blankAnswer: "-ge" }
      ]},
      { id: 7, icon: "🔁", name: "ForEach-Object", steps: [
        { type: "teach", tecnito: "Recorre listas de usuarios o archivos con <strong>foreach</strong>.", title: "📘 Lección 7: Bucles en PowerShell", explain: "<code>foreach ($u in $usuarios) { Write-Host $u }</code>.", example: '1..3 | ForEach-Object { Write-Host $_ }', tip: "1..3 genera automáticamente 1, 2 y 3." },
        { type: "choice", tecnito: "¿Qué genera 1..4 en PowerShell?", title: "Rango numérico", opts: ["Error", "1, 2, 3, 4", "Solo 4", "1.4"], correct: 1 }
      ]},
      { id: 8, icon: "🌐", name: "Red TCP", steps: [
        { type: "teach", tecnito: "Prueba puertos y conexiones como un admin de sistemas con <strong>Test-NetConnection</strong>.", title: "📘 Lección 8: Diagnóstico de Red", explain: "<code>Test-NetConnection google.com -Port 443</code> comprueba si el puerto responde.", example: 'Test-NetConnection 192.168.1.1 -Port 22', tip: "Alias rápido: tnc." },
        { type: "blank", tecnito: "Completa el cmdlet de prueba de red.", title: "Test de red", codeBefore: 'Test-', codeAfter: ' 8.8.8.8 -Port 53', blankAnswer: "NetConnection" }
      ]},
      { id: 9, icon: "📜", name: "Política .ps1", steps: [
        { type: "teach", tecnito: "Los scripts se guardan como <code>.ps1</code> y Windows controla su ejecución.", title: "📘 Lección 9: ExecutionPolicy", explain: "Usa <code>Set-ExecutionPolicy RemoteSigned</code> para permitir tus scripts locales.", example: 'Get-ExecutionPolicy', tip: "No uses Bypass en producción sin motivo." },
        { type: "choice", tecnito: "¿Cuál es la extensión de los scripts PowerShell?", title: "Extensión", opts: [".sh", ".ps1", ".bat", ".pw"], correct: 1 }
      ]},
      { id: 10, icon: "🐉", name: "JEFE FINAL", boss: true, steps: [
        { type: "choice", tecnito: "¡Ataca al Dragón de Windows! ¿Cómo se compara igualdad?", title: "Ataque 1: Comparador", opts: ["==", "-eq", "===", "eq"], correct: 1 },
        { type: "tiles", tecnito: "¡Segundo golpe! Filtra servicios activos.", title: "Ataque 2: Pipeline", bank: ['Get-Service', '|', 'Where-Object', '{ $_.Status -eq "Running" }'], answer: 'Get-Service|Where-Object{$_.Status-eq"Running"}' },
        { type: "code", tecnito: "¡GOLPE FINAL! Imprime <code>ASIR</code> usando <code>Write-Host</code>.", title: "Ataque Final PowerShell", starter: 'Write-Host "ASIR"', check: (c) => /write-host\s+["']ASIR["']/i.test(c), simOut: "ASIR" }
      ]}
    ]
  }
};
