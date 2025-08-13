# Sistema Web de Paquetería

Sistema completo para la gestión de paquetería que incluye recepción, procesamiento y despacho de paquetes con gestión de clientes.

## Características

- **Gestión de Clientes**: Registro y administración de clientes
- **Recepción de Paquetes**: Registro de nuevos paquetes con número de seguimiento automático
- **Procesamiento**: Control del flujo de estados de los paquetes
- **Despacho**: Finalización del proceso de entrega
- **Consulta de Estado**: API para consultar el estado de cualquier paquete
- **Interfaz Web Moderna**: Diseño responsive con Bootstrap

## Estados de Paquetes

1. **RECIBIDO**: Paquete registrado en el sistema
2. **EN_PROCESAMIENTO**: Paquete siendo procesado
3. **DESPACHADO**: Paquete enviado al destino

## Instalación

1. Instalar las dependencias:
```bash
pip install -r requirements.txt
```

2. Ejecutar la aplicación:
```bash
python app.py
```

3. Abrir el navegador en: `http://localhost:5000`

## Uso

### Registro de Clientes
- Accede a "Clientes" → "Nuevo Cliente"
- Completa la información requerida
- El cliente quedará disponible para asignación de paquetes

### Registro de Paquetes
- Accede a "Paquetes" → "Nuevo Paquete"
- Selecciona el cliente destinatario
- Completa la información del paquete
- Se generará automáticamente un número de seguimiento

### Procesamiento de Paquetes
- En la lista de paquetes, usa los botones de acción:
  - **Procesar**: Cambia el estado a "EN_PROCESAMIENTO"
  - **Despachar**: Cambia el estado a "DESPACHADO"

### Consulta de Estado
- Desde la página principal, ingresa el número de seguimiento
- También disponible vía API: `/api/paquetes/estado/{numero_seguimiento}`

## Estructura del Proyecto

```
sistema-paqueteria/
├── app.py              # Aplicación principal Flask
├── requirements.txt    # Dependencias Python
├── README.md          # Documentación
├── paqueteria.db      # Base de datos SQLite (se crea automáticamente)
└── templates/         # Plantillas HTML
    ├── base.html      # Plantilla base
    ├── index.html     # Página principal
    ├── clientes.html  # Lista de clientes
    ├── nuevo_cliente.html
    ├── paquetes.html  # Lista de paquetes
    └── nuevo_paquete.html
```

## API Endpoints

- `GET /api/paquetes/estado/{numero_seguimiento}` - Consultar estado de paquete

## Tecnologías Utilizadas

- **Backend**: Python Flask
- **Base de Datos**: SQLite con SQLAlchemy
- **Frontend**: HTML5, Bootstrap 5, JavaScript
- **Iconos**: Font Awesome

## Autor

Sistema desarrollado para gestión eficiente de paquetería.
