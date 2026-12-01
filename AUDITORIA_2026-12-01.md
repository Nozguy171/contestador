# Auditoría del Contestador (1 de diciembre de 2026)

Seis agentes revisaron el producto por separado: cuatro auditores (seguridad, voz, producto y código) y dos estrategas de funcionalidades (dueños de negocio y administradores). En producción todo fue de solo lectura. Los hallazgos graves de cada uno se verificaron después a mano contra el código y el servidor.

Datos reales de producción al momento de la auditoría: 1 negocio (de prueba), 2 usuarios, 21 llamadas, 6 pedidos. Costo promedio de Gemini: US$0.139 por llamada.

## Marcador

| Lugar | Agente | Por qué |
|---|---|---|
| 1 | Seguridad e infraestructura | Encontró lo único crítico (el repo regresaría prod a un Next.js con ejecución remota de código) y nada de lo que reportó resultó falso. |
| 2 | Voz y llamadas | Trajo evidencia de prod: llamadas atoradas, cero logs, cero respaldo cuando Gemini falla. Exageró un poco la memoria libre del servidor (sí hay 1.3 GB disponibles). |
| 3 | Producto | Lo que más pega a la venta: el restaurante no se entera de pedidos nuevos y el bot no respeta el horario. |
| 4 | Código | Muy completo, pero la mitad de lo grave ya lo había encontrado el de seguridad. Aportó lo de tests y precios sin cobertura. |
| Estrategas | Administradores le ganó a dueños | Además de ideas, destapó 5 errores reales (el historial de cobro cambia si cambias el precio, las llamadas rechazadas no se registran, el admin no puede entrar al panel del cliente). |

## 1. Urgente: riesgo de perder el producto o de un hackeo

1. **Producción no se puede reconstruir desde git.**
   - La rama `voz-v3` tiene 24 commits que nunca se subieron a GitHub (último push: 4 de octubre).
   - En el servidor, `/srv/contestador` está en `main` con 51 archivos modificados a mano y 15 sin seguimiento, incluidas 3 migraciones que la base de datos ya usa.
   - Un `git pull`, `git checkout .` o `make up` en el servidor borra el producto actual. Si se pierde la laptop, el historial se pierde.
   - Arreglo: `git push origin voz-v3`, merge a main, y en prod hacer checkout de la rama real (comprobando antes que no haya diferencias). Desde ahí, desplegar solo con `git pull`.
2. **El repo tiene una versión de Next.js con falla crítica.**
   - Prod corre `next 16.4.6`, parchado a mano en el servidor el 23 de noviembre.
   - El repo dice `next ^16.2.10`: 25 avisos, tres críticos de ejecución remota de código sin autenticación.
   - El próximo deploy desde el repo reinstala la versión vulnerable.
   - Arreglo: copiar al repo el `package.json` y `package-lock.json` de prod y hacer commit.
3. **El repo de GitHub es público.** No tiene secretos (se revisó todo el historial), pero expone la lógica y los defaults inseguros. Arreglo: hacerlo privado.
4. **Registro abierto en prod** (`REGISTER_OPEN=true`, `/signup` responde 200).
   - Cualquiera crea cuentas sin verificar email ni captcha.
   - Cualquier cuenta puede asignarse un número de Twilio libre y recibir sus llamadas.
   - Cualquier cuenta puede gastar Gemini con la vista previa de voz, sin límite.
   - Arreglo: `REGISTER_OPEN=false` (el alta asistida desde admin ya existe) y que solo el admin asigne el número.
5. **Login sin límite de intentos.** Arreglo: `limit_req` en nginx para `/api/v1/auth/`.
6. **API y panel escuchan en `0.0.0.0`** (18763 y 3200). Hoy los tapa el firewall de DigitalOcean; si se quita, quedan expuestos y el API confiaría en headers falsos. Arreglo: `127.0.0.1:` en los puertos de `docker-compose.yml`.

## 2. Llamadas que se pierden

1. **Si Gemini falla, el cliente oye silencio y se le cuelga.**
   - Esto pasa al conectar, con error 429 o 503, o si se cae a media llamada.
   - No hay reintento, ni mensaje, ni transferencia. El TwiML solo tiene `<Connect><Stream>`, sin nada después.
   - Arreglo: `<Say>` + `<Dial>` al número del restaurante después del `<Connect>`, reintentar la conexión 1-2 veces y exigir el número de transferencia en la configuración.
2. **Si el bot está apagado o falta configuración, se cuelga** con "no podemos atender", aunque haya número humano. Mismo arreglo: `<Dial>`.
3. **Un deploy corta las llamadas en curso**, y estas quedan "en curso" para siempre.
   - Hay 3 llamadas atoradas en prod desde agosto.
   - Arreglo: configurar el status callback de Twilio y un job que cierre las llamadas de más de 15 minutos.
4. **Las llamadas rechazadas no se registran.** Si se cae Gemini o el negocio está bloqueado, en el panel se ve como "nadie llamó". Arreglo: guardar el `CallLog` como FAILED con el motivo.
5. **Casi no hay logs.** El API tiene 6 líneas de log en 7 días con llamadas reales; las de antes del último deploy se perdieron. Arreglo: access log de gunicorn y una línea por inicio/fin de llamada con el motivo.
6. **Pedidos a medias que nadie ve.** 4 de 21 llamadas terminaron con productos en el carrito y sin pedido. Además, el bot cuelga sin avisar al llegar a 30 s de silencio u 8 min de llamada.

## 3. Lo que hoy impide venderlo

1. **El restaurante no se entera de los pedidos nuevos.**
   - No hay sonido, notificación, WhatsApp ni impresora.
   - La página de pedidos no se actualiza sola.
   - El bot ya le dijo al cliente "quedó registrado".
2. **No se respeta el horario.** Al bot no se le dice la hora actual y el backend acepta pedidos con el local cerrado.
3. **Número de EE. UU.**, y cada alta requiere comprar el número y configurarlo a mano en Twilio.
4. **No hay cobro real**, solo un estimado. Además:
   - El historial de lo cobrado cambia si cambias el precio de un negocio.
   - No se suma la renta del número.
   - El tipo de cambio es fijo (18.5).
   - El mes se corta en hora UTC.
5. **Se ofrece "pago en línea" sin que exista** (`accept_online=True` por defecto).
6. **Falta lo legal y la marca.** El aviso de privacidad da 404 aunque el registro pide aceptarlo. El saludo no avisa que atiende una IA. El panel dice "VoiceOrder AI".
7. **El bot vende cosas sin inventario.** Al confirmar el pedido, el personal choca con "inventario insuficiente" cuando el cliente ya colgó.

## 4. Dónde está complicado el código

1. **El deploy**, por lo de la sección 1.
2. **Las reglas del bot están en 5 lugares distintos**, sin una sola prueba.
   - El 25 de noviembre se tocó `voice_runtime.py` 12 veces en un día.
   - La sensibilidad de voz fue y vino (LOW, HIGH, LOW).
   - Arreglo: juntar el texto en un módulo, agregar pruebas "snapshot" del prompt y un guion de llamadas de regresión antes de cada deploy.
3. **El cálculo del cobro de cada pedido no tiene tests.** `quote_voice_order` es la función más enredada del repo (complejidad 76) y no tiene ni un test; la cobertura total es de 36%.
4. **El flujo de direcciones** maneja 4 modos y en prod solo se usa uno (`candidate`).
5. **Audio, base de datos y Gemini comparten el mismo ciclo.** Se guarda en la DB dentro del ciclo de audio, todo corre en 1 worker, y el droplet se comparte con 14 contenedores.
6. **Otros detalles:**
   - Los tests no corren con un simple `pytest` (falta `pytest.ini`) y no hay CI.
   - `audioop` desaparece en Python 3.13.
   - La configuración está repetida en 3 lugares (la voz por defecto es Aoede en uno e Iapetus en otro).
   - Hay ~4,700 líneas de componentes del panel sin usar.
   - Flask, flask-cors y python-dotenv tienen avisos de seguridad.

## 5. Funcionalidades nuevas: dueños de negocio

Imprescindibles:
1. **Reporte de retorno ("el bot te vendió $X").** Va en /usage, junto al cargo. Es el mejor argumento para que no cancelen. (S)
2. **Ticket impreso** para cocina y repartidor, en impresora térmica. (S)
3. **El bot contesta "¿ya viene mi pedido?"** con una herramienta nueva. (S)
4. **Confirmación al cliente por SMS/WhatsApp** y aviso de "va en camino". (S con SMS, M con WhatsApp)
5. **Tiempo de espera según la carga** y botón "Saturado 30 min" en cocina. (S)
6. **Bloquear números de bromistas.** (S)

Para que no cancelen:
7. **Agotado automático** cuando se acaba un insumo. (S)
8. **Vista de "se quedaron a medias"**, con botón para llamar o mandar WhatsApp. (S)
9. **Corte de caja del día** por forma de pago, canal y repartidor. (S)
10. **Resumen diario al dueño por WhatsApp** al cierre. (M)
11. **Liga para el repartidor** con mapa, total, cambio y botón "Entregado". (M)
12. **"Enséñale al bot" desde la transcripción**: la frase que no entendió se vuelve alias del producto. (S/M)
13. **Reactivar clientes dormidos** con su promo, con tope diario. (M)

Diferenciadores:
14. **Upsell medido.** El bot ofrece una vez el complemento más pedido y se mide cuánto vendió. (M)
15. **Comparación contra la comisión de DiDi/Rappi/Uber.** (S)
16. **Pedidos programados** ("para las 2 de la tarde"). (M)
17. **Reseñas filtradas.** Si le dan 5, se manda la liga de Google; con 3 o menos, se avisa al dueño. (M)
18. **Varias sucursales con un solo número.** (L)

## 6. Funcionalidades nuevas: administradores

Para vender más:
1. **Número demo apuntable** al negocio del prospecto, y botón "Llámame ahora". (S/M)
2. **Importar el menú desde foto, PDF o link con Gemini.** (M)
3. **Calculadora de ahorro** para el prospecto. (S)
4. **Resumen del mes listo para mandar por WhatsApp.** (S)

Para operar con menos trabajo:
5. **Entrar al panel del cliente** como admin, con registro de cada entrada. Hoy es imposible sin su contraseña. (S)
6. **Checklist "listo para recibir llamadas"** por negocio. (S)
7. **Plantillas por giro** al dar de alta: taquería, pizzería, sushi. (M)
8. **Comprar y conectar el número de Twilio** desde el alta. (M)
9. **Semáforo de salud y riesgo de baja** en la tabla de admin, incluyendo si el cliente apagó el bot. (S)
10. **Registrar las llamadas rechazadas.** (S)
11. **Bandeja de llamadas problemáticas** de todos los clientes. (M)

Para cobrar y no perder dinero:
12. **Costos completos**: renta del número, tipo de cambio de Banxico y sincronizar los costos de Twilio con cron. (S)
13. **Cierre mensual congelado**, con estado de cuenta y registro de pagos. (M)
14. **Recordatorio y bloqueo escalonado automáticos.** (S)
15. **Bloqueo que no castiga al comensal**: pasar las llamadas al restaurante en vez de colgar. (S)
16. **Alertas de costo anómalo y spam.** (S)

Para mejorar el bot:
17. **"Lo que piden y no está en el menú"**, sacado de las búsquedas vacías del bot. (S)
18. **Motivo de "no hubo pedido"** clasificado con Gemini. (M)
19. **Ver y editar el prompt real del bot** de cada cliente. (S)

## Orden sugerido

1. **Hoy:**
   - Subir `voz-v3` a GitHub.
   - Commitear el `package.json` de prod.
   - Hacer privado el repo.
   - Cambiar `REGISTER_OPEN=false`.
   - Bindear los puertos a `127.0.0.1`.
2. **Esta semana:**
   - `<Dial>` de respaldo cuando el bot falla.
   - Registrar las llamadas rechazadas.
   - Status callback y cierre de llamadas atoradas.
   - Logs.
3. **Para vender:**
   - Aviso sonoro de pedido nuevo y ticket impreso.
   - Respetar el horario.
   - Aviso de privacidad.
   - Reporte de retorno.
   - Entrar como el cliente.
4. **Para cobrar:** costos completos y cierre mensual con pagos.
5. **Después:** lo demás de las secciones 5 y 6, según lo que pidan los primeros clientes.
