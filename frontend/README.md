# SPA (sin build)

ES modules + CSS, CSP estricta (`default-src 'self'`), contenido dinámico con `textContent`.
`config.js` se genera en el despliegue (`scripts/publish-frontend.sh`); para desarrollo local copie
`config.template.js` a `config.js` y apunte `apiBase` a la URL del API.

| Vista | Rol | Archivo |
|---|---|---|
| Matrícula (oferta, carrito, horario, SAGA, pago) | Student | `js/views/student.js` |
| Estudiante 360 | Tutor | `js/views/tutor.js` |
| Evidencias | Auditor | `js/views/auditor.js` |
| Cloud Operations Dashboard | Administrator | `js/views/ops.js` |
| Mesa de Ayuda | HelpDesk | `js/views/helpdesk.js` |
